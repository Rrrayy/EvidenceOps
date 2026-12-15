# RAG 16：片段级评测与可选混合检索

## 目标与实际结论

真实运行 run-347c43bb-6b5b-40c9-9226-7bdc3993bfee 找到了 Python 手册，却漏掉解释器核对段。本批保留 cosine 基线，增加关键词词频与向量的 RRF 融合，不改原文、不重编码、不发布新集合、不改前端源码或运行服务。

真实查询从数据库 execution_records 原样读取。17 道开发题含 15 正例和 2 无资料题，现有 7 文档/37 片段，真实 qwen3.7-text-embedding-flash 查询编码，最终 K=3、每路候选=10、RRF 常数=60。

| 正例平均指标 | cosine | hybrid |
| --- | ---: | ---: |
| Precision@3 | 42.22% | 44.44% |
| Recall@3 | 72.22% | 74.44% |
| MRR | 0.7889 | 0.8000 |
| 必需段命中 | 13/15 | 14/15 |

原 Python 查询的解释器段向量排第 4、关键词第 1、融合后第 2；该题相关段从 2/3 到 3/3。反例也保留：rpc-timeout 和 rust-index 相关召回均从 1 降为 0.5；python-pandas 两种方法仍漏必需段。python-environment、rust-unwrap 从 0.5 提高到 1。因此默认继续 cosine，不以平均提升掩盖退步。

## 第一层：计算机基础

检索器输出的是有序列表，哈希表按 chunk_id 去重累计贡献，最终按分数倒序、稳定 ID 打破同分。公式是各路 1/(60+rank) 相加。类比两位评委交名次而非混加不同单位的读数；它仍不保证语义正确。关键词与向量共享本次读取的候选及一次查询向量，网络期间关闭 Session。跨文档发布仍非整库原子；这里的快照指本次读取到的候选组合，不承诺跨文档同一时间点。

## 第二层：Python 与 C++ 桥梁

enumerate(matches,1) 给出当前分支的名次；dict 相当于关联容器，set 检测重复。dataclasses.replace 创建新结果对象，类似复制 C++ 值对象后修改字段，不篡改 cosine 基线。tuple 不递归冻结内部 dict，归档前后不得修改元数据。with 管理 Session，类似 RAII，异常退出仍释放资源。None 过滤代表不限，空 frozenset 代表没有候选，不能混用。

## 第三层：流程与代码职责

1. application/vector_knowledge.py 读取发布候选，检查编码兼容、过滤、内存与总时间预算，编码一次查询，计算完整 cosine。默认返回 Top-K；hybrid 把向量前 candidate_k 与同候选关键词排名交给融合。拒绝 hybrid 使用 cosine threshold。
2. application/hybrid_knowledge.py 的 keyword_ranking 复用已有词频算法：英文词、中文单字、含标题，不是 BM25，没有 IDF 或文档长度归一化。fuse_rankings 检查同路重复、跨路身份冲突，用当前列表顺序累计倒数名次贡献，去重排序并附分路排名、原分数和常数。零关键词命中保留向量分支，两路空就返回空。
3. application/knowledge_retrieval.py 的 KnowledgeMatch 添加可选 retrieval_details；关键词同分改为稳定 chunk_id。application/knowledge_evidence.py 将可选融合信息写入原 source_metadata。Evidence ID、正文快照及模型看到 ID 的时机不变。
4. infrastructure/knowledge_tools.py 从服务端环境选择模式；默认 cosine，候选默认 10、工具装配允许 5–50，最终工具 top_k 仍最多 5。没有新增工具参数或 SSE 事件。
5. application/knowledge_comparison.py 同题只编码一次，完整 cosine 与融合共享结果。限定最多 50 个语料片段，超出拒绝而非截断。校验重复案例、重复标注、标注子集及失效片段，题间候选集合变化则终止。
6. samples/knowledge/fragment_cases.json 是人工开发标注：required 是关键段，relevant 是可接受支持段，待架构师审核，不是独立测试集。fragment_comparison_result.json 保存完整实测、集合身份和哈希，不含密钥或向量。

## 第四层：项目连接与异常路径

基础设施装配工具→应用检索→多片段 Evidence→模型→报告→保存→历史接口。没有改变现有 API。新增测试覆盖 RRF 计算、同分稳定性、空分支、重复与冲突拒绝、过滤、预算上限、非法阈值、失效标注。扩展 Agent 测试覆盖融合信息在模型可见正文、成功/失败归档及历史响应中的一致性；迁移建库测试也验证融合知识证据可保存。最终全量含 PostgreSQL：494 passed、1 skipped、2 warnings。警告为既有 Starlette/httpx 弃用与 postgres marker 未注册；本批无新迁移。

## 第五层：取舍、口径与边界

直接加词频和 cosine 原分数会混合不同尺度；RRF 避开尺度问题但丢失分差。立即加 Rerank 会增加延迟、供应商故障面并混淆实验变量；当前先定位失败。单纯增大 Top-K 会增加上下文与噪声，可另做单变量实验。词频算法偏向长段、标题和常见单字；两路共同偏差可能被强化，RRF 无法补回两路候选都没有的片段。

Precision 分母固定为 K，不足 K 也不改；Recall 分母为人工相关段总数；MRR 为正例首个相关排名倒数的平均。required_hit 只检查必需段，不等于相关段全召回。负例不计正例平均，两种方法仍可能返回无关 Top-K，不能据此证明生成拒答。共享耗时不是独立算法 P95；没有费用数据。本批没有同聊天模型同提示的真实生成语义审核，不宣称报告质量提高。

## 第六层：面试与主动练习

面试官：你为什么用 RRF 而非直接加分？如果版本切换或候选不同怎么办？为什么平均提高却不默认启用？回答框架：精确词与语义互补→分数尺度不同按排名融合→同候选和配置配对→片段级固定标注→分析关键漏检与退步→审计和回退。追问还包括分支候选数量、同分处理、无资料识别和引用语义验证。

讲解后主动练习：解释 required_hit 为真但 Recall 降低为何不矛盾；独立添加一条未见措辞及人工标注，不改算法，预测后验证。当前代码已验证不等于使用者已独立掌握；下一步先审核标注，再做报告与实际引用正文逐条人工对照。

## 复现与回退

在 F:\evidenceops，配置数据库和独立 Embedding 环境变量后运行：

```powershell
$env:PYTHONPATH=(Join-Path $PWD.Path 'src')
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.application.knowledge_comparison --top-k 3 --candidate-k 10
```

仅输出 JSON，不自动写结果、不修改发布。服务可选变量为 EVIDENCEOPS_KNOWLEDGE_RETRIEVAL=hybrid、EVIDENCEOPS_KNOWLEDGE_CANDIDATE_K=10；恢复 cosine 并按原方式重启即可回退。本批未修改运行服务环境。

【核心设计】共享候选和查询编码，按排名融合并归档来源，以片段级对照决定是否推广。
【关键考点】排名融合不保证语义正确，总指标收益不能掩盖关键依据丢失。
【下一步建议】复核标注并抽样验证生成引用，再选择一项变量优化，不叠加基础设施。
