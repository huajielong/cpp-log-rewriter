#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
日志字符串提取器：从 C++ 源文件中提取日志/输出字符串常量。

方案 C：提取所有字符串字面量 → 启发式过滤标明显非日志的 → 输出
对无法判断的条目标记为 suspect，由上游 Agent 做最终判断。

用法：
  python3 log_strings_extractor.py --files layer1_files.txt --output-dir /tmp/layer1

输入：
  --files：文本文件，每行一个 .cc/.hh 源文件路径
  --output-dir：输出目录

输出：
  {output_dir}/unique_strings.txt - 每行一个去重后的字符串常量
  {output_dir}/string_locations.json - 字符串→定位点映射（含 log_context 分类）
"""

import json
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple, Optional

# =============================================================================
# 日志模式库（用于上下文分析，不再作为提取过滤条件）
# =============================================================================
DEFAULT_LOG_PATTERNS = [
    r'(?<!sn)(?:f?printf|f?printf_s)\s*\(',
    r'(?:cout|cerr|clog)\s*<<',
    r'std::(?:cout|cerr|clog)\s*<<',
    r'printLog\s*\(',
    r'logGeneral\s*\(',
    r'(?:log|logger|logging)\s*[->.]\s*(?:error|warn|info|debug|trace|fatal)\s*\(',
    r'(?:error|warn(?:ing)?|info|debug|trace|fatal)\s*<<',
    # Common LOG macro: LOG(ERROR), DM::LOG(INFO), MY_LOG(DEBUG)
    r'(?:\w*[Ll][Oo][Gg])\s*\(\s*(?:ERROR|WARN(?:ING)?|INFO|DEBUG|TRACE|FATAL)\s*\)',
    r'(?:ASSERT|ASSERT_FMT|CHECK|ENSURE|VERIFY)\s*\(',
    r'throw\s+(?:\w+\s*::\s*)*\w*(?:Error|Exception|Failure)\s*\(',
    r'throw\s+(?:\w+\s*::\s*)*\w*error\w*\s*\(',
    r'exitprogram\s*\(',
]

# 日志上下文关键词（用于 L0 行内判断）
LOG_CONTEXT_KEYWORDS = [
    'printf', 'fprintf', 'sprintf', 'snprintf',
    'cout', 'cerr', 'clog', 'printLog', 'drc_form', 'throw',
    'AddMessage', 'log->', 'logger.', 'LOG(', 'TRACE', 'Message',
    'error', 'warn', 'info', 'debug', 'trace', 'fatal',
    'ASSERT', 'CHECK', 'ENSURE', 'VERIFY',
    'exitprogram',
]

# 明确非日志上下文关键词（字符串出现在这些模式中 → 非日志）
NON_LOG_CONTEXT_PATTERNS = [
    # 文件路径 / 扩展名
    r'#include\s*"',
    r'snprintf\s*\(',  # snprintf 用于格式化字符串到缓冲区，不直接输出
    r'\.(?:cpp|cc|hh|c|h|py|txt|json|xml|yaml|conf|cfg|log|dat)\s*["\']?$',
    # 变量声明（最常见的非日志场景）
    r'(?:const\s+)?(?:std::)?string\s+\w+\s*=\s*"',   # string name = "..."
    r'(?:const\s+)?char\s+\w+\s*(?:\[\]|\[.*?\])\s*=\s*"',  # char name[] = "..."
    r'(?:const\s+)?(?:char|auto|const)\s*\*{1,2}\s*\w+\s*=\s*"',  # char* p = "..."
    # 路径 / 文件操作
    r'(?:path|dir|folder|tmp|temp|home|prefix)\s*["\']?\s*\+?\s*=?\s*["\']',
    r'(?:open|fopen|ifstream|ofstream|fstream)\s*\(',
    # 配置 key / 环境变量
    r'getenv\s*\(',
    r'get_config\s*\(',
    r'GetPrivateProfileString\s*\(',
    # 字典 / map 的 key
    r'\[\s*"',
    r'\.\s*at\s*\(\s*"',
    # operator<< 但左侧不是日志对象
    r'(?:oss?stringstream|istringstream)\s*<<',
    # 正则表达式
    r'regex\s*\(',
    r'regex_search\s*\(',
    r'regex_match\s*\(',
    # UI / 界面相关（非日志输出）
    r'(?:setWindowTitle|setText|setToolTip|setStatusTip)\s*\(',
    r'(?:QMessageBox|QDialog|QLabel)\s*[:\*]',
    r'ui->',
    r'tr\s*\(',
]

# 非日志关键词（行内前缀匹配）
# 注意：`#define` 不移入此处——纯字符串常量宏可能被其他文件的日志 API 跨文件引用，
# 由 L2 grep 分析（_check_L2_grep_macro）判断宏的实际使用上下文。
NON_LOG_KEYWORDS = [
    '#include', '#if', '#ifdef', '#endif',
    'import', 'module',
    'return', 'throw',
    'struct', 'class', 'enum', 'namespace',
    'switch', 'case', 'break', 'continue',
    'void', 'int', 'float', 'double', 'bool',
    'static_cast', 'dynamic_cast', 'reinterpret_cast', 'const_cast',
    'sizeof',
    'new', 'delete',
    'if', 'else', 'for', 'while', 'do',
    'using', 'typedef', 'template',
    r'\.open\s*\(', r'\.close\s*\(',
]

# 编译后的默认日志正则
_DEFAULT_LOG_RE = re.compile('|'.join(DEFAULT_LOG_PATTERNS), re.IGNORECASE)

# 编译后的非日志正则
_NON_LOG_RE = re.compile('|'.join(NON_LOG_CONTEXT_PATTERNS), re.IGNORECASE)

# C/C++ 格式说明符正则
FORMAT_SPEC_RE = re.compile(r'%[-+ #0]*(\d+|\*)?(\.(\d+|\*))?([hlLjzt]|ll|hh)?([diufFeEgGxXoscpaAn%])')

# C++ 字符串字面量正则：匹配 "..."（含转义引号 \"）
STRING_LITERAL_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')


def count_words(text: str) -> int:
    """计算文本中有意义的单词数量"""
    text = text.strip().strip('"')
    if not text:
        return 0
    clean = FORMAT_SPEC_RE.sub(' ', text)
    words = re.findall(r'[a-zA-Z0-9_-]{2,}', clean)
    words = [w.strip('_-') for w in words if w.strip('_-')]
    meaningful = [w for w in words if len(w) > 3 and '_' not in w and '-' not in w]
    small = [w for w in words if w.lower() in ['is', 'to', 'the', 'for', 'in', 'and', 'not', 'are']]
    return len(meaningful) + len(small)


def should_filter_string(text: str, min_word_count: int = 3) -> bool:
    """判断是否应该过滤该字符串（太短、纯格式符等）"""
    stripped = text.strip('"')
    if not stripped:
        return True
    # 纯格式符字符串跳过（如 "%s\n"）
    clean = FORMAT_SPEC_RE.sub('', stripped).strip()
    if not clean or clean in ('\n', '\t', ' ', ',', '.', ':', ';', '(', ')'):
        return True
    # 少于 N 个有意义的单词跳过
    if count_words(text) < min_word_count:
        return True
    return False


def is_config_or_path_string(text: str) -> bool:
    """判断字符串是否是配置文件路径、格式名、文件名等"""
    stripped = text.strip('"')
    
    # 纯路径：/xxx/xxx, ./xxx, xxx/xxx.xxx, C:\xxx
    if stripped.startswith('/') or stripped.startswith('./') or stripped.startswith('../'):
        return True
    if len(stripped) > 2 and stripped[1] == ':' and stripped[2] in ('\\', '/'):
        return True
    # 文件扩展名
    if re.match(r'^\.\w+$', stripped):  # .txt, .json, .conf
        return True
    # 纯数字 / 版本号
    if re.match(r'^[\d.]+$', stripped):
        return True
    # XML/JSON 片段标记
    if stripped.startswith('<') and stripped.endswith('>'):
        return True
    # 纯 key=value
    if re.match(r'^\w+=\w+$', stripped):
        return True
    return False


def normalize_multiline(lines: List[str], start_idx: int) -> Tuple[str, int]:
    """处理跨行字符串，拼接相邻的 \"...\" \"...\"
    
    返回：（拼接后的字符串，处理到的行索引）
    """
    collected = []
    i = start_idx
    
    while i < len(lines):
        stripped = lines[i].rstrip()
        if not stripped.strip():
            i += 1
            continue
        
        # 跳过注释行和预处理指令，不中断跨行字符串的收集
        trimmed = stripped.strip()
        if trimmed.startswith('//') or trimmed.startswith('/*') or trimmed.startswith('*') or trimmed.startswith('#'):
            i += 1
            continue
        
        strings = STRING_LITERAL_RE.findall(stripped)
        if not strings:
            i += 1
            break
        
        collected.append(stripped)
        
        last_string_end = max(m.end() for m in STRING_LITERAL_RE.finditer(stripped))
        remainder = stripped[last_string_end:].strip()
        # 行尾有注释或非字符串代码 → 跨行字符串在此行结束
        if remainder and not remainder.startswith('"'):
            i += 1
            break
        
        i += 1
    all_parts = []
    for line in collected:
        for m in STRING_LITERAL_RE.finditer(line):
            all_parts.append(m.group(0))

    if not all_parts:
        return '', start_idx

    inner_parts = []
    for part in all_parts:
        inner = part[1:-1]
        inner_parts.append(inner)

    result = '"' + ''.join(inner_parts) + '"'
    return result, i - 1


class LogStringExtractor:
    """日志字符串提取器"""

    def __init__(self, extra_patterns: Optional[List[str]] = None,
                 min_word_count: int = 3,
                 log_patterns_only: bool = False,
                 context_lines: int = 5,
                 project_files: Optional[List[str]] = None):
        """
        Args:
            extra_patterns: 额外的日志模式正则列表（仅 log_patterns_only 时使用）
            min_word_count: 最少单词数，低于此值的字符串被过滤
            log_patterns_only: 如果为 True，回退到旧行为（仅提取日志模式匹配的行）
            context_lines: L1 分析时上下文的邻近行数
            project_files: 项目源文件列表（用于 L2 grep 跨文件分析宏使用上下文）
        """
        self.min_word_count = min_word_count
        self.log_patterns_only = log_patterns_only
        self.context_lines = context_lines
        self.strings: Dict[str, List[Dict]] = {}
        self.project_files = project_files or []

        # 合并日志模式（用于 L0 分析和 log_patterns_only 模式）
        patterns = list(DEFAULT_LOG_PATTERNS)
        if extra_patterns:
            patterns.extend(extra_patterns)
        self.log_patterns_re = re.compile('|'.join(patterns), re.IGNORECASE)

#—— 上下文分析 ——————————————————————————————————————————————
    def _has_log_pattern_on_line(self, line: str) -> bool:
        """行内是否包含日志模式"""
        return bool(self.log_patterns_re.search(line))

    def _has_non_log_pattern_on_line(self, line: str, string_start_col: int) -> bool:
        """字符串所在行是否包含明确的非日志上下文"""
        # 检查非日志正则
        if _NON_LOG_RE.search(line):
            return True
        # 检查字符串前面的代码
        prefix = line[:string_start_col].strip().lower()
        for kw in NON_LOG_KEYWORDS:
            if re.search(kw, prefix, re.IGNORECASE):
                return True
        return False

    def _check_L0_line_context(self, line: str, col: int) -> Optional[str]:
        """L0 行内判断：该字符串是否在日志上下文中

        Returns:
            "log" | "non_log" | None（不确定）
        """
        if self._has_log_pattern_on_line(line):
            return "log"
        if self._has_non_log_pattern_on_line(line, col):
            return "non_log"
        return None

    def _check_L1_neighborhood(self, lines: List[str], line_idx: int) -> Optional[str]:
        """L1 邻域判断：下 N 行是否包含日志调用

        处理变量拼接场景：
            string msg = "text";  ← 本行字符串在此
            msg += var;
            LOG(ERROR) << msg;    ← 日志调用在下面几行

        注意：仅向下搜索—向上搜索的误判率太高（上方的日志调用不一定与当前字符串相关），被误判的场景会降级为 suspect 由 LLM Agent 做最终判断，更准确。
        """
        n = self.context_lines

        # 检查下 N 行：搜索该变量的使用
        end = min(len(lines), line_idx + n + 1)
        for i in range(line_idx + 1, end):
            stripped = lines[i].strip()
            if self._has_log_pattern_on_line(stripped):
                return "log"
        return None

    # —— L2：跨文件宏使用 grep 分析 ——
    @staticmethod
    def _extract_macro_name(line: str) -> Optional[str]:
        """从 #define 行提取宏名

        示例：
            #define ABORT_MSG "text"   -> "ABORT_MSG"
            #define MSG                 -> "MSG"
            #define ERR() fprintf(stderr, "text") -> None（含参数，不是纯常量宏）
        """
        stripped = line.strip()
        if not stripped.startswith('#define'):
            return None
        # 去掉 #define
        rest = stripped[len('#define'):].strip()
        if not rest:
            return None
        # 取第一个 token
        first_token = rest.split()[0] if rest.split() else ''
        # 如果有 '(' 则是函数宏，不是纯字符串常量宏
        if '(' in first_token:
            return None
        return first_token

    def _check_L2_grep_macro(self, macro_name: str, string_content: str) -> Optional[str]:
        """L2 grep 分析：纯字符串常量宏是否在项目中被用于日志上下文

        对于 #define MACRO "string" 形式的行，搜索整个项目中宏名的使用点，
        检查使用点所在行是否有日志模式。

        Returns:
            "log" | None（未发现日志使用上下文）
        """
        if not self.project_files or not macro_name:
            return None

        # 在项目源文件中 grep 宏名使用（排除 #define 定义自身）
        for filepath in self.project_files:
            if not os.path.isfile(filepath):
                continue
            try:
                with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                    content = f.read()
            except Exception:
                continue

            for line in content.split('\n'):
                stripped = line.strip()
                # 跳过空行、注释、以及宏定义自身
                if not stripped or stripped.startswith('//') or \
                   stripped.startswith('/*') or stripped.startswith('*'):
                    continue
                if stripped.startswith('#define'):
                    continue

                # 宏名作为独立标识符出现（非前缀/后缀匹配）
                # 用单词边界确保不匹配子字符串
                if re.search(r'\b' + re.escape(macro_name) + r'\b', stripped):
                    if self._has_log_pattern_on_line(stripped):
                        return "log"
        return None

    def _classify_context(self, lines: List[str], line_idx: int, col: int,
                          string_content: str) -> Dict:
        """对字符串做多层上下文分类

        Returns:
            {"level": "log"|"non_log"|"suspect",
             "evidence": "描述信息来源"}
        """
        line = lines[line_idx]

        # L0：行内判断
        level = self._check_L0_line_context(line, col)
        if level == "log":
            return {"level": "log", "evidence": f"L0: line contains log pattern"}

        # 额外启发式：配置路径类字符串直接标记为非日志
        if is_config_or_path_string(string_content):
            return {"level": "non_log", "evidence": "heuristic: config/path string"}

        # L1：邻域判断（即使 L0 标记为 non_log，如 snprintf，也检查下游日志调用）
        l1_level = self._check_L1_neighborhood(lines, line_idx)
        if l1_level == "log":
            return {"level": "log", "evidence": f"L1: nearby log call within {self.context_lines} lines"}

        # 现在再返回 L0 的 non_log 结果（L1 没有发现日志调用）
        if level == "non_log":
            return {"level": "non_log", "evidence": f"L0: non-log context"}

        # L2：grep 跨文件分析（纯字符串常量宏的跨文件日志使用）
        macro_name = self._extract_macro_name(line)
        if macro_name:
            l2_level = self._check_L2_grep_macro(macro_name, string_content)
            if l2_level == "log":
                return {"level": "log",
                        "evidence": f"L2: grep: macro '{macro_name}' used in log context"}

        # 默认：不确定
        return {"level": "suspect", "evidence": "L0+L1: no clear context"}

    # 核心提取
    def extract_from_file(self, filepath: str) -> Dict[str, List[Dict]]:
        """从一个源文件中提取字符串字面量并做上下文分类"""
        result = {}
        try:
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
        except Exception:
            try:
                with open(filepath, 'r', encoding='latin-1') as f:
                    content = f.read()
            except Exception as e:
                print(f"[ERROR] 无法读取文件 {filepath}: {e}")
                return result

        lines = content.split('\n')
        i = 0

        while i < len(lines):
            line = lines[i]
            stripped = line.rstrip('\n')

            # 跳过空行和注释行
            if not stripped.strip() or stripped.strip().startswith('//') or \
               stripped.strip().startswith('/*') or stripped.strip().startswith('*'):
                i += 1
                continue

            # 旧模式 (log_patterns_only)：仅提取日志模式匹配的行
            if self.log_patterns_only:
                if not self._has_log_pattern_on_line(stripped) and '<<' not in stripped:
                    i += 1
                    continue
                context_level = "log"
                context_evidence = "L0: log pattern match"
            else:
                # 新模式：提取所有行的字符串，后续做上下文分类
                pass

            # 提取该行上的字符串字面量
            multiline_merged = False
            for m in STRING_LITERAL_RE.finditer(stripped):
                string_text = m.group(0)
                col = m.start()

                # 新模式：上下文分类
                if not self.log_patterns_only:
                    ctx = self._classify_context(lines, i, col, string_text)
                    context_level = ctx["level"]
                    context_evidence = ctx["evidence"]
                else:
                    context_level = "log"
                    context_evidence = "L0: log pattern match"

                # 非日志上下文的字符串跳过（只有新模式有效）
                if context_level == "non_log":
                    continue

                # 处理多行字符串
                normalized = string_text
                last_line_idx = i
                remainder = stripped[m.end():].strip()
                if remainder.startswith('"') or (not remainder and i + 1 < len(lines)):
                    next_line_stripped = lines[i + 1].strip() if i + 1 < len(lines) else ''
                    # 下一行以 "、// 或 #（预处理）开头 → 可能是跨行字符串的延续
                    if next_line_stripped.startswith('"') or next_line_stripped.startswith('//') or \
                       next_line_stripped.startswith('#'):
                        full_text, last_line_idx = normalize_multiline(lines, i)
                        if full_text:
                            normalized = full_text
                            multiline_merged = True

                # 过滤短字符串
                if should_filter_string(normalized, self.min_word_count):
                    continue

                # 记录
                normalized_key = normalized.strip('"')
                loc = {
                    'file': filepath,
                    'line': i + 1,
                    'col': col,
                    'end_line': last_line_idx + 1,
                    'original': normalized_key,
                    'line_content': stripped,
                    'log_context': context_level,
                    'context_evidence': context_evidence,
                }

                if normalized_key not in result:
                    result[normalized_key] = []
                result[normalized_key].append(loc)

                # 若触发多行合并，跳过已合并的后续行
                if multiline_merged:
                    break

            # 跳过已被 normalize_multiline 合并的行
            if multiline_merged:
                i = last_line_idx
            i += 1

        return result

    def process_files(self, file_list: List[str]) -> Tuple[List[str], Dict[str, List[Dict]]]:
        """处理文件列表，返回去重字符串列表和位置映射"""
        all_locations: Dict[str, List[Dict]] = {}

        for filepath in file_list:
            if not os.path.isfile(filepath):
                print(f"  [SKIP] 文件不存在: {filepath}")
                continue
            if not filepath.lower().endswith(('.cc', '.hh', '.c', '.h')):
                continue
            print(f"  [EXTRACT] {filepath}")
            file_strings = self.extract_from_file(filepath)
            for s, locs in file_strings.items():
                if s not in all_locations:
                    all_locations[s] = []
                all_locations[s].extend(locs)

        sorted_strings = sorted(all_locations.keys(), key=lambda s: s.lower())

        # 统计分类
        total = len(sorted_strings)
        suspect_count = sum(
            1 for s in sorted_strings
            if all_locations[s][0].get('log_context') == 'suspect'
        )
        log_count = total - suspect_count
        print(f"\n总计提取: {total} 个唯一字符串")
        print(f"  明确日志: {log_count}")
        print(f"  上下文不确定: {suspect_count} (将由 Agent 判断)")
        print(f"涉及文件: {len(set(loc['file'] for locs in all_locations.values() for loc in locs))} 个")

        return sorted_strings, all_locations


def load_file_list(filepath: str) -> List[str]:
    """从文本文件中加载文件列表"""
    files = []
    with open(filepath, 'r') as f:
        for line in f:
            path = line.strip()
            if path and not path.startswith('#'):
                files.append(path)
    return files


def main():
    import argparse
    parser = argparse.ArgumentParser(description='从 C++ 源文件中提取日志字符串')
    parser.add_argument('--files', required=True, help='文件列表文本文件（每行一个 .cc/.hh 路径）')
    parser.add_argument('--output-dir', default='/tmp/log_strings', help='输出目录')
    parser.add_argument('--layer-name', default='layer1', help='层名（用于输出文件名前缀）')
    parser.add_argument('--extra-patterns', default=None,
                        help='额外的日志模式正则文件（每行一条正则表达式）')
    parser.add_argument('--min-words', type=int, default=3,
                        help='字符串最少有意义的单词数（默认3；设为0关闭过滤）')
    parser.add_argument('--log-patterns-only', action='store_true', default=False,
                        help='回退到旧模式：仅提取匹配日志模式的行（默认关闭）')
    parser.add_argument('--context-lines', type=int, default=5,
                        help='L1 邻域分析的上下行数（默认5）')
    args = parser.parse_args()

    files = load_file_list(args.files)
    print(f"加载 {len(files)} 个文件")

    extra_patterns = None
    if args.extra_patterns:
        with open(args.extra_patterns, 'r') as f:
            extra_patterns = [line.strip() for line in f
                              if line.strip() and not line.startswith('#')]
        print(f"加载 {len(extra_patterns)} 个额外日志模式")

    extractor = LogStringExtractor(
        extra_patterns=extra_patterns,
        min_word_count=args.min_words,
        log_patterns_only=args.log_patterns_only,
        context_lines=args.context_lines,
        project_files=files,
    )

    unique_strings, locations = extractor.process_files(files)

    os.makedirs(args.output_dir, exist_ok=True)

    strings_path = os.path.join(args.output_dir, f'{args.layer_name}_strings_unique.txt')
    with open(strings_path, 'w') as f:
        for s in unique_strings:
            f.write(s + '\n')
    print(f"字符串列表已写入: {strings_path}")

    locations_path = os.path.join(args.output_dir, f'{args.layer_name}_string_locations.json')
    with open(locations_path, 'w') as f:
        json.dump(locations, f, indent=2, ensure_ascii=False)
    print(f"位置映射已写入: {locations_path}")

    # 输出统计
    total = len(unique_strings)
    suspect_count = sum(
        1 for s in unique_strings
        if locations[s][0].get('log_context') == 'suspect'
    )
    print(f"\n提取完成: {total} 个字符串 {total - suspect_count} 个明确日志, {suspect_count} 个待 Agent 确认")


if __name__ == '__main__':
   main()