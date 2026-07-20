#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cpp-log-rewriter Eval 运行脚本。

读取 evals/evals.json 中的评测用例，运行自动化提取→改写→替换→验证流程。
使用同义词典做自动改写（无需 Agent API），适用于快速验证和 CI。

用法：
    python evals/run_evals.py                     # 运行所有 eval
    python evals/run_evals.py --eval-id 0         # 只运行指定的 eval
    python evals/run_evals.py --keep-files        # 不清理临时文件
"""

import json
import os
import sys
import shutil
import subprocess
import tempfile
from pathlib import Path

# 项目根目录
REPO_DIR = Path(__file__).resolve().parent.parent
EVALS_FILE = REPO_DIR / "evals" / "evals.json"
RESULTS_DIR = REPO_DIR / "evals" / "results"

# 脚本路径
EXTRACTOR = REPO_DIR / "scripts" / "log_strings_extractor.py"
APPLIER = REPO_DIR / "scripts" / "log_strings_applier.py"
RETRY = REPO_DIR / "scripts" / "log_strings_retry.py"


def resolve_file(path: str) -> str:
    """将 eval 中的文件名解析为绝对路径"""
    p = Path(path)
    if p.is_absolute():
        return str(p)
    return str(REPO_DIR / path)


def run_eval(eval_case: dict, work_dir: str, keep_files: bool = False) -> dict:
    """运行单个 eval case，返回测试结果"""
    name = eval_case["name"]
    files = eval_case["files"]
    eval_id = eval_case["id"]

    print(f"\n{'='*60}")
    print(f"Eval #{eval_id}: {name}")
    print(f"{'='*60}")

    # 解析文件路径
    abs_files = [resolve_file(f) for f in files]
    missing = [f for f in abs_files if not os.path.isfile(f)]
    if missing:
        return {
            "id": eval_id,
            "name": name,
            "status": "FAIL",
            "steps": [],
            "errors": [f"文件不存在: {m}" for m in missing],
        }

    # 创建文件列表
    file_list = os.path.join(work_dir, "files.txt")
    with open(file_list, "w") as f:
        for fp in abs_files:
            f.write(fp + "\n")
    print(f"  [SETUP] 文件列表 ({len(abs_files)} 个): {', '.join(abs_files)}")

    steps = []
    summary = {
        "id": eval_id,
        "name": name,
        "status": "PASS",
        "steps": steps,
        "errors": [],
    }

    # --- Step 1: 提取字符串 ---
    print(f"  [STEP 1/4] 提取字符串...")
    extract_out = os.path.join(work_dir, "extract")
    ret = subprocess.run(
        [sys.executable, str(EXTRACTOR), "--files", file_list, "--output-dir", extract_out, "--min-words", "0"],
        capture_output=True, text=True
    )
    if ret.returncode != 0:
        summary["status"] = "FAIL"
        summary["errors"].append(f"Extractor failed: {ret.stderr[:200]}")
        return summary
    steps.append({"step": 1, "name": "extract", "status": "PASS"})

    # 读取提取结果
    locations_file = os.path.join(extract_out, "layer1_string_locations.json")
    with open(locations_file, "r") as f:
        locations = json.load(f)
    total_strings = len(locations)
    print(f"  [STEP 1] 提取完成: {total_strings} 个字符串")

    # --- Step 2: 生成改写（使用同义词典 + 句式调整，无需 Agent）---
    print(f"  [STEP 2/4] 生成自动改写...")

    # 注入 retry 脚本的路径
    sys.path.insert(0, str(REPO_DIR / "scripts"))
    from log_strings_retry import generate_rewrite_suggestion, check_format_consistent

    rewrites = {}
    valid_count = 0
    unchanged_count = 0
    format_bad = 0
    for s in locations.keys():
        rewritten = generate_rewrite_suggestion(s)
        if s != rewritten and check_format_consistent(s, rewritten):
            rewrites[s] = rewritten
            valid_count += 1
        elif rewritten == s:
            unchanged_count += 1
        else:
            format_bad += 1

    rewrite_file = os.path.join(work_dir, "rewrites.json")
    with open(rewrite_file, "w") as f:
        json.dump(rewrites, f, indent=2, ensure_ascii=False)

    print(f"  [STEP 2] 改写完成: {valid_count} 有效, {unchanged_count} 未改变, {format_bad} 格式符不匹配")
    steps.append({"step": 2, "name": "rewrite", "status": "PASS" if valid_count > 0 else "WARN",
                  "valid": valid_count, "unchanged": unchanged_count})

    if valid_count == 0:
        summary["status"] = "WARN"
        summary["errors"].append("No valid rewrites generated")
        return summary

    # --- Step 3: 应用改写 ---
    print(f"  [STEP 3/4] 应用改写...")
    # 创建临时副本以避免修改原始文件
    work_files_dir = os.path.join(work_dir, "source_copy")
    os.makedirs(work_files_dir, exist_ok=True)
    for fp in abs_files:
        dest = os.path.join(work_files_dir, os.path.basename(fp))
        shutil.copy2(fp, dest)

    # 创建指向副本的文件列表
    work_file_list = os.path.join(work_dir, "work_files.txt")
    with open(work_file_list, "w") as f:
        for fp in abs_files:
            basename = os.path.basename(fp)
            f.write(os.path.join(work_files_dir, basename) + "\n")

    # 用副本重新提取位置信息
    ret = subprocess.run(
        [sys.executable, str(EXTRACTOR), "--files", work_file_list, "--output-dir", extract_out, "--min-words", "0"],
        capture_output=True, text=True
    )
    if ret.returncode != 0:
        summary["status"] = "FAIL"
        summary["errors"].append(f"Extractor (copy) failed: {ret.stderr[:200]}")
        return summary

    copy_locations_file = os.path.join(extract_out, "layer1_string_locations.json")

    # 运行 applier
    ret = subprocess.run(
        [sys.executable, str(APPLIER), "--rewrites", rewrite_file, "--locations", copy_locations_file],
        capture_output=True, text=True
    )
    if ret.returncode != 0:
        summary["status"] = "FAIL"
        summary["errors"].append("Applier failed")
        return summary

    steps.append({"step": 3, "name": "apply", "status": "PASS"})

    # --- Step 4: 验证 ---
    print(f"  [STEP 4/4] 验证替换结果...")
    # 从 applier 输出中提取替换数量
    applied_count = 0
    for line in (ret.stdout or "").split('\n'):
        if "总计" in line:
            import re as _re
            m = _re.search(r'(\d+)', line)
            if m:
                applied_count = int(m.group(1))
            break

    if not keep_files:
        shutil.rmtree(work_files_dir)

    print(f"  [STEP 4] 验证完成: {applied_count}/{valid_count} 有效改写已应用")
    if applied_count == 0:
        summary["status"] = "FAIL"
        summary["errors"].append("No rewrites were applied to source files")
    steps.append({"step": 4, "name": "verify", "status": "PASS" if applied_count > 0 else "FAIL",
                  "applied": applied_count})

    if summary["status"] == "PASS":
        print(f"\n  [PASS] Eval #{eval_id} PASSED")
    else:
        print(f"\n  [FAIL] Eval #{eval_id} {summary['status']}")
        for e in summary["errors"]:
            print(f"     Error: {e}")

    return summary


def main():
    import argparse
    parser = argparse.ArgumentParser(description="cpp-log-rewriter Eval runner")
    parser.add_argument("--eval-id", type=int, default=None,
                        help="运行指定 ID 的 eval（默认运行所有）")
    parser.add_argument("--keep-files", action="store_true", default=False,
                        help="不清理临时文件（用于调试）")
    args = parser.parse_args()

    if not EVALS_FILE.exists():
        print(f"[ERROR] evals.json 未找到: {EVALS_FILE}")
        sys.exit(1)

    with open(EVALS_FILE, "r", encoding="utf-8") as f:
        evals_data = json.load(f)

    evals = evals_data["evals"]
    if args.eval_id is not None:
        evals = [e for e in evals if e["id"] == args.eval_id]
        if not evals:
            print(f"[ERROR] eval-id {args.eval_id} 未找到")
            sys.exit(1)

    os.makedirs(RESULTS_DIR, exist_ok=True)

    all_results = []
    for eval_case in evals:
        work_dir = tempfile.mkdtemp(prefix=f"eval_{eval_case['id']}_")
        try:
            result = run_eval(eval_case, work_dir, keep_files=args.keep_files)
        finally:
            if not args.keep_files:
                shutil.rmtree(work_dir, ignore_errors=True)
        all_results.append(result)

    # 生成汇总
    print(f"\n{'='*60}")
    print("汇总")
    print(f"{'='*60}")
    passed = sum(1 for r in all_results if r["status"] == "PASS")
    warned = sum(1 for r in all_results if r["status"] == "WARN")
    failed = sum(1 for r in all_results if r["status"] == "FAIL")
    for r in all_results:
        status_icon = "[PASS]" if r["status"] == "PASS" else ("[WARN]" if r["status"] == "WARN" else "[FAIL]")
        print(f"  {status_icon} Eval #{r['id']}: {r['name']} - {r['status']}")

    print(f"\n结果: {passed} passed, {warned} warn, {failed} failed / {len(all_results)} total")

    # 写入结果文件
    results_file = os.path.join(RESULTS_DIR, "results.json")
    with open(results_file, "w") as f:
        json.dump(all_results, f, indent=2, ensure_ascii=False)
    print(f"详细结果已写入: {results_file}")

    if failed > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
