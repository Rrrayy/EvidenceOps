# RAG 第十一批：仓储选择契约与 Cosine 修正

## 本批目标

修复向量检索前的两个正确性问题：同一份不可变原文需要能拥有多个切分集合；相似度函数必须真正计算 cosine，而不是把点积误称余弦。

本批不新增 EmbeddingSet、向量表、发布指针、真实 Provider、pgvector 或 Agent 工具。

## 仓储行为

SqlAlchemyKnowledgeRepository.save_ingestion() 先校验 Document、DocumentVersion、ChunkSet 与 chunks 的归属。原文版本不存在时保存原文版本；版本已存在但新 ChunkSet 不存在时，继续保存这套 ChunkSet 和它的片段。已存在的 ChunkSet 作为幂等重复写入处理，不重复插入片段。

旧实现曾经在发现 version_id 已存在时提前返回。原文不变、仅切分参数变化时，新的 chunk_set_id 因此永远不会进入数据库。

load_chunks(document_id,chunk_set_id) 必须指定集合身份。哈希 ID 只能表示身份，字符串排序不能推断创建时间、最新版本或发布状态。当前没有默认发布指针，仓储因此不再猜测要加载哪套集合。

## Cosine 行为

cosine 定义为 dot(a,b)/(||a||*||b||)。实现现在分别计算两个向量的范数，再除以范数乘积，因此未归一化输入仍可正确比较。维度不一致、空向量、零向量、NaN 和无穷值都拒绝处理。

HashEmbeddingProvider 产出的向量已归一化，所以旧测试只用它验证时，点积恰好等于 cosine；这掩盖了真实 Provider 可能返回未归一化向量的问题。新增测试用 (3,4) 与 (6,8) 验证方向相同但长度不同的向量相似度仍为 1。

## 测试

- tests/test_knowledge_embedding.py 覆盖已归一化与未归一化输入、正交方向、零向量和非有限数字。
- tests/test_knowledge_repository.py 使用 SQLite 验证一份原文下的两套 ChunkSet 能分别保存和读回，且空集合 ID 不被接受。
- tests/test_knowledge_repository_postgres.py 保留真实 PostgreSQL 验收；需要 POSTGRES_PASSWORD 才会执行。

## 仍未完成

此时还没有持久化向量、编码配置配对、EmbeddingSet 构建状态或发布指针。因此不能称为向量检索已完成。本批只清理仓储正确性并建立余弦计算基础；下一批再确定配置快照和向量持久化契约。
