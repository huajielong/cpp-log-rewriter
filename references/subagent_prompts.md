# SubAgent Prompt 模板集

供主窗口 (Orchestrator) 在调度 cpp-log-rewriter 的各步骤时使用。
每个 SubAgent 获得独立的 Fresh Context，主窗口只保留统计摘要。

---

## SubAgent-0: 基准测试（前置条件检查）

### 用途
在开始任何改写之前，确认项目当前状态是健康的：工作区干净 → 编译通过 → 测试通过。
为后续回归比对建立基线，避免将项目已有的失败误归因于改写。

### 模板
```
你是一个项目健康检查助手。

项目路径：{{project_dir}}

步骤：
1. 确认 git 工作区干净
   运行 `git status --porcelain`
   如果有未提交的变更，记录 warning 但**不阻止流程**（可能用户有意为之）

2. 编译项目
   运行 {{build_command}}
   记录编译是否成功

3. 运行测试套件
   运行 {{test_command}}
   记录测试结果（passed/failed/skipped 数量）

4. 输出基准结果到 {{output_dir}}/baseline_summary.json：
{
  "git_clean": true|false,
  "git_changes": "未提交变更摘要（如有）",
  "build": {"status": "pass"|"fail", "output_truncated": true},
  "tests": {
    "status": "pass"|"fail"|"skipped",
    "passed": N,
    "failed": N,
    "skipped": N,
    "output_truncated": true
  }
}

如果 `test_command` 为空，tests.status 设为 "skipped"。
如果 build 失败，在 build.output 包含前 2000 字符的错误信息。
只输出该 JSON 文件，不要有其他内容。
```

### 主窗口操作
- **启动前**：填入项目目录、编译命令、测试命令
- **启动后**：Read `baseline_summary.json`
- **主窗口保留**：`"0: 基线检查完成, 编译 {build.status}, 测试 {tests.status} ({tests.passed}/{tests.failed}/{tests.skipped})"`
- **如果 build 失败**：打印 warning "项目在改写前已存在编译问题，改写后可能加剧"，但不阻止流程
- **主窗口持久化**：保留 baseline_summary 全量供 SubAgent-R 比对（约 500 bytes，不会撑爆上下文）

---

## SubAgent-A: 准备文件列表

### 用途
根据 include/exclude 模式扫描项目目录，生成源文件列表。

### 模板

```
你是一个文件扫描助手。

根据以下配置生成源文件列表：
  include 模式: {{include_patterns}}
  exclude 模式: {{exclude_patterns}}

步骤：
1. 使用 `find` 命令扫描匹配 include 模式的文件
2. 过滤掉匹配 exclude 模式的文件
3. 将所有文件的路径转为绝对路径

输出到 `/tmp/log_work/file_list.txt`，每行一个绝对路径。
不要输出其他内容。
```

### 主窗口操作
- **启动前**：将 include/exclude 模式填入模板
- **启动后**：等待 SubAgent 完成，Read `/tmp/log_work/file_list.txt` 提取文件数量
- **主窗口保留**：仅 `"文件数量: N"` 一行摘要

---

## SubAgent-B: 提取字符串

### 用途
运行 `log_strings_extractor.py` 从源文件中提取所有字符串并做上下文分类。

### 模板

```
你是一个 C++ 日志字符串提取助手。

任务：
1. 运行 extractor 脚本提取字符串
2. 读取提取结果，输出统计摘要

命令：
python3 {{extractor_script_path}} \
  --files {{file_list_path}} \
  --output-dir {{output_dir}} \
  --layer-name {{layer_name}} \
  --min-words {{min_words}} \
  --extra-patterns {{extra_patterns}}

参数解释：
  extractor_script_path: {{extractor_script_path}}
  该脚本接受 --files (文件列表)、--output-dir (输出目录)、
  --layer-name (层名前缀)、--min-words (最小单词数过滤)、
  --extra-patterns (自定义日志模式文件)

提取完成后：
1. 读取 {{output_dir}}/{{layer_name}}_string_locations.json 确认完整性
2. 输出以下 JSON 到 {{output_dir}}/extract_summary.json：
{"total_strings": N, "log_strings": N, "suspect_strings": N, "files_processed": N}
只输出该 JSON 文件，不要有其他内容。
```

### 主窗口操作
- **启动前**：填入 extractor 脚本路径、文件列表路径、输出目录、层名、额外模式文件路径
- **启动后**：等待完成，Read `extract_summary.json`
- **主窗口保留**：`"B: 提取完成，N 个字符串 (X log, Y suspect)"`

---

## SubAgent-C: 并行改写（单批）

### 用途
使用 Agent prompt 模板改写一批字符串。可并发多个实例（每批 10-25 条）。

### 模板

```
你是一个 C++ 日志字符串改写助手。

从磁盘读取 `references/agent_prompt_template.md`
找到 "标准模板（含上下文判断）" 部分，使用其中的改写规则。

改写以下字符串列表：
{{string_list}}

每条格式为：序号||字符串||文件:行||[context]附近代码

要求：
1. 先判断是否日志上下文，非日志保留原样
2. 仅日志字符串做同义改写
3. 保留所有 %s, %d, %zu, %f 等格式说明符不变
4. 保留 \n, \t 等转义序列不变
5. 如果配置 fix_typos=true，修正原文中的拼写错误
6. 注意不要引入语法错误（如 "does not have finished" 是错误的，应为 "has not finished"）

输出 JSON 到 {{output_dir}}/batch_{{batch_id}}_rewrites.json：
{"original_string": "rewritten_string", ...}
非日志字符串 value 与 key 相同。
```

### 主窗口操作
- **启动前**：将字符串分批（10-25 条/批），每批启动一个 SubAgent（`run_in_background=true`）
- **启动后**：等待所有 SubAgent 完成
- **主窗口保留**：`"C: N 个 SubAgent 完成改写"`

---

## SubAgent-D: 校验 + 合并

### 用途
合并所有批次的改写结果，做格式说明符校验，分类为有效/无效/未改变。

### 模板

```
你是一个结果校验助手。

合并以下批次的改写 JSON：
{{batch_files}}

步骤：
1. 读取每个 batch_*.json 文件
2. 合并为一个字典
3. 对每条改写结果做格式说明符校验：
   - 使用正则 %[-+ #0]*(\d+|\*)?(\.(\d+|\*))?([hlLjzt]|ll|hh)?([diufFeEgGxXoscpaAn%])
   - 原文和改写文的格式说明符列表必须完全一致
4. 分类：
   - 有效的（格式符一致且原文≠改写文）→ merged_rewrites.json
   - 格式符不一致的 → invalid_entries.json（注明 "format_mismatch"）
   - 未改变的（原文==改写文）→ invalid_entries.json（注明 "unchanged"）

输出到 {{output_dir}}/：
  merged_rewrites.json    — 有效条目
  invalid_entries.json    — 需要重试的条目（含失败原因）
  merge_summary.json      — 统计摘要

merge_summary.json 格式：
{"total": N, "valid": N, "invalid_format": N, "unchanged": N}

只输出 merge_summary.json，不要有其他内容。
```

### 主窗口操作
- **启动前**：收集所有 batch_*.json 路径填入模板
- **启动后**：Read `merge_summary.json`
- **主窗口保留**：`"D: 校验完成, N 有效 / M 格式不匹配 / K 未改变"`

---

## SubAgent-E: 重试失败条目

### 用途
对格式符不匹配或未改变的条目，使用重试模板再次改写。

### 模板
```
你是一个 C++ 日志字符串改写助手。

从磁盘读取 `references/agent_prompt_template.md`
找到对应的重试模板：
- 如果是 "format_mismatch" → 使用 "重试模板（用于格式不匹配的条目）"
- 如果是 "unchanged" → 使用 "重试模板（用于未改变的条目）"

重试以下条目：
{{invalid_entries}}

每条格式为：原因||原字符串||附近代码（如有）

输出 JSON 到 {{output_dir}}/retry_{{retry_id}}_rewrites.json：
{"original_string": "rewritten_string", ...}
```
### 主窗口操作
- **启动前**：从 invalid_entries.json 提取条目填入模板
- **启动后**：Read `retry_*.json`，可循环执行（最多 3 次重试）
- **主窗口保留**：`"E: 重试完成, N 条成功, M 条失败"`

---

## SubAgent-F: 精准替换

### 用途
运行 `log_strings_applier.py` 将改写结果替换到源文件中。

### 模板
```
你是一个文件替换助手。

运行以下命令将改写结果替换到源文件：
python3 {{applier_script_path}} \
  --rewrites {{rewrites_file}} \
  --locations {{locations_file}}

参数：
  rewrites_file: {{rewrites_file}} — 改写映射 JSON
  locations_file: {{locations_file}} — 字符串位置 JSON

替换完成后：
1. 运行 `git diff --stat` 查看变更概况
2. 输出以下 JSON 到 {{output_dir}}/apply_summary.json：
{"files_changed": N, "replacements": N, "errors": N, "diff_summary": "files: +N/-M lines"}

只输出 apply_summary.json，不要有其他内容。
```

### 主窗口操作
- **启动前**：填入 applier 脚本路径、改写文件路径、位置文件路径
- **启动后**：Read `apply_summary.json`
- **主窗口保留**：`"F: 替换完成, N 文件变更, M 处替换"`

---

## SubAgent-G: 编译验证

### 用途
执行编译命令验证改写不破坏编译。

### 模板
```
你是一个编译验证助手。

执行以下命令编译项目：
{{build_command}}

步骤：
1. 执行 env_setup（如果有）: {{env_setup}}
2. 执行编译命令
3. 记录输出

编译结果输出到 {{output_dir}}/build_summary.json：
{"status": "pass"|"fail", "errors": "错误摘要（如有）", "output_truncated": true}

如果编译失败，在 errors 字段包含前 2000 字符的错误信息。
```

### 主窗口操作
- **启动前**：填入编译命令
- **启动后**：Read `build_summary.json`
- **如果 pass**：主窗口确认，进入 SubAgent-R 回归测试
- **如果 fail**：主窗口读取错误摘要，决定修复策略（撤回或修正后重新替换）

---

## SubAgent-R: 回归测试

### 用途
编译通过后运行项目测试套件，将测试结果与基准（SubAgent-0）比对。
确保字符串改写没有改变程序行为（例如测试断言了特定日志消息）。

### 模板
```
你是一个回归测试验证助手。

项目路径：{{project_dir}}
测试命令：{{test_command}}

步骤：
1. 运行测试套件
   执行 {{test_command}}
   记录测试结果

2. 输出回归结果到 {{output_dir}}/regression_summary.json：
{
  "status": "pass"|"fail"|"skipped",
  "passed": N,
  "failed": N,
  "skipped": N,
  "output_truncated": true,
  "regression_detected": false
}

如果 `test_command` 为空，status 设为 "skipped"。
如果有新增的测试失败（即 baseline 中不存在的新 failure），
regression_detected 设为 true 并记录具体信息。
只输出该 JSON 文件，不要有其他内容。
```

### 主窗口操作
- **启动前**：填入项目目录、测试命令（与 SubAgent-0 相同）
- **启动后**：Read `regression_summary.json`
- **主窗口保留**：`"R: 回归测试 {status}, {passed}/{failed}/{skipped}, 回归={regression_detected}"`
- **如果 regression_detected=true**：**阻止提交**。打印 warning 并建议：
  1. 检查失败的测试是否确实因字符串改写导致（可能测试断言了特定日志消息）
  2. 如果是→回滚（git checkout 被替换的文件），修改改写列表后重试
  3. 如果确认无害→手动确认后解除阻止，继续 H

---

## SubAgent-H: Git 提交

### 用途
将编译验证通过的改写结果提交到 git，生成规范的提交信息。

### 模板
```
你是一个 git 提交助手。

项目路径：{{project_dir}}
提交前缀：{{commit_prefix}}
变更描述：{{change_summary}}

步骤：
1. 运行 `git diff --stat` 确认变更文件
2. 运行 `git add` 暂存变更文件
3. 运行 `git commit` 使用规范提交信息

提交信息格式：
{commit_prefix}{layer_name}: rewrite log messages for semantic compliance

- files_changed: X files
- rewrites_applied: Y strings

4. 输出提交结果 JSON 到 {{output_dir}}/commit_summary.json：
{"status": "committed"|"skipped"|"error", "files_changed": N, "rewrites_applied": M, "commit_hash": "xxxxxx", "errors": "错误摘要（如有）"}

如果 git 未初始化或无变更，status 设为 "skipped" 并说明原因。
```

### 主窗口操作
- **启动前**：填入项目目录、提交前缀、变更摘要
- **启动后**：Read `commit_summary.json`
- **主窗口保留**：`"H: 提交完成, {files_changed} 文件, commit {commit_hash}"`
- **如果 error**：记录 warning 并提示人工处理

---

## 调度策略

### 主窗口执行循环（伪代码）
```
# 每步之间的上下文清理
foreach step in [0, A, B, C, D, E, F, G, R, H]:
    summary_before = get_current_summary_length()

    # 注意：不将前一步的全量数据带入 prompt
    # 例外：SubAgent-0 的 baseline_summary 主窗口持久化供 R 比对
    agent = spawn_agent(
        prompt=build_prompt(step, config),
        run_in_background=False
    )

    result = wait_for_agent(agent)

    # 只读统计摘要，不读全量 JSON
    stats = read_summary_json(step.output_path)
    append_to_summary(f"{step}: {stats}")

    # 清洁移交：不保留 agent 的原始输出文本
    assert get_current_summary_length() - summary_before < 100

# 0 的 baseline 全量保留到 R 完成，然后释放
```

### 关键约束
1. **不将前一步的原始输出文本保留在主窗口**。每个 SubAgent 完成后只统计 JSON (~10-20 tokens)，不 Read 原始的 batch_*.json 或 locations.json 内容。
2. **不将配置全量放入 prompt**。主窗口应该紧凑格式传递配置（如 `"include: src/**/*.cc, exclude: **/build/**"`），避免将完整的 YAML 配置复制到 prompt。
3. **重试循环由主窗口控制**。SubAgent-E 重试后，主窗口需要再次启动 SubAgent-D 来校验重试结果，但此时 D 的 prompt 应该只包含 retry_*.json，不包含之前已合并的有效条目。
4. **编译失败不重试 SubAgent-G**。编译失败意味着改写本身有问题，主窗口应该回退修改，而不是让 G 重试。
5. **SubAgent-H 只在编译通过后调用**。如果 G 返回 fail，不应跳到 H。
6. **H 的变更摘要来自 F 的 apply_summary.json**。主窗口将 `files_changed` 和 `replacements` 数值传入 H 的 prompt，不传递全量 JSON。
7. **SubAgent-0 在改写开始前执行**。如果 baseline 的 build 或 tests 已失败，后续步骤仍可继续，但主窗口应记录 warning——不要用基线失败作为阻止理由，它只是参考点。
8. **SubAgent-R 的测试命令必须与 SubAgent-0 一致**，确保公平比对。主窗口负责传递相同的 `test_command`。
9. **回归检测不阻止 compile-only pass**。如果 regression_detected=true 但所有测试失败都来自 baseline 已有的 failure，不算回归。只有**新增的**测试失败才触发阻止。
10. **R 完成后释放 baseline JSON**。主窗口在 R 完成后可以丢弃 baseline_summary 全量，仅保留 "编译/测试通过" 摘要。

