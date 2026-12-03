# Phase 0：评分基线兼容与资产预检 — 现状梳理与实施计划

状态: 实施中，NJAU 封面 Gold r1 待签核
更新日期: 2026-12-03
上级计划: [inspect-ai-evaluation-migration-plan.md](inspect-ai-evaluation-migration-plan.md)
目标范围: 修复合成回归基线、对齐 Fill Contract v2 Schema、修复 Eval 样式取证、建立并签核首期试点 Gold Revision、落地按运行模式分级的资产预检

---

## 1. 现状梳理（2026-12-03 实证复核）

在动任何代码或 Gold 文件前，对 `evals/template-extraction` 独立工程、三校 Gold、最新产品 Actual 产物及本地受限资产执行了只读探测与临时副本验证，证实当前存在 **5 类阻塞性事实**：

### 1.1 `evals/template-extraction` 自身合成回归套件失修（可立即修复）

- **实测结果**：`cd evals/template-extraction && uv run pytest -q` 为 **36 failed, 141 passed**；`S00-minimal-pass` 返回 `INPUT_ERROR / HASH_MISMATCH`（提交中的 DOCX 仍含旧控件 tag）。
- **验证结论**：在临时副本中运行现有 `fixtures/build_samples.py` 后，**177 项测试全部通过**，仅 27 个 DOCX 发生变化，YAML 和 manifest 字节一致。该阻塞可直接修复。

### 1.2 评分器 Schema 与产品最新 `Fill Contract v2` 存在漂移

- **实测结果**：用 `evals/template-extraction/schemas/fill-contract.schema.json` 校验本地真实 9 槽 NJAU 封面产物（`temp/template-image-evidence-cover-acceptance-20261002/output/fill-contract.yaml`）报 **10 个 `SCHEMA_INVALID` 错误**（`additionalProperties: false`）：
  - 顶层未声明 4 个字段：`profile_registry_digest`、`school_observation_set_digest`、`school_style_candidates`、`known_school_style_gaps`；
  - 每个 `slot` 未声明 6 个字段：`handling`、`property_profile_ref`、`provenance`、`span_ref`、`style_role_id`、`style_role_type`。
- **额外已知边界分支（Phase 0 显式登记，不掩盖）**：
  1. `non_style` 槽位缺少 Eval 当前必填的 `style_contract_ref`（`src/docfit/template/artifact.py:1563` vs `fill-contract.schema.json:300`）；
  2. 真实 NJAU 零槽位产物的 `style_contract_set_digest` 会被 Eval 拒绝（`contracts.py:508`）。

### 1.3 Eval 自身样式取证存在缺陷（NJAU 自比对仅得 90 分）

- **实测结果**：保留 `02-njau-undergraduate` 原 Gold DOCX 字节，在临时目录补入探针 `slot_ref`、对齐 Registry 并隔离人工签核门禁做自比对，结果为 **`FAIL / 90.0`**（双覆盖率均为 100%，25 个槽位全部报 `slot.value_style` 失败）。
- **根因定位**：`evaluators/slots.py:349` 会同时用 `facts/effective_style.py:75` 核对 Gold 控件与 Actual 控件样式；而产品只读样式解析器（`src/docfit/styles/resolver.py:196`）用旧 locator 读取这 25 个槽位时，声明样式值全部匹配。
- **结论**：这是 **Eval 样式取证缺陷**，不能通过篡改已审核的 Gold 样式来绕过；必须作为独立步骤先修 Eval 样式取证。

### 1.4 候选门禁顺序与真实 Actual 源快照对齐问题

- **候选门禁机制**：`contracts.py:784` 的 `load_eval_inputs()` 明确拒绝 `candidate` 状态（返回 `GOLD_NOT_ACCEPTED`），而 `sentinel.py:83` 的 `run_raw_source_sentinel()` 支持对 `candidate` 执行诊断（`diagnostic_only=true`）。因此顺序必须是：**候选诊断 → 人工签核（评测数据审批）→ 正式 `run_eval.py` 评分**。
- **源快照对齐缺口**：`alignment.py:154` 按完整 `slot_ref`（包含 `source_snapshot_sha256`）精确对齐。
  - 本机现有真实 Actual 产物（`temp/template-image-evidence-cover-acceptance-20261002/output/`）是 **9 槽 NJAU 封面**，源快照摘要为 `8b2e3b15...`；
  - 用当前初始化入口重建同一封面清单得到摘要 `3ba3d3b9...`，历史发布记录为 `d9a8571e...`。两份清单均能解析历史 Actual 的 9 个槽。20 个 Word 片段的对象 ID、定位、源和对象字符范围及文本逐一相同，记录的 fingerprint 字段有变化。对照回执绑定两份清单和 Actual 双件；
  - 整校 NJAU 源模板摘要为 `d87b1a4b...`，且**本机历史产物中尚未找到绑定整校摘要 `d87b1a4b...` 的完整真实 Actual 双件**。

### 1.5 三模块本地数据资产现状

| 模块 | 资产项 | 本机状态 | 说明 |
| --- | --- | --- | --- |
| **模板提取** | 三校原模板（`temp/manual-gold-preparation/gold/00-inputs/schools/*.docx`） | **就绪** | 含 NJAU 整校原件 `d87b1a4b...` |
| **模板提取** | `evals/fixtures/template-extraction/minimal-units-0820/` | **就绪** | 6 单元输入包，用于 checkpoint 验证 |
| **模板提取** | 9 槽 NJAU 封面真实 Actual 双件（`temp/template-image-evidence-cover-acceptance-20261002/output/`） | **源引用等价性已核验** | 源快照 `8b2e3b15...`，正式评分等待封面 Gold 人工签核 |
| **模板提取** | 整校 NJAU（`d87b1a4b...`）真实 Actual 双件 | **缺失** | 若首期要跑整校，需先生成/取得该双件 |
| **用户内容提取** | `student-001/002/003` 源文档与 Gold 包 | **缺失（BLOCKED）** | 仅阻断学生提取模式，不阻断模板提取 |
| **Final Word 生成** | `base_packages` 输入包 | **缺失（BLOCKED）** | 阻断基础包/矩阵生成 |
| **Final Word 生成** | 三份 NJAU Final Word quality Gold | **就绪** | 预检需与基础输入包分开报告 |

---

## 2. 首期试点范围

本轮已选择方案 A，NJAU 封面。三项正式评分均在该范围内验收。方案 B 保留为整校评测的条件说明。

- **方案 A（推荐默认）：首期试点定为「NJAU 封面（源快照 `8b2e3b15...`）」**
  - 先核对本机现有 9 槽 NJAU 封面真实双件的源引用等价性，通过后用作正式 Actual；
  - 基于同一封面源快照 `8b2e3b15...` 和范围独立准备、诊断并经人工签核一份封面 Gold revision；
  - 无需等待整校真实生成闭环，Phase 0 与 Phase 1 可在最短路径内达到完整三项正式结果（自比对 100 分 + 受控负例 `status == "FAIL"` + 真实 Actual 双件正式评分报告）。
- **方案 B（备选）：首期试点覆盖「NJAU 整校（源快照 `d87b1a4b...`）」**
  - 保留 NJAU 整校 25 槽范围升级与签核；
  - **必须将“取得绑定整校源快照 `d87b1a4b...` 的完整真实 Actual 双件（`final-template.docx` + `fill-contract.yaml`）”列为 Phase 0 退出前置条件**，不得用封面 Actual 替代整校真实回放验收。

> 无论选方案 A 还是方案 B，Step 0.1、Step 0.2、Step 0.3 与 Step 0.5 均完全相同且可先行推进。

---

## 3. Phase 0 实施计划（5 个有序步骤）

### Step 0.1：修复 `evals/template-extraction` 合成基线（S00–S13）

- **动作**：
  1. 在临时副本运行 `fixtures/build_samples.py`，核对差异后同步 27 个重新生成的 DOCX。保持 YAML、manifest 与原有哈希校验。
  2. 按[独立工程验证命令](../../evals/template-extraction/README.md#运行)运行 lock、Ruff、mypy 和 pytest，确认当前 177 项测试全部通过。Step 0.2 和 Step 0.3 新增用例后按完整套件判定。

### Step 0.2：对齐 `fill-contract.schema.json` 与产品最新 `Fill Contract v2`

- **动作**：
  1. 对照主仓库 `src/docfit/styles/contracts.py` 与 `src/docfit/template/artifact.py`，在 `evals/template-extraction/schemas/fill-contract.schema.json` 中显式补充顶层 4 个与 `slotV2` 6 个可选字段（保持 `additionalProperties: false`）。
  2. Phase 0 支持非空且每个槽位都有样式引用的 v2 合同。单独登记 `non_style` 槽缺少 `style_contract_ref` 与零槽位样式集摘要两类待兼容分支。
  3. 补充契约单测，覆盖新扩展字段合法通过与未知字段仍被 `SCHEMA_INVALID` 拒绝。

### Step 0.3：独立修复 Eval 样式取证缺陷（保持与产品 Agent/Harness 隔离）

- **目标**：消除 `facts/effective_style.py` 与已验证产品只读样式解析器（`src/docfit/styles/resolver.py`）之间的取证偏差，使已审核 Gold 样式无需修改即可在自比对中通过 `slot.value_style`。
- **动作**：
  1. 用历史 NJAU 25 槽和真实 NJAU 封面 9 槽作回归对照，核对字体与字符间距等缺失属性，以及整校两处 20 pt 被读成 24 pt 的行距差异，保留原 Word 和已审核的样式值。
  2. 在 `evals/template-extraction/template_extraction_eval/facts/effective_style.py` 中修复只读样式解析逻辑（优先对齐已验证的只读解析规则，同时保持 `evals/template-extraction` 不 import `docfit`、与产品 Agent/Harness 物理解耦）。
  3. 补充取证回归，覆盖一致的样式通过和受控样式变更被检出，并重跑全量独立工程测试。

### Step 0.4：建立试点 Gold Revision（候选诊断 → 人工签核 → 三项正式评分）

- **顺序硬约束**：严格遵守 **候选准备与诊断 → 人工签核（评测数据审批）→ 正式 `run_eval.py` 评分**，绝不把 `candidate` 直接送入 `run_eval.py` 或伪造 `human_accepted`。
- **动作**：
  1. **保留历史快照**：完整保留既有 `cases/02-njau-undergraduate/review/accepted-2026-08-17/` 与历史 Gold 双件及 `approval-record.yaml`，以独立 revision（如新目录或带版本后缀的 revision）承载新 Gold。
  2. **候选准备与诊断**：
     - 从选定原件、适用的学校要求和同范围人工复核证据独立建立 Gold，逐项复核应保留内容、槽位及样式。已有真实 Actual 只用于评分对照，禁止复制其判断充作 Gold；
     - 锁定原件 SHA-256、初始清单摘要和源对象顺序版本，逐槽将 `source_entry_id + span` 解析回同一初始清单后机械生成 `slot_ref`。同时核验 Registry、样式集摘要及 Eval 的 `w:tag`/`w:alias` 闭包；
     - 使用 `run_raw_source_sentinel` 对 `candidate` 执行候选诊断，确认无 `INPUT_ERROR` 且预期槽位失败断言准确。
  3. **人工签核（评测数据审批）**：
     - 提交源范围、逐槽映射、保留内容与样式审查清单及候选诊断。人审通过后将 case 与合同登记为 `accepted`，再以正式双件的最终 SHA-256 完成签核记录和 case 绑定。
  4. **三项正式 `run_eval.py` 核验**：
     - **正式自比对（Gold vs Gold）**：退出码 `0`，JSON 报告 `status == "PASS"`、总分 `100.0`、`responsibility_coverage == 100%`、`analysis_coverage == 100%`；
     - **正式受控负例**：构造受控修改后的 Actual（同步更新 Actual 的 DOCX SHA-256、`style_contract_set_digest` 及受影响的控件声明，避免触发 `INPUT_ERROR`），断言退出码 `2` **且** JSON 报告 `status == "FAIL"`（不能只看退出码 `2`，因为 `UNKNOWN` 也返回 `2`）且失败归因精准命中预期维度；
     - **正式真实 Actual 双件评分**：核验 Actual 与 Gold 的原件、范围、初始清单和 Registry 绑定。若历史 Actual 与当前初始清单摘要不同，保留两侧证据，逐槽验证同一 `source_entry_id + span` 及其 Word 片段等价并记录结果。错源、错范围或无法证明引用等价时报告输入阻塞，改用有足够证据的真实 Actual。通过预检后用 `run_eval.py` 产出合法 JSON/Markdown 报告，槽位覆盖、字段和样式差异按原评分规则记录。

### Step 0.5：落地按“模块 × 用例 × 运行模式”分级的只读资产预检

- **动作**：
  1. 新增只读预检脚本（如 `evals/preflight_assets.py`），按运行模式分别判定就绪/阻塞，不搞一刀切：
     - **0820 checkpoint 模式**：只检查 `minimal-units-0820` 自身输入包，不因缺少 Gold 阻断；
     - **试点离线正式评分模式**：按试点清单校验 Step 0.4 的源绑定、真实 Actual 双件、Registry 及已签核 Gold，并在 `load_case()` 之外显式核对 `case.yaml` 与 `approval-record.yaml` 所记录的 Gold 双件摘要；
     - **三模块全景盘点**：按清单分别报告模板提取（试点与三校整校分别记状态、0820 单列）、用户内容提取（按 `required` 和 `trend_only` 保留各用例状态）、Final Word 生成（矩阵输入包、具名用例输入包、应有 quality Gold 和无 Gold 组合分别报告）。
  2. 为预检脚本补齐单测（覆盖就绪、按模式放行、缺包阻塞、审批记录双件摘要不匹配、schema 不兼容）。

---

## 4. Phase 0 验收标准

| 验证维度 | 验收判据 |
| --- | --- |
| **评分对账与契约（`logic/contract`）** | 1. 独立工程 lock、Ruff、mypy、pytest 全绿，覆盖 S00–S13、严格 v2 Schema 和样式取证。<br>2. 签核后的 Gold 自比对 `PASS`、100.0 分、双覆盖率 100%。<br>3. 受控负例在输入闭包通过后得 `FAIL`，命中预期维度及断言。<br>4. 预检按模式验证就绪，并覆盖错源、错范围、不可解析的源引用、审批摘要不符及缺包等阻塞。 |
| **真实回放（`real replay`）** | 1. 候选阶段：`run_raw_source_sentinel` 对 `candidate` 跑通诊断，返回 `FAIL` 与预期槽位失败断言（无 `INPUT_ERROR`）。<br>2. 正式阶段：同源快照的真实 Actual DOCX + Fill Contract 双件完整走通 `run_eval.py`，产出可读的 JSON 与 Markdown 评分报告（无 `SCHEMA_INVALID` / `INPUT_ERROR`）。 |
| **Agent 闭环（`E2E agent loop`）** | `not_applicable`。若选用方案 B，由产品流程提供整校真实双件，作为 Step 0.4 的输入。 |
| **最终产物验收（`product acceptance`）** | `not_applicable`。Gold 的人工签核记录在评测数据审批材料中。 |
| **Phase 0 退出门禁** | 独立套件全绿、试点 v2 契约和样式取证验证通过、候选哨兵结论符合预期、Gold 已签核且三项正式结果齐全、分模式预检通过，并归档供 Phase 1 复用的试点与证据清单。 |

## 5. 交给 Phase 1 的输入

由模板提取 Eval 维护一份本地试点清单，包含 `case_id`、来源范围、源 DOCX 与可选要求的摘要、初始清单身份、Registry 和评分器版本、已签核 Gold revision 及双件摘要、冻结的真实 Actual 双件摘要、三项原生评分报告和相应预检结果。Phase 1 的离线对账使用该 Actual，真实运行模式使用同一原件与范围并生成本轮 Actual。0820 checkpoint 另用自己的输入清单。Gold 清单与报告只交给离线 Scorer，学生提取和 Final Word 资产状态随预检报告进入 Phase 2。

## 6. 本轮实施证据

- 独立 Eval 已恢复合成回归，并核对真实封面 Actual 合同的 Schema、摘要、控件和样式。样式分析同时用历史整校合同的 25 槽作回归对照。两次取证均使用原始双件。
- 本地试点清单、初始清单、源引用等价回执和候选哨兵报告位于 `.tmp/inspect-ai-phase0-njau-cover-evidence/`。候选哨兵得到预期 `FAIL`，32 条槽位断言失败，268 条保留断言通过。Word 原生批注和填写观察记录见本地 `evals/template-extraction/cases/02-njau-undergraduate-cover/review/checklist.md`。
- 使用 `uv run python evals/preflight_assets.py --mode checkpoint` 检查 0820，使用 `--mode all` 盘点三模块。`--mode offline-score` 校验冻结的封面试点。需要指定本地清单时传 `--pilot`。签核前该模式应报告 `pending_human_review`。
- 正式自比对、受控负例和真实 Actual 评分均待 Gold 签核。签核后在 Phase 0 内完成核验与归档。
