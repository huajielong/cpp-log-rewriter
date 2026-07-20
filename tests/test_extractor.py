#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""单元测试：log_strings_extractor.py"""

import json
import os
import sys
import tempfile
from pathlib import Path

# 将被测试脚本所在目录加入 sys.path
REPO_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_DIR / "scripts"))

from log_strings_extractor import (
    LogStringExtractor,
    should_filter_string,
    is_config_or_path_string,
    count_words,
    normalize_multiline,
    FORMAT_SPEC_RE,
    STRING_LITERAL_RE,
)


# =============================================================================
# should_filter_string
# =============================================================================
def test_should_filter_string_short():
    """短字符串应被过滤"""
    assert should_filter_string('"yes"', min_word_count=3) is True
    assert should_filter_string('"no"', min_word_count=3) is True


def test_should_filter_string_format_only():
    """纯格式符字符串（脱去格式符后无内容）应被过滤"""
    assert should_filter_string('"%s"', min_word_count=0) is True
    assert should_filter_string('"%d"', min_word_count=0) is True
    # 注意：%s\n 中的 \n 是 C 转义字符，不是格式符，故不会被过滤
    assert should_filter_string('"%s\\n"', min_word_count=0) is False


def test_should_filter_string_normal():
    """正常日志字符串不应被过滤"""
    assert should_filter_string('"failed to open file"', min_word_count=0) is False
    assert should_filter_string('"processing data"', min_word_count=0) is False
    assert should_filter_string('"failed to open configuration file"', min_word_count=3) is False


def test_should_filter_string_empty():
    """空字符串和纯引号应被过滤"""
    assert should_filter_string('""', min_word_count=0) is True
    assert should_filter_string('" "', min_word_count=0) is True


# =============================================================================
# is_config_or_path_string
# =============================================================================
def test_is_config_or_path_absolute():
    """/xxx/xxx 格式应识别为路径"""
    assert is_config_or_path_string('"/etc/config.json"') is True
    assert is_config_or_path_string('"/var/log/data.log"') is True


def test_is_config_or_path_relative():
    """./xxx 和 ../xxx 应识别为路径"""
    assert is_config_or_path_string('"./logs/data/"') is True
    assert is_config_or_path_string('"../config/setting.conf"') is True


def test_is_config_or_path_version():
    """版本号应识别为非日志"""
    assert is_config_or_path_string('"1.0.3"') is True
    assert is_config_or_path_string('"042"') is True


def test_is_config_or_path_xml():
    """XML 片段应识别为非日志"""
    assert is_config_or_path_string('"<root>"') is True
    assert is_config_or_path_string('"</entry>"') is True


def test_is_config_or_path_log_text():
    """普通日志文本不应被误判为路径"""
    assert is_config_or_path_string('"failed to open file"') is False
    assert is_config_or_path_string('"processing data window"') is False


def test_is_config_or_path_windows():
    """Windows 路径应识别"""
    assert is_config_or_path_string('"C:\\\\Users\\\\test"') is True
    assert is_config_or_path_string('"D:\\\\data\\\\file.txt"') is True


# =============================================================================
# count_words
# =============================================================================
def test_count_words_basic():
    """基本单词计数"""
    assert count_words('"failed to open file"') == 4  # 'failed', 'open', 'file' + 'to'


def test_count_words_with_formats():
    """含格式说明符的字符串计数（got 只有 3 字符不计入 meaningful）"""
    assert count_words('"got %d items from list"') >= 3


def test_count_words_empty():
    """空字符串计数"""
    assert count_words('""') == 0


# =============================================================================
# L0 行内上下文判断
# =============================================================================
def test_check_L0_line_context_printf():
    """printf 行应识别为日志上下文"""
    ext = LogStringExtractor(min_word_count=0)
    result = ext._check_L0_line_context('    printf("hello world\\n");', 10)
    assert result == "log", f"Expected log, got {result}"


def test_check_L0_line_context_cout():
    """cout 行应识别为日志上下文"""
    ext = LogStringExtractor(min_word_count=0)
    result = ext._check_L0_line_context('    std::cout << "output text" << std::endl;', 10)
    assert result == "log"


def test_check_L0_line_context_log_macro():
    """LOG(ERROR) 行应识别为日志上下文"""
    ext = LogStringExtractor(min_word_count=0)
    result = ext._check_L0_line_context('    LOG(ERROR) << "error message";', 10)
    assert result == "log"


def test_check_L0_line_context_throw():
    """throw 行应识别为日志上下文"""
    ext = LogStringExtractor(min_word_count=0)
    result = ext._check_L0_line_context('    throw std::runtime_error("error occurred");', 10)
    assert result == "log"


def test_check_L0_line_context_string_decl():
    """string 变量声明应识别为非日志"""
    ext = LogStringExtractor(min_word_count=0)
    result = ext._check_L0_line_context('    std::string path = "/etc/config";', 10)
    assert result == "non_log", f"Expected non_log, got {result}"


def test_check_L0_line_context_fopen():
    """fopen 行应识别为非日志"""
    ext = LogStringExtractor(min_word_count=0)
    result = ext._check_L0_line_context('    FILE* fp = fopen("/var/data.bin", "rb");', 10)
    assert result == "non_log"


def test_check_L0_line_context_getenv():
    """getenv 行应识别为非日志"""
    ext = LogStringExtractor(min_word_count=0)
    result = ext._check_L0_line_context('    std::string env = getenv("DATA_HOME");', 10)
    assert result == "non_log"


def test_check_L0_line_context_config_key():
    """配置 key 赋值应识别为非日志"""
    ext = LogStringExtractor(min_word_count=0)
    result = ext._check_L0_line_context('    std::string key = "enable_feature";', 10)
    # "string <name> = " 匹配 NON_LOG_CONTEXT_PATTERNS
    assert result in ("non_log", None)


# =============================================================================
# L1 邻域判断
# =============================================================================
def test_check_L1_neighborhood_log_below():
    """字符串在日志调用上方 N 行内：L1 应检测到日志"""
    lines = [
        '    std::string msg = "some diagnostic text";',
        '    int x = 42;',
        '    LOG(INFO) << msg;',
    ]
    ext = LogStringExtractor(min_word_count=0, context_lines=5)
    # 在第 0 行（字符串）调用 L1，应检测到第 2 行的 LOG
    result = ext._check_L1_neighborhood(lines, 0)
    assert result == "log"


def test_check_L1_neighborhood_no_log():
    """字符串下方 N 行无日志：L1 应返回 None"""
    lines = [
        '    std::string msg = "some diagnostic text";',
        '    int x = 42;',
        '    int y = x + 1;',
        '    return y;',
    ]
    ext = LogStringExtractor(min_word_count=0, context_lines=5)
    result = ext._check_L1_neighborhood(lines, 0)
    assert result is None


# =============================================================================
# #define 宏名提取
# =============================================================================
def test_extract_macro_name_basic():
    """纯字符串常量宏应正确提取宏名"""
    name = LogStringExtractor._extract_macro_name('#define ABORT_MSG "text"')
    assert name == "ABORT_MSG"


def test_extract_macro_name_no_string():
    """无字符串的 #define 也应提取宏名"""
    name = LogStringExtractor._extract_macro_name('#define MAX_SIZE 1024')
    assert name == "MAX_SIZE"


def test_extract_macro_name_function():
    """函数宏应返回 None"""
    name = LogStringExtractor._extract_macro_name('#define ERR(msg) fprintf(stderr, msg)')
    assert name is None


def test_extract_macro_name_not_define():
    """非 #define 行应返回 None"""
    name = LogStringExtractor._extract_macro_name('int x = 42;')
    assert name is None


# =============================================================================
# 跨行字符串处理
# =============================================================================
def test_normalize_multiline_basic():
    """相邻的字符串应拼接"""
    lines = [
        '    printf("line one\\n"',
        '           "line two\\n");',
    ]
    result, last_idx = normalize_multiline(lines, 0)
    assert result == '"line one\\nline two\\n"'
    assert last_idx == 1


def test_normalize_multiline_single():
    """单行字符串不应被拼接"""
    lines = [
        '    printf("single line\\n");',
    ]
    result, last_idx = normalize_multiline(lines, 0)
    assert result == '"single line\\n"'
    assert last_idx == 0


# =============================================================================
# 集成测试（使用测试夹具文件）
# =============================================================================
def _run_extractor_on_files(file_list: list):
    """在文件列表上运行提取器，返回 (strings, locations)"""
    ext = LogStringExtractor(min_word_count=0, project_files=file_list)
    return ext.process_files(file_list)


def test_extract_data_process_window():
    """验证 DataProcessWindow.cc 的提取结果"""
    fixture = str(REPO_DIR / "test-workspace" / "inputs" / "DataProcessWindow.cc")
    strings, locations = _run_extractor_on_files([fixture])
    assert len(strings) > 0, "应提取到字符串"
    # 验证日志字符串存在
    found_log = any("processing data window" in s for s in strings)
    assert found_log, f"应包含 'processing data window'，实际有: {strings[:5]}"
    # 验证非日志路径被过滤
    path_found = any("/etc/application" in s for s in strings)
    assert not path_found, f"路径字符串应被过滤，但找到: {[s for s in strings if '/etc/application' in s]}"


def test_extract_opcv_sbar():
    """验证 OpcvSbar.cc 的提取结果——含 OPC 术语和格式说明符"""
    fixture = str(REPO_DIR / "test-workspace" / "inputs" / "OpcvSbar.cc")
    strings, locations = _run_extractor_on_files([fixture])
    assert len(strings) > 0
    # 验证 OPC 相关字符串存在
    opc_found = any("OPC server" in s for s in strings)
    assert opc_found, "应包含 OPC 相关字符串"
    # 验证日志上下文标记正确
    for s in strings:
        locs = locations[s]
        for loc in locs:
            if "OPC server" in s or "transferring" in s:
                assert loc["log_context"] in ("log", "suspect"), \
                    f"OPC 字符串 '{s}' 上下文应为 log/suspect，实际为 {loc['log_context']}"


def test_extract_litho_assert():
    """验证 LithoAssert.hh 的提取结果——含 #define 宏和跨行字符串"""
    fixture = str(REPO_DIR / "test-workspace" / "inputs" / "LithoAssert.hh")
    strings, locations = _run_extractor_on_files([fixture])
    # 跨行字符串 "litho assertion library version..." 应被合并提取
    banner_found = any("litho assertion library" in s for s in strings)
    assert banner_found, "跨行 banner 字符串应被合并提取"


def test_classify_context_L1():
    """验证 L1 邻域分类在 test fixture 上正常工作"""
    # 用 DataProcessWindow.cc 测试 L1
    fixture = str(REPO_DIR / "test-workspace" / "inputs" / "DataProcessWindow.cc")
    ext = LogStringExtractor(min_word_count=0, context_lines=5, project_files=[fixture])
    strings, locations = ext.process_files([fixture])
    # 查找 L1 上下文标记的字符串
    l1_strings = []
    for s in strings:
        locs = locations[s]
        for loc in locs:
            if "L1" in loc.get("context_evidence", ""):
                l1_strings.append(s)
    assert len(l1_strings) > 0, f"应有 L1 上下文标记的字符串，找到 {len(l1_strings)}"


def test_classify_context_L0():
    """验证 L0 行内分类正确"""
    fixture = str(REPO_DIR / "test-workspace" / "inputs" / "DataProcessWindow.cc")
    ext = LogStringExtractor(min_word_count=0, project_files=[fixture])
    strings, locations = ext.process_files([fixture])
    l0_log_strings = []
    for s in strings:
        locs = locations[s]
        for loc in locs:
            if "L0" in loc.get("context_evidence", "") and loc["log_context"] == "log":
                l0_log_strings.append(s)
    assert len(l0_log_strings) > 0, "应有 L0 日志标记的字符串"
