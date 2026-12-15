# EvidenceOps RAG 项目实践总结

日期：2026-10-13。

## 本次目标

把今日 RAG 学习内容落到项目中：文档准备、版本与分块、持久化、关键词检索基线、检索指标、Embedding 接口和多片段 Evidence 的基础契约。实现范围刻意控制，避免把尚未验证的真实语义检索写成已完成能力。

## 已完成

### 1. 文档领域对象

`KnowledgeDocument` 表示逻辑文档；`DocumentVersion` 保存不可变原文和内容哈希；`SplitterConfig` 固定切分算法和参数；`ChunkSet` 把版本与切分配置绑定；`KnowledgeChunk` 保存正文、标题路径、字符范围和稳定 ID。

同一正文重复处理得到稳定版本 ID；切分参数变化不覆盖原文版本，而是产生新的 ChunkSet。字符 offset 是 Python 左闭右开字符范围，不是 UTF-8 字节或模型 Token。

### 2. 受控文档加载

`LocalDocumentLoader` 只读取显式指定为 knowledge 的 Markdown/TXT 相对路径。它检查根目录、目录穿越、符号链接逃逸、普通文件、UTF-8/BOM、空正文和 2 MiB 字节上限；返回正文、规范来源、字节数和原始字节哈希。它不识别日志、不生成 Run Evidence。

### 3. 段落优先切分

`KnowledgeSplitter` 识别 LF、CRLF、CR 空行；标题只作为 `heading_path`，正文按段落切分；超长段落按窗口和 overlap 切分；无空格长文本仍保证窗口前进。校验器检查正文片段、标题范围和原文关联。

### 4. 摄取编排

`DocumentIngestionService` 串联加载、版本、ChunkSet 和切分。当前内存缓存键是 `(version_id,chunk_set_id)`，仅用于确定性测试。文件变化产生新版本，切分参数变化产生新集合，切分失败不会写入缓存。

### 5. PostgreSQL 知识表与仓储

Alembic 0006 已创建：`knowledge_documents`、`knowledge_versions`、`knowledge_chunk_sets`、`knowledge_chunks`。同时将 Evidence 的 knowledge 来源、正文快照和元数据字段加入迁移。

`SqlAlchemyKnowledgeRepository` 支持在一个事务中保存文档、版本、ChunkSet 和全部片段，并按版本读取。真实 PostgreSQL 已执行到 0006，重复导入与读取测试通过。当前版本状态默认为 draft，active 发布事务尚未实现。

### 6. 关键词检索基线

`KeywordKnowledgeRetriever` 以标题和正文做可复现词项匹配，返回片段、分数、排名和检索方法。零命中是成功的空集合。它不是语义检索，中文采用粗粒度字符匹配，只作为后续 Embedding 对照基线。

### 7. 检索评测

`RetrievalCase` 和 `evaluate_case` 支持 Precision@K、Recall@K 和 MRR。指标基于期望片段 ID 与实际排序结果计算。当前只有最小程序化案例，没有正式 20/100 条生产式评测集。

### 8. Embedding 接口

`EmbeddingProvider` 定义文本到向量的边界；`HashEmbeddingProvider` 只用于确定性测试，`cosine_similarity` 验证同维归一化向量计算。没有调用真实 Embedding 供应商，也没有把向量保存到数据库。

### 9. 多片段 Knowledge Evidence 基础转换

`matches_to_evidence` 将一次检索的多个匹配转换成多条 `EvidenceSource.KNOWLEDGE`。Evidence ID 绑定 Run、tool_call_id 和序号；来源关联 chunk_id，版本关联 version_id。当前只完成转换函数，还没有把这些 ID 在 AgentLoop 生成模型请求前注入工具消息。

## 验证结果

针对性知识测试：69 passed，包含加载器、领域对象、切分、内存摄取、检索、评测、Embedding、多 Evidence 和已有 Evidence 测试。

PostgreSQL 测试：1 passed，实际验证文档、版本、ChunkSet、Chunk 写入、读取和同批次重复保存。测试有一个未注册 pytest mark 警告，不影响结果，后续应在 pytest 配置中注册 `postgres`。

迁移：数据库从 0005 升级到 0006，当前版本为 0006 head；四张 knowledge 表存在。

## 尚未完成

1. active/draft/retired 的发布与原子切换。
2. 正式仓储幂等冲突策略和失败回滚专项测试。
3. 正式关键词评测集、无答案集、错误版本集和延迟数据。
4. 真实 Embedding Provider、模型版本、维度检查、超时和费用记录。
5. PostgreSQL pgvector 扩展、向量列、索引、过滤和相似度查询。
6. RRF、Rerank、查询构建与查询改写。
7. `search_knowledge` ToolSpec 和 AgentLoop 多片段 ToolResult 协议。
8. 在模型看到结果前绑定 Evidence ID，并保存模型实际看到的正文快照。
9. 报告引用的语义支持判断、引用准确率和无依据断言评测。
10. 知识导入、检索、发布、片段详情的前端 HTTP API。
11. 权限、租户隔离、资料适用的软件版本和多语言元数据过滤。

## 与 C++ 日志证据引擎的边界

本次代码处理技术文档，不识别运行日志事件。未来 C++ 引擎负责日志格式识别、多行异常合并、事件标准化、时间关联和高吞吐读取；知识加载器只提供排障资料摄取。两者可以复用经过验证的受控文件读取能力，但不合并业务模型。

## 给 RAG 学习区的交接问题

下一阶段应重点解释：数据库中的 Document/Version/ChunkSet/Chunk 如何对应 RAG 的数据准备；为什么关键词检索只能做基线；真实 Embedding 的模型版本和维度为什么必须记录；一次检索如何在 Agent 看到结果前生成多条 Evidence；以及为什么“引用 ID 存在”不等于“原文支持结论”。
