# RAG 第八批：Embedding 接口

`EmbeddingProvider` 只定义文本到向量的接口；`HashEmbeddingProvider` 是确定性测试替身，不表示语义质量，也不应用于生产检索。`cosine_similarity` 现在计算完整余弦相似度，不要求调用方预先归一化；输入维度必须一致，且拒绝零向量、NaN 和无穷值。真实供应商需另外实现模型、版本、维度、超时和费用记录。

当前没有 pgvector，也没有把向量写入数据库。先通过接口验证边界，再接真实模型。向量持久化仍属于下一批。
