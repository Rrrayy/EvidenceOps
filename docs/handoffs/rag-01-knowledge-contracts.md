# RAG 第一批：知识数据契约交接

日期：2026-10-13。

## 本次完成的范围

本次仅定义 Python 领域对象和校验规则，没有读取文档文件、执行切分、调用模型、保存数据库或改变现有诊断接口。

新增代码：`src/evidenceops/domain/knowledge.py`。

新增测试：`tests/test_knowledge.py`。

## 对象职责与关联

`KnowledgeDocument` 表示逻辑文档身份，包含 document_id、标题与来源。document_id 由后续摄取入口明确提供，不根据文件路径自动生成，因此来源搬迁不必改变文档身份。

`DocumentVersion` 保存 document_id、原文和来源快照。content_hash 对原文 UTF-8 字节计算 SHA-256；version_id 对逻辑文档 ID 与内容哈希的结构化 JSON 计算哈希。原文不自动 strip 或修改换行，所以换行变化也会产生新版本。

`SplitterConfig` 描述切分算法版本、字符窗口大小和重叠大小。默认 800 字符、100 字符重叠仅是后续基线参数，尚未实现算法，也没有证据证明这些参数最佳。拒绝 bool、浮点窗口和 overlap>=size。

`ChunkSet` 将 version_id 与完整切分配置绑定。同一原文采用不同算法版本、窗口或重叠，产生不同 chunk_set_id。

`KnowledgeChunk` 保存集合、顺序、原文范围、正文、标题路径和派生哈希。chunk_id 包含集合 ID、顺序、位置、内容哈希及标题路径。chunk_index 从 0 开始；位置是 Python 字符索引的左闭右开范围，不是字节或 Token。

关联：逻辑 Document → 内容 DocumentVersion → 切分 ChunkSet → 多个 Chunk。当前只是对象关联契约，不是已存在的数据库表或外键。

## 构造与信任边界

`KnowledgeChunk.from_version(...)` 是后续摄取应使用的构造入口：检查集合属于原文版本、范围没有越界，然后直接从原文切片生成正文。

直接调用 KnowledgeChunk 构造器只能验证片段自身结构和长度；没有完整原文时，不能证明正文确实出自原文。仓储重建或外部输入仍需在具有原文的边界校验关联，不应绕过工厂方法。

所有对象使用 frozen dataclass 与 slots。普通属性赋值被拒绝，限制动态新增属性；这不是数据库不可变约束或防恶意篡改机制。派生字段在 __post_init__ 中使用 object.__setattr__ 初始化，调用方不能通过构造参数伪造哈希或 ID。

身份材料使用 JSON 元组序列化保留字段边界，避免拼接歧义。稳定 ID 支持将来的幂等写入，但本次没有实现数据库唯一约束、去重导入或发布事务。

## 已验证

执行：项目虚拟环境中设置 PYTHONPATH=src，然后运行 `python -m pytest tests/test_knowledge.py tests/test_evidence.py -q`。

结果：24 passed，其中 22 个知识契约测试用例和 2 个已有 Evidence 测试。

覆盖：稳定身份、原文修改、不同文档相同内容、来源搬迁、切分配置变化、Unicode 定位、非法参数、空正文、来源缺失、越界、版本不匹配、片段超长、长度不匹配、无效标题和普通属性赋值限制。

本次仅运行上述针对性测试，没有重跑全量测试或数据库集成测试。

## 讲解师建议讲解顺序

1. 为什么文档身份、内容版本与切分集合必须区分。
2. dataclass、frozen、slots、field(init=False)、__post_init__ 与 C++ 数据结构/只读接口的对照。
3. UTF-8 字节、Python 字符位置、模型 Token 的区别。
4. SHA-256 与稳定身份；哈希不能还原原文，也不能证明原文正确。
5. 为什么工厂方法需要完整版本对象，以及单个对象校验的能力边界。
6. 测试如何验证正常路径与失败路径，而不是只验证能创建对象。

可安排一个主动修改练习：使用同一 DocumentVersion 创建两套不同 overlap 的 ChunkSet，验证 version_id 不变、chunk_set_id 改变，并解释原因。无需接模型或数据库。

## 下一批与未完成能力

下一批：受控目录的 Markdown/TXT 加载器，明确大小上限、UTF-8/BOM、非法编码和空文档处理，然后再实现切分。

尚未完成：摄取去重、版本发布/撤销、软件适用范围过滤、检索、Embedding、pgvector、多片段 Evidence、正文证据快照、Agent 上下文与 RAG 评测。来源搬迁后如何保存元数据修订，应在仓储阶段明确；相同内容不会自动产生新的内容版本。

DocumentVersion 不等于软件版本。后续适用条件、发布状态和索引模型配置分别建模，不将它们混入当前内容版本 ID。
