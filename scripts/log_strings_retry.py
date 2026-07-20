#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
日志字符串改写重试器：对格式说明符不一致或未改变的条目，生成结构化重试信息，
供外部 orchestrator 发送给 Agent 重试改写。

用法：
  python3 log_strings_retry.py \
    --invalid /tmp/layer1/layer1_rewrites_invalid.json \
    --rewrites /tmp/layer1/layer1_rewrites.json \
    --locations /tmp/layer1/layer1_string_locations.json \
    --max-retries 3 \
    --json-output /tmp/layer1/layer1_rewrites_update.json
"""

import json
import os
import re
import sys
from typing import Dict, List, Tuple

# C/C++ 格式说明符正则（与 applier 保持一致）
FORMAT_SPEC_RE = re.compile(
    r'%[-+ #0]*(\d+|\*)?(\.(\d+|\*))?([hlLjzt]|ll|hh)?([diufFeEgGxXoscpaAn%])'
)

# 内置同义替换词典（用于强制改写兜底）
SYNONYM_MAP = {
    # 动词
    "failed": "unable", "fail": "unable", "failure": "problem",
    "found": "detected", "find": "locate", "finding": "locating",
    "get": "retrieve", "gets": "retrieves", "getting": "retrieving",
    "got": "retrieved",
    "set": "configure", "sets": "configures", "setting": "configuring",
    "check": "verify", "checks": "verifies", "checking": "verifying",
    "create": "generate", "creates": "generates", "creating": "generating",
    "add": "append", "adds": "appends", "adding": "appending",
    "remove": "clear", "removes": "clears", "removing": "clearing",
    "run": "execute", "runs": "executes", "running": "executing",
    "open": "access", "opens": "accesses", "opening": "accessing",
    "close": "terminate", "closes": "terminates", "closing": "terminating",
    "save": "store", "saves": "stores", "saving": "storing",
    "load": "read", "loads": "reads", "loading": "reading",
    "write": "output", "writes": "outputs", "writing": "outputting",
    "send": "transmit", "sends": "transmits", "sending": "transmitting",
    "start": "launch", "starts": "launches", "starting": "launching",
    "stop": "halt", "stops": "halts", "stopping": "halting",
    "build": "construct", "builds": "constructs", "building": "constructing",
    "call": "invoke", "calls": "invokes", "calling": "invoking",
    "enter": "input", "enters": "inputs", "entering": "inputting",
    # 名词
    "item": "entry", "items": "entries",
    "file": "document", "files": "documents",
    "list": "catalog", "lists": "catalogs",
    "name": "identifier", "names": "identifiers",
    "type": "category", "types": "categories",
    "size": "magnitude",
    "count": "number", "counts": "numbers",
    "value": "quantity", "values": "quantities",
    "result": "outcome", "results": "outcomes",
    "option": "setting", "options": "settings",
    "input": "source", "inputs": "sources",
    "output": "product", "outputs": "products",
    "info": "information",
    "error": "problem", "errors": "problems",
    "warning": "notice", "warnings": "notices",
    "message": "notification", "messages": "notifications",
    # 形容词 / 副词
    "invalid": "not valid",
    "valid": "acceptable",
    "empty": "blank",
    "null": "none",
    "true": "enabled", "false": "disabled",
    "cannot": "unable to", "can't": "unable to",
    "will not": "will not be",
    "no": "zero",
}

# 句式调整模式
PATTERN_ADJUSTMENTS = [
    # "error: X" → "X error"
    (re.compile(r"^error:\s+(.+)", re.IGNORECASE), lambda m: f"{m.group(1)} error"),
    # "X failed" → "failed to X"
    (re.compile(r"^(.+)\s+failed", re.IGNORECASE), lambda m: f"failed to {m.group(1)}"),
    # "no X" → "X not found" (只对特定名词)
    (re.compile(r"^no\s+(file|item|entry|record|document)s?\s*(.*)", re.IGNORECASE),
     lambda m: f"{m.group(1)} {m.group(2)} not found" if m.group(1) else "not found"),
]


def check_format_consistent(orig: str, new: str) -> bool:
    """校验改写前后的格式说明符完全一致"""
    return FORMAT_SPEC_RE.findall(orig) == FORMAT_SPEC_RE.findall(new)


def get_formats(s: str) -> List[str]:
    """提取字符串中的格式说明符列表"""
    return [m.group(0) for m in FORMAT_SPEC_RE.finditer(s)]


def generate_rewrite_suggestion(text: str) -> str:
    """对字符串做简单的同义改写建议（用于反馈给 Agent 参考）"""
    result = text

    # 第1步：句式调整（优先级高）
    for pattern, transform in PATTERN_ADJUSTMENTS:
        m = pattern.match(result)
        if m:
            result = transform(m)
            if result != text:
                break

    # 第2步：从后往前用同义词典替换（避免部分匹配干扰）
    if result == text:
        tokens = re.split(r'(\s+)', result)
        for i in range(len(tokens)):
            lower = tokens[i].lower().strip(",.!?;:")
            if lower in SYNONYM_MAP:
                replacement = SYNONYM_MAP[lower]
                # 保留原词大小写
                if tokens[i][0].isupper():
                    replacement = replacement[0].upper() + replacement[1:]
                matched = tokens[i]
                punct = ""
                # 分离标点
                if matched and matched[-1] in ",.!?;:":
                    punct = matched[-1]
                    matched = matched[:-1]
                # 只替换首词匹配
                if matched.lower() == lower:
                    tokens[i] = replacement + punct
                    break  # 每句只改一词，避免改得面目全非
        result = ''.join(tokens)

    # 第3步：如果还是没变，尝试更多变换策略
    if result == text:
        words = result.split()
        if len(words) >= 2:
            # 3a: 把"X of Y" → "Y X"
            m = re.match(r"(.+)\s+of\s+(.+)", result)
            if m:
                result = f"{m.group(2)} {m.group(1)}"
            # 3b: 把-leading/last/first 等换序
            elif words[-1].lower() in ('required', 'needed', 'specified'):
                result = f"{words[-1]} {' '.join(words[:-1])}"
            # 3c: 把 "X Y" → "Y of the X"
            elif len(words) == 3 and words[1].lower() == 'to':
                result = f"{' '.join(words[0:2])}"
            # 3d: 尽量做有意义的替换—替换第一个非冠词/介词为同义词
            else:
                for i, w in enumerate(words):
                    lower = w.lower().strip(",.!?;:")
                    if lower in SYNONYM_MAP and lower not in ('the', 'a', 'an', 'to', 'for', 'in', 'of', 'on', 'at', 'by', 'with'):
                        replacement = SYNONYM_MAP[lower]
                        if w[0].isupper():
                            replacement = replacement[0].upper() + replacement[1:]
                        words[i] = replacement
                        break
                new_result = ' '.join(words)
                if new_result != result:
                    result = new_result

    # 第4步：真的是最后办法—有意义的介词/冠词调整（而不是无脑加 "the"）
    if result == text:
        w4 = result.split()
        if len(w4) >= 2 and w4[0].lower() not in ('the', 'a', 'an', 'this', 'that', 'these'):
            result = "this " + result

    return result if result != text else text


def main():
    import argparse
    parser = argparse.ArgumentParser(
        description='重试改写格式说明符不一致或未改变的日志字符串')
    parser.add_argument('--invalid', required=True,
                        help='applier 输出的未通过校验的条目 JSON')
    parser.add_argument('--rewrites', required=True,
                        help='已有的改写结果 JSON（会合并入重试成功的条目）')
    parser.add_argument('--locations', required=True,
                        help='字符串位置映射 JSON（用于输出上下文辅助改写）')
    parser.add_argument('--max-retries', type=int, default=3,
                        help='每条文最多重试次数（默认 3）')
    parser.add_argument('--json-output', required=True,
                        help='合并后的改写结果 JSON 输出路径')
    parser.add_argument('--fallback', action='store_true', default=True,
                        help='对重试失败条目使用内置词典强制改写（默认开启）')
    args = parser.parse_args()

    # 加载数据
    with open(args.invalid, 'r') as f:
        invalid_entries: Dict[str, str] = json.load(f)

    with open(args.rewrites, 'r') as f:
        existing_rewrites: Dict[str, str] = json.load(f)

    with open(args.locations, 'r') as f:
        locations: Dict[str, List[dict]] = json.load(f)

    print(f"需要重试的条目：{len(invalid_entries)} 条")
    print(f"最大重试次数：{args.max_retries}")

    # 按失败原因分类
    unchanged_items = []        # 原文==改写文
    format_mismatch_items = []  # 格式说明符不一致

    for orig, bad_rewrite in invalid_entries.items():
        if orig == bad_rewrite:
            unchanged_items.append(orig)
        else:
            format_mismatch_items.append((orig, bad_rewrite))

    print(f"  未改变：{len(unchanged_items)} 条")
    print(f"  格式不匹配：{len(format_mismatch_items)} 条")

    # 生成结构化重试输出
    # 输出1：未改变条目的重试清单（用"未改变"模板）
    unchanged_retry_path = os.path.splitext(args.json_output)[0] + '_retry_unchanged.txt'
    with open(unchanged_retry_path, 'w') as f:
        for orig in unchanged_items:
            loc_info = locations.get(orig, [])
            context = f"{loc_info[0]['file']}:{loc_info[0]['line']}:{loc_info[0]['col']}" if loc_info else "位置未知"
            suggestion = generate_rewrite_suggestion(orig)
            f.write(f"{orig}||{context}||建议改写为：{suggestion}\n")

    # 输出2：格式不匹配条目的重试清单（用"格式出错"模板）
    fmt_retry_path = os.path.splitext(args.json_output)[0] + '_retry_format.txt'
    with open(fmt_retry_path, 'w') as f:
        for orig, bad_rewrite in format_mismatch_items:
            loc_info = locations.get(orig, [])
            context = f"{loc_info[0]['file']}:{loc_info[0]['line']}:{loc_info[0]['col']}" if loc_info else "位置未知"
            orig_formats = get_formats(orig)
            bad_formats = get_formats(bad_rewrite)
            f.write(f"{orig}||{bad_rewrite}||{context}||原格式符：{orig_formats}||错误格式符：{bad_formats}\n")

    # 输出3：对重试条目的 fallback 强制改写（供重试失败后使用）
    fallback_map = {}
    for orig in unchanged_items:
        fallback_map[orig] = generate_rewrite_suggestion(orig)
    for orig, _ in format_mismatch_items:
        # 对格式不匹配的条目，强制改写但保留原始格式符
        suggestion = generate_rewrite_suggestion(orig)
        # 检查格式符是否被 fallback 改坏了
        if not check_format_consistent(orig, suggestion):
            # 如果 fallback 搞坏了格式，就用原文自己（至少保证格式正确）
            if check_format_consistent(orig, orig):
                suggestion = orig
            else:
                continue
        if check_format_consistent(orig, suggestion):
            fallback_map[orig] = suggestion

    fallback_path = os.path.splitext(args.json_output)[0] + '_fallback.json'
    with open(fallback_path, 'w') as f:
        json.dump(fallback_map, f, indent=2, ensure_ascii=False)

    print(f"\n输出文件：")
    print(f"  未改变重试清单：{unchanged_retry_path}")
    print(f"  格式不匹配重试清单：{fmt_retry_path}")
    print(f"  fallback 强制改写：{fallback_path} ({len(fallback_map)} 条)")
    print(f"\n格式说明：")
    print(f"  未改变：原文||文件:行:列||建议改写为：xxx")
    print(f"  格式不匹配：原文||错误改写||文件:行:列||原格式符：[...]||错误格式符：[...]")


if __name__ == '__main__':
    main()
