# Inspect AI 全面迁移架构评估与分阶段实施计划

状态: 规划中（已按 2026-12-03 实证 Review 修订，待启动 Phase 0）
更新日期: 2026-12-03
涉及模块: 模板提取、用户内容提取、Final Word 生成（Eval 与观测层）
参考基线: `ARCHITECTURE.md`、`STATUS.md`、`tests/README.md`、`evals/template-extraction/stage-replay.md`

---

## 1. 目标、非目标与首期策略

### 目标

将 Inspect AI（当前 `dev` 依赖已锁定 `inspect-ai==0.3.292`）作为 DocFit 统一的**评测编排、日志查看与实验对比入口**，解决三模块 Eval 入口分散、缺乏批量断点续跑和跨版本量化对比的问题。

### 首期策略：先修评分基线，再做 NJAU 可对账试点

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
   - `Sample` 只携带不敏感的 `case_id`。宿主在产物发布后按 `case_id` 将独立本地清单交给离线 Scorer，Solver 和产品运行进程只获得批准的用例数据与任务目录权限。私有清单和原始报告留在共享日志目录之外。脱敏扫描覆盖完整 `.eval`、失败异常与 `inspect view bundle` 导出包。
3. **统一评测入口，但保留各模块的执行机制与发布规则**
   - **Final Word 生成**：`src/docfit/evals/final_generation.py` 现有 Eval 自行执行 `generate` 并将 `quality` 绑定同一轮 DOCX/PDF。首版让 Inspect **单次调用**现有 `eval --suite final-generation` 并直接呈现该轮报告，避免 Solver 生成一次、Scorer 又生成并评价第二份产物。
   - **门禁与矩阵规则归属 DocFit**：
     - 用户内容提取：`student-002` 为 `required`，`student-001/003` 为 `trend_only`（见 `evals/student-content-extraction/case-inventory.yaml`）；
     - Final Word 生成：3×3 矩阵仅 NJAU 三组具备质量 Gold，无 Gold 组合不能标记 `releasable=true`（见 `evals/final-generation/README.md`）；
     - 汇总报告必须保留原始 `verdict`、分母和缺失/不可评分样本，不把 `UNKNOWN` 或 `INPUT_ERROR` 吞并成普通失败或忽略项。
4. **先定义不可变运行清单（Run Manifest），再谈续跑与 A/B**
   - 仅按 `task_name/sample_id` 建目录无法隔离不同实验变体和失败重试。
   - 私有 `run-manifest.json` 固定代码提交、工作树改动摘要（或要求干净工作树）、预期样本集、输入与 Registry 摘要、实验配置、评分器版本和 Gold revision。运行与日志按清单摘要隔离，续跑需命中同一清单并验证已完成样本和其产物仍一致。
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
| **Gold 基线与资产预检** | `evals/template-extraction/`、`evals/` 预检脚本 | 修复合成夹具、试点 v2 契约和样式取证，产出同范围 Gold、真实 Actual 评分证据与按模式预检结果。 | Phase 0 |
| **安全投影与不可变运行清单** | `evals/template-extraction/inspect_stages.py`、`inspect_trace.py`（及共享工具） | 移除 transcript 中的本机绝对路径；实现 `run-manifest.json` 隔离目录与同清单续跑；实现 `Sample` 仅传 `case_id` + Scorer 独立查 Gold；补全 `.eval` 与异常栈脱敏检查。 | Phase 1 |
| **模板提取试点 Task 与 Gold Scorer** | `evals/template-extraction/` | 复用 Phase 0 的 NJAU 试点清单，以 `run_eval.py` 对账同一真实产物，向 Inspect 写入白名单内的评分和诊断字段。 | Phase 1 |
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

> **首期试点范围**优先选 **NJAU 封面（源快照 `8b2e3b15...`）**。现有 9 槽封面双件经源引用等价性核对后可作为 Actual，基于同一源快照独立准备并签核封面 Gold。若选 **NJAU 整校（源快照 `d87b1a4b...`）**，需先取得绑定该快照的完整整校 Actual 双件。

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
| **Phase 0 退出门禁** | 合成基线、试点 Schema 与样式取证通过；候选诊断符合预期，Gold 已签核且三项正式结果齐全；分模式预检通过并归档试点与证据清单。 |

**交给 Phase 1**。模板提取 Eval 提供[试点与证据清单](inspect-ai-phase0-gold-baseline-plan.md#5-交给-phase-1-的输入)。Phase 1 固定使用其中的同一 `case_id`、源文档与范围、Registry、Gold revision 和已评分 Actual。0820 checkpoint 使用自己的输入清单。学生提取与 Final Word 资产清点交给 Phase 2。

---

### Phase 1（首期最小试点）：NJAU 模板提取 Inspect 试点、隔离与脱敏上线

**阶段目标**：用 Phase 0 已验收的 NJAU 试点范围验证 Inspect 对账、隔离、脱敏与续跑。选择封面时，真实运行的完整链路指从封面原件到封面双件与评分报告。

#### 迁移任务

- **T1.1 清理现有适配器绝对路径并落盘不可变 Run Manifest**
  - 在 `inspect_stages.py`、`inspect_trace.py`、任务与 Solver 参数、异常及回执进入日志前执行脱敏，使用不敏感的用例和尝试标识。
  - 按 2.1 的私有运行清单隔离目录。同一清单内，已评分且产物可校验的样本复用，未完成样本使用独立尝试目录。若要恢复产品 checkpoint，则走产品原生校验。
- **T1.2 Gold 零泄漏隔离与独立 Scorer 清单**
  - `Sample` 仅包含不敏感的 `case_id`（`Sample.input`、`Sample.target`、`Sample.metadata` 均不包含 Gold 路径、Gold 摘要或原始文档正文）。
  - `@scorer` 在产物发布后由宿主解析 Gold，通过独立的 `evals/template-extraction/run_eval.py` 取原生 `status`、`score.total`、两视角、8 分项和双覆盖率。`FAIL` 保留有效分数，`UNKNOWN` 保留临时分数标记，`INPUT_ERROR` 读取 CLI 结构化错误码，分数和覆盖率置空。若展示失败 Top N，仅投影维度、状态和不含来源信息的匿名标识。
- **T1.3 NJAU 试点 Task 与 0820 阶段隔离回归**
  - 新增模板提取试点 Task：
    - 离线评分模式（直接对已有 Actual 目录评分，用于与原 CLI 逐字段对账）；
    - 真实运行模式（`model="none"` 调用 `docfit prepare-template`，发布本轮双件后由 `@scorer` 对照同范围 Gold）。
  - 扩展 0820 六单元阶段 Task：验证 `--max-tasks 1 --max-samples 2` 并发下的 `task_root` 隔离与 checkpoint 检查。（注：0820 六单元在具备同源、版本绑定且已接受的 `reference proof` 并支持逐单元 `source_entry_id + span` 核对前，不宣称其具备边界质量评分能力。）
- **T1.4 脱敏与隔离守卫测试**
  - 将可预期异常转为结构化安全回执。意外原生异常的日志在本地受限存放，完整解码扫描通过后才可共享。
  - 用 Inspect 日志读取器检查完整 `.eval`（含任务参数、`samples`、`events`、`metadata`、`target`）、失败异常及 `inspect view bundle` 导出包：
    - 无本机绝对路径泄露；
    - 无 Gold 路径、摘要、原始报告内容或 locator 出现在共享字段、事件、任务或 Solver 参数中；
    - 无测试夹具中的敏感正文 sentinel 字符串或 API key。

#### 验收标准（首期退出条件）

| 验证维度 | 验收判据 |
| --- | --- |
| **评分对账与契约** | 全仓与独立 Eval 回归全绿。对 Phase 0 的同一真实双件，原 CLI 与 Inspect 的状态、总分、双视角分、8 分项和双覆盖率逐字段一致。`FAIL`、`UNKNOWN`、`INPUT_ERROR` 在 `.eval` 和 Viewer 中正确呈现，完整日志、异常与 bundle 通过隔离和脱敏守卫。 |
| **真实回放** | 归档 Phase 0 已冻结双件的离线对账证据。以 `--max-tasks 1 --max-samples 2` 验证目录隔离；多样本受控中断覆盖已评分、运行中及未开始的样本，同清单只重跑未完成项，新清单使用新目录。 |
| **Agent 闭环** | 资产与凭据就绪时用 0820 真实阶段任务和选定 NJAU 试点验证本轮 trace，记录实际 feedback/revision。结论单列通过、失败或 `BLOCKED`。 |
| **最终产物验收** | `not_applicable`。本阶段验收 Inspect 评测基础设施。 |
| **Phase 1 退出门禁** | 离线对账、异常状态投影、并发隔离与续跑、日志及 bundle 脱敏、回归测试全部通过，并归档交接清单。Phase 1 的退出针对基础设施；Phase 2 按其必需用例独立验收真实闭环。 |

**交给 Phase 2**。Inspect 适配层提供运行清单及样本状态接口、可复用的续跑与脱敏投影、NJAU 原生 CLI/Inspect 对账证据、0820 checkpoint 隔离证据和 live 验证状态。后续模块分别绑定本模块的 case 输入与原生 CLI，由 DocFit 批次聚合器消费这些接口和安全投影。

---

### Phase 2：三模块统一接入与 DocFit 侧门禁聚合

**阶段目标**：沿用 Phase 1 的评测接口，将三校整校模板提取、用户内容提取与 Final Word 生成接入 Inspect，并由 DocFit 侧判定批次门禁。三个产品模块继续以各自稳定产物和合同交接。

#### 迁移任务

- **T2.1 补齐三校整校 Gold 与真实 Actual，按需准备 0820 Reference Proof**
  - 为 HUNAU 和 PKU 各自完成 Phase 0 的整校签核、自比对、负例及真实 Actual 对账。若 Phase 1 用 NJAU 封面，还须独立完成 NJAU 整校的同源 Actual 与签核 Gold，封面仍作为独立试点回归。若 Phase 1 已用 NJAU 整校，复用其验收证据。各校如触及 Phase 0 已登记的 `non_style` 或零槽位契约缺口，先补相应兼容性与回归，再验收该用例。
  - 若需对 0820 六单元做边界质量评分，先固化同源、版本绑定且已接受的 `reference proof`，Scorer 必须**逐单元核对 `source_entry_id + span`**，禁止仅凭单元数量和总覆盖率判通过。
- **T2.2 接入用户内容提取与 Final Word 生成 Inspect Tasks**
  - **用户内容提取**（`evals/student-content-extraction/inspect_tasks.py`）：前置资产预检；Solver 跑 `docfit extract-student-content`，Scorer 跑 `docfit eval-student-content --json`（严格脱敏，零学生正文进入 `.eval`）；保留 `student-002=required`、`student-001/003=trend_only` 标签。
  - **Final Word 生成**（`evals/final-generation/inspect_tasks.py`）：输入是该用例配置钉住的模板双件、Student Content Model 及其他生成输入。单次调用 `docfit eval --suite final-generation`，质量检查绑定该轮生成的 DOCX/PDF，投影 `check_status`、`generate_status`、`quality_status`、`release_status`、`releasable`。按 case 区分应有 NJAU quality Gold 却缺失的阻塞与设计上无 Gold 的组合。
- **T2.3 DocFit 侧批次门禁聚合器**
  - 以运行清单内预期的 `case_id` 与 gate 为分母，按样本合并预检回执和 `.eval`，保留原生状态与缺失、阻塞、不可评分计数。`required` 的 `FAIL`、`UNKNOWN`、`INPUT_ERROR`、缺失或 `BLOCKED` 均阻断批次质量通过。`trend_only` 结果计入报告，无 quality Gold 的组合按原生规则维持 `releasable=false`。
  - 记录三模块独立的脱敏运行证据。模板和学生提取记录 Agent trace 投影，Final Word 记录输入检查、生成、质量与发布事件。

#### 验收标准

| 验证维度 | 验收判据 |
| --- | --- |
| **评分对账与契约** | 三模块公开投影字段与各自原生 CLI 报告逐字段一致。聚合回归覆盖 `required` 的失败、不可评分、缺失和阻塞，`trend_only` 失败仍入报告，以及应有却缺 Gold 与无 Gold 两类结果。 |
| **真实回放** | 模板提取三校与学生 `student-002` 使用已有真实双件或内容模型完成离线对账。Final Word 用固定输入运行 `student-001-njau-complete-debug`，确认生成仅调用一次，质量与发布报告绑定同轮产物。三模块投影均通过脱敏扫描。 |
| **Agent 闭环** | 对三校整校模板提取和学生 `student-002` 各取得真实运行证据，记录实际发生的 feedback/revision。Final Word 走确定性生成、质量与发布验证，Agent 闭环标为 `not_applicable`。 |
| **最终产物验收** | 归档指定 Final Word 用例的 DOCX、原生发布状态及人工复核结论。产品签收按模块合同单列，只有满足原生发布条件的产物可以发布。 |
| **Phase 2 退出门禁** | 三模块真实对账、指定运行证据、脱敏、聚合及人工复核记录齐全，并建立 Phase 3 可复用的基线。缺少必需资产或证据的模块标记 `BLOCKED`，Phase 2 整体验收保持待完成。真实质量结论按各自门禁保留，准确记录的质量失败可作为改进基线。 |

**交给 Phase 3**。DocFit Eval 维护可比较的用例集、输入与 Gold 版本、评分器及投影版本、三模块基线 `.eval` 和批次门禁报告。每个模块仅向实验层提供其版本化评测接口与脱敏证据。0820 边界质量实验另需对应的签核 reference proof。

---

### Phase 3：受控 A/B 对比、纯语义微评测与 Delta 回归报告

**阶段目标**：用 Phase 2 的版本化基线验证模型/后端或模板提取 Skill 的单变量 A/B，以及独立的模板提取语义微评测。

#### 迁移任务

- **T3.1 受控实验配置与 Trace 元数据**
  - **模型/后端 A/B（首版复用现有机制）**：使用 `src/docfit/app/settings.py` 固定每组的唯一后端和模型，用独立子进程环境启动，记录实际生效配置。不符合实验声明的回退或变更标记为无效样本。
  - **模板提取 Skill A/B**：`prepare-template --skill-dir` 让 `unit-boundary` 和 `post-unit` 使用同一个仓库外 staging 机制，拒绝 symlink，以实际 staging 字节计算 `skill_digest`。清单和 checkpoint 绑定该摘要，不同 Skill 使用新任务目录。用户内容提取沿用内建 `system_prompt`。
- **T3.2 模板提取纯语义微评测（仅用合成或获准脱敏阅读包）**
  - 针对 `unit-boundary`（固化 `document_map`）与 `post-unit`（固化 `unit reading packet`），搭建使用 Inspect 原生 `model` + structured output 的轻量微评测 Task。
  - 用合成或获准脱敏的输入与独立参考结果。边界按 `source_entry_id + span` 核对，post-unit 按可判定的语义责任、范围和字段核对。参考结果只交离线评分，测试至少覆盖通过样本与预期失败样本。
- **T3.3 Baseline-vs-Candidate Delta 对比脚本**
  - 基于 `inspect_ai.log.read_eval_log()` 实现 `evals/compare_logs.py`，按 `case_id` 对账，校验用例集、输入、Gold、评分器及其他固定设置一致。不可比较的组合单独标注。输出 Markdown 和 JSON，包含评分、门禁、缺失及不可评分变化和可核验的耗时、Token、revision 数据；缺测字段置空。

#### 验收标准

| 验证维度 | 验收判据 |
| --- | --- |
| **评分对账与契约** | `--skill-dir` 隔离与实际模型/Skill 记录通过回归。对比工具正确处理分数与门禁变化、不可比较及缺失样本。两类语义微评测的正负例均命中预期，`.eval` 通过脱敏扫描。 |
| **真实回放** | 两组可比较的历史 `.eval` 生成的 Delta，人工逐项核对原生报告；选择一组输入或评分版本有差异的对照验证拒绝混比。 |
| **Agent 闭环** | 使用 `inspect eval-set`（`--max-tasks 1 --max-samples 2`）完成至少一轮真实单变量 A/B。两组各有独立 `run-manifest.json`、实际生效配置与 `.eval`，一个 Delta 报告可追溯到两组用例。 |
| **最终产物验收** | A/B 工具本身的产品签收为 `not_applicable`。采用实验配置进入主干是单独的决策，须先完成对应模块的真实闭环和人工产物验收。 |
| **Phase 3 退出门禁** | 单变量实验及对比报告可复核，微评测正负例与脱敏守卫通过，配置和版本绑定可追踪，证据归档。 |

**交给独立退场评审**。观测维护方取得 Phase 2 的三模块脱敏事件和 Phase 3 的实际使用记录、日志与 Delta 报告，据此核对旧观测站能力。退场决策与上述阶段验收各自记录。

---

### 独立决策：`docfit observe` 退场评审（不绑死在迁移阶段内）

**触发前提**：Phase 3 已退出，至少一轮实际研发迭代留下从运行、查看/导出到对比的记录，并有 Phase 2 三模块各自的脱敏事件证据。

#### 评审与收口清单

1. **能力差距核对**：逐项用实际记录检查实时调试、历史、证据访问、导出与对比，登记可替代入口以及需要保留的缺口。
2. **产品依赖核对**：定位 Web UI、legacy `convert --observation` 与 `SDKTranscriptManager`、`isolated_sdk_environment` 的调用关系。验证生产仍使用的 recorder、存储、SDK 隔离与清理路径，按调用关系决定 Web 依赖清理范围。
3. **Go/No-Go 结论**：
   - **Go（退场）**：移除 `docfit observe` CLI、Web UI、专属测试及确认无其他使用者的依赖，同步更新 `README.md`、`STATUS.md`、`tests/README.md`。
   - **No-Go（保留）**：明确冻结 Web UI 功能范围，不再与 Inspect View 重复开发评测对比特性。

**独立验收标准**。归档能力对照表及对应的用例证据、调用依赖回归和维护方确认的 Go/No-Go 结论。Go 需覆盖仍需使用的功能及运行时回归，再执行 UI 退场。No-Go 记录未覆盖项与继续保留的能力。两种结论均可关闭本次评审。

---

## 5. 推进纪律

1. **按验收证据推进**：Phase 1 消费 Phase 0 冻结试点，Phase 2 消费已验收的 Inspect 接口和对账证据，Phase 3 消费 Phase 2 版本化基线。各阶段分别记录实际完成的证据层级；必需资产或证据阻塞时标记本阶段待完成。
2. **小步提交与证据分级**：每个子任务独立提交，汇报时严格区分 `logic/contract`、`real replay`、`E2E agent loop` 与 `product acceptance` 四层验证状态。
3. **结论回流**：各阶段稳定后的长期契约与入口命令回流到 `tests/README.md` 和各模块 Eval `README.md`，本计划完成后按 `docs/plans/README.md` 归档。
