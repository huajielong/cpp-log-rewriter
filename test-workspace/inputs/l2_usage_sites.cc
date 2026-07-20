// =============================================================================
// l2_usage_sites.cc - L2 跨文件宏使用测试
// 使用 LithoAssert.hh 和 DataProcessWindow.cc 中定义的纯字符串常量宏，
// 用于测试 extractor 的 L2 grep 跨文件分析能力。
// =============================================================================

#include "LithoAssert.h"
#include "DataProcessWindow.h"
#include <cstdio>
#include <iostream>

// L2: 在日志上下文中使用 LithoAssert.hh 的纯字符串常量宏
// extractor 应在 LithoAssert.hh 中提取这些宏时，
// 通过跨文件 grep 发现此处 LITHO_ERR_OUT_OF_MEMORY 在 LOG 上下文中，
// 从而将宏的字符串标记为 log 而非 suspect。
void reportMemoryFailure() {
    LOG(ERROR) << LITHO_ERR_OUT_OF_MEMORY;
    printf("SYSTEM: %s\n", LITHO_ERR_INVALID_PARAM);
}

// L2: 在 fprintf 日志上下文中使用宏
void logFileError(const char* filename) {
    fprintf(stderr, "%s: %s\n", filename, LITHO_ERR_FILE_NOT_FOUND);
}

// L2: 在 CHECK/ENSURE 中使用宏
void checkSystemState() {
    CHECK(system_ready) << LITHO_WARN_TIMEOUT;
}

// L2: 在 throw 中使用 DW_ABORT_MSG（来自 DataProcessWindow.cc 的宏）
void abortDataProcessing() {
    throw std::runtime_error(DW_ABORT_MSG);
}

// 非日志上下文中的宏使用（应保持 suspect/non_log）
void configureRetryPolicy() {
    std::string retry_msg = DW_RETRY_MSG;
    int delay = 5000;
    printf("configured retry with delay %d ms\n", delay);
}
