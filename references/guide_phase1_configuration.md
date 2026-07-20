# Phase 1: 配置说明

将 Phase 0 收集的信息写入配置，供后续执行使用。

## 使用配置模板

`references/config_template.yaml` 提供了完整配置模板。复制到项目根目录，按 Phase 0 收集的信息修改：

```bash
cp <skill-path>/references/config_template.yaml ./log_rewrite_config.yaml
```

## 核心配置项

```yaml
project:
  name: "my-cpp-project"

files:
  include_patterns: ["src/**/*.cc", "src/**/*.hh"]
  exclude_patterns: ["**/third_party/**", "**/build/**"]

log_patterns:
  extra:
    # 项目特有的日志 API (正则表达式)
    # - "MY_LOG\\s*\\("
    # - "CUSTOM_TRACE\\s*\\("

build:
  system: "cmake"
  env_setup: "source path/to/env.sh"
  release_command: "make -j$(nproc)"
```

## 如果不想用配置模板

直接告诉 Claude Phase 0 的信息即可——Claude 会根据这些信息在执行时动态适配提取和编译参数。