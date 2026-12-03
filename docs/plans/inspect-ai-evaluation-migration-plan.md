# Inspect AI 全面迁移架构评估与分阶段实施计划

状态: 规划中（待评审启动）
更新日期: 2026-12-03
涉及模块: 模板提取、用户内容提取、Final Word 生成（Eval 与观测层）
参考基线: `ARCHITECTURE.md`、`STATUS.md`、`tests/README.md`、`evals/template-extraction/stage-replay.md`

---

## 1. 目标与非目标

### 目标

将 Inspect AI（当前 `dev` 依赖已引入 `inspect-ai==0.3.292`）从“模板提取两阶段 CLI trace 查看器”升级为 DocFit 全仓库统一的**评测编排、批量实验、Prompt/Skill/Model A/B 对比、Gold 量化评分聚合与日志观测平台**：

1. **统一三模块 Eval 入口**：把模板提取、用户内容提取、Final Word 生成三套现有离线评分体系接入标准 Inspect `Task / Dataset / Solver / Scorer` 架构。
2. **现有 Gold 资产一键接入与快速对比**：复用现有 accepted Gold 和离线评分内核，在运行结束后自动产出多维分数、覆盖率、硬门禁结论和跨版本 Delta 回归表。
3. **支持批量回归与 Prompt/Skill/Model 对比**：通过 `inspect eval-set` 实现并发、断点续跑、多配置矩阵对比，并支持轻量级的“纯语义微评测”加速 Prompt/Skill 迭代。
4. **观测层收敛评估**：在 Inspect View 与 `.eval` 日志体系成熟后，评估并有序收敛自研本地观测站 `docfit observe`（`src/docfit/observability/**`）。

### 非目标

- **不替代产品 Agent Runtime**：产品主链路（`prepare-template`、`extract-student-content`、`generate-final`）继续基于 Claude Agent SDK + DocFit Harness + 确定性 DOCX Tool，不长出第二套 Agent runtime。
- **不替代 `pytest` 单元测试**：确定性代码逻辑、OOXML 操作、schema/hash/contract 回归仍由 `pytest` 承担，保持毫秒级 CI 门禁。
- **不重写现有离线评分引擎**：不把 `evals/template-extraction/template_extraction_eval`、`src/docfit/evals/student_content.py`、`src/docfit/evals/final_generation*.py` 推倒重来，而是通过 `@scorer` 复用。
- **不破坏独立工程与 Gold 边界**：保持 `evals/template-extraction/` 与 `docfit` 的物理解耦，保持“Gold 绝不注入被测 Agent 运行时”的铁律。

---

## 2. 现状基线与架构影响分析

### 当前起点

- 仓库已在 `pyproject.toml` 的 `dev` 依赖中固定 `inspect-ai==0.3.292`。
- `evals/template-extraction/inspect_stages.py` 已实现最小闭环：用 `model="none"` 的 Inspect Task 通过子进程执行 `docfit prepare-template --until unit-boundary|post-unit`，校验 CLI 退出状态与 checkpoint，并将 `work/.docfit/template-agent-execution.json` 投影到 Inspect Transcript。
- `evals/template-extraction/inspect_trace.py` 已支持将既有 CLI trace 离线导入为 `.eval` 日志并在 `inspect view` 中查看。

### 全面采用 Inspect AI 对整体架构的 4 个核心影响

1. **产品运行时边界保持不动**
   - 端到端和阶段回归继续采用黑盒包装（`model="none"` + subprocess 调用 `docfit` CLI），完整保留 Claude Agent SDK 的 Skill 加载、`agent_home` 隔离、permission callback、structured output 和 Harness revision loop。
   - 仅在剥离 DOCX 物化的“单步纯语义微评测”中直接使用 Inspect 原生 `model` / `generate()`。
2. **三套分散 Eval 编排统一，评分内核与 Gold 隔离不变**
   - Inspect 的 `Solver`（只消费 `Sample.input`）与 `Scorer`（运行结束后才消费 `Target` / Gold）天然对齐 DocFit 的 Gold 隔离原则。
   - 模板提取独立评测工程（`evals/template-extraction/run_eval.py`）通过子进程被 Inspect `@scorer` 调用，不把评测依赖反向耦合进主产品包。
3. **App / CLI 层需要新增受控的“实验变量注入点”**
   - 现有 `cli.py`、`agent_home.py`、`settings.py` 对 Skill 路径（固定从仓库 `.claude/skills/<name>` 复制）和后端模型选择（依赖环境变量 `DOCFIT_AGENT_BACKEND_ORDER`）缺乏显式实验级覆写参数。
   - 为支撑 Inspect 的 Prompt / Skill / Model A/B 对比矩阵，需在 App 层开放受控覆写口子，且严格保持 `agent_home` 仓库外隔离与不可信输入边界（DOCX 内容绝不能控制这些参数）。
4. **自研观测层 `docfit observe` 可逐步收敛**
   - `src/docfit/observability/**` 当前维护了一套独立的本地 Web UI（Starlette、Uvicorn、Jinja2、SQLite、comparison/report 以及 13 个 `test_observability_*.py`）。
   - 迁到 Inspect 后，`.eval` 日志、`inspect view`（及静态导出 `inspect view bundle`）与 `inspect_ai.log` Python API 可承接运行历史、Transcript、Span、Tool/Skill 调用、Token/耗时和多轮对比。
   - 必须保留原观测层的隐私脱敏规则（只记录 hash、ID、计数、状态，不记录学生正文），并固定 `ViewerConfig(trust_content=False)`。

---

## 3. 分层修改清单

| 责任层 | 涉及路径 | 修改内容 | 改动量级 |
| --- | --- | --- | --- |
| **App / CLI 与配置层** | `src/docfit/app/cli.py`、`src/docfit/app/agent_home.py`、`src/docfit/app/settings.py`、`src/docfit/app/prepare_template.py` | 1. 增加实验级覆写参数：`--skill-dir`（外部 Skill 目录覆写，仍走 content-hash + 仓库外 staging 隔离校验）、`--backend` / `--model`（显式选择后端或模型）。<br>2. 将实验元数据（`skill_digest`、`skill_variant`、`backend`、`model`）写入 trace JSON。 | 小—中 |
| **Trace 投影层** | `evals/template-extraction/inspect_trace.py`（可提炼为共享工具模块） | 补充用户内容提取（`work/agent-evidence.json`）与 Final Word 生成的 trace 投影函数，统一走白名单脱敏，不输出文档原文。 | 小 |
| **Eval Dataset 与 Task 层** | `evals/template-extraction/`、`evals/student-content-extraction/`、`evals/final-generation/` | 1. 将三校全集、0820 六单元、`case-inventory.yaml`、final-generation cases 与 3×3 矩阵转为 Inspect `Dataset`。<br>2. 新增三模块端到端 Task、模板提取分阶段批量 Task、以及纯语义微评测 Task。 | 中 |
| **Gold Scorer 层** | 各模块 Inspect `@scorer` 适配代码 | 包装现有三套离线评分器，把 JSON 报告中的 verdict、总分、分项分、覆盖率、核心 issues 映射到 Inspect 多维 `Score`。 | 中 |
| **对比与报表脚本** | `evals/` 下的轻量对比脚本 | 基于 `inspect_ai.log.read_eval_log()`，实现 `baseline.eval` vs `candidate.eval` 的多维 Delta 回归表生成（Markdown / JSON）。 | 小 |
| **观测层收敛（后期）** | `src/docfit/observability/**`、`pyproject.toml`、`tests/unit/test_observability_*.py` | 确认 `inspect view` 完全覆盖本地调试与对比需求后，再评估下线 `docfit observe` 及其 `starlette`/`uvicorn`/`Jinja2` 依赖。 | 中（Phase 3 决策） |
| **文档与守卫测试** | `tests/README.md`、`evals/template-extraction/stage-replay.md`、`tests/contract/` | 增加 Gold 零泄漏守卫、隐私脱敏守卫、并发 `task_root` 隔离测试，并同步测试入口文档。 | 小 |

---

## 4. Inspect AI 关键能力接入设计

### 4.1 批量化回归与并发隔离（`inspect eval-set`）

- 使用 `inspect eval-set` 批量调度三校模板提取、`minimal-units-0820` 六单元、用户内容提取 inventory、或 Final Word 3×3 矩阵。
- **隔离约定**：每个 `Sample` 必须使用唯一 `task_root`（如 `<run_root>/<task_name>/<sample_id>`），禁止多样本共享同一输出目录。
- **并发与续跑**：通过 `--max-samples` 限制并发度（建议初始值 `2`，保护 Docker LibreOffice 渲染和模型 API 限流）；利用 `eval-set` 内置重试与断点续跑避免重复消耗已通过样本的 token。

### 4.2 单元测试边界与 Prompt / Skill / Model 双轨对比

- **确定性代码单测**：继续由 `pytest` 负责，不迁入 Inspect。
- **轨道 A — 黑盒产品闭环对比（真实 E2E / 阶段对比）**：
  - 使用 `model="none"` 的 Inspect Task 调用 `docfit` CLI，通过 `-T skill_dir=...` / `-T backend=...` / `-T model=...` 形成参数矩阵，对比真实 Harness 闭环下的通过率、revision 次数、耗时、Token 和 Gold 分数。
- **轨道 B — 单步纯语义微评测（高频 Prompt / Skill 快速迭代）**：
  - 输入已固化的 `document_map`（`unit-boundary`）或 `unit reading packet`（`post-unit`），直接使用 Inspect 原生 `model` + 结构化输出测试不同 Skill/Prompt 文本或底座模型。
  - 跳过 Claude Code CLI 冷启动与 DOCX 物化/渲染开销，快速筛选优胜 Prompt/Skill 变体，再回到轨道 A 验证真实 E2E 闭环。

### 4.3 现有 Gold 资产接入与快速对比

1. **模板提取 Gold（`evals/template-extraction/cases/*/gold/`）**
   - **补齐输入映射**：当前 `cases/*/case.yaml` 只绑定输出 Gold 真值，未直接声明原始学校输入路径。新增一份轻量的 `eval-dataset.yaml`（只记录 `case_id -> source_template + school_requirements + field_registry + case_yaml` 及其 hash），不改动 accepted Gold 目录。
   - **Scorer 映射**：`Solver` 产出 `output/final-template.docx` 与 `output/fill-contract.yaml` 后，`@scorer` 通过子进程调用 `evals/template-extraction/run_eval.py`，解析 `template-extraction-eval-report.json`，输出多维 `Score`：
     - `verdict`（`PASS` / `FAIL` / `UNKNOWN` 硬门禁）
     - `total_score`、`protected_score`（/50）、`slot_score`（/50）
     - 8 个细项分、`responsibility_coverage`、`analysis_coverage`
     - `explanation` / `metadata` 记录失败 Top N 与报告文件路径。
   - **中间阶段对比**：针对 `minimal-units-0820` 等无最终 Gold 的阶段包，接 `stage-replay` reference proof 作为阶段 `@scorer`（比对 `unit_count`、`unit_id` 集合与 `source_span` 覆盖率）。
2. **用户内容提取 Gold（`evals/student-content-extraction/case-inventory.yaml`）**
   - 直接读取 `case-inventory.yaml` 生成 Inspect `Dataset`；`Solver` 执行 `docfit extract-student-content`（不带 `--eval`），`@scorer` 执行 `docfit eval-student-content --json`，将 8 个评分维度映射为 Inspect 多维 `Score`（严格不记录学生正文）。
3. **Final Word 生成 Gold（`evals/final-generation/`）**
   - 将带 `expected.quality.gold_docx` 的 release cases 与 3×3 组合矩阵转为 `Dataset`，`@scorer` 复用 `input / style / generate / quality` 检查结果，输出 `check_status`、`quality_status`、`release_status`、`releasable` 与 Gold 差异指标。
4. **跨版本快速 Delta 对比**
   - 除 `inspect view` 原生并排对比外，通过 `read_eval_log()` 脚本输入 `baseline.eval` 与 `candidate.eval`，自动输出按 case 和分项维度展开的 Delta 回归表（提升项、退步项、硬门禁变化、耗时与 Token 变化）。

---

## 5. 架构红线与风险控制

1. **Gold 零泄漏**：Gold 路径、Gold 摘要与 `case.yaml` 只允许存在于 `Sample.metadata` 或 `Target` 中供 `@scorer` 读取，绝不进入 `Sample.input` 或 `Solver` 传给 `docfit` CLI 的参数。
2. **隐私与不可信内容防线**：真实学生正文、DOCX 原始文本不得写入 Inspect `transcript()`、`Sample.input`、`Score.explanation`；所有 Inspect Task 固定 `ViewerConfig(trust_content=False)`。
3. **保持 `evals/template-extraction` 物理解耦**：Inspect `@scorer` 仅通过子进程调用独立 `run_eval.py` 并解析 JSON 报告，不把独立评测包合并进主工程依赖。
4. **先稳用、再减负**：在 Phase 1 与 Phase 2 稳定运行并完成真实迭代验证前，不得删除 `src/docfit/observability/`。

---

## 6. 分阶段迁移计划、任务拆解与验收标准

> **验证层级约定**（沿用 `AGENTS.md`）：每个阶段分别验收 `logic/contract`（单测/契约/守卫）、`real replay`（真实输入与已有产物回放）、`E2E agent loop`（真实 live Agent 运行闭环）与 `product acceptance`（人工验收），不以局部单测通过代替真实链路验收。

---

### Phase 1：统一 Eval 骨架与 Gold 快速对比闭环

**阶段目标**：不动或极少动产品运行时，先打通三模块的 Inspect `Dataset + Solver + Gold Scorer`，实现批量运行和 `inspect view` 多维 Gold 评分查看。

#### 迁移任务

- **T1.1 补齐模板提取 Dataset 清单**
  - 在 `evals/template-extraction/` 新增标准数据集清单（如 `inspect_datasets.yaml`），分别声明：
    - 三校完整 Gold case 集合（`01-hunau-undergraduate`、`02-njau-undergraduate`、`03-pku-graduate` 对应的原始学校输入模板、可选学校要求、Field Registry 与 `case.yaml` 映射）；
    - `minimal-units-0820` 六单元阶段回归集合。
  - 确保 accepted Gold 目录文件及 hash 零改动。
- **T1.2 封装三套现有离线 Eval 为 Inspect `@scorer`**
  - 模板提取 Scorer：子进程调用独立 `evals/template-extraction/run_eval.py`，解析 `template-extraction-eval-report.json`，输出多维 `Score`（`verdict`、`total_score`、`protected_score`、`slot_score`、8 分项、双覆盖率、失败 Top N）。
  - 用户内容提取 Scorer：调用 `docfit eval-student-content --json`，输出 8 维度 `Score`（全量脱敏，无原文）。
  - Final Word 生成 Scorer：复用 `eval --suite final-generation` 的 `input/style/generate/quality` 检查，输出 `check_status`、`quality_status`、`release_status`、`releasable`。
  - 模板提取阶段 Scorer：在现有 `checkpoint_outcome` 基础上，支持可选 reference proof 比对（`unit_count`、`unit_id` 集合、`source_span` 覆盖率）。
- **T1.3 构建三模块批量 Inspect Tasks**
  - 扩展 `evals/template-extraction/inspect_stages.py`（或拆分为 `inspect_tasks.py`）：支持单样本、0820 多单元批量、三校完整 `prepare-template -> Gold Scorer` 端到端 Task，以及“纯离线对已有 Actual 目录评分”的 Replay Task。
  - 新增 `evals/student-content-extraction/inspect_tasks.py`（读取 `case-inventory.yaml`）。
  - 新增 `evals/final-generation/inspect_tasks.py`（支持 `--case` 与 3×3 组合矩阵）。
  - 所有 Task 强制按 `sample.id` 分配独立 `task_root`，并固定 `ViewerConfig(trust_content=False)`。
- **T1.4 守卫测试与文档更新**
  - 新增契约测试：验证 `Sample.input` 不含 Gold 路径/内容、Solver 命令行参数不含 Gold 路径、并发样本 `task_root` 互不冲突、脱敏输出不含正文泄露。

#### 验收标准

| 验证层级 | 验收判据 |
| --- | --- |
| **`logic/contract`** | 1. `uv run ruff check src tests`、`uv run mypy src`、`uv run pytest -q` 全绿。<br>2. 新增 Inspect Dataset/Scorer/守卫测试通过：覆盖 `PASS`、`FAIL`、`UNKNOWN`、`INPUT_ERROR` 四类评分映射，以及 Gold 零泄漏和 `task_root` 隔离断言。<br>3. `evals/template-extraction` 独立工程的 `uv run pytest -q` 与 `uv lock --check` 全绿，未引入对 `docfit` 的反向依赖。 |
| **`real replay`** | 1. 使用 S00–S13 合成样本或已有 Actual 产物运行模板提取离线 Gold Scorer Task，`.eval` 中的总分、双视角分、八分项与直接运行 `run_eval.py` 的 JSON 报告完全一致。<br>2. 对已有学生提取产物（如 `student-002`）与已有 Final Word 生成产物运行离线 Scorer Task，分数和 verdict 与既有 CLI 报告完全一致，且 `.eval` 中无学生正文泄露。 |
| **`E2E agent loop`** | 1. 通过 `inspect eval` / `inspect eval-set` 至少跑通一组多样本批量任务（例如 `minimal-units-0820` 的 `01-cover` + `02-integrity-statement` 并发 `--max-samples 2`），确认两样本目录隔离、`inspect view` 可同时查看 Transcript 与评分结果。<br>2. 至少跑通 1 个完整带 Gold 评分的真实 case（如模板提取 1 校或用户内容提取 `student-002`），验证“产品 CLI 执行 -> 自动 Gold 评分 -> `.eval` 落盘 -> `inspect view` 展示”端到端闭环。 |
| **退出门禁** | 不再需要人工手工拼接 `prepare-template` 和 `run_eval.py` 命令即可在 `inspect view` 中看到单次/批量运行的完整多维 Gold 分数与失败归因。 |

---

### Phase 2：实验注入点与 Prompt / Skill / Model A/B 对比体系

**阶段目标**：让团队可以低成本、可复现地对比不同 Skill 版本、Prompt 策略和底座模型（如 MiniMax vs Kimi），并用自动化 Delta 报告驱动迭代决策。

#### 迁移任务

- **T2.1 App / CLI 受控实验注入点**
  - `src/docfit/app/agent_home.py`：支持可选 `skill_overrides: Mapping[str, Path]`，允许用指定目录替换默认 `.claude/skills/<name>`，仍强制执行 symlink 拒绝、content-hash 命名与仓库外隔离校验（`assert_isolated_agent_home`）。
  - `src/docfit/app/settings.py` & `cli.py`：为 `prepare-template` 与 `extract-student-content` 增加受控参数 `--skill-dir`、`--backend`、`--model`（或规范化实验环境变量），并在 trace 中记录 `skill_digest`、`experiment_label`、`backend`、`model`。
  - 确保这些参数只能来自 CLI/宿主配置，绝不可由 DOCX/PDF 输入数据触发。
- **T2.2 搭建模板提取“纯语义微评测”Task（轨道 B）**
  - 针对 `unit-boundary`（固化 `document_map` + 页面证据）与 `post-unit`（固化 `unit reading packet`），新增直接调用 Inspect 原生 `model` + structured output 的轻量评测 Task。
  - 支持直接切换不同 system prompt / `SKILL.md` / `references/*.md` 文本变体和不同模型，跳过 Claude Code CLI 启动与 DOCX 物化开销。
  - 配对轻量语义 Scorer（如边界覆盖率、字段归类准确率、schema 合法率）。
- **T2.3 `inspect eval-set` 矩阵配置与 Baseline-vs-Candidate Delta 对比脚本**
  - 提供标准化的 `eval-set` 运行入口/配置模板，支持一键跑多组实验（如 `baseline Skill` vs `candidate Skill`，或 `minimax` vs `kimi`）。
  - 编写基于 `inspect_ai.log.read_eval_log()` 的对比脚本（如 `evals/compare_logs.py`），输入两份 `.eval`（或两个 log 目录），输出 Markdown + JSON 回归对比报告：
    - 顶层指标变化（总分、双视角分、通过率、硬门禁变化）；
    - 逐 case / 逐分项 Delta（明确标注退步项与新增通过项）；
    - 运行成本对比（平均耗时、Token 消耗、Harness feedback/revision 次数）。

#### 验收标准

| 验证层级 | 验收判据 |
| --- | --- |
| **`logic/contract`** | 1. 新增单测覆盖 `--skill-dir` 仓库外隔离校验（拒绝仓库内非法路径、拒绝 symlink）、不同 Skill 内容生成不同 `agent_home` hash、trace 正确记录 `skill_digest` / `backend` / `model`。<br>2. `compare_logs.py` 单测通过：能正确计算多维分数 Delta、识别硬门禁从 `PASS -> FAIL` 的退步、处理缺失样本或 `UNKNOWN` 状态。 |
| **`real replay`** | 1. 使用两组已保存的 `.eval` 日志运行 `compare_logs.py`，产出的 Markdown/JSON 回归表准确无误。<br>2. 使用已固化的 `unit reading packet` 跑通纯语义微评测 Task，确认跳过 DOCX 物化且能产出结构化评分。 |
| **`E2E agent loop`** | 1. 使用 `inspect eval-set` 对同一组真实样本（如 `01-cover` + `04-paper-body`）执行一次完整的 A/B 对比（例如两版 Skill 或两个模型/后端），两份 `.eval` 均成功落盘。<br>2. 在 `inspect view` 中可并排对比两组实验的评分与 Transcript，且 `compare_logs.py` 生成可直接用于评审的 Delta 回归表。 |
| **退出门禁** | 修改任一 `SKILL.md` 或切换模型时，可以在 1 条命令内完成多样本 A/B 对比并产出量化 Delta 报告，且无任何仓库配置污染。 |

---

### Phase 3：全模块 Trace 投影与观测层收敛

**阶段目标**：将用户内容提取和 Final Word 生成的运行可观测性统一到 Inspect Transcript，在验证 `inspect view` 完全覆盖本地调试需求后，决定是否退役 `docfit observe` 以降低维护成本。

#### 迁移任务

- **T3.1 共享 Trace 投影层**
  - 将 `evals/template-extraction/inspect_trace.py` 提炼为三模块共享的 trace 投影工具。
  - 新增用户内容提取（`work/agent-evidence.json` + inventory 统计）与 Final Word 生成（`generate-final` receipt + 渲染/验证摘要）的投影函数，接入 Phase 1 对应的 Inspect Tasks。
- **T3.2 隐私审计与静态评审包归档**
  - 审计三模块生成的 `.eval` 日志，确保学生论文正文、敏感路径、API 凭据零泄露。
  - 验证 `inspect view bundle` 静态导出流程，确认不启动本地 Python 服务也可把一次评测结果打包给评审者查看。
- **T3.3 `docfit observe` 退场评估与清理（需显式 Go/No-Go 评审）**
  - 对照 `src/docfit/observability/` 的现有功能清单与 `inspect view` 能力做差距核对：
    - 若仅用于开发者本地调试且 `inspect view` 已完全覆盖：制定清理 PR，移除 `docfit observe` 命令、`src/docfit/observability/`、对应 `test_observability_*.py` 以及不再需要的 `starlette`/`uvicorn`/`Jinja2` 依赖。
    - 若仍有产品侧内置 Web 观测需求：保留最小后端或明确将其冻结为独立可选能力，不再重复开发对比视图。
- **T3.4 文档与入口收口**
  - 更新 `README.md`、`STATUS.md`、`tests/README.md`、`docs/docfit-02-testing-and-iteration.md` 及各模块 Eval README，将 Inspect AI 晋升为正式评测与观测入口，归档本迁移计划。

#### 验收标准

| 验证层级 | 验收判据 |
| --- | --- |
| **`logic/contract`** | 1. 三模块 trace 投影器均有完整单元测试（含非法 schema 拒绝与隐私字段剥离断言）。<br>2. 隐私审计测试扫描生成的 `.eval` 归档，断言不包含测试夹具中的敏感正文 sentinel 字符串和任何 API key。<br>3. 若执行 `docfit observe` 清理，全仓 `uv run ruff check src tests`、`uv run mypy src`、`uv run pytest -q` 及 `uv run docfit doctor` 全部通过，无残留死引用。 |
| **`real replay`** | 1. 三模块各自的真实历史产物/trace 均可离线导入为 `.eval`，并在 `inspect view` 及 `inspect view bundle` 静态包中正常展开阶段耗时、Tool/Skill 调用、权限事件与评分结果。 |
| **`E2E agent loop` / 评审门** | 1. 完成至少 1 轮基于 Inspect AI 的真实研发迭代（如一次 Skill 优化或模型对比），团队成员确认 `inspect view` + Delta 报告已完全满足日常排障与回归评审需求，再签发 `docfit observe` 退场 Go 结论。 |
| **退出门禁** | 三模块评测与观测统一收敛到 Inspect AI，文档与当前实现一致，无双轨维护负担。 |

---

## 7. 推进纪律

1. **逐阶段闭合**：Phase 1 的 Gold Scorer 与批量回归未在真实样本上跑通前，不急于进入 Phase 2 的大规模矩阵实验；Phase 2 未经过真实迭代验证前，不提前删除 `docfit observe`。
2. **小步提交**：每个子任务（如 T1.1、T1.2、T2.1）独立形成内聚 commit，附带对应层级的测试结果，不把跨阶段大改动混在单个提交中。
3. **结论回流**：各阶段完成后，将长期稳定的命令、入口和契约提升到 `tests/README.md`、各模块 Eval `README.md` 或 `ARCHITECTURE.md`，本计划完成后按 `docs/plans/README.md` 规则归档。
