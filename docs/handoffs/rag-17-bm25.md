# RAG 17：BM25 对照与混合检索

## 目标

当前简单关键词分支只按词项出现次数计分，长片段和常见字容易占优。本文实现固定参数 BM25，保留旧关键词与 cosine，比较 BM25 单路和 BM25-RRF，不实现查询路由、Rerank、查询改写或关键词索引服务。

## 计算机基础与公式

BM25 是倒排检索的经典相关性评分：词项命中贡献由词频、逆文档频率和文档长度归一化共同决定。当前实现对每个候选片段统计长度 `|D|`，全集平均长度 `avgdl`，查询词在多少片段出现的 `df`，参数固定 `k1=1.2,b=0.75`：

`IDF=log(1+(N-df+0.5)/(df+0.5))`

`score += IDF * tf*(k1+1)/(tf+k1*(1-b+b*|D|/avgdl))`

当前 tokenizer 是 `word-or-han-char-v1`：ASCII 单词/标识符和单个中文字符，标题与正文一起计数。旧关键词虽然用同一查询正则，却通过 str.count 做子串匹配；BM25 对文档也分词，按词项匹配。因此 rpc 不匹配 rpc_timeout，不能把收益全部归因于评分公式。没有词干化、停用词、同义词或查询改写。

文档词频必须保留重复，否则 tf 永远为 1；查询词则去重，避免重复异常名改变权重。k1 控制饱和程度，b=0 关闭长度归一化。当前是小语料扫描，不是倒排索引服务；df 的统计范围是受控过滤后的候选集合，不是固定全库统计，分数不能跨集合直接比较。

## 文件职责与流程

- `application/bm25_knowledge.py`：分词、BM25 统计和稳定排序；不读取数据库、不判断权限、不调用 Embedding。
- `application/vector_knowledge.py`：仍负责发布集合、编码兼容、候选预算和 cosine；根据方法选择单路 BM25 或 BM25-RRF。
- `application/hybrid_knowledge.py`：RRF 新增 `keyword_name=bm25`，融合审计中保存 BM25 分支名和分数；旧 keyword 融合保持兼容。
- `infrastructure/knowledge_tools.py`：允许环境变量模式 `cosine`、`keyword`、`bm25`、`hybrid`、`hybrid_bm25`，默认仍为 cosine。
- `application/knowledge_comparison.py`：一次共享 cosine 候选，同时输出五种模式；BM25 不重复编码查询。无资料题不计入正例平均，也不把返回空当成生成拒答。
- `samples/knowledge/fragment_acceptance_cases.json`：8 道首次运行前冻结的留出题；开发者另编，不是外部盲测，标注待架构师复核，不能用来反复调参。
- `tests/test_bm25_corpus.py`：在原37片段上复现本地词法质量对照，不用假向量冒充真实效果。

## 运行状态与边界

BM25 单路不调用 Embedding 查询，但当前仍复用发布向量集合仓储、读取已存向量并校验编码配置；启动仍要求配置与 Key，不是独立无凭据全文检索服务。BM25 与向量使用同一最终 Top-K、候选数量和片段标注。RRF 仍按名次 `1/(60+rank)` 融合，分数不能与 cosine 或 BM25 原始分数互换。没有资料和检索服务故障分别保留不同语义，供应商错误不会降级成空结果。

融合审计额外含 branches.bm25、bm25_candidates 与可选 bm25_config；词法没有候选时不伪造分支和配置。现有候选/内存预算、过滤、超时检查与外层取消行为不变。本地同步评分没有逐词抢占取消，外层运行时会丢弃取消后的迟到结果，不能宣称强制终止线程。

首轮只证明实现正确和可对照，不预先承诺 BM25 一定提升。短中文查询会被拆成单字，可能出现常见字噪声；这是下一项独立分词实验，不在本批修复。候选超过当前预算直接失败，不能静默截断。

## 测试与验收

确定性回归覆盖：IDF、长度归一化、参数边界、空命中、稳定排序、单路不依赖 Embedding、BM25-RRF 元数据、旧策略兼容、模型可见 Evidence 和历史归档。执行：

```powershell
$env:PYTHONPATH=(Join-Path $PWD.Path 'src')
.\.venv\Scripts\python.exe -X utf8 -m pytest tests/test_hybrid_knowledge.py tests/test_knowledge_agent.py -q
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.application.knowledge_comparison --cases samples/knowledge/fragment_cases.json --top-k 3 --candidate-k 10
```

在参数冻结后运行独立题集：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.application.knowledge_comparison --cases samples/knowledge/fragment_acceptance_cases.json --top-k 3 --candidate-k 10
```

结果需要逐类比较必需段命中、Recall、MRR、无资料行为和本地计算耗时；不能只看一个总通过率。timings 区分 shared_load_encode_cosine_seconds 与 keyword/BM25/RRF 本地算法耗时，BM25 本地时长包括分词统计。共享请求对照不是各配置独立端到端或 P95 性能实验。没有真实聊天模型语义审核，就不能声称报告质量提升。

## Python/C++语法与职责拆解

tuple(dict.fromkeys(tokens)) 保留首次出现顺序并去重查询词，类似 C++ 用集合去重、另用顺序容器保留次序。enumerate 同时取序号与对象。dataclasses.replace 创建新结果对象，类似复制值对象再修改字段，不覆盖 cosine 对照。tuple 不递归冻结内部 dict，审计元数据不应在归档后修改。

BM25KnowledgeRetriever.search 先检查参数和重复身份，再统计标题加正文的词项、长度和 df，最后按公式累加正分匹配；没有命中返回空，错误配置抛异常。bm25_ranking 保留原来源与编码身份，仅更新方法、分数、名次和参数。复合排序键 (-score,chunk_id) 保证同分稳定；空 frozenset 与 None 的过滤语义不同，不能合并。

VectorKnowledgeService 先取受控发布候选再分支：keyword/bm25 直接词法评分；cosine 编码查询一次；两种 hybrid 在同一批候选上取每路前10，再融合取前3。数据库 Session 在模型网络请求前释放，类似 C++ RAII。应用层算法不读环境变量，基础设施组装层只决定策略开关。

后续链路仍是 KnowledgeMatch → 工具返回正文和逐片段 ID → 模型报告引用 → 正文快照和元数据持久化 → SSE 终止结果及历史回查。模型后续协议失败、超时、伪造引用，已收集证据仍保存、报告为空。资料是排障方法，不是本次故障观测，BM25 分数不是根因置信度。

## 2026-10-18 实测结果与限制

本地加载原7份手册并按原切分生成37片段，开发题17道（15正例、2负例），留出题8道（7正例、1负例）。参数冻结后未根据留出结果调参。

| 题集/方法 | Precision@3 | Recall@3 | MRR | 必需段 |
| --- | ---: | ---: | ---: | ---: |
| 开发/旧词频 | 44.44% | 74.44% | 0.6889 | 15/15 |
| 开发/BM25 | 42.22% | 71.11% | 0.7111 | 14/15 |
| 留出/旧词频 | 23.81% | 50.00% | 0.3333 | 3/7 |
| 留出/BM25 | 38.10% | 78.57% | 0.8571 | 6/7 |

BM25 开发漏 pool-timeout 必需段，留出漏 accept-rust-backtrace。旧词频留出漏 RPC、池生命周期、Java 扩堆风险和 Rust 栈。三个无资料题在两种词法下都返回3条，说明常见字噪声仍存在，不能仅凭返回结果强行回答。

首轮整批本地算法耗时：开发旧词频约7.90ms、BM25约20.13ms；留出约1.36ms、11.81ms。单次观测含分词统计，不含数据库/模型，不是延迟SLA。Precision不足K仍除以K，Recall以相关依据数作分母，MRR取第一条相关名次倒数；负例不混入正例平均。本文结果只是词法对照，不使用模拟向量代替真实向量效果。

最初执行时Docker/PostgreSQL不可用；这一历史阻塞已在本日后续验收中解除，详见下节。没有重编码、切换发布指针或覆盖上批真实结果。上批 cosine/旧混合的数字不能当成本批 BM25 的质量证明。

可重复运行本地观测和Python回归：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest tests/test_bm25_corpus.py -q -s
.\.venv\Scripts\python.exe -X utf8 -m pytest tests -q --tb=short
```

公式专项覆盖数值oracle、稀有词IDF、长度归一化、词频饱和、重复查询、空词项、NaN/无穷/bool参数、稳定同分及词项边界；链路覆盖BM25和BM25-RRF的模型可见ID、成功/协议错误/超时/伪造引用保存、SSE与历史元数据一致。SQLite验证不代替PostgreSQL专项。根目录直接 pytest 另会收集已有C++ CLI脚本并缺少可执行路径参数，Python验收明确使用 tests 目录，未修改C++文件。

数据库恢复前执行 `pytest tests -q --tb=short`：517 passed、16 skipped，34.03秒；跳过项主要依赖PostgreSQL。此前强制启用数据库测试时曾出现15项数据库连接超时，不能用随后跳过这些测试来宣称数据库验收通过。恢复后的结果见下节，勿将本段历史数字当作最终结论。

讲解文档与前端交接文档当前受仓库既有忽略规则影响，不在普通git status中出现；文件已在本机保存，未改忽略规则、未暂存、未提交或推送。

## PostgreSQL恢复后的真实五路验收

2026-10-18，数据库当前版本与Alembic head均为0009，本批没有迁移。只读取manifest指定的7份原手册、37条已发布片段；全部ready，配置指纹与当前查询编码器相同。未重建语料、未重新编码文档、未切换发布指针。其他测试文档不进入实验范围。

使用qianwen-platform部署的qwen3.7-text-embedding-flash、1024维，修订信息仍是unknown；配置身份一致不能排除供应商静默升级。25个查询分别编码，每个查询在五种方法间共用同一查询向量；没有调用聊天模型。Top-K=3，每路候选上限10，RRF常数60，分词与k1/b不变。

| 题集/方法 | Precision@3 | Recall@3 | MRR | 必需段 |
| --- | ---: | ---: | ---: | ---: |
| 开发/cosine | 42.22% | 72.22% | 0.7889 | 13/15 |
| 开发/旧关键词 | 44.44% | 74.44% | 0.6889 | 15/15 |
| 开发/BM25 | 42.22% | 71.11% | 0.7111 | 14/15 |
| 开发/旧关键词RRF | 44.44% | 74.44% | 0.8000 | 14/15 |
| 开发/BM25-RRF | 44.44% | 74.44% | 0.7667 | 14/15 |
| 留出/cosine | 42.86% | 85.71% | 0.9048 | 7/7 |
| 留出/旧关键词 | 23.81% | 50.00% | 0.3333 | 3/7 |
| 留出/BM25 | 38.10% | 78.57% | 0.8571 | 6/7 |
| 留出/旧关键词RRF | 42.86% | 85.71% | 0.6905 | 6/7 |
| 留出/BM25-RRF | 38.10% | 78.57% | 0.8571 | 6/7 |

每行的必需段分母是有相关标注的正例数量，负例不混入Precision、Recall、MRR平均。留出题由开发者另编，在首次实验前冻结，但不是独立第三方盲测；当前不能据小样本声称泛化优势。

### 哪些问题改善，哪些问题未解决

1. python-real-regression：解释器核对段在cosine中第4，未进入最终3条；BM25第1、BM25-RRF第2，必需段得以进入，符合最初优化目标。
2. python-pandas短查询：BM25第3含解释器段，但融合后被排出最终3条。RRF只看名次，丢弃原始分数间距；适用范围、其他片段得到两路共同支持，仍可压过必需依据。不能把“Python问题已解决”作为总括结论。
3. rpc-timeout：cosine与BM25-RRF Recall均为1，旧关键词RRF为0.5；BM25避免了旧融合在这题上的退步。留出RPC因果题BM25单路和BM25-RRF均为1，旧关键词单路为0。
4. rust-index：cosine Recall=1，BM25-RRF=0.5，仍退步；accept-rust-backtrace的cosine Recall=0.5且含必需段第3，BM25与BM25-RRF Recall=0且漏必需段。这不是版本缺失：同一集合的cosine已经找到它，损失发生在词法排名和融合选择。
5. pool-timeout：BM25单路Recall=0，混合由向量补回到0.5；留出连接池生命周期题BM25和混合Recall=1，但旧关键词为0。补回一个失败不代表全局最优。
6. 三道无适用资料题在五种模式下均返回3条。无阈值向量Top-K与宽松中文字匹配都会产生候选，不能把非空检索解释为可回答，更不能伪造故障事实。生成是否拒答需单独验收。

决策：保留cosine为默认，五路作为显式实验选项。不根据留出题调整权重、分词、候选数或标签；本轮没有足够证据支持部署查询路由，更不引入模型路由、Rerank或查询改写。下一项质量实验需要先提出可检验假设，再准备未参与调参的独立验收数据。

### 结果文件与复现

完整记录保存在samples/knowledge/fragment_bm25_comparison_result.json、samples/knowledge/fragment_bm25_acceptance_result.json，原fragment_comparison_result.json未覆盖。每条保留查询、相关/必需标注、最终命中、必需段名次（缺失为null）、分路分数、来源与集合身份；顶层有37片段快照、案例/清单哈希和UTC实验时间。summary另外记录负例返回非空的数量，不把它命名为生成幻觉率。

新增可选--output输出完整JSON，拒绝覆盖已有文件；先完成整份案例的结构校验再发网络请求，坏案例不会在前面案例已经收费后才被发现。比较执行失败会释放数据库连接池且不创建输出。结果文件是离线实验，不是Run；不能拿它生成GET /runs请求。

复现需要先按已有安全方式配置POSTGRES_PASSWORD和Embedding参数、Key；不要把密码、Key或完整连接URL写进文档、终端日志或结果JSON。以下路径应每次更换，已有文件会被拒绝覆盖：

```powershell
$env:PYTHONPATH=(Join-Path $PWD.Path 'src')
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.application.knowledge_comparison --cases samples/knowledge/fragment_cases.json --top-k 3 --candidate-k 10 --output samples/knowledge/bm25_dev_next.json
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.application.knowledge_comparison --cases samples/knowledge/fragment_acceptance_cases.json --top-k 3 --candidate-k 10 --output samples/knowledge/bm25_acceptance_next.json
$env:EVIDENCEOPS_TEST_POSTGRES='1'
.\.venv\Scripts\python.exe -X utf8 -m pytest tests -q -rs --tb=short
```

开发17题共享加载/编码/cosine累计8.821秒，BM25本地累计25.7ms；留出8题分别3.593秒、13.8ms。这些来自首轮真实对照，BM25词频缓存优化前；不是优化后性能对照，不是独立配置端到端延迟，也不是P95。没有供应商计费凭证，不报告金额或Token成本。

### 本轮计算优化与语言桥梁

原先每个查询词都对正文tokens做一次count，重复扫描；现在先为每个片段建立Counter，再按查询词查计数，同时每个词的IDF只算一次。近似工作量由N个片段、每段L个词、Q个查询词的O(NLQ)变成O(NL+NQ)，代价是额外词频映射内存；对37片段可接受，不能据此承诺大规模检索能力。

Counter类似C++的unordered_map<string,size_t>频率表；缺失键读取为0。这里不是改变分词、公式或权重，而是复用相同统计结果。数值oracle与原37片段词法结果回归保持一致。替代做法是缓存整库倒排索引，但需要集合失效、发布切换和内存生命周期管理，本批不引入这类额外状态。

新增CLI测试验证输出审计、旧文件保护、失败释放和输入案例快照哈希。完整报告不是算法正确性的替代：公式由单元测试验证，数据库行为由PostgreSQL测试验证，质量由固定题集观察，生成支持性还需人工复核。

最终回归：显式启用PostgreSQL后执行上述tests命令，534 passed、1 skipped，39.84秒。唯一跳过为SQLite参数下的真实行锁测试，对应PostgreSQL参数已通过，不是数据库连接失败或绕过专项。包含发布冲突、失败构建保留旧集合、多ChunkSet、实例锁、恢复事务、事件持久化、知识SSE与历史等既有回归。另有2条既有警告：Starlette/httpx弃用提示、postgres自定义标记未注册；本批未调整依赖或无关测试配置。git diff --check通过，只有既有换行转换提醒。

未完成的专项明确保留：真实聊天模型在各检索配置下的同提示生成对照及人工引用支持性审核、前端浏览器端到端、独立延迟/成本实验。不能把检索指标、确定性Mock报告测试或本次数据库通过解释为这些专项已经验收。交接文档受既有忽略规则影响已保存本机但不自动进入Git；未执行暂存、提交或推送。

## 设计取舍与面试验收

替代方案一是直接默认切BM25，可减少单路网络调用，但中文单字和匹配边界会漏召回，本次开发题已退步，所以不采用。替代方案二是同时引入搜索服务、中文词典、重排器，适合更大语料，却引入多变量和部署成本，本批不做。线性扫描适合37片段，不承诺百万片段性能；扩容再依据实测考虑倒排服务。

面试官：“你为什么加BM25，不直接提高向量Top-K？”回答骨架：Python漏关键段 → 错误标识需要精确匹配 → 固定参数同题对照 → 观察必要依据及分类退步 → 不以平均提升决定全局启用。

追问一：“两种分数尺度不同怎么办？”解释RRF按名次、常数与稳定同分规则，再指出它丢失分数间距，也会放大错误排名。追问二：“无资料也返回三条怎么办？”区分弱词项匹配、无阈值Top-K与生成拒答，引用ID合法不证明正文支持。追问三：“何时做路由？”需要某类别稳定受益或低成本等质证据，不能用一道题或“有错误码”决定单路策略。

交给讲解区的主动练习：先解释公式测试分母，再仅在测试对象中把b改为0，预测长片段分数变化；不要修改冻结验收题和生产默认值。能解释与看懂实现不等于独立实现或调试掌握。

【核心设计】固定参数并保留旧基线，用可审计的BM25/RRF实验验证互补，不预设质量提升。
【关键考点】BM25 的 IDF 和长度归一化解决什么问题，为什么仍受分词和候选召回上限限制。
【下一步建议】先复核本日真实五路结果及Python/Rust失败片段，再安排真实报告的引用支持性审核；目前保留cosine默认，不加入路由。
