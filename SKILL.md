
---
name: cpp-log-rewriter
description: >
  C++ 源代码中日志/输出/断言字符串的合规改写（同义改写）。提取源文件中所有日志相关字符串 -> 用于 Agent 并行执行英文同义改写 -> 精确替换回源文件 -> 编译验证的完整自动化流程。

当用户提到以下内容时，**必须使用此 skill**：
- "日志合规"、"日志改写"、"msg 改写"、"字符串同义改写"
- "日志字符串改写"、"log message rewrite"、"string compliance"
- "对日志消息进行合规改写"、"改写日志msg"、"同义改写日志"
- "需要修改日志输出"、"重新组织日志文本"、"日志消息内容需要调整"
- "合规检查日志"、"改写所有 print/printf/cout 字符串"
- 涉及 C++ 项目中大量字符串常量的批量改写任务
- 需要从 .cc/.h/.hpp 中提取 log/printf/fprintf/cout/assert 字符串并批量替换
- "任何 C++ 项目**的日志字符串改写，不只是 LEPV/OPC

此 skill 不适用于：
- 非字符串内容的代码改写（变量名、函数名、注释等）
- 翻译任务（中译英/英译中）
- 单条字符串的手动改写（直接对话即可）
---

# C++ 日志字符串合规改写 Skill

## 设计思路

本 skill 将改写任务分为三个阶段：

```
Phase 0 - 项目适配    | 一次性设置，了解项目日志体系
    ↓
Phase 1 - 配置        | 生成配置文件，定义日志模式、编译方式
    ↓
Phase 2 - 执行        | 提取→改写→替换→编译，每批提交
```

**为什么分三阶段？** 因为日志改写不是一次性任务——你可能会分批处理不同模块、不同的 CI 窗口。配置只需做一次，后续执行可重复使用。

---

## Phase 0：项目适配（首次设置）

如果你是第一次适配本项目，Claude 会问几个问题（日志 API、文件范围、编译系统等）。
也可先看 `references/guide_phase0_project_adaptation.md` 了解完整问卷。
后续执行直接进入 Phase 2。

---

## Phase 1：配置（首次设置）

参见 `references/guide_phase1_configuration.md` 获取配置模板和说明。
也可以直接告诉 Claude 项目信息，它会动态适配。

---

## Phase 2：执行（10 步 SubAgent 隔离架构）

这是核心执行流程。**每个步骤由独立的 SubAgent 在 Fresh Context 中完成**，主窗口（当前对话）只负责调度和统计摘要，不保留中间数据全量。这样可有效防止上下文窗口溢出。

```
主窗口（摘要统计 ~300 tokens）      SubAgent（独立 Fresh Context）
Step 0：基准测试            ────Spawn──→  编译 + 测试，输出 baseline_summary.json
Step 1：准备文件列表        ────Spawn──→  文件扫描并输出 file_list.txt
Step 2：提取字符串          ────Spawn──→  运行 extractor，输出 locations + 统计
Step 3：并行改写            ────Spawn──→  多个 SubAgent 各处理一批（10-25 条）
Step 4：校验 + 合并         ────Spawn──→  格式校验，分类有效/无效/未改变
Step 5：重试失效条目        ────Spawn──→  使用重试模板再次改写
Step 6：精准替换            ────Spawn──→  运行 applier 替换到源文件
Step 7：编译验证            ────Spawn──→  运行编译命令，返回 pass/fail
Step R：回归测试            ────Spawn──→  运行测试套件，比对 baseline
Step 8：提交               ────Spawn──→  git commit，生成规范提交信息
```

各步骤的详细 Prompt 模板见 `references/subagent_prompts.md`。

### Step 0：基准测试（前置条件检查）

启动 SubAgent-0，传入编译命令和测试命令。
SubAgent 确认 git 工作区状态 → 编译项目 → 运行测试套件，输出 baseline_summary.json。
主窗口持久化 baseline 全量（约 500 bytes）供 Step R 回归比对。
如果项目在改写前已有编译/测试失败，记录 warning 但不阻止流程。

### Step 1：准备文件列表

启动 SubAgent-A（参考 `subagent_prompts.md` 模板），传入 include/exclude 配置。
SubAgent 将文件列表写入 `/tmp/log_work/file_list.txt`。
主窗口读取后仅保留文件数量摘要。

### Step 2：提取字符串

启动 SubAgent-B，传入文件列表路径和 extractor 脚本路径。
SubAgent 运行提取器，输出 locations JSON 和统计摘要到磁盘。
主窗口读取统计摘要后不保留 locations JSON 全量。

### Step 3：并行改写

从 locations JSON 中提取字符串列表，按 10-25 条分批。
每批启动一个 SubAgent-C（`run_in_background=true`），各实例并行执行。
每个 SubAgent 从磁盘读取 `agent_prompt_template.md` 的标准模板，
做上下文判断 + 同义改写，输出 batch_*.json。
所有 SubAgent 完成后，主窗口仅记录批次数。

### Step 4：校验 + 合并

启动 SubAgent-D，传入所有 batch_*.json 路径。
SubAgent 合并结果，做格式说明符一致性校验，分类为有效/无效/未改变。
输出 merged_rewrites.json + invalid_entries.json + 统计摘要。
主窗口仅保留统计摘要。

### Step 5：重试失效条目

如 invalid_entries.json 非空，启动 SubAgent-E 重试（最多 3 轮）。
每轮重试后再次校验，直到全部通过或次数用完。
剩余无效条目跳过，记录 warning。

### Step 6：精准替换

启动 SubAgent-F，传入 merged_rewrites.json 和 locations.json 路径。
SubAgent 运行 applier 脚本，输出替换统计。
主窗口读取统计摘要。

### Step 7：编译验证

启动 SubAgent-G，传入编译命令。
SubAgent 执行编译，输出 pass/fail 结果。
编译失败时退回 Step 6 修正，成功后进入 Step R 回归测试。

### Step R：回归测试

启动 SubAgent-R，传入与 Step 0 相同的测试命令。
SubAgent 运行测试套件，输出测试结果并与 baseline 比对。
如果 `regression_detected=true`（新增的测试失败），**阻止提交**：
- 检查失败测试是否因断言了特定日志消息而失败
- 如果是 → `git checkout` 回滚被替换的文件，调整改写列表后重试
- 如果确认无害 → 手动确认后解除阻止，继续 Step 8
如果 `test_command` 为空，跳过本步骤（`status: skipped`）。

### Step 8：提交

启动 SubAgent-H，传入项目目录和提交前缀。
SubAgent 执行 `git diff --stat` → `git add` → `git commit`，输出 commit hash。
主窗口读取提交摘要。如果变更不符合预期（如文件数异常），触发人工审查。

---

### 关于分批执行

按模块/目录分批（一个 CMake target 或 ~20-50 个文件），每批独立提交：

```
<prefix>.<module>: <description> (<n> files, <m> rewrites)
```

---

## 配置项

关键配置在 `references/config_template.yaml` 中，支持：

| 配置 | 默认值 | 说明 |
|------|--------|------|
| `rewrite.agent_batch_size` | 25 | 每批字符串数，小批量(10-15)适合复杂改写，大批量(30-50)适合简单 printf |
| `rewrite.fix_typos` | false | 改写时是否修正原文拼写错误（如 "qualt" → "quote"） |
| `filter.min_word_count` | 3 | 最少单词数，低于此值跳过不处理 |
| `build.system` | cmake | 编译系统类型 |
| `build.test_command` | "" | 测试命令（留空跳过回归测试） |

## 已知限制和解决方案

见 `references/troubleshooting.md`（rewrite 失效或编译报错时参考）。

---

## 打包脚本说明

| 脚本 | 功能 |
|------|------|
| `scripts/log_strings_extractor.py` | C++ 源文件日志字符串提取（3 层启发式过滤） |
| `scripts/log_strings_applier.py` | 按位置精确替换字符串 |
| `scripts/log_strings_retry.py` | 重试失败条目，生成 fallback 强制改写 |

所有脚本自包含 Python 3，无外部依赖。运行 `--help` 查看完整选项。

---

## 测试与示例

### 测试夹具
`test-workspace/inputs/` 包含 4 个带各种日志模式的 C++ 源文件，覆盖 `printf`/`cout`/`LOG`/`throw`/`ASSERT`/`AddMessage` 及 L0/L1/L2 各层提取场景：

| 文件 | 覆盖场景 |
|------|----------|
| `DataProcessWindow.cc` | printf/cout/LOG/throw/ASSERT, L1 邻域, #define 宏, 非日志字符串 |
| `OpcvSbar.cc` | AddMessage 模式, OPC 术语, 格式说明符, exitprogram |
| `LithoAssert.hh` | LITHO_SOFT_ASSERT, CHECK/ENSURE, #define 纯字符串常量宏(L2) |
| `l2_usage_sites.cc` | L2 跨文件 grep：在其他文件中使用 LithoAssert.hh 的宏于日志上下文 |

运行提取器验证：
```bash
echo "test-workspace/inputs/DataProcessWindow.cc" > /tmp/files.txt
echo "test-workspace/inputs/OpcvSbar.cc" >> /tmp/files.txt
echo "test-workspace/inputs/LithoAssert.hh" >> /tmp/files.txt
python3 scripts/log_strings_extractor.py --files /tmp/files.txt --output-dir /tmp/test_extract --min-words 0
```

### 各步骤输出格式示例
`test-workspace/outputs/*.example.json` 展示了每个 SubAgent 步骤的输出 JSON 格式（extract_summary、batch_rewrites、merge_summary、apply_summary、build_summary、commit_summary），供调试参考。

---

## 不要做的事情

- 不要改注释——只改字符串字面量
- 不要改变量名/函数名——只改字符串
- 不要做全文 substring 替换——必须按行+列精确定位
- 不要跳过编译验证——即使只是字符串变动，也可能影响编译
- 不要一次改太多——每批独立验证，快速定位问题




