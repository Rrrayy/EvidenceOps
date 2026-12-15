# RAG 第五批：知识库 PostgreSQL 持久化

日期：2026-10-13。

## 设计状态

本批新增知识文档、版本、切分集合和片段的 SQLAlchemy 模型，以及 Alembic 0006 迁移。文档版本和 ChunkSet 使用稳定 ID；片段通过 ChunkSet 关联，不覆盖历史原文。Evidence 增加 knowledge 来源及正文快照字段的模型预留。

迁移尚未自动执行；运行前需确认 PostgreSQL 环境并执行 `alembic upgrade head`。本批不假装已配置 pgvector。

## 表关系

`knowledge_documents` 保存逻辑文档身份；`knowledge_versions` 保存不可变原文；`knowledge_chunk_sets` 保存切分算法和参数；`knowledge_chunks` 保存片段、字符范围、标题路径和哈希。

关系：Document 1:N Version 1:N ChunkSet 1:N Chunk。版本和片段集合不能被新导入覆盖。数据库唯一约束保护同一集合内的 chunk_index。

## 事务要求

后续仓储必须在一个事务内完成文档、版本、ChunkSet 和所有 Chunk 的写入；任一片段失败则全部回滚。`active` 发布应在整批写入后原子切换，不能先发布空版本。

本次只完成 schema，不完成仓储，避免在事务边界尚未讨论清楚时把导入逻辑写死。

## 前端影响

暂无新 API。前端不得显示“已入库”或发布状态；迁移是内部数据库变化。

## 验收缺口

需要数据库运行时测试：重复导入唯一约束、失败回滚、旧版本保留、发布事务。若 PostgreSQL 镜像没有 vector 扩展，向量阶段需切换镜像或明确外部向量库。
