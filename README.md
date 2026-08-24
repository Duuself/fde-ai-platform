# FDE 智能业务平台

> 一个面向企业的 **AI 应用平台**：把 5 个企业级 AI 能力集成到统一工作台，全程用 **LangGraph** 做 Agent 编排、**DeepSeek** 做推理/生成、**Streamlit** 做多页前端。

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org)
[![Tests](https://img.shields.io/badge/tests-169%20passed-brightgreen.svg)](tests/)

---

## ✨ 项目亮点

- **5 大 AI 应用全链路可用**，均经真模型 / 真库验证（非 demo 玩具）。
- **LangGraph StateGraph 编排**：审查管线、监控↔审查联动、调度器主循环三张图显式化，节点异常自吞、条件边表达业务分支。
- **严格分层架构**：`core/`（公共能力）· `agents/`（应用 Agent）· `pages/`（前端）三层解耦，业务代码统一走 `core/llm.py` 与 `core/db.py`，无硬编码密钥、无直连数据库。
- **169 条自动化测试零回归**；核心链路另有真模型 / 向量库验证脚本。
- **零成本可跑**：无 API Key 时自动走 `mock` 模式，本地逻辑（NL2SQL、规则引擎、评分、图表）照常可用；填入 Key 后真模型链路即时生效。

---

## 🧩 五大应用模块

| # | 应用模块 | 核心能力 |
|---|---------|---------|
| 1 | **NL2SQL 自然语言数据查询** | 自然语言问数据 → 自动转 SQL 执行 → 返回结果与校验 |
| 2 | **智能问答 RAG** | 基于知识库的检索增强问答，带 `[文档n]` 引用溯源（本地向量化，零成本） |
| 3 | **智能报告生成** | 多源数据自动汇聚，生成结构化分析报告（KPI + 图表 + LLM 叙述，可导出 HTML/PDF/Word） |
| 4 | **智能监控指标** | 业务指标异常预警、偏离告警、趋势可视化、AI 归因分析 |
| 5 | **智能审查辅助** | 单据 / 合同合规、格式、完整性自动审查（规则引擎 → 逐条审查 → 加权评分 → 报告导出） |

---

## 🛠 技术栈

| 层 | 选型 | 作用 |
|----|------|------|
| Agent 编排 | **LangGraph** | 关键流水线显式化为 StateGraph |
| LLM | **DeepSeek**（V3 主力 / R1 推理） | 推理、生成、SQL / 报告 / 审查 |
| 前端 | **Streamlit**（Multi-page） | 5 个应用各一页 |
| 向量库 | **ChromaDB** | 知识库记忆（RAG 用，本地重建） |
| Embedding | **bge-base-zh**（本地） / 智谱 embedding-3（可插拔） | 文本向量化 |
| 数据库 | **SQLite** | 模拟电商业务库（只读，三层安全保险） |
| 报告导出 | **ReportLab** + **python-docx** | PDF / Word |

---

## 🏗 系统架构

```
Streamlit 前端（5 个页面，左侧导航自动生成）
        │
        ▼
Agent 编排层
  ├─ LangGraph StateGraph × 3：
  │     · 审查管线图（解析→审查→评分→报告）
  │     · 监控↔审查联动图（超标才审查关联单据）
  │     · 调度器流水线图（计算→告警→落历史→联动）
  └─ 应用 Agent：nl2sql / rag / report / monitor / review
        │
        ▼
核心能力层 core/（统一接口，业务代码禁止绕过）
  ├─ llm.py        统一 LLM 接口（DeepSeek，多模型切换，mock 可降级）
  ├─ db.py         DataSource 抽象层（SQLite 模拟 / 真库切换，只读保险）
  ├─ tools.py      Tool 注册与执行框架
  ├─ memory.py     对话历史管理
  └─ prompt.py     Prompt 模板管理
        │
        ▼
存储层：ChromaDB（知识库向量） + SQLite（业务数据）
```

---

## 📁 目录结构

```
fde-ai-platform/
├── app.py                  # Streamlit 首页（应用总览 + 实时进度）
├── pages/                  # 5 个应用页（Streamlit 多页）
│   ├── 1_数据问答.py
│   ├── 2_文档问答.py
│   ├── 3_报告生成.py
│   ├── 4_监控.py
│   └── 5_review.py
├── core/                   # 公共能力层（llm / db / tools / memory / prompt）
├── agents/                 # 各应用 Agent + orchestration 编排层
│   ├── nl2sql_agent/  rag_agent/  report_agent/
│   ├── monitor_agent/  review_agent/  orchestration/
├── data/                   # 数据库 / 向量库 / 初始化与迁移脚本
│   ├── init_db.py          # 建模拟业务库（含各应用表）
│   └── migrate_linkage.py  # 监控↔审查联动增量表
├── prompts/                # 提示词模板
├── docs/                   # 方法论与过程文档（需求/预研/设计/执行）
├── tests/                  # 169 条自动化测试
├── requirements.txt
├── .env.example            # 配置模板（.env 不进版本库）
└── .gitignore
```

---

## 🚀 快速开始

```bash
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. 配置（可选）：复制模板填入 DeepSeek Key
cp .env.example .env
#   不填也能跑：默认 LLM_PROVIDER=mock，本地逻辑全可用

# 3. 初始化模拟数据库 + 联动增量表
python data/init_db.py
python data/migrate_linkage.py

# 4. 启动平台
streamlit run app.py
```

启动后在浏览器打开 `http://localhost:8501`，左侧导航即可切换 5 个应用。

> **关于 Key**：不填 Key 时，数据问答走 mock SQL、RAG 用本地向量化、规则引擎/评分/图表均离线可用；填入 `DEEPSEEK_API_KEY` 后，SQL 生成、报告叙述、监控归因、审查 LLM 分支会真实调用 DeepSeek。

---

## 🧪 测试

```bash
# 全量离线回归（不联网、不调大模型）
pytest tests/ --ignore=tests/test_vectorstore.py

# 真模型 / 向量库验证（需联网 + Key，约 3 次短调用）
python tests/verify_live_models.py
```

---

## 📚 文档索引

| 文件 | 说明 |
|------|------|
| `docs/01_需求量化.md` | 需求三栏法（功能 / 非功能 / 量化指标） |
| `docs/02_预研报告.md` | 技术选型 + 竞品 + 可行性 + 风险 |
| `docs/03_设计文档.md` | 架构 + 数据库 + 任务拆解 + 原型 ✅ |
| `docs/04_执行记录.md` | 五轮迭代执行记录（含 LangGraph 化、监控联动）✅ |
| `docs/进度与决策.md` | 进度 / 决策 / 错位记录（持续更新）✅ |
| `docs/05_运营复盘.md` | 运营复盘（规划中） |

---

## 📄 许可证

本项目采用 [MIT License](LICENSE)。
