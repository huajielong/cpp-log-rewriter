#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
日志字符串替换器：根据 JSON 改写结果和位置映射，在源文件中精确定位替换字符串内容。

用法：
  python3 log_strings_applier.py \
    --rewrites /tmp/layer1/layer1_rewrites.json \
    --locations /tmp/layer1/layer1_string_locations.json \
    --files /tmp/layer1/layer1_files_with_msgs.txt
"""

import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Set, Tuple

# C/C++ 格式说明符正则
FORMAT_SPEC_RE = re.compile(r'%[-+ #0]*(\d+|\*)?(\.(\d+|\*))?([hlLjzt]|ll|hh)?([diufFeEgGxXoscpaAn%])')

# 字符串字面量正则（严格按行内匹配，禁止跨行匹配换行符）
_STR_LIT_PAT = '"((?:[^"\\\\\\n]|\\\\.)*)"'
STRING_LITERAL_RE = re.compile(_STR_LIT_PAT)


def check_format_consistent(orig: str, new: str) -> bool:
    """校验改写前后的格式说明符完全一致"""
    return FORMAT_SPEC_RE.findall(orig) == FORMAT_SPEC_RE.findall(new)

def apply_rewrite_to_file(filepath: str, file_locations: List[dict], rewrite_map: Dict[str, str]) -> Tuple[str, int, int]:
    """对一个文件执行字符串替换
    返回:(filepath,替换次数,文件是否变更)
    """
    try:
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()
    except Exception as e:
        return (filepath, 0, f"读取失败: {e}")

    # 保留原始内容快照(用于跨行拼接匹配,避免已被替换的行干扰)
    original_lines = lines[:]

    # 按行号分组(从大到小排序,避免行号偏移)
    locs_by_line: Dict[int, List[dict]] = {}
    for loc in file_locations:
        line_no = loc['line']
        if line_no not in locs_by_line:
            locs_by_line[line_no] = []
        locs_by_line[line_no].append(loc)

    # 从后往前处理,避免偏移
    sorted_lines = sorted(locs_by_line.keys(), reverse=True)
    changed = False
    total_replacements = 0

    for line_no in sorted_lines:
        locs = locs_by_line[line_no]
        # 从后往前处理同一行上的多个字符串
        line_idx = line_no - 1  # 0-based index
        if line_idx >= len(lines):
            continue
        line = lines[line_idx]
        line_changed = False

        # 对该行上的每个定位点进行替换（从后往前避免偏移）
        for loc in sorted(locs, key=lambda x: x['col'], reverse=True):
            original = loc['original']
            col = loc['col']
            rewritten = rewrite_map.get(original)
            if not rewritten or not check_format_consistent(original, rewritten):
                continue

            # 检查该位置上是否确实是原始字符串
            end_line = loc.get('end_line', line_no)

            if line_no != end_line:
                # --- 跨行字符串替换 ---
                end_idx = end_line - 1
                if end_idx >= len(lines):
                    continue
                merged = ''.join(original_lines[line_idx:end_idx + 1])
                # 用正则从 merged 中提取所有字符串字面量内容，拼接后匹配 original
                all_strs = STRING_LITERAL_RE.findall(merged)
                if not all_strs:
                    continue
                merged_content = ''.join(all_strs)
                if merged_content != original:
                    continue

                # 在原始文本中定位字符串字面量区域（第一个 " 到最后一个 "）
                first_quote = merged.find('"')
                last_quote = merged.rfind('"')
                if first_quote < 0 or last_quote <= first_quote:
                    continue
                quoted_region = merged[first_quote:last_quote + 1]

                # 验证：提取所有引号内容拼合成 original
                inner_parts = []
                for m in STRING_LITERAL_RE.finditer(quoted_region):
                    inner_parts.append(m.group(1))
                if ''.join(inner_parts) != original:
                    continue

                # 跨行替换策略：逐行替换每个 "..." 片段
                # 将 rewritten 按行分配（平均分割单词）
                rewritten_words = rewritten.split()
                n_sources = len(all_strs)
                if n_sources == 0:
                    continue

                # 计算每行应分配的词数
                base_per_line = len(rewritten_words) // n_sources
                extra = len(rewritten_words) % n_sources
                str_iter = iter(rewritten_words)
                for line_offset in range(end_idx - line_idx + 1):
                    cur_idx = line_idx + line_offset
                    # 找到该行上的字符串字面量
                    local_strs = list(STRING_LITERAL_RE.finditer(original_lines[cur_idx]))
                    if not local_strs:
                        continue
                    # 计算该行分配的单词数
                    n_words = base_per_line + (1 if line_offset < extra else 0)
                    if n_words == 0:
                        continue
                    line_words = []
                    for _ in range(n_words):
                        try:
                            line_words.append(next(str_iter))
                        except StopIteration:
                            break
                    line_replacement = ' '.join(line_words)
                    # 保留原始字符串片段的前导/后续空格
                    local_m = local_strs[0]
                    old_local = local_m.group(0)
                    inner = local_m.group(1)
                    if inner.startswith(' ') and not line_replacement.startswith(' '):
                        line_replacement = ' ' + line_replacement
                    if inner.endswith(' ') and not line_replacement.endswith(' '):
                        line_replacement = line_replacement + ' '
                    # 从 original_lines 确定旧字符串并替换
                    lines[cur_idx] = original_lines[cur_idx].replace(
                        old_local, '"' + line_replacement + '"', 1)
                # 确认所有单词都分配完毕
                try:
                    remaining = list(str_iter)
                    if remaining:
                        # 有剩余单词追加到最后一行
                        lines[end_idx] = lines[end_idx].rstrip('\n') + ' '.join(remaining) + (lines[end_idx][-1] if lines[end_idx].endswith('\n') else '')
                except StopIteration:
                    pass
                # 跨行替换直接修改了 lines[]; 同步 line 变量
                line = lines[line_idx]
                total_replacements += 1
                line_changed = True
            else:
                # --- 单行字符串替换 ---
                # 先尝试按存储的列位置替换
                if line[col:].startswith(original):
                    line = line[:col] + rewritten + line[col + len(original):]
                    total_replacements += 1
                    line_changed = True
                else:
                    # 列位置不匹配时回退到全文 find()
                    pos = line.find(original)
                    if pos >= 0:
                        line = line[:pos] + rewritten + line[pos + len(original):]
                        total_replacements += 1
                        line_changed = True

        # 行内所有 loc 处理完毕，写回该行
        if line_changed:
            lines[line_idx] = line
        changed = changed or line_changed

    if changed:
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                f.writelines(lines)
            return (filepath, total_replacements, True)
        except Exception as e:
            return (filepath, total_replacements, f"写入失败: {e}")

    return (filepath, 0, False)


class LogStringsApplier:
    """日志字符串替换器"""

    def __init__(self, rewrites_path: str, locations_path: str, max_workers: int = 8):
        self.rewrites_path = rewrites_path
        self.locations_path = locations_path
        self.max_workers = max_workers
        self.rewrite_map: Dict[str, str] = {}
        self.locations: Dict[str, List[dict]] = {}
        self.fallback_map: Dict[str, str] = {}

    def load(self, fallback_path: str = None):
        """加载改写结果和位置映射，分离一致和不一致的条目

        Args:
            fallback_path: 可选的 fallback JSON 路径，对仍无效的条目做强制改写
        """
        with open(self.rewrites_path, 'r') as f:
            self.rewrite_map = json.load(f)
        with open(self.locations_path, 'r') as f:
            self.locations = json.load(f)

        # 分离一致和不一致的改写
        self.valid_rewrites: Dict[str, str] = {}
        self.invalid_rewrites: Dict[str, str] = {}
        self.unchanged: Dict[str, str] = {}
        for k, v in self.rewrite_map.items():
            if k == v:
                self.unchanged[k] = v
            elif check_format_consistent(k, v):
                self.valid_rewrites[k] = v
            else:
                self.invalid_rewrites[k] = v

        if self.unchanged:
            print(f"  [WARN] {len(self.unchanged)} 条字符串未改变:")
            for k in self.unchanged:
                print(f"      {k!r} → {k!r}")

        if self.invalid_rewrites:
            print(f"  [WARN] {len(self.invalid_rewrites)} 条格式说明符不匹配:")
            for k, v in self.invalid_rewrites.items():
                print(f"      {k!r} → {v!r}")

        # 如果提供了 fallback 映射，对未被 valid 接受的条目做强制改写
        if fallback_path and os.path.isfile(fallback_path):
            with open(fallback_path, 'r') as f:
                self.fallback_map = json.load(f)
            fallback_accepted = 0
            for k in list(self.unchanged.keys()):
                if k in self.fallback_map and check_format_consistent(k, self.fallback_map[k]):
                    self.valid_rewrites[k] = self.fallback_map[k]
                    del self.unchanged[k]
                    fallback_accepted += 1
            for k in list(self.invalid_rewrites.keys()):
                if k in self.fallback_map and check_format_consistent(k, self.fallback_map[k]):
                    self.valid_rewrites[k] = self.fallback_map[k]
                    del self.invalid_rewrites[k]
                    fallback_accepted += 1
            if fallback_accepted:
                print(f"  [INFO] fallback 强制改写成功: {fallback_accepted} 条")

        print(f"加载 {len(self.rewrite_map)} 个改写映射（其中 {len(self.valid_rewrites)} 个有效，{len(self.invalid_rewrites)} 个格式不匹配待重试，{len(self.unchanged)}个未改变待重试@fallback{len(self.fallback_map)}条)")

    def run(self) -> Tuple[List[Tuple[str, int, object]], Dict[str, str]]:
        """执行替换

        Returns:
            results: 替换结果列表
            remaining_invalid: 仍不匹配的改写条目（供重试处理）
        """
        # 按文件分组定位点（仅用有效改写）
        file_locations: Dict[str, List[dict]] = {}
        for s, locs in self.locations.items():
            if s not in self.valid_rewrites:
                continue
            for loc in locs:
                fp = loc['file']
                if fp not in file_locations:
                    file_locations[fp] = []
                file_locations[fp].append(loc)

        print(f"将处理 {len(file_locations)} 个文件")
        results = []
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            future_map = {
                executor.submit(apply_rewrite_to_file, fp, locs, self.valid_rewrites): fp
                for fp, locs in file_locations.items()
            }
            for future in as_completed(future_map):
                fp = future_map[future]
                try:
                    result = future.result()
                    results.append(result)
                    fp, count, status = result
                    if count > 0:
                        print(f"  [OK] {fp}: {count} 处替换")
                    elif isinstance(status, str):
                        print(f"  [ERR] {fp}: {status}")
                except Exception as e:
                    print(f"  [ERR] {fp}: {e}")
                    results.append((fp, 0, str(e)))

        # 统计
        total = sum(r[1] for r in results)
        changed_files = sum(1 for r in results if r[1] > 0)
        print(f"\n总计：{total} 处替换，{changed_files} 个文件变更")

        # 返回未通过校验的条目（供上层重试），包含格式不匹配和未改变的
        remaining_invalid = {}
        remaining_invalid.update(self.invalid_rewrites)
        remaining_invalid.update(self.unchanged)
        return results, remaining_invalid


def main():
    import argparse
    parser = argparse.ArgumentParser(description='应用日志字符串改写结果到源文件')
    parser.add_argument('--rewrites', required=True, help='改写结果 JSON 文件')
    parser.add_argument('--locations', required=True, help='字符串位置映射 JSON 文件')
    parser.add_argument('--workers', type=int, default=8, help='并发工作线程数')
    parser.add_argument('--fallback', default=None,
                        help='fallback 强制改写 JSON 文件（对仍未通过的条目做强制替换）')
    args = parser.parse_args()

    applier = LogStringsApplier(args.rewrites, args.locations, args.workers)
    applier.load(fallback_path=args.fallback)
    results, remaining_invalid = applier.run()

    # 输出未通过校验的条目（供重试使用）
    if remaining_invalid:
        invalid_path = os.path.splitext(args.rewrites)[0] + '_invalid.json'
        with open(invalid_path, 'w') as f:
            json.dump(remaining_invalid, f, indent=2, ensure_ascii=False)
        print(f"未通过校验的条目已写入: {invalid_path}")
        print(f"提示: 这些条目需要重新改写后再尝试替换（{len(remaining_invalid)} 条)")


if __name__ == '__main__':
    main()
