# RAG 第三批：段落优先知识切分器

日期：2026-10-13。

## 本次完成

新增 `src/evidenceops/application/knowledge_splitter.py` 与 `tests/test_knowledge_splitter.py`。

切分器接收已有的 `DocumentVersion` 和 `ChunkSet`，按空行识别段落；Markdown 标题只作为 `heading_path` 元数据，正文段落按配置生成 `KnowledgeChunk`。超长段落按字符窗口切分，尽量在空格处回退，并使用 overlap 保留边界上下文；没有空格的长字符串也会强制向前推进。

本批没有读取文件、数据库、Embedding、检索、Agent、Evidence 或 API 改动。

## 执行流程

1. 校验 ChunkSet 属于指定 DocumentVersion。
2. 扫描 CRLF、LF 和 CR 形式的空行，Windows 文档不会因为换行不同而整篇合并。
3. 去掉段落边界两侧的分隔空白，但不修改原文；切片范围仍定位到原始字符串。
4. 单独标题更新标题栈。`#` 到 `######` 表示层级，遇到同级或更高层级标题时弹出旧路径。
5. 普通段落在不超过 chunk_size 时创建一个 Chunk；超过时滑动窗口创建多个 Chunk。
6. 输出后检查片段顺序、原文切片相等、所有正文非空字符覆盖；标题正文由显式标题范围校验，标题上下文通过 heading_path 传给检索阶段。

## 标题为什么不放进每个 Chunk 正文

标题属于原文，保留在 DocumentVersion 中；如果复制到每个片段正文，检索上下文会重复消耗空间，也会让正文哈希与原始范围关系变复杂。本批使用 `heading_path` 保存上下文，未来构造模型上下文时可以明确选择“标题+正文”的展示格式。

因此，不能用“所有原文非空白字符都必须出现于 Chunk.content”验证当前策略；正确验证是：正文字符出现在 Chunk.content，标题字符由标题范围/标题元数据负责。`validate_chunk_coverage` 支持显式传入标题范围，防止调用方把标题遗漏当作正常结果。

## 字符范围、重叠与完整性

offset 是 Python 字符索引的左闭右开区间。中文一个字符可能占多个 UTF-8 字节，所以 offset 不能直接作为文件字节位置；原文仍由 DocumentVersion 负责保存。

overlap 只影响同一长段落相邻窗口。短段落之间不会因为全局 overlap 被拼接。窗口没有可用空格时，算法至少推进一个字符，避免 `next_start` 不变导致死循环。

当前分隔空白不进入正文 Chunk；这不会丢失语义内容，但意味着原文的所有空白不属于检索正文。原文审计仍读取 DocumentVersion.content。未来若需要逐字节导出，应另做原文快照定位，不应把 Chunk 拼接结果当原文。

## 已验证

执行针对性命令：`python -m pytest tests/test_knowledge_splitter.py tests/test_local_document.py tests/test_knowledge.py tests/test_evidence.py -q`，在项目虚拟环境并设置 `PYTHONPATH=src`。

结果：53 passed。覆盖 CRLF 段落、标题层级、字符定位、短段落、超长段落、overlap、无空格长文本、空文档、版本不匹配、缺失正文覆盖和错误顺序。

开发中曾发现 Windows 双换行没有被识别，以及标题被错误纳入正文覆盖；修复后回归通过。这两项是本批真实失败路径，不是理论测试。

## 讲解师建议

讲解顺序：正则分隔符 → 标题栈 → 左闭右开切片 → 窗口和 overlap → 无空格终止条件 → 标题元数据与正文覆盖分离 → 校验器的职责。

面试问题：“为什么不简单按固定字符数切？”回答应包含段落完整性、标题上下文、长段落兜底和重叠成本；追问“怎么证明没有漏文本？”说明原文范围校验、覆盖验证和标题单独校验。

主动练习：把 `chunk_size` 调小，预测片段数量、offset 和 overlap，再检查 `heading_path` 是否仍然正确；不要改变 `DocumentVersion` 的原文。

## 下一步

下一小批是摄取编排：将 Loader、DocumentVersion、Splitter 组合成一个纯应用服务，明确 document_id、重复导入和结果返回。仍先不接 PostgreSQL；数据库迁移前要先把内存对象和失败语义稳定。
