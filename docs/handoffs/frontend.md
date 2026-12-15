# EvidenceOps 前端交接

## 2026-10-18 后端上下文与 Token 治理增量

本批先完成后端，不修改前端源码。后端新增模型上下文配置、确定性输入估算、单次请求容量保护、Run累计预算、Provider输出上限和usage计量字段。前端接入必须以后端实际响应为准，旧Run缺少字段时显示“未记录”，不能显示为0。

模型连接可返回以下可选配置：`context_window_tokens`、`max_output_tokens`、`safety_margin_tokens`、`max_run_tokens`、`limits_source`、`limits_verified_at`。旧连接使用明确标注的`legacy_compatibility`兼容来源；不能把兼容值展示为供应商官方窗口。Run的`model_config`快照记录实际采用配置，编辑连接不会改变已启动Run。

模型执行记录可返回：`estimated_input_tokens`、`reserved_output_tokens`、`reported_input_tokens`、`reported_output_tokens`、`reported_total_tokens`、`usage_status`、`payload_hash`。`usage_status`为`complete`、`partial`、`missing`、`invalid`或`unknown`；缺失字段保持null。估算值是`heuristic-json-v1`启发式，不是供应商绝对Token数，不能显示成精确账单。

容量失败使用后端错误码：`CONTEXT_BUDGET_EXCEEDED`表示当前请求放不进窗口；`RUN_TOKEN_BUDGET_EXCEEDED`表示累计预算不足；`TOKEN_USAGE_INVALID`表示供应商计量格式异常。容量拒绝发生在`model_started`之前，前端不得伪造模型已调用；这些错误不能统一显示成“证据不足”。

本批已执行Alembic迁移`0010`，创建Run token_summary、执行记录计量字段和model_context_audits表。真实上下文审计的前端字段以后端后续完整接通为准；本批暂不承诺前端可展示Evidence选择、去重映射和省略统计，不能提前编造接口。

## 2026-10-18 BM25 实验增量

默认仍是cosine，不改变API、工具入参、SSE事件或Evidence ID；本批没有修改前端源码。服务端可选bm25、hybrid_bm25，对应retrieval_method=bm25-v1、hybrid-rrf-bm25-v1。单路retrieval_details含score_kind=bm25、k1、b、tokenizer；融合含score_kind=rrf、branches.vector/bm25的rank/score、vector_candidates、bm25_candidates，以及可选bm25_config（词法候选为空时省略）。分数均不能转为置信度百分比，bm25_candidates不是返回总数。旧记录、缺失分支和缺少details必须兼容。

2026-10-18 PostgreSQL恢复后，已完成真实Qwen查询编码的17道开发题、8道留出题五路对照，使用原7份手册37片段，没有重编码原文或切换发布。BM25混合开发Recall@3为74.44%，但留出78.57%低于cosine的85.71%，因此不默认启用，也不加入查询路由。三个无资料题在全部模式均返回3条，不能展示“找到了答案”。完整结果位于samples/knowledge/fragment_bm25_comparison_result.json和fragment_bm25_acceptance_result.json；这些是离线实验，不是可查询的诊断Run，也没有新增HTTP接口。真实生成语义审核、前端页面端到端本批未执行。后端SSE、历史快照兼容通过确定性回归验证。

## 2026-10-15 混合检索增量（优先于下方历史说明）

默认仍为 cosine；服务端可选 hybrid，不新增 HTTP API、工具入参、SSE 事件、上传入口或浏览器配置。知识 Evidence.source_metadata 可新增 retrieval_details，含 score_kind=rrf、rrf_constant、branches.vector/keyword 的 rank/score，以及实际分路候选数量。retrieval_method=hybrid-rrf-keyword-v1 时顶层 score 是排名融合分数，不是 cosine、准确率或置信度，不能转百分比。某一路未命中时对应 branches 键缺省；旧记录没有 retrieval_details，应兼容。Evidence ID、正文快照和引用定位不变。本批未改前端源码或执行前端测试，前端需自行扩展可选字段解析才可显示分路审计；不能把当前 UI 未显示解释为后端未保存。真实对照有收益也有退步，尚未默认启用，未做真实生成语义验收。

维护日期：2026-10-15。以下“当前有效契约”优先于文末历史批次记录。

## 安装版接入修正（2026-10-15）

后端安装入口不再将数据库版本写死为0005，按本机Alembic单头迁移链识别当前版本；未知版本拒绝启动。能力接口明确返回knowledge_search:boolean，仅存储ready且实际注册search_knowledge时为true；维护、降级和未就绪时为false，sources同时移除knowledge。该字段仍不保证资料已发布或供应商可用。

备份记录真实schema版本，包含知识文档、原文版本、ChunkSet、片段、Embedding配置、向量、发布指针，以及Run知识快照。旧版档案先按声明版本验证，再转换可空字段与空知识表；不伪造旧正文。SQLite恢复仍使用新文件，PostgreSQL仍要求空目标。

专项测试23项通过，包含安装入口SSE、历史、备份恢复及恢复后再次检索（确定性编码和生成替身）；全量最终结果见rag-15-installed-knowledge-compatibility.md。真实网页服务验收尚未完成：旧8014服务因版本不兼容已停止，后台重启被执行环境策略拦截，3013/8014当前未监听。需要用户按该讲解文档的启动命令启动，不能宣称网页已恢复或真实模型全链路已验收。本批未改前端源码、用户默认模型或凭据。

## 本批补充：明确证据不足与多文档知识来源

此节覆盖下文旧的单文档范围说明。后端允许服务端配置1到16份已发布知识文档，查询统一排序；前端不传文档路径或任意文档ID。没有新增知识上传/管理HTTP API。本批不修改前端源码，知识资料也不代表已支持对应语言的日志解析器。

诊断响应和终止SSE已经有error_detail；历史接口现在也返回error_detail，可为null。明确的证据不足返回以下结构，HTTP请求处理成功不表示诊断生成成功：

```json
{
	"status":"failed",
	"error_code":"EVIDENCE_INSUFFICIENT",
	"error_detail":{
		"code":"EVIDENCE_INSUFFICIENT",
		"message":"现有手册不适用于React hydration，缺少现场观测",
		"missing_information":["完整错误栈","复现步骤及版本"]
	},
	"report":null,
	"evidences":[]
}
```

示例evidences为空仅用于简化，真实拒答可能保留检索到但不适用的知识快照。不能因为存在知识Evidence就显示“已确认根因”。建议使用“证据不足，需补充信息”文案，显示message及missing_information列表；后者为可选字段，不能要求所有旧错误都含有。普通协议错误仍显示MODEL_PROTOCOL_ERROR，不要将所有失败都替换成证据不足。

本结果仍是run_failed终止事件，不增加run_insufficient，不展示成功报告或编造引用。历史说明来自同一次已持久化终止事件；旧Run未保存说明时为null。正文继续按不可信纯文本处理。检索Top-K、分数和引用合法性不证明语义支持，也不能把候选数量作为答案质量。

练习资料清单：samples/knowledge/manifest.json；固定检索案例：samples/knowledge/acceptance_cases.json。新增Python、PostgreSQL、SQLAlchemy、Java、Go、Rust资料，加原RPC共7份；资料自编并参考官方文档，不是完整多语言知识库。详细实现和验收记录见rag-14-insufficient-and-corpus.md。

## 当前有效契约：Agent 知识检索

后端显式启用时新增 Agent 工具 `search_knowledge`，没有新增浏览器直连的知识搜索、上传、构建或发布接口。前端继续调用既有诊断/SSE/历史接口。知识资料和实际运行日志职责不同，不能将 TXT 上传自动视为知识入库。

`GET /api/v1/agent/capabilities` 新增 `knowledge_search:boolean`；工具注册时 sources 包含 knowledge，否则保持 log/metric/config。这个字段表示工具已启用，不保证目标文档已发布、供应商可用或本次模型一定会调用它。

普通诊断返回、SSE 的 run_completed/run_failed/run_cancelled 中 `data.result`、`GET /api/v1/agent/runs/{run_id}` 的 evidences，均新增以下可空字段：

| 字段 | 意义 |
| --- | --- |
| source=knowledge | 参考资料，不是本次故障观测 |
| content_snapshot | 当时实际交给模型的片段原文；旧证据为 null |
| source_version | 内容版本身份，不是适用软件版本 |
| source_ref | knowledge:chunk_id，业务标识，不是文件 URL |
| source_metadata.document_id/source_ref | 逻辑文档和原资料来源；来源不是可点击服务器路径 |
| source_metadata.chunk_id/chunk_set_id | 片段及切分集合身份 |
| source_metadata.embedding_set_id/config_fingerprint | 本次检索真实使用的编码集合与配置身份 |
| source_metadata.heading_path/start_offset/end_offset | 标题与 Python 字符范围，左闭右开；不是字节或 JS UTF-16 索引 |
| source_metadata.score/rank/retrieval_method | 本次检索评分、排名、方法；score 不是准确率或置信度 |

报告引用仍为 evidence_ids 数组。通过该 ID 匹配本 Run 的 evidences，展示知识片段抽屉；不要使用 tool_call_id 直接关联唯一片段，因为一次工具调用可对应零至多条知识 Evidence。原文作为纯文本或经过安全过滤的 Markdown 展示，不能执行脚本或把正文当页面指令。标题路径缺失时显示“知识片段”。

tool_started/tool_finished 已有事件会出现 tool_name=search_knowledge，无新增知识专属事件。它们不携带完整片段；等待终止 result 或查询历史取得正文。execution_records.query_arguments 可包含 query/top_k，不包含密钥、任意文档选择或服务器文件路径。

零命中为成功工具、零条知识 Evidence，不生成“没有找到资料”的证据。存在其他观测时可继续；整体没有证据仍 failed/EVIDENCE_INSUFFICIENT。检索故障沿用失败策略，可能表现为 TOOL_EXECUTION_FAILED、TOOL_TIMEOUT、RUN_TIMEOUT 或取消。模型后续失败时知识快照仍可显示，但 report 必须为空。

本批没有修改前端代码。建议前端工作区在现有证据详情中增加“知识参考”类型和正文/来源展示；未启用时不要显示已支持知识增强。不要宣传支持上传知识库、多文档融合、重排、自动无答案识别或提示注入防护。

验收依据：确定性 SSE/历史接口测试通过；真实 Embedding+PostgreSQL 成功/协议失败两例均保存3条知识快照。生成模型在这两例中为替身，真实诊断大模型的实际选工具和语义引用仍需联调。详细后端教学见 rag-13-agent-knowledge-integration.md。

## 历史批次记录（以下描述的是当时状态，已被上方契约覆盖）

## 当前批次：知识文档加载

本批实现的是后端内部 LocalDocumentLoader，不是上传接口。没有新增知识库 HTTP 路由、请求 DTO、SSE 事件或历史响应字段。

前端目前不能调用文档导入、检索、发布或查看知识片段的 API；不得把这些功能呈现为已经可用。不要将本地 relative_path 暴露成浏览器可传的服务器路径，也不要把此处异常码当作已发布的 HTTP 错误协议。

## 切分进度

后端现在已有内部段落优先切分器，但仍没有 HTTP 接口。它保留文档标题路径和片段字符范围，不能在前端展示为“已入库”或“已可搜索”。

后端还增加了内部摄取编排服务，可以在单进程内组合加载、版本和切分；它不是持久化任务，也没有处理状态或前端轮询接口。进程重启后该内存缓存不会保留。

未来知识详情页面可以展示文档版本、切分配置、标题路径和原文引用位置；字段名称与 API 契约尚未冻结，不要提前绑定。

## 业务用途边界

排障手册、技术资料属于知识导入；某次运行日志属于日志证据入口。TXT 仅是格式，不能决定业务用途。未来入口应由用户明确选择用途，不按扩展名猜测。

知识资料提供背景与检查方法，不证明本次故障根因。未来报告展示应区分本次日志/指标观测、引用的知识资料与推测。

## 已实现的内部规则

- 只读取配置的本地知识目录中的相对来源，校验解析后的目录边界。
- 支持 .md/.txt，扩展名不区分大小写。
- UTF-8，兼容文件开头 BOM；不自动识别 GBK/UTF-16，不修改换行或正文空白。
- 默认上限 2 MiB，按文件字节计算，包含 BOM。此值是内部默认配置，未来上传限制需通过 API 明确。
- 空正文、非法编码、不支持格式、超限、无法读取等明确失败。
- 返回来源、原文、字节数和文件字节哈希；尚不保存数据库或生成 Run。
- 段落优先切分和标题路径仅为后端内部能力，尚未生成可供前端消费的状态。
- 摄取编排仅为应用层内部能力，尚未提供导入按钮、任务 ID、进度、发布状态或失败 API。
- 已建立知识库数据库模型和迁移文件，但迁移执行、仓储接口、发布任务及 HTTP API 尚未完成；前端不能显示已入库。
- 已有关键词检索、评测和 Embedding 的内部纯函数/接口，但没有查询 API、检索页面或向量搜索能力。
- 多片段 Knowledge Evidence 目前只有应用层转换函数，尚未进入 Agent、历史响应或前端引用展示。
- 本日后端已完成知识表迁移、真实 PostgreSQL 文档/片段仓储、关键词检索与评测纯函数；这些仍没有 HTTP API，前端无需接入。
- Hash Embedding 仅是测试替身；pgvector、真实向量检索、检索结果流式事件和引用详情页面均未完成。
- 知识仓储支持同一原文版本保存多套切分集合，但读取必须由后端显式指定 chunk_set_id；尚无发布指针、检索 API 或前端可用状态。
- 知识仓储支持同一原文版本保存多套切分集合，但读取必须由后端显式指定 `chunk_set_id`；尚无发布指针、检索 API 或前端可用状态。

## 待定前端能力

以下仅为后续设计方向，不能据此提前绑定接口：知识导入入口、资料用途、处理状态、文档版本、适用范围、检索片段与引用原文查看。

HTTP 错误映射、上传方式、发布流程、鉴权及权限过滤尚未实现。正式接入时追加端点、请求响应示例、失败码、空结果语义与事件行为。

## 本次前端行动

2026-10-14 向量基础层补充：后端新增内部 CLI 的 ingest/build/publish/search、编码集合/JSON向量/文档默认指针和精确 cosine 检索。没有新增知识库 HTTP API、SSE 事件或 Agent 工具，前端无需修改。真实供应商联调尚未完成，不得展示已支持语义RAG诊断。详见 rag-12-vector-foundations.md。

无需修改现有页面。若准备原型，可设计独立的“知识资料”与“运行日志”入口并标注尚未接入；不能声称已支持上传、RAG 或多语言日志解析。

## 更新记录

- 2026-10-13：建立交接文档；明确知识数据契约和本地加载器仍属于内部能力，无新增前端接口。
- 2026-10-13：增加内部段落切分器；无新增前端接口，前端无需修改。
- 2026-10-13：增加内存摄取编排；无新增前端接口，前端无需修改；不能展示为已入库。
- 2026-10-13：增加知识库 schema、关键词检索基线、基础评测、Embedding 接口和多 Evidence 转换；没有新增前端接口，前端无需修改。
- 2026-10-13：完成知识表迁移和 PostgreSQL 仓储验收；仍无知识库 HTTP API，前端不得展示已支持搜索或发布。
- 2026-10-14：修复同一版本多 ChunkSet 保存与哈希倒序读取问题，并修正 cosine 计算；没有新增前端接口，前端无需修改。
