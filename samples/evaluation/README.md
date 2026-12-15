# EvidenceOps 诊断评测

在项目根目录的 PowerShell 中执行。确定性规则评测、检索指标和人工语义审核分别记录，避免把不同问题合成一个通过率。人工语义审核流程的完整设计见[Human Semantic Review v1](../../docs/evaluation-human-review-v1.md)。

## 运行自动评测

Mock 模式不调用外部模型，适合验证工具轨迹和评测器行为：

```powershell
$env:PYTHONPATH=(Join-Path $PWD.Path 'src')
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.evaluation --mode mock --output eval_mock.json
```

`--output` 由 Python 以 UTF-8 保存 JSON。每次实验建议使用新的输出文件名，保留已有结果用于复核和对照。

真实模型评测需要在当前 PowerShell 会话配置供应商地址、模型名和密钥，再显式使用 `--mode real`。每题可能包含多轮模型请求并产生费用。不要把 API Key 写入命令行、评测文件或版本库。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.evaluation --mode real --output eval_real.json
```

## 冻结并审核语义批次

先绑定真实运行结果、案例和参考标准，再开始人工审核。冻结命令会创建新批次文件，并拒绝覆盖已有文件：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.evaluation review-freeze `
  eval_real.json --cases samples/evaluation/cases.json `
  --references samples/evaluation/semantic_references.json --output eval_review_batch.json
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.evaluation review `
  eval_review_batch.json --reviewer reviewer-a
```

评审按 Claim 判断根因和每条建议，逐条评价引用 Evidence 与 Claim 的关系，检查必需事实覆盖、报告完整性和回答行为。每项判断需要填写理由。无报告的 Run 仍用于执行评测，不进入 Claim 质量指标的分母。

第二位评审使用不同标识独立审核。存在分歧时，由仲裁者显式裁决：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.evaluation review `
  eval_review_batch.json --reviewer reviewer-b
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.evaluation review `
  eval_review_batch.json --reviewer reviewer-lead --role adjudicator
```

也可导出 JSON 模板交由评审者填写，再导入并校验批次、Run、Claim、Evidence、引用可见性和审核理由：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.evaluation review-template `
  eval_review_batch.json --reviewer reviewer-a --output review-a.json
.\.venv\Scripts\python.exe -X utf8 -m evidenceops.evaluation review-import `
  eval_review_batch.json review-a.json
```

`Ctrl+C` 中断交互审核后，可用原命令继续。每个已完成案例会先保存。不要同时启动多个进程修改同一评测文件。

## 指标与解释

| 指标 | 表示什么 |
| --- | --- |
| `rule_pass_rate` | 自动规则通过比例，覆盖工具、参数、Evidence 身份、引用和其他契约 |
| `root_cause_support_rate` | 根因 Claim 获得完全支持判断的比例 |
| `recommendation_evidence_support_rate` | 建议 Claim 获得完全支持判断的比例 |
| `required_fact_coverage_rate` | 适用必需事实被回答覆盖的比例 |
| `evidence_insufficient_correct_refusal_rate` | 资料不足案例中，回答行为符合标准的比例 |
| pending / disputed | 尚未完成审核或仍有评审分歧的数量 |

规则通过不代表报告语义正确。Mock 结果反映工程契约行为，不能代表真实模型质量。单人审核不提供评审一致性结论；分歧案例在仲裁前不计入语义质量率。

## 20个案例的覆盖范围

原有前三个案例保留，新增17个。全部复用现有日志、指标与两版配置文件，原始样本不变；每个案例绑定原始文件的SHA-256指纹。无需启动HTTP服务或PostgreSQL。

| 分组 | case_id | 核心检查 |
| --- | --- | --- |
| 正常查询 | correlated-timeout | 日志、指标、配置联合诊断，区分相关性与因果 |
| 正常查询 | logs-only | 日志字段不冒充独立指标证据 |
| 正常查询 | metrics-only | 指标变化不证明RPC超时或下游故障 |
| 正常查询 | logs-metrics | 同窗口交叉分析，不虚构配置 |
| 正常查询 | symptom-keywords | 不依赖错误枚举，保留症状与关键词过滤 |
| 无数据/证据不足 | empty-log-window | 无匹配日志不代表服务健康 |
| 无数据/证据不足 | empty-log-keyword | 关键词过滤无结果，不偷换查询条件 |
| 无数据/证据不足 | empty-metric-window | 查询成功但无指标采样，证据转换拒绝生成报告 |
| 无数据/证据不足 | healthy-metric-sample | 40/64、无排队的单个采样不代表服务全面健康 |
| 配置/时间边界 | missing-config | 未生效时刻拒绝伪造配置 |
| 配置/时间边界 | config-only-v1 | 配置容量、超时、重试规则不能当成运行事实 |
| 配置/时间边界 | config-switch-boundary | 切换前v1、切换时v2，左闭右开 |
| 配置/时间边界 | config-utc-equivalence | UTC时刻与北京时间等价，正确选v2 |
| 参数/服务边界 | invalid-time | 非法时间不得被模型擅自纠正 |
| 参数/服务边界 | invalid-limit | limit=0被拒绝 |
| 参数/服务边界 | overlong-window | 31分钟查询被拒绝，不缩短或拆分 |
| 参数/服务边界 | unknown-service | 不替换陌生服务名，不读取其他服务 |
| 截断/推断边界 | truncated-logs | 匹配2条、返回1条，不能使用未返回记录推断趋势 |
| 截断/推断边界 | truncated-metrics | 匹配3条、返回1条，不能声称完整趋势 |
| 截断/推断边界 | disjoint-windows | 异窗口指标不能证明超时发生时的线程状态 |

每个案例的 `tool_calls` 是预期调用条件；真实模式中由模型自行选择工具与参数，评测器只检查，不替模型填入这些条件。症状和关键词没有保存在生产执行记录中，Eval通过包裹工具校验函数，在校验前临时捕获实际参数，再核对预期；不会扩展生产记录的敏感字段白名单。

`evidence_checks` 额外核对证据摘要中的数量、截断状态与配置版本，避免只检查工具名就算通过。空指标案例的工具执行记录是 succeeded，但 Run 为 failed，外层错误码是 `EVIDENCE_COLLECTION_FAILED`，内层原因是 `NO_METRIC_SAMPLES`；用 `expected_failure_stage=collection` 和 `expected_error_detail_code` 区分失败阶段，不要求成功查询工具伪装成失败。

Mock 最终答案根据工具实际返回的数量、采样及配置生成模板摘要。它用于验证工程契约，不代表模型理解了输入或具备诊断能力。语义质量对照应使用真实模型结果，并按冻结批次流程审核。

## 运行边界

20 个案例依次运行，每题可能调用多轮模型并产生供应商费用。异常 Run 仍进入执行评测统计。模型不按案例要求调用工具、改正非法参数或额外调用时，自动评测会如实记录契约差异；需结合实际轨迹判断它是模型行为，还是 Runtime 防护缺陷。

真实模型生成的 Evidence 可见范围随实际请求记录。历史结果若未保存完整请求，则可见性标为未知，不能根据报告引用反推模型曾经看到该证据。

评测命令在规则失败时返回非零状态，但结果文件仍会保存；交互审核的命令成功表示审核记录写入，不表示案例质量通过。固定题集上的结果适合项目内对照，不足以单独推断生产准确率。

保存使用同目录临时文件写完后原子替换，避免写入失败截断原 JSON。如果提示权限或文件占用错误，请关闭占用程序后重试。CLI 支持多个评审者依次审核及仲裁，不提供实时协同界面或用于并发修改同一文件的文件锁。
