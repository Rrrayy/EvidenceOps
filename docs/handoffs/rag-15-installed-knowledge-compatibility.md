# RAG 第十五批：安装版的迁移、能力与知识档案恢复

日期：2026-10-15。r哥，本批解决开发后端支持RAG、安装入口却仍拒绝新数据库的接入问题。没有改前端源码，也没有修改用户模型默认值或执行真实库恢复覆盖。

## 目标与验收

链路：安装启动→识别数据库版本→必要时备份并迁移→读写检查→组装实际工具→能力声明→诊断SSE→历史→备份恢复。正常路径要求知识正文、引用、向量和发布指针完整保留；失败路径要求未知版本拒绝、不完整备份拒绝、维护不宣传可用知识能力。

## 一、计算机基础

数据库版本是结构契约，不是字符串大小排序。Alembic迁移链说明允许从哪些旧结构升级到当前结构。程序不知道的未来版本不能靠数字较大就接受，也不能自动降级。

逻辑备份是表记录序列化，不是复制数据库目录。跨SQLite/PostgreSQL恢复需要保留外键顺序、日期语义、JSON内容、显式主键和PostgreSQL序列。向量恢复成功还不够，发布指针必须仍能找到对应ready集合。

快照隔离让多张表来自同一数据库时刻；否则先备份片段再备份指针时，另一个构建可能切换资料，得到不一致档案。PostgreSQL导出采用REPEATABLE READ；SQLite显式开始读取事务。模型连接配置仍来自独立配置库，不声称两个数据库有分布式事务。

## 二、Python及C++对照

`@lru_cache(maxsize=1)`缓存本进程迁移链，避免每次状态请求读取脚本；发布新代码后重启进程加载新链。C++可类比进程内只读静态配置，但不是编译器强制校验。

`set`比较表和字段集合，不靠数量相同判定结构相同。C++可类比unordered_set的集合关系。`{**payload,...}`创建恢复输入副本，原始文件及其校验和仍保持不变；校验必须先于转换，否则校验的就不是用户提供的原件。

`with engine.begin()`对导入提供提交/回滚边界，类似RAII事务；异常时不应留下导入一半的表。`finally`关闭连接和实例锁，避免一次失败阻塞下一实例。

## 三、文件逐块说明

schema_versions.py集中读取Alembic脚本位置和单头链，提供current_schema、database_schema及require_supported。多头数据库与未知版本明确拒绝。archive_shape则逐版本登记备份表和字段：运行表从0001出现、证据从0002、报告执行记录从0003、事件从0004、模型快照从0005、知识正文表从0006、向量发布从0007。迁移可升级性和档案可恢复性分别维护，不能认为能迁移就自动知道旧JSON结构。新增迁移影响档案时必须更新映射。

local_storage.py复用迁移配置；SQLite仅旧版本升级前保留一次数据库副本，当前版本重复启动不再生成无意义副本。未知/多头版本在迁移前拒绝。测试可指定目标revision以构造真实旧库，不用伪造新库版本号冒充旧结构。

installed_app.py的prepare在PostgreSQL中识别实际版本，当前版本直接读写检查，旧版本需明确初始化升级操作，升级前导出旧结构备份。迁移后重新读版本，未到当前版本拒绝启动；检查写入始终回滚，不留下测试Run。SQLite沿原有自动迁移策略。

安装版capabilities不再写死知识缺席，依据ready、非维护及assembly.tools实际注册情况返回knowledge_search和sources。它是运行准入能力，不是查询资料可用性的健康承诺。模型连接默认配置没有改动，provider_mode描述系统装配，不代表每个Run选择的模型。

storage_archive.py导出实际schema，而非全部标0005。按该版本选择表和列；新库缺必填列直接拒绝，0006/0007历史缺可空快照列允许null，随后由0008补偿。校验先验证原始校验和、表集合、字段集合，再在副本中补旧版不存在的可空列和空知识表。不从现有资料猜旧Run正文。

旧安装版曾把当前完整结构标成0005：仅当表和字段符合完整当前结构时兼容，不接受随意缺表。当前结构中含知识版本、片段、编码配置、向量和发布指针；import_tables保持外键排序和整次导入事务，拒绝非空目标，并校验恢复后内容。

tests/test_installed_knowledge.py覆盖0001至0009真实旧结构档案转换、SQLite升级只备份一次、未知版本拒绝、错标兼容、不完整档案拒绝、安装版SSE/历史、备份恢复后知识再检索、维护能力收紧、隔离PostgreSQL旧库升级及失败保留。PostgreSQL测试使用随机schema及测试锁，不在public做恢复实验。

## 四、层次位置

本批集中在基础设施和安装入口；domain、AgentLoop、知识检索算法及前端组件不变。修改的是服务如何真正组装已有能力、如何保全资料，不增加新知识管理平台。安装入口是生产路径的一部分，不能仅凭开发工厂测试就宣称网页可用。

## 五、设计取舍

方案一把0005直接替换0009，短期能启动，但下次迁移再次失配；本批读迁移单头。方案二接受任意较新版本，可能向未知列和约束写入，因此拒绝。

备份方案一把旧档案缺字段全部补null，会掩盖新备份损坏；本批先按声明版本严格校验。方案二强制所有旧备份失效，简单却丢失用户可迁移性；本批保留显式版本映射。校验和只能检测损坏，不证明来源可信；既有本机权限和空目标限制仍保留。

没有将供应商Key、Embedding启动环境自动写入备份。资料恢复后仍需要匹配的编码器配置和密钥。大规模向量库不适合100MB逻辑档案，应使用数据库原生备份及专门的数据迁移策略。

## 验证与当前运行限制

安装版专项23 passed。最终完整回归485 passed、1 skipped、2 warnings，用时32.68秒，已显式开启PostgreSQL测试。跳过SQLite不适用的真实行锁用例；警告为既有TestClient兼容提示和未注册postgres标记。alembic check未发现新迁移操作，git diff --check通过。原有前端文件未改，也未重新运行浏览器视觉验收。

真实旧8014服务仍运行旧代码，返回unsupported_version；重启时已核对进程命令行并停止，统一启动监督器同步停止3013网页。随后后台Start-Process命令被执行环境策略拒绝，未绕过限制。因此当前3013/8014未监听，真实网络/浏览器知识闭环尚未验收。数据库和原安装配置未删除覆盖，未执行Git操作。

请在自己的PowerShell 7终端执行以下非敏感配置，DASHSCOPE_API_KEY须已按原步骤设置，不能把Key打印或粘进文档：

```powershell
cd F:\evidenceops
$env:EMBEDDING_PROVIDER='qianwen-platform'
$env:EMBEDDING_ENDPOINT='https://maas.qianwenaiapi.com/compatible-mode/v1/embeddings'
$env:EMBEDDING_MODEL='qwen3.7-text-embedding-flash'
$env:EMBEDDING_DIMENSIONS='1024'
$env:EVIDENCEOPS_KNOWLEDGE_ENABLED='true'
$env:EVIDENCEOPS_KNOWLEDGE_DOCUMENT_IDS='rpc-manual,python-import-manual,postgres-connection-manual,sqlalchemy-pool-manual,java-heap-manual,go-race-manual,rust-panic-manual'
pwsh -NoProfile -File scripts/start_installed.ps1 -DataDirectory 'C:\Users\rr\AppData\Local\Packages\OpenAI.Codex_2p2nqsd0c76g0\LocalCache\Local\EvidenceOps'
```

保留该终端。另开终端查询`curl.exe http://127.0.0.1:3013/api/backend/capabilities`，预期persistence=true、knowledge_search=true、sources包含knowledge；storage/status预期ready及0009。不要改用全新目录掩盖原安装问题。此次旧安装模型连接列表为空，默认为null；另一个开发目录虽有保存连接，不能擅自复制或改默认。网页真实模型验收需在当前安装明确配置并验证连接，或由r哥指定使用原开发连接目录。

## 六、面试与主动练习

问题：你为什么不能只把版本号改成最新？回答框架：运行schema契约→迁移链单头→未知拒绝→旧版备份和显式升级→升级后核验。追问：多头怎么处理？旧档案缺字段是否都能补null？分别说明拒绝自动合并和按声明结构校验。

问题：你如何证明RAG备份可恢复？回答框架：完整表快照→外键顺序→空目标事务导入→内容与引用核对→发布指针解析→恢复后再检索。追问：向量维度相同就能查询吗？备份一致是否包括独立模型配置库？说明完整编码指纹配对及非分布式事务边界。

主动练习：添加一条当前档案缺knowledge_publications的拒绝测试，再解释为什么“没有知识资料”和“备份缺少知识表”不是同一个状态。已有测试通过属于实现验收，不代表已经独立掌握这些机制。

【核心设计】运行迁移版本统一读取，档案兼容显式验证，安装能力按实际装配声明。
【关键考点】迁移与备份版本、快照一致性、未知结构拒绝和恢复后的可用性验证。
【下一步建议】先恢复统一服务并核对能力，再以明确选择的真实模型做网页SSE及历史回查验收。
