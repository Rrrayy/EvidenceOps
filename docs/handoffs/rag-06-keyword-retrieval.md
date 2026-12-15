# RAG 第六批：关键词检索基线

`KeywordKnowledgeRetriever` 对已有 Chunk 做确定性词项匹配，按命中比例和 chunk_index 排序，返回 `KnowledgeMatch(chunk,score,rank,retrieval_method)`。零命中是成功空结果，不是异常。

这是对照基线，不是语义检索。中文当前按单字和 ASCII 词项粗粒度拆分，不能宣称支持同义表达。它的价值是给后续 Embedding、混合检索提供可复现比较。

没有数据库接口，输入是内存 Chunk 元组；没有修改 AgentLoop。
