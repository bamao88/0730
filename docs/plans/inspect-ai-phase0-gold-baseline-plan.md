# Phase 0：评分基线兼容与资产预检 — 现状梳理与实施计划

状态: 规划与实证勘查完成（已按 2026-12-03 Codex 深度评审修订，未执行代码与 Gold 修改）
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
  - 整校 NJAU 源模板摘要为 `d87b1a4b...`，且**本机历史产物中尚未找到绑定整校摘要 `d87b1a4b...` 的完整真实 Actual 双件**。

### 1.5 三模块本地数据资产现状

| 模块 | 资产项 | 本机状态 | 说明 |
| --- | --- | --- | --- |
| **模板提取** | 三校原模板（`temp/manual-gold-preparation/gold/00-inputs/schools/*.docx`） | **就绪** | 含 NJAU 整校原件 `d87b1a4b...` |
| **模板提取** | `evals/fixtures/template-extraction/minimal-units-0820/` | **就绪** | 6 单元输入包，用于 checkpoint 验证 |
| **模板提取** | 9 槽 NJAU 封面真实 Actual 双件（`temp/template-image-evidence-cover-acceptance-20261002/output/`） | **就绪** | 源快照 `8b2e3b15...`，可直接做封面试点 Actual |
| **模板提取** | 整校 NJAU（`d87b1a4b...`）真实 Actual 双件 | **缺失** | 若首期要跑整校，需先生成/取得该双件 |
| **用户内容提取** | `student-001/002/003` 源文档与 Gold 包 | **缺失（BLOCKED）** | 仅阻断学生提取模式，不阻断模板提取 |
| **Final Word 生成** | `base_packages` 输入包 | **缺失（BLOCKED）** | 阻断基础包/矩阵生成 |
| **Final Word 生成** | 三份 NJAU Final Word quality Gold | **就绪** | 预检需与基础输入包分开报告 |

---

## 2. 首期试点范围决策（启动 Step 0.4 前确认）

为保证“真实 Actual DOCX + Fill Contract 双件完整走通 `run_eval.py` 并产出可读评分报告”且与上级计划门禁严格一致，提供两个明确选项：

- **方案 A（推荐默认）：首期试点定为「NJAU 封面（源快照 `8b2e3b15...`）」**
  - 直接以本机现有 9 槽 NJAU 封面真实双件作为 Actual；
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
  1. 确认 S00–S13 差异仅来自旧控件 tag 导致的 DOCX 漂移，运行 `fixtures/build_samples.py` 重新生成 27 个 DOCX（保持 YAML 与 manifest 字节一致）。
  2. 验证 `evals/template-extraction` 独立工程：`uv lock --check`、`uv run ruff check .`、`uv run mypy --strict ...`、`uv run pytest -q`（**177 passed / 0 failed**）。

### Step 0.2：对齐 `fill-contract.schema.json` 与产品最新 `Fill Contract v2`

- **动作**：
  1. 对照主仓库 `src/docfit/styles/contracts.py` 与 `src/docfit/template/artifact.py`，在 `evals/template-extraction/schemas/fill-contract.schema.json` 中显式补充顶层 4 个与 `slotV2` 6 个可选字段（保持 `additionalProperties: false`）。
  2. 在文档与测试中明确 Phase 0 支持范围（有样式槽位的标准 v2 contract），显式登记两个暂不展开的边界分支：`non_style` 槽缺少 `style_contract_ref`、以及零槽位产物的 `style_contract_set_digest` 校验。
  3. 补充契约单测，覆盖新扩展字段合法通过与未知字段仍被 `SCHEMA_INVALID` 拒绝。

### Step 0.3：独立修复 Eval 样式取证缺陷（保持与产品 Agent/Harness 隔离）

- **目标**：消除 `facts/effective_style.py` 与已验证产品只读样式解析器（`src/docfit/styles/resolver.py`）之间的取证偏差，使已审核 Gold 样式无需修改即可在自比对中通过 `slot.value_style`。
- **动作**：
  1. 定位 NJAU 25 个槽位在 `facts/effective_style.py:75` 与 `src/docfit/styles/resolver.py:196` 之间的具体取证差异（继承链、默认样式、段落/run 优先级或单位换算）。
  2. 在 `evals/template-extraction/template_extraction_eval/facts/effective_style.py` 中修复只读样式解析逻辑（优先对齐已验证的只读解析规则，同时保持 `evals/template-extraction` 不 import `docfit`、与产品 Agent/Harness 物理解耦）。
  3. 补充针对性单元测试覆盖上述样式取证场景，并重跑全量独立工程测试（确保 S00–S13 无回归）。

### Step 0.4：建立试点 Gold Revision（候选诊断 → 人工签核 → 三项正式评分）

- **顺序硬约束**：严格遵守 **候选准备与诊断 → 人工签核（评测数据审批）→ 正式 `run_eval.py` 评分**，绝不把 `candidate` 直接送入 `run_eval.py` 或伪造 `human_accepted`。
- **动作**：
  1. **保留历史快照**：完整保留既有 `cases/02-njau-undergraduate/review/accepted-2026-08-17/` 与历史 Gold 双件及 `approval-record.yaml`，以独立 revision（如新目录或带版本后缀的 revision）承载新 Gold。
  2. **候选准备与诊断**：
     - 按确认的试点范围（方案 A：NJAU 封面 `8b2e3b15...`；或方案 B：NJAU 整校 `d87b1a4b...`）补齐 canonical `slot_ref`、对齐 `field_registry_ref.sha256`、`style_contract_set_digest` 与 `w:tag`/`w:alias` 闭包；
     - 使用 `run_raw_source_sentinel` 对 `candidate` 执行候选诊断，确认无 `INPUT_ERROR` 且预期槽位失败断言准确。
  3. **人工签核（评测数据审批）**：
     - 输出清晰的复核清单（源快照摘要、槽位 `slot_ref` 映射、双件 SHA-256、候选诊断结果），经人工审核签字后更新 `case.yaml`、`fill-contract.gold.yaml` 与 `approval-record.yaml` 为正式 `accepted`。
  4. **三项正式 `run_eval.py` 核验**：
     - **正式自比对（Gold vs Gold）**：退出码 `0`，JSON 报告 `status == "PASS"`、总分 `100.0`、`responsibility_coverage == 100%`、`analysis_coverage == 100%`；
     - **正式受控负例**：构造受控修改后的 Actual（同步更新 Actual 的 DOCX SHA-256、`style_contract_set_digest` 及受影响的控件声明，避免触发 `INPUT_ERROR`），断言退出码 `2` **且** JSON 报告 `status == "FAIL"`（不能只看退出码 `2`，因为 `UNKNOWN` 也返回 `2`）且失败归因精准命中预期维度；
     - **正式真实 Actual 双件评分**：将同源快照的真实 Actual DOCX + Fill Contract 双件送入 `run_eval.py`，产出合法 JSON/Markdown 评分报告（无 `INPUT_ERROR` / `SCHEMA_INVALID`）。

### Step 0.5：落地按“模块 × 用例 × 运行模式”分级的只读资产预检

- **动作**：
  1. 新增只读预检脚本（如 `evals/preflight_assets.py`），按运行模式分别判定就绪/阻塞，不搞一刀切：
     - **0820 checkpoint 模式**：只检查 `minimal-units-0820` 自身输入包，不因缺少 Gold 阻断；
     - **试点离线正式评分模式**：校验试点原件、真实 Actual 双件、Registry hash、已签核 Gold 状态，并在 `load_case()` 之外**显式核对 `case.yaml` 与 `approval-record.yaml` 钉住的 Gold DOCX / Contract 双件摘要**；
     - **三模块全景盘点**：分别报告模板提取（三校原件、0820、试点 Gold、HUNAU/PKU `legacy_v1_pending`）、用户内容提取（`student-001/002/003` 源与 Gold 缺失 → `BLOCKED`）、Final Word 生成（`base_packages` 缺失 → `BLOCKED`，同时单独报告三份 NJAU quality Gold 就绪）。
  2. 为预检脚本补齐单测（覆盖就绪、按模式放行、缺包阻塞、审批记录双件摘要不匹配、schema 不兼容）。

---

## 4. Phase 0 验收标准

| 验证维度 | 验收判据 |
| --- | --- |
| **评分对账与契约（`logic/contract`）** | 1. `evals/template-extraction` 独立工程：`uv lock --check`、`ruff`、`mypy --strict`、`uv run pytest -q`（含修复后的 S00–S13、v2 扩展字段单测、样式取证单测）**全绿**。<br>2. 试点 Gold revision 经人工签核后，正式 `run_eval.py` 自比对：`status == "PASS"`、总分 `100.0`、双覆盖率 `100%`。<br>3. 受控修改负例（同步更新 Actual hash/摘要/控件声明）跑 `run_eval.py`：断言 JSON `status == "FAIL"` 且精准命中预期维度（不仅凭退出码 `2` 判定）。<br>4. `evals/preflight_assets.py` 单测全绿，能按运行模式准确区分“0820 checkpoint 就绪”、“试点离线评分就绪”、“审批摘要不匹配拦截”、“学生/Final Word 输入包缺失阻塞”及“NJAU quality Gold 就绪”。 |
| **真实回放（`real replay`）** | 1. 候选阶段：`run_raw_source_sentinel` 对 `candidate` 跑通诊断，返回 `FAIL` 与预期槽位失败断言（无 `INPUT_ERROR`）。<br>2. 正式阶段：同源快照的真实 Actual DOCX + Fill Contract 双件完整走通 `run_eval.py`，产出可读的 JSON 与 Markdown 评分报告（无 `SCHEMA_INVALID` / `INPUT_ERROR`）。 |
| **Agent 闭环（`E2E agent loop`）** | 本阶段不跑新 live Agent 闭环（标注 `not_applicable`；若选用方案 B 且缺少整校真实 Actual 双件，则取得整校双件为进入 Step 0.4 正式验收的前置条件）。 |
| **最终产物验收（`product acceptance`）** | 试点新 Gold revision 的人工签核属于评测数据审批，必须在正式 `run_eval.py` 验收前完成并写入 `approval-record.yaml`；不冒充最终学校模板或最终 Word 的产品签收。 |
| **Phase 0 退出门禁** | 合成基线 177 全绿 + Schema 兼容最新 v2（含边界分支登记） + Eval 样式取证修复 + 试点 Gold 人工签核且三项正式结果通过（自比对 100 分 / 受控负例 `status == "FAIL"` / 同源真实 Actual 双件出可读报告） + 分模式预检通过。满足后方可进入 Phase 1。 |
