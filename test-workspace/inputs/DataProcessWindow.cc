// =============================================================================
// DataProcessWindow.cc - 数据处理窗口实现
// 包含多种日志输出模式用于测试提取和改写
// =============================================================================

#include "DataProcessWindow.h"
#include <cstdio>
#include <iostream>
#include <stdexcept>

// L0: printf 日志字符串（应被提取并改写）
void DataProcessWindow::showProcessingStatus(int percent) {
    printf("processing data window: %d%% completed\n", percent);
    printf("current stage: data transformation in progress\n");
    fprintf(stderr, "warning: memory usage exceeds threshold\n");
}

// L0: cout 流式输出（应被提取并改写）
void DataProcessWindow::logOperation(const std::string& op) {
    std::cout << "operation " << op << " has finished successfully" << std::endl;
    std::cerr << "failed to initialize data pipeline" << std::endl;
    std::clog << "debug: checking input file format" << std::endl;
}

// L0: LOG 宏（应被提取并改写）
void DataProcessWindow::validateInput() {
    LOG(INFO) << "started validation of input dataset";
    LOG(WARNING) << "found missing fields in record";
    LOG(ERROR) << "cannot open configuration file for reading";
}

// L0: throw 异常消息（应被提取并改写）
void DataProcessWindow::loadConfig(const std::string& path) {
    if (path.empty()) {
        throw std::runtime_error("config file path is empty and cannot proceed");
    }
    if (path.find("..") != std::string::npos) {
        throw std::invalid_argument("invalid path contains parent directory reference");
    }
}

// L0: ASSERT 断言消息（应被提取并改写）
void DataProcessWindow::processBatch(int* data, size_t count) {
    ASSERT(data != nullptr, "input data pointer is null pointer, cannot process");
    ASSERT(count > 0, "batch count is zero, nothing to process");
    CHECK(count < 1000000) << "batch count exceeds maximum allowed limit";
}

// 非日志字符串（应原样保留）
void DataProcessWindow::setupPaths() {
    std::string config_path = "/etc/application/datawindow.conf";
    const char* log_dir = "./logs/data_processing/";
    std::string temp = "/tmp/dataprocess/";
    int version = 42;  // 纯数字，非日志

    // 纯格式模板字符串（非日志，保留）
    const char* fmt_template = "%s-%d.json";
}

// L1: 邻域日志调用（字符串定义在下，日志使用在上方几行）
void DataProcessWindow::reportSummary() {
    std::string msg = "generated summary report for data window";
    int count = 100;
    // 中间可能有其他代码
    std::string detail = "total records processed by this window";
    // ...
    LOG(INFO) << msg;
    LOG(INFO) << detail;
}

// L1 反向: 日志调用在下方（应被检测到）
void DataProcessWindow::composeWarning() {
    std::string warning_text = "data window resource usage is too high, please check";
    std::string suggestion = "consider reducing input batch size for better performance";
    // 其他非日志代码...
    printf("WARNING: %s\n", warning_text.c_str());
    printf("SUGGESTION: %s\n", suggestion.c_str());
}

// 非日志：文件操作路径
void DataProcessWindow::openDataFiles() {
    FILE* fp = fopen("/var/lib/application/data.bin", "rb");
    if (fp) {
        fclose(fp);
    }
    std::ifstream ifs("./output/results.dat");
}

// 非日志：配置 key
void DataProcessWindow::readConfigKeys() {
    std::string key = "enable_feature";
    std::string value = get_config("output_directory", "/tmp");
    std::string env = getenv("DATA_HOME");
}

// #define 纯字符串常量宏（L2 跨文件检测）
#define DW_ABORT_MSG "data window abort due to critical internal error"
#define DW_RETRY_MSG "retry data window processing after temporary failure"

// exitprogram 调用（日志上下文）
void DataProcessWindow::fatalError() {
    exitprogram("fatal error in data window, cannot continue execution", -1);
}
