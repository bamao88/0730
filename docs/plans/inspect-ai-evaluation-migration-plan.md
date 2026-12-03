# Inspect AI 全面迁移架构评估与分阶段实施计划

状态: 规划中（已按 2026-12-03 实证 Review 修订，待启动 Phase 0）
更新日期: 2026-12-03
涉及模块: 模板提取、用户内容提取、Final Word 生成（Eval 与观测层）
参考基线: `ARCHITECTURE.md`、`STATUS.md`、`tests/README.md`、`evals/template-extraction/stage-replay.md`

---

## 1. 目标、非目标与首期策略

### 目标

将 Inspect AI（当前 `dev` 依赖已锁定 `inspect-ai==0.3.292`）作为 DocFit 统一的**评测编排、日志查看与实验对比入口**，解决三模块 Eval 入口分散、缺乏批量断点续跑和跨版本量化对比的问题。

### 首期策略：先修评分基线，再做一校可对账试点

2026-12-03 实证核查确认，当前推进批量评测的最大阻塞不是 Inspect 编排，而是**评分基线与本地数据资产尚未就绪**：

1. **三校现有模板提取 accepted Gold 均无法通过当前评分器输入校验**：
   - `01-hunau-undergraduate` 与 `03-pku-graduate` 的 `gold/fill-contract.gold.yaml` 仍使用已退役的 `docfit-template-fill-contract/v1`（且 `field_registry_ref.sha256` 与 `case.yaml` 不一致）；
   - `02-njau-undergraduate` 虽为 v2 结构，但包含当前 schema 拒绝的槽位字段定义（如 `slot_id`）。
2. **本工作区缺失部分受限资产**：`temp/manual-gold-preparation/` 缺少三份真实学生源文档，`temp/final-generation-base-packages-20260816/` 缺失 Final Word 矩阵基础包。

因此，本计划**不直接铺开三模块批量与 A/B**，而是采用**“Phase 0 修基线 → Phase 1 一校模板提取可对账试点 → Phase 2 扩三模块 → Phase 3 A/B 与微评测 → 独立决策观测站退场”**的渐进路径。

### 非目标

- **不替代产品 Agent Runtime**：产品主链路（`prepare-template`、`extract-student-content`、`generate-final`）继续基于 Claude Agent SDK + DocFit Harness + 确定性 DOCX Tool，不长出第二套 Agent runtime。
- **不替代 `pytest` 单元测试**：确定性代码逻辑、OOXML 操作、schema/hash/contract 回归继续归 `pytest`。
- **不重写现有离线评分内核**：复用 `evals/template-extraction/template_extraction_eval`、`src/docfit/evals/student_content.py` 与 `src/docfit/evals/final_generation*.py`，不破坏 `evals/template-extraction/` 的独立工程边界。
- **不以 Inspect 运行退出码代替业务质量门禁**：`inspect eval-set` 在样本质量评分失败时仍可能返回运行成功；批次是否通过必须由 DocFit 按各模块规则聚合判定。

---

## 2. 架构影响与核心设计约束

### 2.1 对整体架构的 4 个实质性影响

1. **产品运行时边界保持不动**
   - 端到端与阶段评测统一用 `model="none"` 的 Inspect Task 包装产品 CLI，完整保留 Claude Agent SDK 的 Skill 加载、`agent_home` 隔离、permission callback、structured output 与 Harness revision loop。
2. **Gold 隔离与脱敏必须在第一批真实数据上线时落地**
   - 实测 Inspect AI `0.3.292`：**`Solver` 可以读取 `state.target` 和 `state.metadata`，且两者都会被序列化写入 `.eval` 日志**；原生 `generate()` 会将输入写入模型事件；`ViewerConfig(trust_content=False)` 仅控制前端显示，不阻止原始敏感信息进入日志；现有 `evals/template-extraction/inspect_stages.py` 也已将本机绝对路径 `task_root` 写入 transcript。
   - 因此，**不能把 Gold 路径、Gold 摘要、学生正文或本机绝对路径放入 `Sample.input`、`Sample.target`、`Sample.metadata` 或 `transcript()`**。
   - 标准做法：`Sample` 只携带不敏感的 `case_id`；`@scorer` 在产物生成后，通过 **Solver 不可见的独立本地清单**按 `case_id` 解析 Gold 路径；脱敏校验必须覆盖完整 `.eval` 日志、失败异常栈以及 `inspect view bundle` 导出包。
3. **统一评测入口，但保留各模块的执行机制与发布规则**
   - **Final Word 生成**：`src/docfit/evals/final_generation.py` 现有 Eval 自行执行 `generate` 并将 `quality` 绑定同一轮 DOCX/PDF。首版让 Inspect **单次调用**现有 `eval --suite final-generation` 并直接呈现该轮报告，避免 Solver 生成一次、Scorer 又生成并评价第二份产物。
   - **门禁与矩阵规则归属 DocFit**：
     - 用户内容提取：`student-002` 为 `required`，`student-001/003` 为 `trend_only`（见 `evals/student-content-extraction/case-inventory.yaml`）；
     - Final Word 生成：3×3 矩阵仅 NJAU 三组具备质量 Gold，无 Gold 组合不能标记 `releasable=true`（见 `evals/final-generation/README.md`）；
     - 汇总报告必须保留原始 `verdict`、分母和缺失/不可评分样本，不把 `UNKNOWN` 或 `INPUT_ERROR` 吞并成普通失败或忽略项。
4. **先定义不可变运行清单（Run Manifest），再谈续跑与 A/B**
   - 仅按 `task_name/sample_id` 建目录无法隔离不同实验变体和失败重试。
   - 必须把**产品代码版本（git commit/dirty 标记）、输入 hash、实验配置、评分器版本、Gold revision** 写入不可变的 `run-manifest.json`，以清单摘要隔离运行目录与日志目录；**只有同一清单才允许续跑**。
   - 并发需同时约束任务数与每任务样本数，试点阶段从 `--max-tasks 1 --max-samples 2` 起步。
   - **A/B 范围与约束**：
     - 模型/后端对比首版直接复用 `src/docfit/app/settings.py` 现有后端与模型环境变量，固定每组后端并在 trace 中记录**实际生效的模型**；
     - Skill 对比仅限于模板提取（`src/docfit/app/student_content_fill.py` 当前明确 `skills=[]`、`disallowed_tools=[..., "Skill"]`，使用内建 `system_prompt`）。

### 2.2 自研观测站 `docfit observe` 与 SDK Transcript 隔离的解耦

- `src/docfit/observability/transcript.py` 中的 `SDKTranscriptManager` 和 `isolated_sdk_environment` 被产品运行时（如 `student_content_fill.py`）直接依赖，用于每次尝试的 `CLAUDE_CONFIG_DIR` 隔离与清理。
- 因此，**`docfit observe` Web UI 的退场必须作为独立决策**，不能一刀切删除整个 `src/docfit/observability/`；即便未来下线本地 Web UI，也必须保留并独立维护 SDK transcript 隔离与清理能力。

---

## 3. 分层修改清单

| 责任层 | 涉及路径 | 修改内容 | 所属阶段 |
| --- | --- | --- | --- |
| **Gold 基线与资产预检** | `evals/template-extraction/cases/`、`evals/` 预检脚本 | 保留历史 accepted Gold；为一校建立与当前合同兼容的新 Gold revision 并完成自比对/负例核验；新增三模块本地资产预检（缺包明确报阻塞）。 | Phase 0 |
| **安全投影与不可变运行清单** | `evals/template-extraction/inspect_stages.py`、`inspect_trace.py`（及共享工具） | 移除 transcript 中的本机绝对路径；实现 `run-manifest.json` 隔离目录与同清单续跑；实现 `Sample` 仅传 `case_id` + Scorer 独立查 Gold；补全 `.eval` 与异常栈脱敏检查。 | Phase 1 |
| **模板提取试点 Task & Gold Scorer** | `evals/template-extraction/` | 补齐 `case_id -> source` 独立清单；通过子进程封装 `run_eval.py` 为 `@scorer`（输出原始 `verdict`、总分、双视角分、8 分项、双覆盖率、失败 Top N）；接入一校真实产物对账。 | Phase 1 |
| **三模块统一接入与门禁聚合** | `evals/student-content-extraction/`、`evals/final-generation/`、`evals/` 聚合器 | 接入用户内容提取与 Final Word 生成（单次调用现有 Eval）；实现 DocFit 侧批次门禁聚合（区分 `required`/`trend_only`、有/无 Gold、`UNKNOWN`/`INPUT_ERROR`）。 | Phase 2 |
| **受控实验注入与 A/B 对比** | `src/docfit/app/agent_home.py`、`settings.py`、`cli.py`、`evals/compare_logs.py` | 固定后端并记录实际生效模型；为模板提取增加受控 `--skill-dir` 覆写；搭建基于合成/脱敏阅读包的纯语义微评测；实现 `read_eval_log` Delta 对比脚本。 | Phase 3 |
| **观测站退场评审（独立）** | `src/docfit/observability/**`、`pyproject.toml` | 独立核对实时调试/历史能力与 `inspect view` 差距；确保 `transcript.py` 隔离与清理能力不受影响后再决策是否下线 Web UI。 | 独立决策 |

---

## 4. 分阶段迁移计划、任务拆解与验收标准

> **验收分层约定**：每一阶段按四类证据分开记录，不得混淆：
> 1. **评分对账与契约（`logic/contract`）**：单测、守卫测试、原 CLI 与 Inspect 评分完全一致；
> 2. **真实回放（`real replay`）**：基于真实历史产物或固化输入的离线回放与脱敏核查；
> 3. **Agent 闭环（`E2E agent loop`）**：真实 live Agent 运行、收到 Harness 反馈并完成修订；
> 4. **最终产物验收（`product acceptance`）**：最终 DOCX、fill-contract、evidence/report 人工可用性确认。

---

### Phase 0（前置阻塞解除）：评分基线兼容与资产预检

> 详细现状实测与分步实施计划见：[inspect-ai-phase0-gold-baseline-plan.md](inspect-ai-phase0-gold-baseline-plan.md)。

**阶段目标**：在不改产品运行时的前提下，先修复独立评测工程合成基线、对齐最新 Fill Contract v2 Schema、修复 Eval 样式取证缺陷，为首期试点建立并签核兼容当前合同的 Gold revision，并落地按运行模式分级的资产预检。

> **首期试点范围（上下计划统一）**：优先推荐 **NJAU 封面（源快照 `8b2e3b15...`）**，直接复用本机现有 9 槽真实封面 Actual 双件并基于同一源快照独立准备、签核封面 Gold；若首期必须覆盖 **NJAU 整校（源快照 `d87b1a4b...`）**，则将“取得绑定整校源快照 `d87b1a4b...` 的完整真实 Actual 双件”列为 Phase 0 退出前置条件。

#### 迁移任务

- **T0.1 修复 `evals/template-extraction` 合成回归基线（S00–S13）**
  - 重新同步 S00–S13 DOCX 夹具，使独立工程 `uv run pytest -q` 恢复 177 项全绿。
- **T0.2 对齐 `fill-contract.schema.json` 与产品最新 `Fill Contract v2`**
  - 显式补充顶层 4 个与 `slotV2` 6 个可选扩展字段（保持 `additionalProperties: false`），并登记 `non_style` 槽缺 `style_contract_ref` 与零槽位样式集摘要两个边界分支。
- **T0.3 独立修复 Eval 样式取证缺陷**
  - 修复 `facts/effective_style.py` 样式取证与产品只读解析器（`src/docfit/styles/resolver.py`）的偏差，保留已审核 Gold 样式，保持与产品 Agent/Harness 物理解耦。
- **T0.4 建立首期试点 Gold Revision（候选诊断 → 人工签核 → 三项正式评分）**
  - 保留历史 accepted 快照；先以 `candidate` 跑 `run_raw_source_sentinel` 诊断，完成人工评测数据签核后再跑正式 `run_eval.py`：
    1. **自比对（Gold vs Gold）**：`status == "PASS"`、总分 `100.0`、双覆盖率 `100%`；
    2. **受控负例**（同步更新 Actual DOCX hash、`style_contract_set_digest` 及受影响控件声明）：断言 JSON `status == "FAIL"`（不仅凭退出码 `2`）且精准命中预期维度；
    3. **同源快照真实 Actual 双件**：完整跑通 `run_eval.py` 并产出可读 JSON/Markdown 报告。
- **T0.5 按“模块 × 用例 × 运行模式”分级的只读资产预检**
  - 0820 checkpoint 模式只校验自身输入；正式离线评分模式要求已签核 Gold 且显式核对 `case.yaml` 与 `approval-record.yaml` 钉住的双件摘要；三模块盘点中将缺失的学生源/Gold、Final Word 基础输入包与就绪的 NJAU quality Gold 分别报告。

#### 验收标准

| 验证维度 | 验收判据 |
| --- | --- |
| **评分对账与契约** | 1. `evals/template-extraction` 独立工程全绿（含 S00–S13、v2 扩展字段与样式取证单测）。<br>2. 人工签核后的试点 Gold revision 跑正式 `run_eval.py`：自比对 `status == "PASS"`（100 分、双覆盖率 100%）；受控负例 JSON `status == "FAIL"` 且维度精准归因。<br>3. 分模式资产预检单测通过，能准确区分就绪、按模式放行、审批摘要不匹配与缺包阻塞。 |
| **真实回放** | 1. 候选阶段 `run_raw_source_sentinel` 跑通诊断。<br>2. 正式阶段同源快照的真实 Actual DOCX + Fill Contract 双件完整走通 `run_eval.py` 并产出合法 JSON/Markdown 报告（无 `SCHEMA_INVALID` / `INPUT_ERROR`）。 |
| **Agent 闭环 / 产物验收** | 试点 Gold 人工签核属于评测数据审批，须在正式评分前完成；本阶段不涉及新 Agent 闭环与最终 Word 产品签收。 |
| **阶段退出门禁** | 合成基线全绿 + Schema 对齐 + 样式取证修复 + 试点 Gold 人工签核且三项正式结果全部通过 + 分模式预检通过。 |

---

### Phase 1（首期最小试点）：一校模板提取 Inspect 试点、隔离与脱敏上线

**阶段目标**：先将范围收敛为**一校模板提取可对账试点**，把 Gold 零泄漏、脱敏检查、不可变运行清单续跑和 CLI/Inspect 对账一次做扎实，验证通过后再横向扩展。

#### 迁移任务

- **T1.1 清理现有适配器绝对路径并落盘不可变 Run Manifest**
  - 清理 `evals/template-extraction/inspect_stages.py` 写入 transcript 的本机绝对路径（改写相对任务标识或摘要）。
  - 定义不可变的 `run-manifest.json`（包含代码版本/git SHA、输入文件 SHA256、实验配置摘要、评分器版本、Gold revision SHA256），按清单摘要隔离输出目录与 `.eval` 日志目录；明确仅在同一清单下允许续跑。
- **T1.2 Gold 零泄漏隔离与独立 Scorer 清单**
  - `Sample` 仅包含不敏感的 `case_id`（`Sample.input`、`Sample.target`、`Sample.metadata` 均不包含 Gold 路径、Gold 摘要或原始文档正文）。
  - `@scorer` 在产物生成后，从 Solver 不可见的独立本地映射清单按 `case_id` 查找对应 `case.yaml`，通过子进程调用独立 `evals/template-extraction/run_eval.py`，将 JSON 报告完整映射为 Inspect 多维 `Score`（保留原始 `verdict`、`total_score`、`protected_score`、`slot_score`、8 分项、双覆盖率、失败 Top N），且正确呈现 `FAIL`、`UNKNOWN` 和 `INPUT_ERROR` 不可评分样本。
- **T1.3 一校模板提取试点 Task + 0820 阶段隔离回归**
  - 新增模板提取试点 Task：
    - 离线评分模式（直接对已有 Actual 目录评分，用于与原 CLI 逐字段对账）；
    - 完整端到端模式（`model="none"` 调用 `docfit prepare-template` → `@scorer` 评 Gold）。
  - 扩展 0820 六单元阶段 Task：验证 `--max-tasks 1 --max-samples 2` 并发下的 `task_root` 隔离与 checkpoint 检查。（注：0820 六单元在具备同源、版本绑定且已接受的 `reference proof` 并支持逐单元 `source_entry_id + span` 核对前，不宣称其具备边界质量评分能力。）
- **T1.4 脱敏与隔离守卫测试**
  - 编写自动扫描测试，检查完整 `.eval` 日志（含 `samples`、`events`、`metadata`、`target`）、失败异常栈和 `inspect view bundle` 导出包：
    - 无本机绝对路径泄露；
    - 无 Gold 路径或 Gold 摘要出现在 `Sample.input` 或 Solver 参数中；
    - 无测试夹具中的敏感正文 sentinel 字符串或 API key。

#### 验收标准（首期退出条件）

| 验证维度 | 验收判据 |
| --- | --- |
| **评分对账与契约** | 1. 一校真实产物分别用原 `run_eval.py` 与 Inspect 试点 Task 评分，原始 `verdict`、总分、双视角分、8 分项与双覆盖率 **100% 对账一致**。<br>2. 已知失败样本（`FAIL`）和不可评分样本（`UNKNOWN` / `INPUT_ERROR`）在 `.eval` 和 `inspect view` 中准确呈现，不被吞并或误报为通过。<br>3. 脱敏与隔离守卫测试通过（覆盖完整 `.eval`、失败异常与 `inspect view bundle`）。<br>4. 全仓 `ruff`、`mypy`、`pytest` 及 `evals/template-extraction` 独立测试全绿。 |
| **真实回放** | 1. 使用一校已有真实 Actual 产物完成离线对账回放。<br>2. 人为中断一组多样本任务后，以同一 `run-manifest.json` 续跑，验证**仅重跑未完成样本**；修改配置生成新清单时，验证**不误复用旧目录/旧结果**。 |
| **Agent 闭环** | 1. 以 `--max-tasks 1 --max-samples 2` 跑通 0820 多单元真实 Agent 阶段任务，确认并发目录隔离、transcript 可见阶段耗时/工具调用/Harness feedback 与修订记录。<br>2. 在资产与凭据就绪条件下，跑通至少 1 次试点学校的完整 `prepare-template` → Gold Scorer 闭环并记录实际修订情况。 |
| **最终产物验收** | 明确标注当前仅完成评测基础设施对账，不替代学校模板人工产品签收。 |
| **首期退出门禁** | **一校真实产物用原 CLI 和 Inspect 对账一致 + 已知失败和不可评分样本正确呈现 + 中断后仅续跑同配置未完成样本 + 共享日志通过脱敏检查**。达到此门禁后才启动 Phase 2。 |

---

### Phase 2：三模块统一接入与 DocFit 侧门禁聚合

**阶段目标**：在 Phase 1 试点稳定后，将模板提取其余两校、用户内容提取与 Final Word 生成接入同一套 Inspect 规范，并由 DocFit 侧统一判定批次门禁。

#### 迁移任务

- **T2.1 补齐模板提取其余两校 Gold Revision 与 0820 Reference Proof（按需）**
  - 按 Phase 0 同样流程将剩余两校升级到兼容当前合同的新 Gold revision 并完成自比对与负例核验。
  - 若需对 0820 六单元做边界质量评分，先固化同源、版本绑定且已接受的 `reference proof`，Scorer 必须**逐单元核对 `source_entry_id + span`**，禁止仅凭单元数量和总覆盖率判通过。
- **T2.2 接入用户内容提取与 Final Word 生成 Inspect Tasks**
  - **用户内容提取**（`evals/student-content-extraction/inspect_tasks.py`）：前置资产预检；Solver 跑 `docfit extract-student-content`，Scorer 跑 `docfit eval-student-content --json`（严格脱敏，零学生正文进入 `.eval`）；保留 `student-002=required`、`student-001/003=trend_only` 标签。
  - **Final Word 生成**（`evals/final-generation/inspect_tasks.py`）：前置资产预检；**单次调用**现有 `docfit eval --suite final-generation`（不拆成两次生成），直接将该轮的 `check_status`、`generate_status`、`quality_status`、`release_status`、`releasable` 映射进 Inspect `Score`；严格区分有 quality Gold 的 NJAU 组合与无 Gold 组合。
- **T2.3 DocFit 侧批次门禁聚合器**
  - 编写聚合脚本读取 `.eval` 日志，按 DocFit 业务规则输出批次级结论：
    - 保留原始 `verdict`、样本分母、缺失/阻塞/不可评分样本数；
    - 区分 `required` 失败（阻断）与 `trend_only` 失败（记录不阻断）；
    - 不以 `inspect eval-set` 退出码 `0` 作为质量门禁通过。

#### 验收标准

| 验证维度 | 验收判据 |
| --- | --- |
| **评分对账与契约** | 1. 三模块 Inspect 评分结果与各自原生 CLI 报告逐字段对账一致；Final Word 确认单次运行只生成 1 份产物。<br>2. 批次聚合器单测覆盖：`required` 失败阻断、`trend_only` 失败不阻断、无 quality Gold 组合 `releasable=false`、`eval-set` 成功但质量失败时聚合器正确判 `FAIL`。 |
| **真实回放** | 在本地资产齐全环境下，三模块各自至少完成 1 次真实历史产物回放与脱敏扫描（缺资产时预检明确报 `BLOCKED`）。 |
| **Agent 闭环** | 模板提取三校、用户内容提取 `student-002`、Final Word `student-001-njau-complete-debug` 在资产就绪后分别完成真实闭环验证，记录实际 feedback/revision 证据。 |
| **最终产物验收** | 对 Final Word 完整运行提供生成的 DOCX 链接并标注 `release_status`/`releasable`，由人工确认最终产物状态。 |

---

### Phase 3：受控 A/B 对比、纯语义微评测与 Delta 回归报告

**阶段目标**：在三模块稳定运行的基础上，引入低成本、可复现的模型/后端与模板提取 Skill A/B 对比，以及高速纯语义微评测。

#### 迁移任务

- **T3.1 受控实验配置与 Trace 元数据**
  - **模型/后端 A/B（首版复用现有机制）**：通过 `src/docfit/app/settings.py` 现有后端与模型环境变量固定每组实验后端，确保 trace 明确记录**实际生效的 backend 与 model**（而不是只记默认配置）。
  - **模板提取 Skill A/B（仅限模板提取）**：在 `src/docfit/app/agent_home.py` 与 `prepare-template` CLI 增加受控 `--skill-dir` 覆写（强制走仓库外 staging、symlink 拒绝与 content-hash 命名），将 `skill_digest` 与 `experiment_label` 写入 trace 和 `run-manifest.json`。用户内容提取保持无 Skill 边界，不强行接入 Skill 对比。
- **T3.2 模板提取纯语义微评测（仅用合成或获准脱敏阅读包）**
  - 针对 `unit-boundary`（固化 `document_map`）与 `post-unit`（固化 `unit reading packet`），搭建使用 Inspect 原生 `model` + structured output 的轻量微评测 Task。
  - **数据安全硬约束**：首版输入必须仅使用合成夹具或经过脱敏审批的阅读包，避免原生 `generate()` 把未脱敏敏感内容写入模型事件日志。
- **T3.3 Baseline-vs-Candidate Delta 对比脚本**
  - 基于 `inspect_ai.log.read_eval_log()` 实现 `evals/compare_logs.py`：对比两份（或两组）`.eval` 日志，输出 Markdown + JSON 回归表，展示顶层与逐分项 Delta、硬门禁升降、缺失/不可评分样本变化、耗时、Token 及 Harness revision 次数变化。

#### 验收标准

| 验证维度 | 验收判据 |
| --- | --- |
| **评分对账与契约** | 1. `--skill-dir` 隔离单测通过（拒绝仓库内路径与 symlink，不同内容产生不同 `agent_home` hash）；trace 准确记录实际生效模型与 `skill_digest`。<br>2. `compare_logs.py` 单测覆盖分数 Delta、硬门禁退步高亮、缺失/不可评分样本与 `required`/`trend_only` 标注。<br>3. 纯语义微评测 `.eval` 日志通过脱敏扫描。 |
| **真实回放** | 使用两组既有 `.eval` 日志跑通 `compare_logs.py`，输出的 Delta 回归表与原始报告人工核对一致；使用合成/脱敏阅读包跑通纯语义微评测。 |
| **Agent 闭环** | 使用 `inspect eval-set`（`--max-tasks 1 --max-samples 2`）完成至少 1 轮真实 A/B 对比（例如两版模板提取 Skill 或两个固定后端），产出独立 `run-manifest.json`、两份 `.eval` 与一份 Delta 对比报告。 |
| **最终产物验收** | A/B 胜出配置在进入主干前，仍须按对应模块要求跑完真实闭环并由人工核对产物。 |

---

### 独立决策：`docfit observe` 退场评审（不绑死在迁移阶段内）

**触发前提**：Phase 1–3 在实际研发迭代中稳定运行至少 1–2 轮，且三模块 trace 均已具备脱敏后的 Inspect Transcript 投影。

#### 评审与收口清单

1. **能力差距核对**：逐项核对 `src/docfit/observability/` 提供的实时调试视图、本地历史浏览、对比视图是否已由 `inspect view` + `inspect view bundle` + `compare_logs.py` 完全覆盖。
2. **产品依赖解耦保护**：明确保留并独立维护 `src/docfit/observability/transcript.py`（`SDKTranscriptManager`、`isolated_sdk_environment` 等被产品运行时直接依赖的 SDK transcript 隔离与清理能力），若下线 Web UI，需先将其迁至中立模块（如 `src/docfit/app/` 或 `src/docfit/runtime/`）并通过全量回归。
3. **Go/No-Go 结论**：
   - **Go（退场）**：移除 `docfit observe` CLI、Web UI（`web.py`/模板/静态资源）、对应 Web 单测及不再需要的 `starlette`/`uvicorn`/`Jinja2` 依赖，并更新 `README.md`、`STATUS.md`、`tests/README.md`。
   - **No-Go（保留）**：明确冻结 Web UI 功能范围，不再与 Inspect View 重复开发评测对比特性。

---

## 5. 推进纪律

1. **先基线、再试点、后扩展**：Phase 0 的一校 Gold 兼容性未闭合前，不启动 Phase 1；Phase 1 的首期退出条件未全部达成前，不扩到三模块和 A/B。
2. **小步提交与证据分级**：每个子任务独立提交，汇报时严格区分 `logic/contract`、`real replay`、`E2E agent loop` 与 `product acceptance` 四层验证状态。
3. **结论回流**：各阶段稳定后的长期契约与入口命令回流到 `tests/README.md` 和各模块 Eval `README.md`，本计划完成后按 `docs/plans/README.md` 归档。
