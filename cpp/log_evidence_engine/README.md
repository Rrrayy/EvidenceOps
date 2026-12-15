# 日志证据解析 CLI

本文说明 **C++20 日志解析 CLI** 子组件。项目中的 Python Adapter 会以受限方式调用该 CLI、校验版本化 JSON 并创建日志 Evidence；Run 生命周期、来源注册和 Evidence 归档由仓库其他模块负责，本 CLI 不直接管理这些业务状态。

支持当前 RPC 样本中的 glog、ZooKeeper、带 UTC `Z` 的 muduo，以及三条普通文本规则。未知或损坏行保留为 unknown 事件，附带警告；空白行跳过并计数。事件序号按交付顺序从 1 开始，输入行号从 1 开始。

## 构建与验证

要求支持 C++20 的编译器、CMake 3.20+、Python 3（仅测试使用）。旧 GCC 8.1 的 `c++2a` 模式不作为正式验收工具链。

通用构建命令，在本目录执行：

```powershell
cmake -S . -B build -DCMAKE_BUILD_TYPE=Debug
cmake --build build
ctest --test-dir build --output-on-failure
```

本机已验证的工具链：Zig 0.16.0 提供的 Clang 21.1.0、libc++、CMake 4.4.4、Ninja 1.13.2，Windows x64，Debug，严格 C++20。工具仅放在临时目录，没有更改系统默认编译器。要在当前机器重建，可执行：

```powershell
python -m pip install --target "$env:TEMP/evidenceops-build-tools" cmake==4.4.4 ninja==1.13.2 ziglang==0.16.0
& "$env:TEMP/evidenceops-build-tools/cmake/data/bin/cmake.exe" -S . -B build-cxx20 -G Ninja "-DCMAKE_MAKE_PROGRAM=$env:TEMP/evidenceops-build-tools/bin/ninja.exe" "-DCMAKE_CXX_COMPILER=$env:TEMP/evidenceops-build-tools/ziglang/zig.exe" -DCMAKE_CXX_COMPILER_ARG1=c++ -DCMAKE_BUILD_TYPE=Debug
& "$env:TEMP/evidenceops-build-tools/cmake/data/bin/cmake.exe" --build build-cxx20 -j 4
& "$env:TEMP/evidenceops-build-tools/cmake/data/bin/ctest.exe" --test-dir build-cxx20 --output-on-failure
```

测试断言在 Release 配置中也保持启用。`tests/cli_test.py` 使用 Python 标准 `json` 模块验收输出；这是测试工具，不是后端 Adapter。可额外传入原始服务端样本路径，验证其中 220 条 muduo 记录。该可选验收针对当前固定样本计数。

## 运行

```powershell
.\build-cxx20\log_evidence_cli.exe --input "C:/logs/server.log" --source-id rpc-server --role server --max-input-bytes 16777216 --max-line-bytes 262144 --max-events 10000 --max-output-bytes 16777216 --bom accept
```

必需参数为 `--input`、`--source-id`。可选参数还有 `--service`、`--environment`；角色为 server、client 或 unknown，默认 unknown。限制必须为正十进制整数。BOM 策略为 accept 或 reject，默认 accept。路径由用户或可信调用方指定，CLI 不提供模型任意路径访问控制。文件内容要求 UTF-8，支持 LF 和 CRLF；文件末尾孤立 CR 属于正文，保留并计入正文限制。

stdout 仅输出版本化 JSON，不附带换行；帮助和程序诊断写 stderr。

| 退出码 | 含义 | 输出 |
|---|---|---|
| 0 | 完整处理，或请求帮助 | 正常处理输出 complete JSON；帮助仅写 stderr |
| 2 | 资源上限导致部分处理 | partial JSON，包含停止原因 |
| 1 | 文件、编码、输出或内部失败 | 能组织结果时输出 failed JSON；最小结果也无法容纳时 stdout 为空 |
| 3 | 参数非法 | stdout 为空，stderr 说明原因 |

格式未知或头部损坏本身不导致非零退出码：原文会成为 unknown 事件，警告说明解析问题。文件非法 UTF-8 会停止并返回失败；此前交付事件可能保留。输出通道自身故障可能留下不完整传输，调用方必须结合退出码校验，不能仅依赖 stdout。

## JSON 与资源语义

schema_version 固定为 log-evidence-v1。顶层包含 status、error、source、statistics、events。source_id 为调用方提供的来源标签，不是不可变文件身份。

- SHA-256 本批延后：input_sha256 为 null，hash_basis 为 not_computed，不能作为内容身份或快照保证。
- glog、ZooKeeper 和普通文本缺少可确定时区时，timestamp 为 null；muduo 的 Z 时间序列化为带微秒的 UTC 字符串。
- 输入计数包含消费过的 BOM、换行符和未能交付的行字节。正文和 raw_text 不含已移除的文件头及行结束符，不是原文件字节快照。
- 输出事件是完整前缀。总输入、单行、事件数或输出上限触发时，停止并报告 partial；未交付行不会作为成功事件输出。
- 达到事件上限后，会读取下一条非空白行以判断是否确实还有事件；因此 input_bytes 不等于已输出事件的字节和。
- 序列化时逐步检查预算，提前预留元数据空间，逐个接纳完整事件；不截断 JSON，也不先序列化整个超大输入。预留是保守预算，因此输出可能小于指定上限即停止。
- 内存受单行、输入与输出预算共同约束，输出组装期间存在临时副本；输出字节上限不是进程 RSS 上限。
- attributes 保留整数、布尔与字符串类型；Python json 可精确读取整数，JavaScript 大整数使用方需注意精度。

QPS 等统计增强、命令细分类、默认时区和 CLI 内部哈希仍未实现。仓库的 Python Adapter 会为完整输入快照计算 SHA-256，并对 CLI 输出执行额外边界校验。解析成功只表示输入按当前规则转换为事件，不代表诊断结论正确；本 README 不提供性能提升的基准结论。
