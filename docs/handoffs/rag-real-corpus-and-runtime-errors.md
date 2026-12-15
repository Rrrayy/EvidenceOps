# 真实 RAG 基线与 ToolRuntime 错误治理

## 数据库和语料快照

2026-12-03 在本机 PostgreSQL 上核对并升级 Alembic revision `0012` 到 `0013`。升级只为 `model_context_audits` 增加 `budget_plan` 和 `evidence_selection` 两列，不重建知识语料或更改发布指针。

当前容器报告 PostgreSQL 17.12、pgvector 0.8.7。`samples/knowledge/manifest.json` 的 7 份手册全部已发布，7 个 EmbeddingSet 均为 ready，目标向量共 37 条，维度 1024，配置指纹一致。对应 HNSW 索引存在且 `indisvalid=true`。

数据库内还包含大量其他文档、测试集合和测试向量。基线比较只限定到 manifest 的七份文档。当前文档元数据没有授权字段，快照明确标为 `not_recorded`，这不能视为已经核实授权。

最新库存和 BM25 结果保存在 `samples/knowledge/rag_real_corpus_inventory_20261203_run5.json`。快照包括文档文件 SHA-256、正文版本哈希、ChunkSet、切分参数、片段范围/哈希、Embedding 配置身份、发布状态、向量数、数据库 revision、HNSW 索引和题集哈希。存储向量自查询 smoke test 的 HNSW@10 相对 Exact 候选召回为 1.0，查询向量来自已有片段，因此这只验证索引执行链路，不是语义检索质量数据。

## 题集边界与当前 BM25

`fragment_cases.json` 是开发集，含 17 题并链接历史 Run。`fragment_acceptance_cases.json` 有 8 道本地整理的留出验收题，题集自述为首次运行前冻结，但它不是外部盲测。`answerability_cases.json` 有 5 道回答能力回归题。旧 `acceptance_cases.json` 是文档级回归，并与开发集复用了 case ID，不作为片段级留出集。

快照检查到全部片段标签都属于当前发布语料。BM25 单路当前结果如下，正例题的 Precision/Recall/MRR/nDCG 以 Top-3 计算：

| 题集 | 案例 | Precision@3 | Recall@3 | MRR | nDCG@3 | 必需片段命中 |
|---|---:|---:|---:|---:|---:|---:|
| 开发片段集 | 17 | 0.422 | 0.711 | 0.711 | 0.638 | 14/15 |
| 留出片段集 | 8 | 0.381 | 0.786 | 0.857 | 0.802 | 6/7 |
| Answerability 回归集 | 5 | 0.500 | 0.583 | 1.000 | 0.689 | 2/2 |

开发题和留出题都是人工标注，answerability 集的样本也只有 5 道。该结果只衡量 BM25 的片段检索，不等于诊断回答准确率。无答案负例各有非空 Top-3，代表检索器没有空结果阈值，必须由后续回答策略处理拒答。

## 向量对照状态

仓库 `.env` 中有 `EMBEDDING_API_KEY`。第一次测试因 `AllocationQuota.FreeTierOnly` 被拒绝。关闭免费额度用尽即停后，查询返回 HTTP 200 和 1024 维向量；之后同题集完成 Exact、HNSW、BM25-RRF 对照。优惠券具体抵扣状态需要在千问控制台账单中确认，本次实验不能推断优惠券余额或最终费用。

开发集结果在 `samples/knowledge/rag_vectors_development_20261203.json`，留出集结果在 `samples/knowledge/rag_vectors_holdout_20261203.json`。两组使用同一 7 文档发布快照、同一 Embedding 配置和每题单次查询向量。表中 Recall、MRR 和必需片段命中以正例题计算，Top-3；无答案负例单独统计是否有非空 Top-3。

| 题集/方法 | Precision@3 | Recall@3 | MRR | nDCG@3 | 必需片段命中 |
|---|---:|---:|---:|---:|---:|
| 开发集 Cosine/Exact | 0.422 | 0.722 | 0.789 | 0.690 | 13/15 |
| 开发集 HNSW | 0.422 | 0.722 | 0.789 | 0.690 | 13/15 |
| 开发集 旧关键词 | 0.444 | 0.744 | 0.689 | 0.635 | 15/15 |
| 开发集 BM25 | 0.422 | 0.711 | 0.711 | 0.638 | 14/15 |
| 开发集 Cosine+旧关键词 RRF | 0.444 | 0.744 | 0.800 | 0.708 | 14/15 |
| 开发集 Cosine+BM25 RRF | 0.444 | 0.744 | 0.767 | 0.688 | 14/15 |
| 留出集 Cosine/Exact | 0.429 | 0.857 | 0.905 | 0.846 | 7/7 |
| 留出集 HNSW | 0.429 | 0.857 | 0.905 | 0.846 | 7/7 |
| 留出集 旧关键词 | 0.238 | 0.500 | 0.333 | 0.367 | 3/7 |
| 留出集 BM25 | 0.381 | 0.786 | 0.857 | 0.802 | 6/7 |
| 留出集 Cosine+旧关键词 RRF | 0.429 | 0.857 | 0.762 | 0.770 | 6/7 |
| 留出集 Cosine+BM25 RRF | 0.381 | 0.786 | 0.857 | 0.802 | 6/7 |

开发集 Cosine/HNSW 漏掉 `python-pandas` 和 `python-real-regression` 必需片段。关键词单路找到全部必需片段，但排序质量较低；RRF 提升了开发集 MRR/nDCG，仍漏掉 `python-pandas`。留出集 Cosine/HNSW 达到 7/7 必需命中，BM25 和两种 RRF 均为 6/7，BM25-RRF 没有超过 Cosine。留出集必需片段漏召回发生在 `accept-rust-backtrace`。这些题集较小，结果不证明普遍优劣。

HNSW 相对 Exact 的 Top-10 候选 Recall 两组均为 1.0。开发集 Exact/HNSW 检索 P50/P95 分别约为 100/137ms 与 93/118ms；留出集约为 98/106ms 与 92/105ms。语料只有 37 个目标向量，这些数据不能证明 HNSW 有可观的生产性能优势。每题查询 Embedding P50/P95，开发集约为 193/354ms，留出集约为 202/305ms。Embedding Provider 未报告 usage，因此供应商 Token 成本保持未知。所有方法的无答案负例仍返回非空 Top-3，检索结果不具备拒答阈值。

复跑时，先在 PowerShell 将 `.env` 加载到当前进程，再设置为已发布集合记录的模型配置，保持其 Embedding 指纹一致：

```powershell
Get-Content .env | ForEach-Object {
	if ($_ -match '^\s*([^#=\s]+)\s*=\s*(.*)$') {
		$name = $Matches[1]
		$value = $Matches[2].Trim().Trim('"').Trim("'")
		Set-Item -Path "Env:$name" -Value $value
	}
}
$env:PYTHONPATH = 'src'
$env:EMBEDDING_PROVIDER = 'qianwen-platform'
$env:EMBEDDING_ENDPOINT = 'https://maas.qianwenaiapi.com/compatible-mode/v1/embeddings'
$env:EMBEDDING_MODEL = 'qwen3.7-text-embedding-flash'
$env:EMBEDDING_DIMENSIONS = '1024'
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
.\.venv\Scripts\python.exe -X utf8 -c "import sys; sys.path.insert(0,'src'); from evidenceops.application.knowledge_comparison import main; main()" --cases samples/knowledge/fragment_cases.json --case-role development_fragment --output "samples/knowledge/rag_vectors_development_$stamp.json"
.\.venv\Scripts\python.exe -X utf8 -c "import sys; sys.path.insert(0,'src'); from evidenceops.application.knowledge_comparison import main; main()" --cases samples/knowledge/fragment_acceptance_cases.json --case-role holdout_fragment --output "samples/knowledge/rag_vectors_holdout_$stamp.json"
```

同一道题只调用一次 Embedding，Exact 与 HNSW 重用同一查询向量。实验记录每题 exact/HNSW/BM25/RRF 排名、必需片段命中、HNSW 相对 Exact 的候选 Recall、nDCG、查询向量载荷估算和分阶段 P50/P95。HNSW 漏掉标注相关片段会记为未命中并计入召回损失，不会中断评测。发布指针或语料快照在运行期间改变会让比较失败。当前 Embedding Provider 不报告 usage，因此费用保留为未知。

## ToolRuntime 失败策略

ToolRuntime 现在只向模型、SSE 和 Run 历史返回稳定错误码与安全描述。任意 handler、参数校验、文件系统或数据源异常的原始 `str(error)` 不再离开 Runtime；字段级时间参数错误只返回由已知字段名组成的安全提示，配置版本重叠使用固定白名单文案。日志只记录工具名和异常类型。OpenAI-compatible Provider 的 HTTP 错误只包含状态码，不拼接上游响应正文。工具批次协议错误也使用固定说明。

分类保留 `INVALID_ARGUMENTS`、`TOOL_POLICY_DENIED`、`UNKNOWN_TOOL`、`UNKNOWN_SERVICE`、`ACCESS_DENIED`、`TOOL_SOURCE_NOT_FOUND`、`TOOL_TIMEOUT`、`RUN_TIMEOUT` 和 `TOOL_EXECUTION_FAILED`。成功返回的空数据仍是正常无匹配，不会被转换为超时或异常。

当前诊断采取 fail-closed 部分来源策略。并行批次中的来源都执行并收集结果；只要有一个工具失败，Run 就失败且不生成报告。其他成功来源绑定的 Evidence 会保留在失败 Run 中，失败信息不以空结果传给模型。这样不需要在缺失报告里伪造 `evidence_gaps` 或限制说明。将来若允许特定只读来源降级，必须单独定义工具策略并在报告中列出缺口，不能全局吞掉错误。

错误分类包括参数无效、工具越权/未知、服务未知、来源连接不可用、工具超时、Run 总预算超时、无权访问、来源文件不存在和未分类工具执行故障。handler 抛出的 `TimeoutError` 与 `Future.result()` 的等待超时使用相同异常类型，因此归为 `TOOL_TIMEOUT`；Run 总预算超时仍独立归为 `RUN_TIMEOUT`。可重试性尚未实现，Runtime 不自动重试任何工具。

回归覆盖 handler 抛出含密码/本地路径的异常、参数校验异常、上游 HTTP 错误正文、一个来源失败另一个来源成功、SSE 和历史响应脱敏与成功 Evidence 保留，以及 HNSW 漏召回仍可落入评测结果。当前全量测试为 633 passed、9 skipped、1 条未注册 `postgres` marker 警告。

## 后续门槛

当前 Exact/HNSW 向量基线和本地留出集复核已完成，结果文件为 `samples/knowledge/rag_vectors_development_20261203.json` 与 `samples/knowledge/rag_vectors_holdout_20261203.json`。在 37 个向量的小语料上 HNSW 与 Exact 质量相同，延迟差异不足以据此证明生产收益。BM25-RRF 在开发集提升 MRR/nDCG，但在留出集没有超过 Cosine，且两组均有必需片段漏召回。下一步先围绕已漏召回的 Python、Rust 案例复核标注/检索特征，再决定是否做 Rerank Worker 对照。Rerank 只能重排已召回候选，不能修复漏召回；后续对照仍需固定候选与 RRF，并记录必需片段命中、nDCG、无答案负例、Context Recall、P95 和真实费用。多 Agent、Reflection 与 Checkpoint 仍不在本批范围。
