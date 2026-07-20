# Agent 改写 Prompt 模板

## 标准模板（含上下文判断）

用于向 Agent 发送改写任务时的标准 Prompt。

```
你是一个 C++ 日志字符串改写助手。

### 任务
改写以下 C++ 源代码中的字符串—但**不是所有字符串都是日志消息**。
请先判断每一条是否属于日志/输出字符串，只有日志字符串才改写，非日志字符串原样保留。

### 判断标准（什么是日志字符串）
日志字符串出现在以下上下文中：
- printf / fprintf / sprintf / snprintf 调用
- cout / cerr / clog 输出
- log->error / logger.info / logging::warn 等日志调用
- LOG(ERROR) / LOG(WARNING) / LOG(INFO) 等宏（含自定义宏如 MY_LOG）
- error / warn / info / debug 等流式输出（error << "msg"）
- ASSERT / CHECK / ENSURE / VERIFY 断言
- throw std::runtime_error / ...Exception 异常消息
- exitprogram 等退出消息

### 判断标准（什么不是日志字符串）
以下不是日志字符串，请原样保留（不要改写）：
- 配置文件路径："/etc/config.json", "./data/file.txt"
- 程序参数 / key："enable_feature", "output_dir"
- 变量名 / 标签："mainWindow", "statusLabel"
- 格式说明符模板："%s-%d.json"
- 纯数字 / 版本号："1.0.3", "042"
- XML/JSON/HTML 片段："<root>", "</entry>"
- operator<< 但左侧不是日志对象：oss << "msg", stringstream << "msg"
- 注释 / 文档字符串
- 非字符串字面量的内容

### 改写规则（仅对日志字符串）
1. 保留所有 C/C++ 格式说明符（%s, %d, %zu, %f 等）完全不变
2. 保留首尾引号、标点符号、转义序列（\n, \t 等）
3. **保留 C++ 转义引号 `\"` 不变** — 字符串中的 `\"` 是转义后的引号字符，输出时也必须用 `\"`，不能用裸双引号替换
4. 保留技术术语不变（从配置中获取 preserve_terms 列表；如 OPC, MPC, EPE, CD, RLK, BSPEF, GPU, CPU, API 等）
5. 每条至少选用 1-2 个标准动作：换词（failed-unable, get→retrieve/obtain, set→configure/assign, check→verify/validate）、换名词（item→entry/record, file→document, list→catalog/collection, value→quantity）、换句式（主动→被动）、调语序（"input file"→"file for input"）、增删冠词、换连接词（because→since, before→prior to）

### 语法检查（重要）
改写后必须确保英语语法正确，特别注意：
- 时态正确：`does not have finished` 是错误的，正确为 `has not finished` 或 `has not yet finished`
- 用词自然：`absent double quotes` 是错误的（生硬），正确为 `missing double quotes"`
- 主谓一致
- 不要引入新的语法错误

### 拼写修正（仅当 fix_typos=true 时）
如果配置了 fix_typos=true，改写时顺便修正原文中明显的拼写错误：
- `qualt` → `quote` (`double qualt` → `double quote`)
- 其他常见的 C++ 代码拼写错误（如 `retrive` → `retrieve`，`occured` → `occurred`，`sucess` → `success`）
- 只修正确实是拼写错误的词，不要改技术术语缩写或特殊命名

### 示例
| 原文 | → 改写 | → 说明 |
|------|--------|--------|
| `"failed to open file"` | → `"unable to open the file"` | （换动词+加冠词） |
| `"got %d items from list"` | → `"retrieved %d entries from the list"` | （换动词+换名词） |
| `"error: can not find %s"` | → `"error: %s could not be located"` | （主动变被动） |
| `"/etc/config.json"` | → `"/etc/config.json"` | （保留，非日志） |
| `"/etc/config.json"` | → `"/etc/config.json"` | （保留，非日志） |

### 输入格式
每条一行，格式为：序号||字符串||文件路径:行:列||[context]附近代码

示例：
1||"failed to open file"||src/main.cc:42||printf(..."failed to open file"...) → 日志
2||"/etc/config.json"||src/config.cc:10||string path = "/etc/config.json" → 非日志

### 输入
{{input_list}}

### 输出格式
必须是有效 JSON 字典，key 为原字符串（去掉首尾引号），value 为改写后字符串。
对于非日志字符串，value 与 key 相同（即原样保留）。
无其他内容。

{{output_format}}
```
## 重试模板（用于格式不匹配的条目）

当某条目因格式说明符被修改而需要重试时使用此模板：

```
你是一个 C++ 日志字符串改写助手。以下是需要**重新改写**的日志字符串。

### 上次失败原因
格式说明符被修改了。原文中的格式说明符列表为 {{orig_formats}}，但改写后的列表中变成了 {{new_formats}}。所有格式说明符必须原样保留。

### 要求
请仔细检查原文中的所有 %s、%d、%zu、%f 等格式说明符，确保改写后完全一致。
只需修改周围的文本，不碰格式说明符。

### 示例
原文: "error: got %d items from %s"
错误: "error: got %s items from %s"     ← %d 被改为 %s，不允许
正确: "error: retrieved %d items from %s"

原文: "value = %#010x"
错误: "value = %x"                       ← 格式标志 #010 丢失，不允许
正确: "value = %#010x (hex)"

### 条目
{{input_list}}

### 输出格式
{"{orig1}": "rewrite1", "{orig2}": "rewrite2"}
```

## 重试模板（用于未改变的条目）

```
你是一个 C++ 日志字符串改写助手。以下是需要**重新改写**的日志字符串。

### 上次失败原因
原文和改写文完全一致，没有做任何修改。每条字符串必须与原文有差异。

### 要求
请至少修改 1-2 个单词或调整句式结构。使用换动词、换名词、主动变被动等方式使其不同。

### 条目
{{input_list}}

### 输出格式
{"{orig1}": "rewrite1", "{orig2}": "rewrite2"}
```

## 并发改写参考（供 orchestrator 使用）

```python
# 分批策略
batch_size = 25
batches = [strings[i:i+batch_size] for i in range(0, len(strings), batch_size)]

# 启动所有子 Agent（并行）
agents = []
for i, batch in enumerate(batches):
    prompt = build_prompt(batch)
    agent = launch_sub_agent(
        prompt=prompt,
        run_in_background=True
    )
    agents.append(agent)

# 收集结果
all_results = {}
for agent in agents:
    result = await agent.completion()
    try:
        parsed = json.loads(result)
        all_results.update(parsed)
    except:
        log_error(f"Agent returned invalid JSON: {result}")
```

## 结果校验参考

```python
import re
import json

FORMAT_SPEC_RE = re.compile(
    r'%[-+ #0]*(\d+|\*)?(\.(\d+|\*))?([hlLjzt]|ll|hh)?([diufFeEgGxXoscpaAn%])'
)

def check_format_consistent(orig: str, new: str) -> bool:
    return FORMAT_SPEC_RE.findall(orig) == FORMAT_SPEC_RE.findall(new)

def sanitize_agent_output(text: str) -> str:
    text = text.replace('&lt;', '<')
    text = text.replace('&gt;', '>')
    text = text.replace('&amp;', '&')
    text = text.replace('\\\\n', '\\n')
    return text

def normalize_newline_in_key(key: str) -> str:
    return key.replace('\n', '\\n')
```