<!-- markdownlint-disable MD033 -->

# C++ Log String Rewriter · Claude Code Skill

<p align="center">
  <strong>企业级 C++ 日志字符串批量改写引擎</strong><br>
  合规自动化 · 术语统一 · 大规模代码审计修复 · 编译安全 · 回归测试验证
</p>

---

## 商业价值

### 合规驱动的日志治理（年省 $50K-200K+）

金融、汽车（AUTOSAR/MISRA）、医疗器械（FDA）、半导体等行业对日志消息有**严格的合规要求**：

- **审计修复**：代码审计发现 N 条不合规日志消息 → 传统做法是人工逐条修改，成本 ≈ $5-15/条。本 Skill 自动完成从提取到提交的完整流程，千人时级的修复任务缩短到小时级
- **标准落地**：新合规标准出台（如日志必须包含模块前缀、特定错误码格式）→ 配置日志模式 + 改写规则，一键批量修正历史代码
- **举证能力**：每次改写经过格式校验 + 编译验证 + 回归测试，提供可审计的变更轨迹

### 术语统一与品牌一致性

大型企业往往有多个团队、多个产品线，日志消息的措辞风格五花八门：

- **Post-Merger 整合**：并购后多个代码库的日志风格统一，避免给客户/运维人员带来困惑
- **全球化团队**：非英语母语的开发人员写的日志消息常有语法或用词不当的问题，批量提升专业性
- **品牌语言**：将 "kill process" → "terminate process"、"crash" → "unexpected exit" 等品牌敏感词全局替换

### 重构 / 代码迁移的配套

代码库大规模重构（如从自研日志库迁移到 spdlog、glog）时，日志字符串本身也需要重新组织：

- 不是简单的查找替换，而是**语义级改写**，确保新项目中的日志表达自然、规范
- 配合格式说明符校验，防止迁移中引入 `%s` 与 `%d` 不匹配等 bug

### 成本对比

| 方案 | 单人日产出 | 1000 条字符串总成本 | 编译断裂风险 | 风格一致性 |
|------|-----------|-------------------|-------------|-----------|
| 手动修改 | 40-60 条/天 | ~$12,500-25,000 | 中 | 低 |
| 脚本查找替换 | 100-200 条/天（含验证） | ~$3,500-6,000 | 高（无校验） | 低 |
| **本 Skill** | **自动完成** | **~$0（Agent API 调用成本忽略不计）** | **低（自动编译验证）** | **高（逐条 Agent 改写）** |

---

## 企业级应用场景

### 场景 1：季度合规审计修复

```
背景：某金融科技公司季度代码审计发现 3,000+ 条日志消息不符合新版合规标准
     （缺少模块前缀、错误码格式不正确）
方案：Phase 0 适配日志 API → Phase 1 配置合规模板
      → Phase 2 分 6 批执行（每批 ~500 条），每批独立提交
结果：2 天完成全库修复，零编译失败，零回归
```

### 场景 2：并购后代码统一

```
背景：A 公司收购 B 公司，两套 C++ 代码库日志风格完全不同，
     合并到统一产品线前需要统一日志措辞
方案：对 B 代码库运行技能，按 A 的风格标准批量改写所有日志字符串
结果：1 周内完成百万行代码库的日志统一，CI 流水线自动拦截不合规的新增日志
```

### 场景 3：全球化日志质量提升

```
背景：某 EDA 工具厂商的日志消息由多国工程师编写，语法错误和措辞不当的
     问题长期被客户投诉
方案：配置 preserve_terms 保护技术术语 → 批量改写所有日志字符串 →
     使用 rewrite.fix_typos 同时修正拼写错误
结果：下一个 LTS 版本所有日志消息经过专业改写，客户满意度显著提升
```

### 场景 4：CI/CD 流水线集成

```
背景：某自动驾驶公司要求在每次大规模重构后自动检查日志合规性
方案：将 Eval 评测脚本集成到 CI 流水线 → 在 PR 提交前自动扫描新增或修改
     的日志字符串是否合规，标记不合规项阻塞合并
结果：从"季度审计修复"升级为"持续合规"，降低合规风险积累
```

---

## 工作流程

```
Phase 0 ─ 项目适配（一次性）
 │  了解目标项目的日志 API、文件范围、编译系统
 │
Phase 1 ─ 配置（一次性）
 │  生成 log_rewrite_config.yaml，定义日志模式、编译方式
 │
Phase 2 ─ 十步隔离执行（可重复）
 │
 ├─ Step 0  基准测试     编译 + 测试，建立回归基线
 ├─ Step A  文件列表     按 include/exclude 扫描源文件
 ├─ Step B  字符串提取    3 层启发式上下文分类（L0 行内 / L1 邻域 / L2 跨文件 grep）
 ├─ Step C  并行改写      每批 10-25 条，多条并行，独立 Agent 上下文
 ├─ Step D  校验 + 合并   格式说明符校验，分离有效/无效/未改变条目
 ├─ Step E  重试失败      最多 3 轮重试 + ~70 组同义词典兜底
 ├─ Step F  精准替换      按行 + 列精确定位，支持跨行拼接
 ├─ Step G  编译验证      编译通过才继续，失败退回上一步
 ├─ Step R  回归测试      与基线比对，检测新增测试失败
 └─ Step H  提交          git commit，生成规范提交信息
```

### 架构特点

- **SubAgent 隔离**：每步运行在独立的 Fresh Context 中，主窗口仅保留 ~10-20 tokens 的统计摘要，从根本上防止上下文溢出
- **企业级异常处理**：编译失败不回滚全部，退回 Step F 修正；回归检测到新增失败则阻止提交、回滚后调整改写列表
- **分批执行**：按模块/目录分批处理（一个 CMake target 或 ~20-50 个文件），每批独立提交，风险可控
- **可审计**：每个改写条目都经过格式校验 + 编译验证 + 回归比对，提供完整的变更轨迹

---

## 核心脚本

| 脚本 | 功能 |
|------|------|
| `scripts/log_strings_extractor.py` | 3 层启发式提取器（L0 行内正则 / L1 邻域 / L2 跨文件 grep），自动过滤路径/配置/变量声明等非日志字符串 |
| `scripts/log_strings_applier.py` | 按行 + 列精确定位替换，自动校验格式说明符一致性，支持跨行字符串拼接替换，多线程并发 |
| `scripts/log_strings_retry.py` | 重试失败条目，内置 ~70 组动词/名词/形容词同义词典 + 句式调整模式作为 fallback 兜底 |

所有脚本为 **Python 3 自包含**，零外部依赖。

---

## 安装

### 前置条件

- **[Claude Code](https://claude.ai/code)**（已安装并登录）— 本 Skill 运行在 Claude Code 中
- **Git**
- **Python 3** — 核心脚本依赖

### 安装步骤

#### 方式一：作为 Claude Code Skill 安装（推荐）

```bash
# 1. 克隆仓库
git clone https://github.com/huajielong/cpp-log-rewriter.git

# 2. 配置 Claude Code 识别此 Skill
#
# 编辑 Claude Code 的 settings.json 文件：
#   - 全局设置：~/.claude/settings.json
#   - 或项目内设置：在目标 C++ 项目的 .claude/settings.json
#
# 将本仓库的父目录加入 claude_skills 列表：
# {
#   "skills": {
#     "claude_skills": [
#       "/path/to/cpp-log-rewriter"
#     ]
#   }
# }
#
# ⚠️ 路径必须指向包含 SKILL.md 的目录（即仓库根目录），
#    而不是仓库的父目录或子目录。

# 3. 验证安装
# 在 Claude Code 中（在任意 C++ 项目下），输入以下任一关键词：
#   - "日志合规" / "日志改写"
#   - "log message rewrite"
#   - "字符串同义改写"
#   - "改写日志msg"
# Skill 应自动激活并进入 Phase 0 项目适配流程。
```

#### 方式二：作为独立脚本使用（不依赖 Claude Code）

如果你只需要提取/替换工具，不运行 Agent 改写流程：

```bash
# 字符串提取
python scripts/log_strings_extractor.py --files filelist.txt --output-dir ./output

# 字符串替换
python scripts/log_strings_applier.py --rewrites rewrites.json --locations locations.json

# 重试失败条目
python scripts/log_strings_retry.py --invalid invalid_entries.json --output-dir ./retry
```

所有脚本支持 `--help` 查看完整选项。

### 首次使用流程

安装完成后，在目标 C++ 项目目录中启动 Claude Code，触发 Skill 后：

1. **Phase 0** — 回答问卷（日志 API、文件范围、编译系统等），了解项目
2. **Phase 1** — 生成 `log_rewrite_config.yaml` 配置文件
3. **Phase 2** — 执行提取→改写→替换→编译→提交的完整流程

详细指南见 [`references/guide_phase0_project_adaptation.md`](references/guide_phase0_project_adaptation.md) 和 [`references/guide_phase1_configuration.md`](references/guide_phase1_configuration.md)。

### 配置示例

```yaml
# log_rewrite_config.yaml（由 Phase 1 生成）
project:
  name: "my-project"
file_scope:
  source_dir: "src/"
  include_patterns: ["*.cc", "*.hh"]
  exclude_patterns: ["**/build/**", "**/unittest/**"]
rewrite:
  agent_batch_size: 25
  preserve_terms: ["GPU", "API", "OPC"]
  fix_typos: false
build:
  system: "cmake"
  test_command: "cd build && ctest --output-on-failure -j$(nproc)"
```

完整配置模板见 [`references/config_template.yaml`](references/config_template.yaml)。

---

## 快速验证

```bash
# 运行单元测试（58 个用例）
python -m pytest tests/ -v

# 运行 Eval 评测（验证提取→改写→替换全流程）
python evals/run_evals.py

# 手动测试提取器
echo "test-workspace/inputs/DataProcessWindow.cc" > /tmp/files.txt
python scripts/log_strings_extractor.py \
  --files /tmp/files.txt \
  --output-dir /tmp/test_extract \
  --min-words 0

# 查看提取结果
cat /tmp/test_extract/layer1_string_locations.json
```

---

## 项目结构

```
├── SKILL.md                          # Skill 定义（触发规则 + 执行流程）
├── CLAUDE.md                         # 项目文档（面向 Claude Code 实例）
├── README.md                         # 本文件
│
├── scripts/
│   ├── log_strings_extractor.py      # 字符串提取器
│   ├── log_strings_applier.py        # 字符串替换器
│   └── log_strings_retry.py          # 重试 + 同义词典
│
├── references/
│   ├── agent_prompt_template.md      # Agent 改写 Prompt 模板
│   ├── config_template.yaml          # 配置模板
│   ├── guide_phase0_project_adaptation.md  # Phase 0 指南
│   ├── guide_phase1_configuration.md       # Phase 1 指南
│   ├── subagent_prompts.md           # 各 SubAgent Prompt 模板
│   └── troubleshooting.md            # 故障排查
│
├── tests/
│   ├── test_extractor.py             # 提取器测试（20 用例）
│   ├── test_applier.py               # 替换器测试（11 用例）
│   └── test_retry.py                 # 重试器测试（13 用例）
│
├── evals/
│   ├── evals.json                    # 评测用例定义
│   ├── run_evals.py                  # 评测运行脚本
│   └── results/                      # 评测结果输出
│
├── test-workspace/
│   ├── inputs/                       # 测试夹具（C++ 源文件）
│   │   ├── DataProcessWindow.cc
│   │   ├── OpcvSbar.cc
│   │   ├── LithoAssert.hh
│   │   └── l2_usage_sites.cc
│   └── outputs/                      # 各步骤输出示例
│       └── *.example.json
│
└── .claude/
    └── settings.local.json           # 本地权限配置
```

---

## 文档索引

| 文档 | 内容 |
|------|------|
| `SKILL.md` | Skill 触发规则、三阶段流程、10 步 SubAgent 架构详细说明 |
| `CLAUDE.md` | 项目开发指南、核心架构、脚本说明 |
| `references/agent_prompt_template.md` | Agent 改写 prompt 模板（改写规则、保留规则） |
| `references/config_template.yaml` | 完整配置模板说明 |
| `references/subagent_prompts.md` | 各 SubAgent 步骤 prompt 模板 |
| `references/troubleshooting.md` | 常见问题排查 |

---

## 技术栈

- **运行时**：Claude Code（SubAgent 隔离架构）
- **脚本语言**：Python 3（零外部依赖）
- **字符串提取**：正则 + 3 层启发式上下文分析（L0 行内 / L1 邻域 / L2 跨文件 grep）
- **格式校验**：完整 C printf 格式说明符正则（`%[-+#0]*(\d+|\*)?(\.(\d+|\*))?([hlLjzt]|ll|hh)?([diufFeEgGxXoscpaAn%])`）
- **改写兜底**：~70 组同义词典 + 句式调整模式
- **测试框架**：pytest（58 个用例覆盖全部核心逻辑）

---

## 许可证

项目专用，无开源许可证。
