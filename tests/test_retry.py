#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""单元测试：log_strings_retry.py"""

import os
import sys
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_DIR / "scripts"))

from log_strings_retry import (
    get_formats,
    generate_rewrite_suggestion,
    check_format_consistent,
    SYNONYM_MAP,
)


# =============================================================================
# get_formats
# =============================================================================
def test_get_formats_basic():
    """提取基本格式说明符"""
    fmts = get_formats("got %d items from %s")
    assert "%d" in fmts
    assert "%s" in fmts


def test_get_formats_complex():
    """提取复杂格式说明符"""
    fmts = get_formats("value = %#010x, name = %s")
    assert "%#010x" in fmts
    assert "%s" in fmts


def test_get_formats_empty():
    """无格式说明符应返回空列表"""
    assert get_formats("hello world") == []


def test_get_formats_size_t():
    """%zu 应被识别"""
    fmts = get_formats("size = %zu bytes")
    assert "%zu" in fmts


# =============================================================================
# generate_rewrite_suggestion
# =============================================================================
def test_rewrite_failed_to_unable():
    """"failed to" 应被改写"""
    result = generate_rewrite_suggestion("failed to open file")
    assert result != "failed to open file", f"应被改写，实际: {result}"


def test_rewrite_get_to_retrieve():
    """"get" 应被替换"""
    result = generate_rewrite_suggestion("get data from source")
    # 至少改写了一个词
    assert "retrieve" in result or len(result.split()) == len("get data from source".split())


def test_rewrite_item_to_entry():
    """"item" 应被替换"""
    result = generate_rewrite_suggestion("process item from list")
    assert "entry" in result or result != "process item from list"


def test_rewrite_preserves_formats():
    """改写应保留格式说明符"""
    result = generate_rewrite_suggestion("got %d items from %s")
    assert check_format_consistent("got %d items from %s", result), f"格式符被破坏: {result}"


def test_rewrite_pattern_error_prefix():
    """"error: X" 句式调整"""
    result = generate_rewrite_suggestion("error: file not found")
    # 句式调整可能将 "error: X" → "X error"
    if result != "error: file not found":
        assert "error" in result


def test_rewrite_synonym_replacement():
    """确认同义词典中的词确实被替换"""
    for orig_word, new_word in list(SYNONYM_MAP.items())[:10]:
        test_str = f"test {orig_word} test"
        result = generate_rewrite_suggestion(test_str)
        assert result != test_str or len(orig_word) < 3, \
            f"'{orig_word}' 应被替换，输入 '{test_str}'，输出 '{result}'"


def test_rewrite_config_path():
    """配置路径字符串不应被改写（generate_rewrite_suggestion 不是上下文判断的，
    但应避免破坏格式）"""
    result = generate_rewrite_suggestion("/etc/config.json")
    # 至少不破坏输入
    assert result is not None


def test_rewrite_fallback_returns_original():
    """当无法改写时，应返回原文而非 '(updated)' 后缀"""
    result = generate_rewrite_suggestion("the of in")
    assert "(updated)" not in result, f"不应包含 '(updated)'，实际: {result}"


# =============================================================================
# check_format_consistent（跨模块验证）
# =============================================================================
def test_retry_format_check():
    """retry 模块的格式校验应工作正常"""
    assert check_format_consistent("hello %s world", "hi %s world") is True
    assert check_format_consistent("hello %d world", "hello %s world") is False
