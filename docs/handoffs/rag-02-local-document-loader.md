# RAG 第二批：知识文档加载器

日期：2026-10-13。

## 变更与调用关系

新增 `src/evidenceops/connectors/local_document.py` 和 `tests/test_local_document.py`。

后续摄取应用调用 LocalDocumentLoader.load(relative_path,purpose="knowledge") → 返回 DocumentInput → 再由应用层明确 document_id 并构造 DocumentVersion。当前尚未实现摄取编排、切分或数据库。

DocumentInput 包含 source_ref、content、byte_count、raw_hash。source_ref 是相对于允许根目录的规范化来源，不包含机器绝对路径。它尚不是全局来源 URI，未来跨知识库须绑定来源命名空间。

加载器不根据 TXT 内容自动判断日志；purpose 必须显式指定为 knowledge。此参数表达调用方意图，不验证文本是否真是手册，也不是权限系统。

## 执行过程

1. 初始化允许目录和正整数的字节限制，默认 2 MiB。
2. 校验用途与相对路径；解析真实路径，拒绝目录外目标。
3. 校验 Markdown/TXT 和普通文件。
4. 用二进制 with 打开，使用 fstat 检查已打开文件大小。
5. 最多读取 max_bytes+1 字节，发现超过上限时失败。
6. 严格按 utf-8-sig 解码，兼容起始 BOM；保留 CRLF、LF、前后空白。
7. 拒绝空白正文，返回加载结果。关闭文件后才进行解码。

## 原理与取舍

先 stat 不足以限制读取，因为文件在检查后可能增长，所以读取本身必须有上限。这里读取输入最多上限加一字节，解码后字符串也占内存，因此不能将上限理解成进程总内存上限。

二进制读取避免 Windows 文本读取自动统一换行。BOM 从解码正文移除：带/不带 BOM 的同样文本得到相同内容版本，但 raw_hash 不同。raw_hash 针对磁盘原始字节，DocumentVersion.content_hash 针对解码正文重新编码后的 UTF-8 字节。

替代一：直接 read_text，实现短但不提供本批要求的读取大小边界。替代二：自动猜测编码，使用方便但可能误解码；第一版使用明确 UTF-8 契约，错误可复现。未来可在显式编码选项与测试支持下扩展。

with 类似 C++ RAII 的作用：正常返回和异常都会关闭句柄。pathlib 处理路径与真实链接，os.fstat 检查打开的文件，异常转换提供内部稳定失败类型。

## 异常契约

DocumentLoadError.code 为内部分类：INVALID_ROOT、INVALID_PURPOSE、INVALID_PATH、OUTSIDE_ROOT、UNSUPPORTED_FORMAT、NOT_REGULAR_FILE、DOCUMENT_READ_FAILED、DOCUMENT_TOO_LARGE、INVALID_ENCODING、EMPTY_DOCUMENT。

读取失败不会被伪装成空文档。错误没有映射为 API 状态码，也不改变诊断工具失败策略。

## 安全与能力边界

解析后的链接逃逸会被拒绝，但路径校验与打开之间仍存在竞争窗口；第一版假设本地允许目录由可信进程维护。它不是抵御恶意并发路径替换的跨平台沙箱，也不支持不可信网络文件、设备或流式日志。后续上传入口需单独定义保存与访问边界。

文件读取期间被其他进程修改时，本批保证读取大小有界，不保证获得整份文件的原子快照。后续导入可使用受控暂存文件。此时只校验实际读到的字节，不将其冒充发布成功的知识版本。

知识加载和未来 C++ 日志引擎只共享部分基础读取需求，不合并业务模块；等日志引擎真实需求出现后再评估抽取公共能力。

## 验收

执行 `python -m pytest tests/test_local_document.py tests/test_knowledge.py tests/test_evidence.py -q`，使用项目虚拟环境并设置 PYTHONPATH=src。

结果：44 passed（20 个加载器用例、22 个知识契约用例、2 个已有 Evidence 用例），当前环境符号链接测试实际通过。仅运行上述针对性测试，未执行全量回归或数据库测试。

覆盖：Unicode、CRLF、来源、字节哈希、BOM、大小边界、尺寸检查后增长、空白、非法编码、路径穿越、绝对路径、链接逃逸、不支持格式、目录、文件不存在、用途和参数错误。

## 讲解与练习

讲解顺序：业务用途 → 字节/字符/Token → pathlib 与 with → 大小检查竞争 → 哈希范围 → 异常分类 → 当前沙箱边界。

面试问题：“检查文件大小后为何还要有界读取？”追问文件增长与路径替换；回答分别说明大小限制和目录隔离的能力边界，不宣称已经解决所有竞争。

主动练习：把同一正文分别保存为 UTF-8 与 UTF-8 BOM，解释为什么 raw_hash 不同，但 DocumentVersion.version_id 相同。

下一批：基于原文范围实现段落优先切分，保留稳定片段集合与覆盖验证。本批没有新增 API、SSE 事件、迁移或模型调用。
