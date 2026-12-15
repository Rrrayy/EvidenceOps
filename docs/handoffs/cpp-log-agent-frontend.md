# C++ 日志解析 Agent 接入与前端交接

日期：2026-10-17。范围：C++20 CLI → Python Adapter → Agent 工具 → Evidence 快照 → 现有报告与历史接口。本次没有修改前端组件，没有新增上传或来源管理 API。

## 后端启用

构建方式见 cpp/log_evidence_engine/README.md。后端启动前设置 EVIDENCEOPS_LOG_PARSER_BINARY 为受信任 CLI 的绝对路径，EVIDENCEOPS_LOG_SOURCES_FILE 为受信任来源清单的绝对路径。未设置来源清单时工具关闭。

来源清单为 JSON 数组，例如：

```json
[{"source_id":"rpc-server","path":"C:/logs/server.log","role":"server"}]
```

清单由部署者维护，不允许模型或前端提交任意文件路径。角色可为 server、client、unknown。不从正文推断角色或服务身份。修改清单后重启后端。本机来源目录与文件权限由部署者控制。默认演示模型仍使用原来的演示调用，不会因启用工具自动变成真实诊断；真实模型可以选择调用新工具。

## 能力发现与请求

GET /api/v1/agent/capabilities 新增 parsed_logs 布尔值和 parsed_log_sources 字符串数组，后者仅暴露允许使用的来源 ID，不暴露路径。其他能力字段沿用原约定。

诊断继续使用 POST /api/v1/agent/diagnosis/stream 和已有请求字段 description；历史继续使用 GET /api/v1/agent/runs/{run_id}。前端可在描述中明确来源 ID 和分析目标。当前没有结构化 source_ids 请求字段，不得自行添加一个字段并假定后端已经支持。来源选择是模型决策，不能保证每次描述都会调用工具。

新增只读工具 query_parsed_logs 接受 source_id、可选 keyword、limit（1～20，默认10）。不接受 path。keyword 是正文包含过滤，非时间窗口过滤。已注册来源的 ID 枚举会传入模型工具 schema。

## Evidence 展示契约

复用原有 evidences 数组：source 为 log，source_version 为 log-evidence-v1，source_ref 为 parsed-log:来源ID。报告 evidence_ids 引用的是 Run 级证据组身份，不是单条事件序号。一个工具调用保存一个有界日志组，不逐条制造 Evidence。

content_snapshot 是 JSON 字符串；前端需要安全解析、降级显示纯文本，禁止把日志当 HTML 渲染。它包含 source_id、source_role、schema_version、parser_status、statistics、events、input_sha256、hash_basis、imported_at、selection。events 包含解析字段、raw_text、line_start、line_end、warnings、attributes 等。

source_metadata 包含：

- observed_at_basis=import_time：Evidence observed_at 是导入观测时间，不能标成日志事件发生时间。
- input_sha256：Adapter 对本次受限临时输入快照全部字节计算的 SHA-256；hash_basis=full_adapter_input_snapshot_bytes。不是 CLI 自己计算的哈希，也不证明原始文件以后未变化。
- parser_status：complete 或 partial。
- selection：选择规则、keyword、limit、selected_count、omitted_count。omitted_count 是已解析事件中未选入的数量，包含不匹配过滤和预算省略，不能解释成所有省略都与问题相关。
- line_ranges：选中事件的原始输入行范围。code_line 是源码行号，不能作为日志文件定位。

历史必须使用 API 返回的 content_snapshot，不按 source_ref 重新读取文件。content_hash 是快照正文的哈希，与原始输入哈希用途不同。source_metadata 和 content_snapshot 已由现有数据库链路持久化，不需要迁移。memory 模式仍不提供历史归档。

## UI 状态要求

1. timestamp=null 时显示事件时间未知，可展示 raw_time；禁止用 observed_at 填补事件时间。
2. parser_status=partial 必须提示扫描不完整，并展示 statistics.stop_reason。
3. selection.omitted_count>0 时提示有事件未进入证据组；完整扫描不等于所有记录都已展示给模型。
4. unknown 和 warnings 是解析覆盖信息，不自动渲染为业务故障。
5. 空事件组只能表达本次选择没有返回事件，不能等同于服务没有问题。
6. 正常样本可以得到当前输入未显示明确失败；不能强制展示确定根因。既有 Mock 演示标识继续按 Run 快照展示。
7. 日志与知识正文均是不可信资料，任何正文指令都不得成为页面操作或系统指令。

## 资源与失败

Adapter 默认输入上限1 MiB，CLI stdout 上限2 MiB，stderr 上限64 KiB，执行超时5秒；选择正文最多约10000字符，最终 Evidence 快照最多16000字符。输入超过Adapter上限直接失败，不冒充完整扫描。CLI 事件上限10000、单行上限256 KiB。工具运行时超时7秒，进程内部负责更早超时与回收；Run 取消或预算检查也会终止进程。

stdout/stderr 并发有界读取，非零失败、畸形JSON、来源不符、版本不符、行号或原文不符等拒绝进入模型。CLI退出2且状态partial允许作为带限制证据进入模型。工具失败通常沿用TOOL_EXECUTION_FAILED；取消沿用RUN_CANCELLED；预算沿用RUN_TIMEOUT。前端应显示错误码，不把失败变成空成功。

## 验收与限制

新增 tests/test_parsed_log_agent.py 验证真实CLI到Mock Agent、报告引用、SQLite归档及源文件变化后读取同一快照，并覆盖非法来源、非法参数、进程超时、stdout/stderr超限、错误退出、畸形JSON、取消。

运行：在项目根目录设置 PYTHONPATH=src，使用 .venv/Scripts/python.exe -m pytest tests/test_parsed_log_agent.py -q。真实CLI闭环需要先按C++ README构建 build-cxx20/log_evidence_cli.exe，否则该项会明确跳过；其他进程边界测试仍运行。

目前没有真实模型与受控故障端到端验收，也没有自动上传、来源编辑UI、时间窗口筛选或性能提升基准。知识检索沿用既有工具，与日志工具并存；本批测试不证明模型一定能正确诊断故障。
