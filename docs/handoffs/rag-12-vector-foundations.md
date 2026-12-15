# RAG 第十二批：向量构建、发布与精确检索

## 交付边界与业务问题

目标是把指定切分集合编码、保存，并通过一个文档级默认指针进行检索。此时不接 Agent，不生成 Run Evidence，不支持跨文档检索，不使用 pgvector 或 HNSW。Hash 和测试编码器不能代表语义质量。samples/knowledge/rpc_timeout.txt 是自编练习资料，不是权威供应商手册。真实供应商与真实手册的质量验收尚未完成。

## 1. 计算机基础

数据库事务只保护数据库内的一组修改；它不能撤销已经发送的 HTTP 请求。因此构建期间先关闭读取 Session，再请求编码服务，最后用短事务保存完整向量。构建失败只改变构建集合状态，不改变发布指针。默认指针像一个路标，旧路标仍指向可用集合，只有显式 publish 才切换。

数据库行锁串行化同文档发布。锁逻辑文档行而不是可空的指针行，让第一次发布也有可锁对象。expected_active 是乐观版本检查：两个发布者都以空指针为前提时，仅第一个成功，第二个看到指针已变便失败。

## 2. Python 与框架语法

冻结 dataclass 保存配置快照，asdict 转为可持久化字典；JSON 排序序列化再做 SHA256，生成配置指纹。它类似 C++ const 配置对象，但 Python 的冻结不是任意深层对象安全保证，本配置只保存基本类型。

with factory.begin() 类似 RAII 事务守卫：正常退出提交，异常退出回滚并关闭 Session。HTTP 客户端也用 with 释放资源。monotonic 是不会随墙钟校时倒退的计时基准，不能当作数据库业务时间。

## 3. 文件职责与执行顺序

- domain/knowledge_vectors.py：保存供应商、部署端点、模型、revision、维度、查询/文档模式与前缀、预处理、截断、归一化及字符上限；逐批校验数量、维度、有限值与零向量。采用最大绝对值缩放后 L2 归一化，避免极大有限数平方溢出。
- infrastructure/providers/embedding_provider.py：独立 OpenAI 兼容 embeddings HTTP Adapter，要求 HTTPS 完整端点，禁止 URL 凭据、重定向和自动重试。响应按 index 恢复原请求顺序，拒绝重复/越界索引。只支持 default 编码模式，专有 input_type 需要另一个 Adapter。API key 不进入配置、指纹或数据库。
- infrastructure/database/models.py 与 alembic/versions/0007_knowledge_vectors.py：增加编码集合、JSON 向量和默认发布指针三张表。不是 pgvector，不提供近似索引。
- infrastructure/database/vector_repository.py：pending → building → ready/failed；complete 校验整套 ChunkSet 完整覆盖并原子保存。ready 不允许继续构建。失败重建创建新 UUID 集合，保留失败记录，不覆盖旧集合。
- application/vector_knowledge.py：读取指定集合 → 关闭 Session → 分批编码并验证 → 完整入库 ready。publish 独立执行。查询读取发布集合与配置 → 校验编码器指纹 → 先过滤候选 → 关闭 Session → 编码查询 → cosine → 阈值 → Top-K，同分按 chunk_id 排序。
- application/knowledge_vector_cli.py：内部 ingest/build/publish/search 验收命令，没有 HTTP API。

查询编码器需与集合配置指纹一致，同模型名或同维度都不足够。revision=unknown 如实表示供应商未提供可靠修订；指纹不能发现供应商同端点同模型的静默漂移。

## 4. 正常与失败验收

2026-10-14 实测：全量 431 passed、8 skipped，两个既有警告分别为 TestClient 弃用提示与未注册 postgres 标记；向量专项 10 passed、1 skipped，其中 SQLite 行锁测试按设计跳过，PostgreSQL 并发首次发布实际执行通过。真实仓储多 ChunkSet 测试通过。CLI 已将自编练习资料导入真实库，共 4 个片段。

迁移执行到 0008。0007 创建三张向量基础表；alembic check 随后发现历史数据库缺少 Evidence 快照列，且 JSON/JSONB 类型不一致，0008 用补偿迁移补齐并转换，保留已有数据。再次 alembic check 返回 No new upgrade operations detected。没有执行数据库降级或清空数据。

tests/test_vector_knowledge.py 在 SQLite 与 PostgreSQL 验证构建、发布、返回正文及来源版本、部分批次失败保留旧集合、预算错误、候选上限、空过滤、阈值及配置不兼容。PostgreSQL 专项线程并发验证首次发布只允许一个成功，SQLite 不用于证明行锁。MockTransport 验证 HTTP 乱序索引恢复与重复索引拒绝。全量结果以工作区汇报为准。

None 表示无额外过滤，空 frozenset 表示无候选；无阈值可能返回无关 Top-K，不代表自动无答案识别。候选数与浮点值总数有上限，这是小语料基线，不是精确 Python 堆内存字节限制。

## 5. 可复现的 CLI 操作

在 F:/evidenceops 设置 PYTHONPATH=F:/evidenceops/src 和 POSTGRES_PASSWORD，执行 alembic upgrade head。命令均使用 ./.venv/Scripts/python.exe -X utf8 -m evidenceops.application.knowledge_vector_cli。

1. ingest samples/knowledge rpc_timeout.txt rpc-manual --title RPC排障练习，记下 chunk_set_id。
2. 在当前进程设置 EMBEDDING_PROVIDER、EMBEDDING_ENDPOINT（完整 HTTPS embeddings 端点）、EMBEDDING_MODEL、EMBEDDING_DIMENSIONS、EMBEDDING_API_KEY；修订可用时设置 EMBEDDING_REVISION，否则记录 unknown。需要前缀时设置 EMBEDDING_DOCUMENT_PREFIX 与 EMBEDDING_QUERY_PREFIX。不要把密钥写入命令记录或提交。
3. build rpc-manual <chunk_set_id> --budget 60，记下 embedding_set_id 和配置指纹。
4. 核对构建和样本结果后显式 publish rpc-manual <embedding_set_id>。首次发布不传 expected-active；替换时必须传 --expected-active <旧集合ID>。
5. search rpc-manual RPC超时 --top-k 3，核对正文、集合、版本、位置、分数。threshold 应使用标注样本校准，不直接猜一个通用阈值。

内部 Provider 仅面向运维配置端点，本批未复用面向用户的受控出站/凭据管理，不可直接暴露给用户配置路由。真实调用需要用户提供专用 Embedding 配置，不自动拿聊天模型配置调用。字符上限不是供应商 Token 上限，供应商限制仍可能导致请求拒绝。

请求 timeout 是 httpx 阶段超时，不是强制墙钟取消；整体预算在批次前后检查，超预算结果不会成为 ready。若供应商持续慢速返回，不能保证立即打断网络请求；严格取消/硬截止尚需可取消异步 Adapter。进程崩溃留下 building/pending 的集合不会被发布；构建恢复与清理未实现，失败重建创建新集合。

## 6. 取舍与面试

JSON 向量加应用层精确 cosine 便于小语料验证，但加载和比较成本随候选量增长。pgvector 可把距离计算与索引移入数据库，但仍需要迁移、维度转换与检索质量验证，不是简单换列。默认一个指针比多检索配置平台更容易验收，规模扩大才考虑多配置。

面试问题：你为什么不把模型请求放在数据库事务里？如果两个实例同时首次发布怎么办？追问：编码成功但入库失败如何处理？供应商同维度模型静默升级怎么办？回答框架：短事务释放资源 → 不可变集合 → 逐批协议校验 → ready与发布分离 → 锁文档加expected_active → 保存配置但承认漂移检测边界。

【核心设计】构建与发布分离，完整集合与配置配对后才切换默认指针。
【关键考点】事务资源生命周期、首次发布并发与向量编码空间兼容。
【下一步建议】先完成真实Embedding/真实资料小样本验收，再接search_knowledge与多片段引用闭环，不扩张基础设施平台。
