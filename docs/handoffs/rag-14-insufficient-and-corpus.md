# RAG 第十四批：证据不足结果与可检索的练习知识库

日期：2026-10-15。面向r哥及RAG讲解工作区。本批承接第十三批的多片段引用链路，不建设新的发布平台或日志解析器。

## 业务问题、产出与验收标准

知识检索始终取Top-K时，React错误也可能命中RPC手册。如果模型只能返回带引用的根因报告，它容易硬凑引用；如果返回没有引用的说明，旧协议又将其拒绝为MODEL_PROTOCOL_ERROR。真正需要的是可区分的“没有足够依据”，而非放宽所有报告的证据要求。

另一问题是资料范围只有RPC。增加Python、Java等文件却仍只查询rpc-manual，并不能使资料参与诊断。本批把资料维护、真实编码、默认发布和少量文档统一检索一起打通。

最小产出：独立的证据不足JSON、保留成功观测的失败归档、历史说明、7份37片段知识资料、16个固定检索题、多文档全局cosine排序、CLI及回归测试。正常验收是资料检索后形成有效引用；失败验收是资料不适用时保留快照、report为空、原因和待补信息可回查。既有超时、取消及错误引用约束不放松。

## 第一层：计算机基础

### 业务结果与协议错误不同

协议错误是数据形状不符合约定，例如missing_information不是数组。证据不足是合法数据明确表达“不能形成诊断”。这类似HTTP成功收到一个业务失败结果：传输完成不等于业务目标完成。当前Run状态沿用failed，错误码EVIDENCE_INSUFFICIENT；没有增加新数据库状态。

### 异常既能控制流程，也能携带已完成事实

抛异常不等于撤销此前工具成功。模型已经看过的片段必须保存下来。AgentCollectionError携带错误码、说明、执行记录、Evidence及扩展details；Service负责统一归档，避免每个分支自己提交数据库。

### 排名不是二分类

cosine排序回答“候选之间谁更相似”，没有阈值时不回答“是否存在适用资料”。类比从一组不合适的应聘者中仍能排出第一名：排名最高不代表满足岗位要求。这个类比只解释相对排名，实际分数由向量余弦计算。这里未增加自动无答案分类器。

### 事务与幂等

一个发布指针的更新要么提交、要么回滚。七份文档依次发布，不是七份共同的单个事务；第六份失败时，前五份可能已经发布。重复导入相同版本、切分和编码配置时复用现有已发布集合，不重复付编码成本。供应商网络调用不占数据库Session。

## 第二层：Python语法与C++迁移

`@dataclass(frozen=True,slots=True)`用于InsufficientEvidence。dataclass生成构造等方法，frozen阻止普通字段重赋值，slots约束实例属性；它类似固定字段的C++值对象，但不保证内部可变成员深度不可变。因此缺失信息归一为tuple，而非保存调用者的list。

`tuple[str,...]`表达任意长度字符串元组，是类型提示，不是运行时校验。`from_mapping`检查数组类型、长度和字符串，补足不可信模型输入的运行时边界。C++类比是JSON反序列化后检查字段，不是仅靠结构体声明保证外部输入合法。

`{**error.details,"code":...,"message":...}`复制扩展字段，再覆盖权威错误码和说明，避免details覆盖终止原因。C++可以类比复制map后写入确定键；Python字典不是静态DTO，因此前端必须把missing_information视为可选扩展。

`with factory() as session`负责会话作用域；`with factory.begin()`还负责提交或异常回滚，类似C++ RAII事务对象。将HTTP请求放在with外，意味着模型/编码等待不长期占用数据库资源。

`None`与空集合不同：None表示不加片段过滤，空frozenset表示没有候选。类似C++ optional<set<string>>：无过滤条件与一个空过滤集合不能混同，否则会从“查不到”意外扩成“查全部”。

## 第三层：按文件和执行顺序讲解

### 1. diagnosis_draft.py：冻结独立结果契约

InsufficientEvidence只接受outcome、reason、missing_information三个键。outcome必须逐字为insufficient_evidence；reason为1到2000字符的非空文本；missing_information为1到8项数组，每项1到500字符。输入规范化为去首尾空白的字符串和元组。

严格限制字段，是防止模型把未经支持的根因塞入拒答结果。正常DiagnosisDraft仍要求根因和每条建议具有非空Evidence ID列表；没有将“无证据也成功”变成通用规则。

### 2. agent_loop.py：先让模型知道两种输出形状

系统消息明确两种互斥JSON：正常报告不带outcome；证据不足只带三个专用键。补充数组长度和字符上限，是为了让提示和后端校验对齐。提示不能保证供应商每次遵守，所以解析器仍负责拒绝错误结构，不自动改字段或修补JSON。

模型工具调用和多片段绑定沿用前一批：检索返回片段→每片段绑定Evidence ID→正文及ID进入下一轮工具消息→最终报告引用同一批身份。资料只是参考，不能证明本次根因。

### 3. agent_evidence_collector.py：先保留事实，再判定结果

collect先整理成功工具结果。search_knowledge直接收集已绑定Evidence；普通工具沿用转换器。随后_convert_result判定显式outcome并验证结构。合法不足结果转换成EVIDENCE_INSUFFICIENT异常，格式错误仍为MODEL_PROTOCOL_ERROR。

不足异常在解析try之外抛出，避免被except误包装成协议错误。外层统一给异常附上已经收集的Evidence和执行记录，所以没有适用资料不等于没有检索记录。零命中才是零条知识Evidence；命中不适用正文仍可留作审计。

### 4. agent_collection_result.py、diagnosis_service.py：把说明带到终态

异常增加details，Service读取其中missing_information，合并code/message，再沿既有stop路径将Run置为failed并保存Evidence、记录和终止事件。report仍为空。没有新建“拒答报告”，也没有跳过正常报告的引用验证。

### 5. diagnosis_history.py、history_response.py：历史为什么还能读到原因

终止事件已经保存完整result.error_detail，本批复用它：在同一读取事务中查询Run最后一个事件，如果它是终止事件，读取其error_detail作为历史说明。新增可空响应字段，不重复增加数据库列。旧记录没有说明时返回null，不能从当前知识库重新推测过去的失败原因。

这种设计依赖终止事件保留。未来若支持事件清理，需要在清理前迁移必要的终态摘要；本批没有事件过期删除机制。

### 6. vector_knowledge.py：少量文档如何统一检索

search保留单文档兼容入口，search_many接受1到16个不同文档ID。逐个解析已发布ready集合，校验完整编码指纹兼容，读取片段、向量、来源。多文档配置缺一个发布集合即报错，不能悄悄只搜索半个知识库。单文档未发布保留旧空结果语义。

候选数和向量元素数上限在文档之间共享，不会因多文档变成每份都可占一整份预算。读取结束关闭Session，只编码一次query，逐候选验证向量、计算完整cosine。排序为分数降序、chunk_id稳定破同分，截取全局Top-K并分配全局rank。不是每份取K后简单拼接，也没有跨模型空间强行比较。

### 7. knowledge_tools.py、knowledge_search.py：配置属于后端

配置EMBEDDING_*创建独立编码器；诊断模型连接不充当Embedding连接。EVIDENCEOPS_KNOWLEDGE_DOCUMENT_IDS为逗号分隔清单，兼容旧单数变量。模型仍只能传query和top_k，不能传服务器文件路径、任意endpoint或未配置的文档身份。

### 8. knowledge_corpus_cli.py：文件如何成为可查资料

prepare先检查清单和全部本地文件，再逐文档执行摄取保存、检查当前发布集合、必要时编码构建。显式--publish才切换新指针；构建失败仍保留该文档旧指针。已发布且原文、切分和配置均未变化则复用。

evaluate逐条执行真实检索。14个正例只统计目标文档是否首位或出现在前3个片段中；2个负例不计入这个分母，不要求无阈值查询返回空。review_criteria留给后续人工生成审核，CLI没有执行聊天模型或自动judge。

### 9. samples/knowledge与tests/test_knowledge_outcomes.py

manifest.json清点7份资料。原RPC为4片段，Python、PostgreSQL、SQLAlchemy各6片段，Java、Go、Rust各5片段，合计37。六份新增Markdown标明适用范围、观测需求、谨慎处置和官方参考。它们不是自动下载的全量官方知识库。

新增测试覆盖合法不足、错误形状、已有快照保留、SSE/历史说明一致、多文档全局排序、过滤和共享内存上限、重复准备及失败保留旧集合。真实PostgreSQL测试使用随机文档ID，避免替身向量覆盖本机真实样例的发布指针。

## 第四层：在项目中的位置

domain维护文档、版本、向量配置和Evidence的业务身份；application负责结果契约、循环编排、查询及摄取；infrastructure负责HTTP编码和SQLAlchemy持久化；connectors提供模型可调用的受控知识工具；API继续沿用诊断、SSE和历史路由。

删掉独立不足结果会回到“硬凑报告或协议失败”的二选一。删掉多文档检索会使新增文件无法同时参与实际诊断。删掉快照留存会使知识更新后无法解释旧报告。没有把这些职责合并为通用文件引擎，未来C++日志证据处理仍有独立职责。

## 第五层：取舍、替代方案和边界

替代方案一：允许所有报告不带引用。它能容纳拒答，但也放过无依据成功结论；独立结果契约保留正常引用门槛。替代方案二：把任何解析失败自动当证据不足。它掩盖供应商协议故障，不能用于审计，本批拒绝这样做。

检索替代一：每份手册查询时各编码一次query，增加请求和开销；这里同空间只编码一次。替代二：立即引入向量库和Rerank，能面向大规模优化，但不能解决拒答协议缺口；37片段用有界精确检索更容易验证。资料量增长或空间不兼容时，要重新设计分路和融合，不能无限扩大此实现。

发布替代一：把所有文档准备和供应商请求放进一个长数据库事务，会长期占连接；当前短事务逐文档发布，代价是整库不原子。替代二：一次性整库发布版本，可满足严格一致版本，但需要新聚合和回滚机制，当前小语料没有该需求。

本批没有新增pgvector、BM25、RRF、Rerank、查询改写、知识管理界面、自动执行修复、语义支持自动证明或多语言日志解析器。提示中要求不执行资料指令，不等于完成提示注入防护验收。

## 操作方法：构建、检索与服务启用

在F:\evidenceops的PowerShell中使用现有虚拟环境。先按原有步骤启动PostgreSQL并恢复POSTGRES_PASSWORD、PYTHONPATH和本机Key；不打印任何Key。下面命令只设置非敏感编码配置：

```powershell
$env:EMBEDDING_PROVIDER='qianwen-platform'
$env:EMBEDDING_ENDPOINT='https://maas.qianwenaiapi.com/compatible-mode/v1/embeddings'
$env:EMBEDDING_MODEL='qwen3.7-text-embedding-flash'
$env:EMBEDDING_DIMENSIONS='1024'
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.application.knowledge_corpus_cli prepare samples/knowledge/manifest.json --publish
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.application.knowledge_corpus_cli evaluate samples/knowledge/manifest.json
```

prepare输出每份文档的chunk_count、embedding_set_id、published和reused；重复不变时应全部reused=true。evaluate只输出检索身份和命中统计，不输出凭据或完整向量。运行真实供应商会产生实际API请求。

要让正在开发的API使用整批资料，在启动服务的同一终端补充：

```powershell
$env:EVIDENCEOPS_PERSISTENCE='postgres'
$env:EVIDENCEOPS_KNOWLEDGE_ENABLED='true'
$env:EVIDENCEOPS_KNOWLEDGE_DOCUMENT_IDS='rpc-manual,python-import-manual,postgres-connection-manual,sqlalchemy-pool-manual,java-heap-manual,go-race-manual,rust-panic-manual'
```

然后用原启动方式重启API。父进程环境改变不会更新已运行子进程。本批直接验证构建服务和API装配，没有修改用户保存的默认模型、凭据、启动脚本或.env。

## 验收记录

- 真实Embedding模型qwen3.7-text-embedding-flash，1024维；新增6份编码并发布，原RPC复用原集合。
- 再执行prepare，7份全部reused=true，没有新建编码集合。
- 真实检索：14个正例的文档级Top1=14/14，Top3=14/14。2个负例均有候选，未计作成功拒答或生成质量分数。这是同批自编小语料基线，不能外推成真实事故准确率。
- PostgreSQL开启后的完整回归：472 passed、1 skipped、2 warnings。跳过项为SQLite上不适用的真实行锁用例；警告为既有TestClient兼容提示及未注册postgres标记。
- alembic check：No new upgrade operations detected。本批不足结果及多文档检索不增加迁移；前一批0009为knowledge来源CHECK修正。
- 真实聊天模型qwen3.8-flash：RPC与Python两例成功，均检索3条知识，逐一核对模型可见正文/元数据、数据库、HTTP历史与持久化终止结果。RPC没有确认inventory-service为已证实根因；Python建议核对解释器与依赖环境，明确缺少现场观测。
- 超范围React前两次分别因outcome不符、missing_information结构不符被拦为MODEL_PROTOCOL_ERROR；3条知识快照均保留。随后明确提示的两种格式及字段上限，保留严格校验，没有自动修复响应。调整后真实模型返回failed/EVIDENCE_INSUFFICIENT、report=null、3条知识快照及6项待补信息，并通过HTTP历史和终止事件一致性断言。单次成功不代表供应商永远遵守协议。

可从本机既有历史接口核对的Run：RPC为run-aa5ff549-0391-4cf3-a0fc-b847484fad78；Python为run-b1a48c66-b658-457e-9f4e-21a87900c223；合法不足为run-5cf23424-67f0-405f-a95e-8124ee19d4a9。它们是验收演示，不能包装成客户事故数据。前两次React失败也保留，没有通过删除失败样例美化统计。

另一次真实聊天模型通过HTTP POST /api/v1/agent/diagnosis/stream验证，Run为run-16276712-4700-4b1c-846c-e6e0d6a45786：run_failed/EVIDENCE_INSUFFICIENT、3条知识快照、report=null、6项待补信息。模型可见内容、实际SSE响应、GET历史及数据库终止事件的相关字段一致。使用TestClient的进程内HTTP链路验证，不是外部反向代理或浏览器断线验收；没有启动全局恢复扫描或修改正在运行的服务配置。

## 第六层：面试、追问和主动修改

面试问题：“你为什么不把检索分数低或模型格式错误都当作无答案？”回答框架：排名相对性→阈值需标注校准→协议错误独立→合法不足结果→保留观察和待补信息。

追问一：“模型引用的ID存在就能证明结论正确吗？”追问二：“失败Run为什么还会有不适用的知识Evidence？”回答需分别区分身份验证与语义支持、检索事实与事故事实。

面试问题：“如果七份手册中第六份构建失败，会不会影响线上？”回答框架：文档级构建和发布→旧指针保留→前五份可能已切换→整库非原子→需要更强一致性时引入整库快照。

追问一：“维度一样是否能混用向量？”追问二：“为什么HTTP请求不能放事务里？”分别回答完整配置空间配对与连接/锁占用，不要只说性能更好。

主动修改练习：阅读后给insufficient结果补一条missing_information包含空白项的测试，再对同一查询把top_k从3改为1，预测并核对输出。解释为什么候选减少不能证明拒答质量提高。文件已生成不代表独立实现已掌握；当前学习状态仍需通过你的解释、修改和故障定位验收。

【核心设计】合法不足与协议错误分开，成功检索快照保留，少量兼容文档共享查询编码并统一排名。
【关键考点】结果类型、引用与事实的差异、发布粒度、编码配对、异常和事务的边界。
【下一步建议】先让讲解区按文件解释本批，再人工审核负例和引用语义，依据失败样例决定是否引入混合检索与重排。
