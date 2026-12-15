# RAG 第四批：文档摄取编排

日期：2026-10-13。

## 本次完成

新增 `src/evidenceops/application/document_ingestion.py` 和 `tests/test_document_ingestion.py`。

`DocumentIngestionService` 将已有 `LocalDocumentLoader`、`DocumentVersion`、`ChunkSet` 与 `KnowledgeSplitter` 编排成一次内存摄取。它返回 `IngestionResult`：逻辑文档、内容版本、切分集合、片段和是否新结果。

本批仍不写数据库、不发布 active 版本、不生成 Evidence、不调用 Embedding、不接 Agent/API。内存字典仅用于验证稳定身份和失败语义，不能当作生产持久化。

## 执行顺序

1. 校验 KnowledgeDocument、相对路径和 SplitterConfig。
2. 通过 loader 以 `purpose="knowledge"` 加载文件。
3. 使用加载后的规范来源和正文构造 DocumentVersion。
4. 使用内容版本与配置构造 ChunkSet。
5. 以 `(version_id, chunk_set_id)` 查当前进程缓存。
6. 命中则返回 `is_new_version=False`，不重复切分。
7. 未命中才调用 KnowledgeSplitter，成功后一次性放入缓存并返回 `is_new_version=True`。

只在切分成功后缓存结果；loader、版本构造或切分抛错时，缓存不出现半成品。数据库阶段需要把这个“成功后写入”的原则提升为事务：文档版本、ChunkSet、Chunks 全部成功才发布，失败则回滚。

## 身份与幂等语义

原文不变、切分配置不变时，version_id 和 chunk_set_id 不变，同一进程重复导入返回同一对象内容。修改原文会产生新 version_id；仅修改 chunk_size/overlap/算法版本会复用 version_id、产生新 chunk_set_id。

`is_new_version` 更准确地表示“本进程此前是否缓存过这组版本和切分集合”，不是数据库意义的发布状态，也不是文档是否第一次出现。后续 API 不应直接把它显示成“已发布”。

source_ref 由 loader 返回并用于版本对象；KnowledgeDocument.source_ref 当前是业务元数据，摄取不会用它覆盖实际来源，也不会根据路径自动创建 document_id。实际系统应由导入调用方明确 document_id。

## 为什么先做编排再接数据库

如果把加载、切分、SQL、版本发布一次写进同一函数，失败时难以区分是文件问题、切分问题还是事务问题。现在应用服务只协调纯对象，下一批可针对真实对象设计仓储接口和事务边界，再选择 PostgreSQL 表结构。

替代方案是让 Loader 直接写数据库；这样连接器会同时承担文件、版本和存储职责，测试需要数据库，未来 C++ 日志入口也容易被错误抽象。当前拆分保留了后续复用空间。

## 已验证

执行 `python -m pytest tests/test_document_ingestion.py tests/test_knowledge_splitter.py tests/test_local_document.py tests/test_knowledge.py tests/test_evidence.py -q`，结果 `61 passed`。

覆盖：组合流程、同配置重复摄取、内容改动、切分配置改动、错误输入、非法编码失败和失败不写缓存。未运行 PostgreSQL、API 或真实模型测试。

## 讲解师交接重点

讲解顺序：应用层编排职责 → dataclass 聚合结果 → `(version_id,chunk_set_id)` 复合幂等键 → 成功后缓存 → 内存幂等与数据库幂等的区别 → 事务发布前置条件。

面试问题：“为什么不能只用 document_id 做幂等键？”回答：同一逻辑文档有多个不可变内容版本和多套切分集合；只用 document_id 会覆盖历史或误复用旧 Chunk。追问“进程重启后怎么办？”回答：当前内存缓存丢失，正式方案由数据库唯一约束和事务恢复。

主动练习：解释同一正文改变 `chunk_overlap` 时三个 ID 哪些改变；再说明如果切分失败为什么不能把空 ChunkSet 写入数据库。

## 下一步

下一批建立 PostgreSQL 的 `knowledge_documents`、`knowledge_versions`、`knowledge_chunk_sets`、`knowledge_chunks` 表及仓储/事务，先完成重复导入、失败回滚和不可变版本查询，再做关键词检索。
