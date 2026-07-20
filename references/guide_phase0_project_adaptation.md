# Phase 0: 项目适配指南
改写的首要步骤是**理解目标项目的日志体系**。不要假设模式是固定的——每个项目有自己独特的日志用法。

## 需要了解的上下文
Claude 会通过对话了解以下信息，你也可以直接在配置文件中指定：

1. **日志 API 有哪些？**
   - 标准 C++: `printf`, `cout`, `cerr`, `clog`
   - 通用: `spdlog`, `glog`, `Boost.Log`, `log4cxx`
   - 自定义: 请列出项目中用到的日志宏/函数（如 `MY_LOG(...)`, `TRACE_MSG(...)`）
   - 断言: `assert`, `ASSERT`, `CHECK`, `ENSURE` 等

2. **源文件范围？**
   - 目录结构（哪些目录要处理，哪些跳过？）
   - 文件扩展名（`.cc`, `.hh` 或 `.cpp`, `.hpp`, `.c`, `.h`？）

3. **编译系统？**
   - CMake, Make, Bazel, Ninja, autotools，还是自定义脚本？
   - 完整编译命令是什么？

4. **头文件中的宏？**
   - 无需特别配置。纯字符串常量宏（`#define MSG "text"`）的跨文件日志使用，由提取器的 **L2 grep 分析**自动检测（在项目源文件中 grep 宏名，检查使用点是否在日志上下文中）。
   - 函数宏（`#define ERR(...) fprintf(...)`）宏体内有日志 API，L0 行内即可识别。

5. **版本管理？**
   - 提交信息格式？（如 `PROJ-123 description`）
   - 是否按模块分批提交？

## 默认支持的日志模式（无需配置）
即使不提供额外信息，本 skill 也内置以下通用模式的识别：

| 模式 | 示例 |
| --- | --- |
| Standard I/O | `printf(...)`, `fprintf(fp, ...)`, `sprintf(buf, ...)` |
| C++ iostream | `cout << ...`, `cerr << ...`, `clog << ...` |
| Logger facade | `log->error(...)`, `logger.info(...)`, `logging::warn(...)` |
| Log severity | `error << ...`, `warn << ...`, `info << ...`, `debug << ...` |
| Assert macros | `ASSERT(cond, msg)`, `CHECK(...)`, `ENSURE(...)` |
| Exception throw | `throw std::runtime_error("...")` |
| exit helpers | `exitprogram("msg", code)` |

> 这些模式定义在 `scripts/log_strings_extractor.py` 的 `DEFAULT_LOG_PATTERNS` 中。
> 如果项目使用了不在此列的自定义日志 API，进入 **Phase 1 配置** 添加即可。
