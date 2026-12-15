# EvidenceOps 文档中心

> 本索引区分当前行为说明、操作手册、设计记录和阶段性交接材料。涉及“当前是否实现”的问题，以源码、测试和[架构现状](architecture-status.md)为准。

<div align="right"><a href="README.en.md">English</a></div>

## 从这里开始

| 你的目标 | 从哪里开始 |
| --- | --- |
| 了解项目并运行演示 | [项目首页](../README.md) · [快速启动](../README.md#快速启动) |
| 了解当前架构和技术边界 | [架构现状](architecture-status.md) |
| 本机安装、配置和备份 | [客户安装与数据存储](../CUSTOMER_INSTALLATION.md) |
| 搭建开发环境并运行测试 | [贡献指南](../CONTRIBUTING.md) |
| 维护人工语义评测 | [人工语义评测 v1](evaluation-human-review-v1.md) · [评测 CLI 使用说明](../samples/evaluation/README.md) |
| 查看前端 API 约定 | [模型连接接口契约](../frontend/MODEL_CONNECTIONS_CONTRACT.md) |
| 构建或运行 C++ 日志解析器 | [日志解析 CLI](../cpp/log_evidence_engine/README.md) |

## 架构与设计

| 文档 | 状态 | 内容 |
| --- | --- | --- |
| [架构现状](architecture-status.md) | 当前维护 | 当前实现、已知边界、潜在风险和可验证的后续路线 |

## 评测与基线

| 文档或数据 | 用途 |
| --- | --- |
| [人工语义评测 v1](evaluation-human-review-v1.md) | 冻结真实评测批次、独立审核、争议仲裁和语义指标 |
| [评测 CLI 使用说明](../samples/evaluation/README.md) | 运行离线题集和继续人工审核 |
| `eval_*.json` | 已保存的诊断评测运行快照 |
| `samples/knowledge/rag_*_20261203*.json` | 小型语料库存、开发集和留出集的检索实验快照 |
| `samples/knowledge/fragment_*_result.json` | BM25 与检索融合的片段级实验结果 |

JSON 文件是带时间和语料范围的实验记录。它们不能单独证明当前数据库状态、线上质量或大规模生产性能。运行新实验时请使用新的输出文件名，保留旧基线便于比较。

## 分阶段交接材料

[`docs/handoffs/`](handoffs/) 保存 RAG、前端和日志 Agent 的教学及交接材料。编号表示学习和实现顺序，不代表所有内容仍是当前开发任务。判断功能是否已完成时，请回到当前源码、测试和架构说明核实。

## 带日期的验收记录

- [前端验收报告](../frontend/FRONTEND_TEST_REPORT.md)记录 2026-10-15 的浏览器和前端验证。

这些文件是历史证据，日期与测试数量保留其当时语境。查看当前验证状态时，请重新执行对应测试或查阅最新 CI/评测结果。

## 项目治理

- [贡献指南](../CONTRIBUTING.md)
- [安全问题报告方式](../SECURITY.md)
- [行为准则](../CODE_OF_CONDUCT.md)
- [变更记录](../CHANGELOG.md)
