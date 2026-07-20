// =============================================================================
// LithoAssert.hh - 断言工具头文件
// 包含自定义断言宏、CHECK/ENSURE 模式、以及 #define 纯字符串常量宏
// =============================================================================

#ifndef LITHO_ASSERT_HH
#define LITHO_ASSERT_HH

#include <cassert>
#include <stdexcept>

// 自定义断言宏（L0：宏体内含 fprintf，行内即可识别）
#define LITHO_SOFT_ASSERT(cond, msg) \
    do { \
        if (!(cond)) { \
            fprintf(stderr, "LITHO ASSERT: %s\n", msg); \
        } \
    } while(0)

// 纯字符串常量宏（L2：需要跨文件 grep 检测使用上下文）
#define LITHO_ERR_OUT_OF_MEMORY "system memory is exhausted, allocation failed"
#define LITHO_ERR_INVALID_PARAM "function parameter has invalid value"
#define LITHO_ERR_FILE_NOT_FOUND "requested file could not be located on disk"
#define LITHO_WARN_TIMEOUT "operation did not complete within expected time"

// 枚举 + 字符串映射（非日志，保留）
enum LithoErrorCode {
    ERR_NONE = 0,
    ERR_MEMORY = 1,
    ERR_PARAM = 2,
    ERR_FILE = 3,
};

// CHECK/ENSURE 断言
template<typename T>
void checkNotNull(T* ptr, const char* context) {
    CHECK(ptr != nullptr) << "null pointer detected in context: " << context;
    ENSURE(ptr != nullptr) << "postcondition failed: pointer should not be null";
}

// LOG 宏 + 断言混合
inline void validateLithoState(bool ready) {
    LOG(ERROR) << "litho validation failed because state is not ready";
    ASSERT(ready, "litho state machine is not in ready state");

    if (!ready) {
        throw std::runtime_error("cannot proceed with litho operations due to invalid state");
    }
}

// 非日志字符串（路径、key 等）
inline void setupLithoPaths() {
    std::string log_path = "/var/log/litho/";
    const char* data_dir = "/opt/litho/data/";
    std::string config_file = "/etc/litho/litho.conf";
}

// L1 邻域测试：变量拼接后日志调用
inline void composeAssertMessage(int errorCode) {
    std::string msg = "error code " + std::to_string(errorCode) + " indicates litho subsystem failure";
    std::string hint = "refer to litho documentation for error code details";
    // 中间有赋值操作
    int severity = (errorCode > 100) ? 1 : 0;
    printf("ERROR: %s\n", msg.c_str());
    printf("HINT: %s\n", hint.c_str());
}

// cout/cerr 日志
inline void logLithoVersion(int major, int minor) {
    std::cout << "litho library version " << major << "." << minor << " initialized";
    std::cerr << "litho compatibility check: ABI version mismatch detected";
}

// 跨行字符串
inline void printBanner() {
    printf("litho assertion library version 2.0\n"
           "built for high performance computing environment\n"
           "all rights reserved");
}

#endif // LITHO_ASSERT_HH
