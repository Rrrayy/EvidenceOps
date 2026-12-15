# RAG 第九批：多片段 Evidence 契约

`matches_to_evidence` 将一次检索得到的每个 `KnowledgeMatch` 转成一条 Evidence，来源为 knowledge，ID 绑定 run_id、tool_call_id 和序号，版本关联 ChunkSet 的 version_id。

这只验证领域转换，尚未接入 AgentLoop 的模型可见工具消息，也未保存正文快照。完整接入必须先创建 Evidence，再把每个 ID 与正文发给模型；最终报告只能引用本次真实返回的 ID。
