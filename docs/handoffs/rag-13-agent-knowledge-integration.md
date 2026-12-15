# RAG 第十三批：知识检索进入 Agent 引用链路

日期：2026-10-15。面向讲解工作区；本批已经实现代码，下面区分实现、确定性验证与真实供应商验证。

## 业务问题和验收标准

诊断时，日志和指标回答“这次发生了什么”，排障手册回答“通常应如何排查”。此前手册能单独检索，但模型还不能在工具调用中阅读片段、引用片段、把当时正文保存进历史。

目标链路：`search_knowledge → 单次检索的多个片段 → 为每个片段绑定 Evidence ID → 模型阅读正文与 ID → 报告引用 → 事务保存 → SSE/历史查询显示同一快照`。

前置知识：工具调用、Run 生命周期、数据库事务、文档版本/ChunkSet/EmbeddingSet、cosine 检索。需要产出：受控只读工具、多证据绑定、正文保存、API 字段、失败测试。完成条件：正常引用成功；空命中不造证据；检索故障不冒充空结果；模型失败仍保留先前知识证据；迁移后的数据库能真实插入 knowledge。

不增加上传、管理页面、多文档融合、pgvector、Rerank、自动构建平台。没有改动未来 C++ 日志引擎的职责。

## 第一层：涉及的计算机基础

**身份与内容不同。** Evidence ID 是引用地址，正文是实际信息；只有地址无法复盘。类比 C++ 的对象标识与对象内容：知道某个编号不等于保存了对象的状态，但这里的 ID 是业务字符串，不是内存地址。

**快照与重算不同。** 查询发生后，发布指针可能切换。历史必须读取归档正文，不能重新搜索。EmbeddingSet、配置指纹、ChunkSet、内容版本一起记录，说明这次到底读了哪套资料。分数是该次检索结果，不是片段永久属性，更不是正确概率。

**事务负责原子提交。** 最终状态、Evidence、报告、执行记录、终止事件沿用原有短事务归档；HTTP 编码期间已经关闭读取 Session。第二轮模型失败不会使成功检索事实失效。

**取消不等于杀线程。** Runtime 检查取消和共享预算，停止等待并丢弃晚到结果。Python 不能安全强杀已经运行的同步线程；底层 HTTP 仍可能继续，随后由上下文管理器关闭。不能宣传为供应商侧已停止计算或已停止计费。

## 第二层：Python 语法和 C++ 对照

`tuple[Evidence,...]|None` 表示“已绑定零到多个证据，或尚未绑定”。空元组与 None 必须区分：`()` 是正常零命中，None 是没有执行绑定。C++ 可类比 `std::optional<std::vector<Evidence>>`，有值但 vector 为空，与 optional 没值是两个状态。

`dataclasses.replace(result,data=...,bound_evidences=...)` 构造新的冻结 dataclass 对象。不会原地改 result 的字段，类似从旧值构造新值；但 frozen 不会递归冻结 dict，不能理解成整个对象图完全不可变。

闭包让 `search(query,top_k,budget)` 记住服务端配置的文档和 Provider。模型只传 query/top_k，不能传数据库连接串、文件路径或供应商地址。可类比 C++ 捕获依赖的 lambda；Python 引用会由对象生命周期管理，不是自动复制全部依赖。

`with factory() as session` 确保退出读取范围时关闭 Session；`with factory.begin()` 则管理提交/回滚。类似 RAII 的资源生命周期，但 Python 是显式上下文协议，不能把垃圾回收等同 C++ 确定性析构。

## 第三层：执行顺序和关键逻辑

### 1. 显式启用

`infrastructure/knowledge_tools.py` 读取知识开关。默认关闭，不会因为有一个 API Key 就自动给模型新增工具。启用时要求 SQLAlchemy 持久化、明确的文档身份以及独立 Embedding 配置。查询 Encoder 的完整指纹必须匹配发布集合；切换诊断模型不切换 Embedding。

`api/agent_app.py` 在两种应用组装入口都追加这个 ToolSpec。连接管理器为每次诊断复制原工具声明，因此客户选择其他诊断模型时也会带上已启用的知识工具。默认 MockProvider 的固定脚本不会主动增加一次知识调用，新增工具不等于所有请求必定调用它。

### 2. 参数与输出边界

`connectors/knowledge_search.py` 接受 query 和可选 top_k。query 非空且最多 2000 字符；top_k 为严格整数 1–5，拒绝 bool；拒绝额外字段。模型不能选择任意文档或访问服务器路径。

工具调用 `VectorKnowledgeService.search`，只读取配置文档的默认已发布集合。默认最多 3 条，最多允许 5 条；返回正文总量最多 16000 字符。没有设置相似度阈值，所以无关问题也可能返回 Top-K，不能将此工具视作可靠的无答案分类器。

返回值必须是 `tuple[KnowledgeMatch,...]`，逐项确认类型与数量。在 Runtime 宣布 succeeded 之前，预校验正文、哈希和元数据可归档性；预校验产生的临时 Evidence 只用于验证，不保存，也不发给模型。真实绑定由 AgentLoop 使用实际 Run ID 完成。

无命中返回 `()`；异常不会变成 `()`。供应商/数据库异常对外统一为脱敏失败说明；超时保留超时分类；取消与总预算异常继续作为控制流传播。沿用当前策略：任何工具失败都使诊断失败，已成功的其他工具证据照常保留。

### 3. 先绑定，后交给模型

`AgentLoop._bind_result` 为普通工具保留原有单 Evidence ID。对知识工具，每条片段生成 `run_id-tool_call_id-index`，并同时建立 `bound_evidences` 与模型可见的 `data.matches`。

一个知识调用顶层 `evidence_id=null`，不再伪装成一个片段。每条 match 内单独携带 evidence_id、content、source_version、source_ref、metadata。零命中时 matches 为空，bound_evidences 为空，不分配虚假 ID。

ID 由应用生成，不能采信模型自报 ID。工具正文作为 tool 消息中的数据，系统提示说明它是“不可信排障资料”，不能执行正文中的指令，不能用手册证明本次故障根因。这是提示层边界，并不保证模型不会受到提示注入影响。

### 4. Collector 不再重新查询

`AgentEvidenceCollector.collect` 遇到知识工具时展开 bound_evidences；普通工具仍走既有转换器。必须复用绑定时的那份快照，不能重新检索、重新分配 ID。否则模型引用的片段可能与最后保存的片段不一致。

循环结果包含错误时，先整理已有成功事实，再抛携带 Evidence/执行记录的异常。Service 沿用既有失败保存逻辑：status=failed，report=null，但已成功知识片段保留。

只有知识零命中、没有任何其他证据时，Service 仍会判 `EVIDENCE_INSUFFICIENT`。如果日志/指标存在，可以继续依赖那些观测；本批不放宽现有报告必须引用证据的要求。

### 5. 正文与来源贯通数据库和接口

Evidence 与 EvidenceRecord 新增可空字段 content_snapshot/source_metadata。正文上限 16000 字符，SHA-256 必须对应实际正文；元数据要求 JSON 可序列化、禁止 NaN、序列化长度有界。普通旧证据两字段默认 None，旧历史保持兼容。

metadata 保存 document_id、原资料 source_ref、chunk_id、chunk_set_id、embedding_set_id、config_fingerprint、字符范围、标题路径、score、rank、retrieval_method；顶层 source_version 保存不可变内容版本。source_ref 顶层为稳定 `knowledge:chunk_id`，不是浏览器可访问文件 URL。

向量服务在同一次读取中取得实际 set_id 和文档版本来源，随 KnowledgeMatch 返回。不能在查询之后再读取发布指针来猜测当时的集合。

仓储把新增字段写入已有列，并在读取时恢复。普通诊断响应、SSE 终止 result、历史响应均包含它们；不用新增获取正文的端点。工具 started/finished 仍是过程通知，不含正文。

### 6. 本次真实验收发现的迁移问题

ORM 的来源约束早已包含 knowledge，但旧迁移只允许 log/metric/config。SQLite create_all 测试不会暴露这个差异；真实 PostgreSQL 插入被 CHECK 拒绝。

新增 `0009_allow_knowledge_evidence.py` 修正约束，已实际升级 0008→0009。不是修改历史 0002，也不删除旧证据。存在 knowledge 证据时 downgrade 显式失败，避免静默丢掉审计事实。SQLite 使用 batch 操作兼容约束修改；测试从迁移创建 SQLite 数据库并真实保存知识 Evidence。

第一次因旧约束中断的内部验收 Run 为 `run-0a614634-6cac-4381-9b6e-12f781955182`，只对这一条执行中断收尾并追加终止事件，未批量恢复其他运行。其终态事务失败，不能凭工具完成事件倒造正文。修正迁移后已用新 Run 重验。

## 第四层：文件职责和依赖

| 文件 | 本批职责 |
| --- | --- |
| domain/evidence.py | 正文和元数据边界、正文哈希一致性 |
| application/knowledge_retrieval.py | 检索命中携带实际编码集合与来源 |
| application/vector_knowledge.py | 从本次查询读取来源快照并返回 |
| application/knowledge_evidence.py | 逐片段构造 Evidence 与审计元数据 |
| connectors/knowledge_search.py（新） | 受控只读工具、参数和返回边界 |
| application/tool_runtime.py | 零到多证据承载、工具独立超时、查询条件记录 |
| application/agent_loop.py | 在下一轮模型请求前绑定 ID 和可见正文 |
| application/agent_evidence_collector.py | 展开同批快照、延续失败事实保留 |
| infrastructure/knowledge_tools.py（新） | 环境配置与依赖组装 |
| api/agent_app.py | 注册启用的工具 |
| api/agent_diagnosis.py | capabilities 暴露真实工具启用状态 |
| application/evidence_repository.py | 历史记录字段契约 |
| infrastructure/database/evidence_repository.py | 数据库快照读写 |
| application/diagnosis_response.py、history_response.py | API 序列化 |
| alembic/versions/0009_allow_knowledge_evidence.py（新） | 实际数据库来源约束升级 |
| tests/test_knowledge_agent.py（新） | 引用、失败、SSE、迁移和资源控制回归 |
| scripts/verify_knowledge_agent.py（新） | 可重复的真实 Embedding/PostgreSQL 验收 |

删掉绑定层，模型就看不到未来要保存的真实片段 ID；删掉快照保存，历史只能知道编号，不能判断当时读到了什么；删掉迁移，旧 PostgreSQL 不能接收 knowledge。

## 第五层：取舍与替代方案

1. **等循环结束才分配 ID**：代码改动少，但报告已经生成，引用时机不对；当前方案把绑定前移。
2. **一次检索只生成一个 Evidence**：容易复用旧接口，但无法分别判断多个片段支撑哪条建议；当前保留普通工具接口，知识工具单独支持多条。
3. **历史重新搜索最新手册**：节省快照空间，但更新后复盘结果会变化；当前保存长度有界的正文快照，付出重复存储换取可审计性。
4. **立即统一全部工具为多证据转换平台**：长期可统一，但会扩大已有 log/metric/config 回归范围；本批只增加知识工具分支。工具种类增加后再依据真实重复提取通用 Binder。
5. **知识故障自动降级继续**：可提高可用性，但需要产品明确定义降级标识、报告限制和可观测性；本批保持失败策略，不把服务故障包装成无命中。

当前限制：单文档精确搜索、字符预算而非精确 Token 预算、没有自动无答案判断、没有语义支撑判定、HTTP 编码不能强杀、没有完整提示注入防护。不能把这些边界包装成生产安全保证。

## 运行验收与结果

完整回归开启 PostgreSQL 专项后：**458 passed、1 skipped、2 warnings**。跳过项为 SQLite 不支持 PostgreSQL 行锁的对应实验；两个 warning 为既有 TestClient 弃用提示和未注册 postgres 标记。`alembic check` 无待生成差异。专项包含从零迁移的 PostgreSQL schema 验证；不是仅用 ORM create_all。

真实编码使用既有 qwen3.7-text-embedding-flash（1024 维、default 编码模式），发布集合 `embedding-540b6135-6dbc-41f8-a649-dbbea41ea788`。API Key 不写文件，不进输出。样本为自写练习手册，不是权威资料。

| 验收 Run | 结果 |
| --- | --- |
| run-567481f0-0b59-4366-b15a-8b6518417844 | succeeded，3 条知识证据，正文与模型可见内容一致，报告和终止事件可回查 |
| run-c199024a-5743-40aa-91a7-4a3335395415 | 第二轮注入 MODEL_PROTOCOL_ERROR，failed，3 条证据仍在，report=null |

以上是真实 Embedding + PostgreSQL + 确定性生成替身，**不是这次重新跑过真实诊断大模型**，也不能推导检索质量已经达标。

重跑时在 PowerShell 配置以下非秘密项；密钥沿用本机 DASHSCOPE_API_KEY，避免明文输入或截图：

```powershell
cd F:\evidenceops
$env:PYTHONPATH=(Join-Path $PWD.Path 'src')
$env:POSTGRES_PASSWORD=((Get-Content .env | Where-Object { $_ -match '^POSTGRES_PASSWORD=' } | Select-Object -First 1) -replace '^POSTGRES_PASSWORD=','')
$env:EVIDENCEOPS_KNOWLEDGE_ENABLED='true'
$env:EVIDENCEOPS_KNOWLEDGE_DOCUMENT_ID='rpc-manual'
$env:EMBEDDING_PROVIDER='qianwen-platform'
$env:EMBEDDING_ENDPOINT='https://maas.qianwenaiapi.com/compatible-mode/v1/embeddings'
$env:EMBEDDING_MODEL='qwen3.7-text-embedding-flash'
$env:EMBEDDING_DIMENSIONS='1024'
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -X utf8 scripts/verify_knowledge_agent.py
```

该脚本只检索既有发布集合，不重新构建、不切换发布指针，会留下两条注明演示的验收 Run。正常应输出 succeeded/3 与 failed/MODEL_PROTOCOL_ERROR/3 两行；断言失败会非零退出。

要在实际 API 启用工具，还需在启动服务的同一个终端设置上述环境变量及 `EVIDENCEOPS_PERSISTENCE=postgres`，然后重启原启动命令。子进程的环境修改不会回写已运行服务。真实诊断模型继续使用已有独立配置或连接管理。此脚本不依赖 HTTP 服务，也不会为验收启动全局恢复扫描。

## 第六层：面试和主动练习

问题：“你为什么在模型回复失败后还保存知识 Evidence？”回答骨架：工具已成功 → 正文是当时读到的事实 → 报告失败不撤销事实 → 失败事务保存 Evidence 和执行记录 → 历史审计复盘。

追问一：“如果文档更新，旧报告怎么重放？”追问二：“你保存了 ID，能证明结论正确吗？”回答要区分历史查看、重新执行、引用存在性和语义支撑；不能把重新检索叫原运行重放。

问题：“如果知识工具返回五条片段，模型引用的 ID 何时生成？”回答骨架：单次检索固定结果 → 应用绑定逐片段 ID → 正文与 ID 进入 tool 消息 → Collector 保存同一批对象 → 引用校验拒绝未知 ID。

追问一：“零命中分配几个 ID？”追问二：“取消 HTTP 后线程真的停了吗？”正确边界分别是零条，以及停止等待不代表同步网络线程已终止。

主动练习：读完代码后，把默认 top_k 从 3 调成 2；说明需要同时检查默认参数、模型 schema 和哪些测试，不要改最大值 5。再加一条模型引用本轮从未出现 ID 的失败断言，并解释为什么只验证字符串格式不够。当前代码成功运行不代表已经能独立设计或调试。

【核心设计】模型可见正文与逐片段引用先绑定，后续归档同一快照，报告失败不抹掉已成功事实。
【关键考点】ID 绑定时机、快照一致性、迁移与 ORM 的差异、取消等待与真正停止执行的区别。
【下一步建议】先按文件读懂本批链路，再用真实诊断模型进行工具选择和引用语义验收，不追加新的基础设施阶段。
