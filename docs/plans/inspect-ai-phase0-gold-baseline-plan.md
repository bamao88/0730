# Phase 0：评分基线兼容与资产预检 — 现状梳理与实施计划

状态: 规划与实证勘查完成（未执行代码与 Gold 修改，待确认启动）
更新日期: 2026-12-03
上级计划: [inspect-ai-evaluation-migration-plan.md](inspect-ai-evaluation-migration-plan.md)
目标范围: 修复模板提取离线评分基线、对齐最新 Fill Contract v2 Schema、建立一校兼容 Gold Revision、落地三模块只读资产预检

---

## 1. 现状梳理（2026-12-03 实测实证）

在动任何代码或 Gold 文件前，对 `evals/template-extraction` 独立工程、三校 Gold、最新产品 Actual 产物及本地受限资产执行了只读探测，证实当前存在 **4 类阻塞性事实**：

### 1.1 `evals/template-extraction` 自身合成回归套件已失修

- **实测命令**：`cd evals/template-extraction && uv run pytest -q`
- **实测结果**：**36 failed, 141 passed**。
- **直接原因**：合成夹具 `fixtures/S00-minimal-pass/actual-template.docx` 等文件的实际 SHA-256（`1d5b5984...`）与对应 contract 中记录的 `template_sha256`（`862bac2b...`）不一致，导致 `run_eval.py` 直接返回 `INPUT_ERROR / HASH_MISMATCH`（退出码 `3`）。
- **结论**：必须先修绿 `evals/template-extraction` 自身的 S00–S13 回归基线，否则无法确认评分器本身是否健康。

### 1.2 评分器 Schema 与最新产品 Actual 产物存在字段漂移

- **实测对象**：最新真实模板提取产物 `temp/template-image-evidence-cover-acceptance-20261002/output/fill-contract.yaml` vs `evals/template-extraction/schemas/fill-contract.schema.json`。
- **实测结果**：报 **10 个 `SCHEMA_INVALID` 错误**（Schema 中顶层与 `slotV2` 均设置了 `additionalProperties: false`）：
  - **顶层未声明的 4 个产品新增字段**（来自 style-property closure 线）：
    - `profile_registry_digest`
    - `school_observation_set_digest`
    - `school_style_candidates`
    - `known_school_style_gaps`
  - **每个 `slot` 未声明的 6 个产品新增字段**：
    - `handling`
    - `property_profile_ref`
    - `provenance`
    - `span_ref`
    - `style_role_id`
    - `style_role_type`
- **结论**：若只升级 Gold 而不把 `fill-contract.schema.json` 同步到产品最新 `Fill Contract v2`，最新 `prepare-template` 产出的 Actual 产物仍会被评分器拒之门外。

### 1.3 三校现有 Accepted Gold 自比对全部返回 `INPUT_ERROR`

| 学校 Case | 实测退出码 & 错误码 | 根因定位 | 升级复杂度 |
| --- | --- | --- | --- |
| `01-hunau-undergraduate` | `3` / `CONTRACT_MISMATCH` | `gold/fill-contract.gold.yaml` 仍为已退役的 `docfit-template-fill-contract/v1`，缺少 `styles` / `style_contract_set_digest` / `slot_ref`，且 `field_registry_ref.sha256` 为旧值 `6928e374...`（`case.yaml` 已是 `e139059b...`） | 高（需从 v1 重建 v2 样式合同） |
| **`02-njau-undergraduate`** | `3` / `SCHEMA_INVALID` | **已是 v2 结构**（已有 `regions`、`styles`、`style_contract_set_digest`）；实测 50 个错误全部来自 25 个 slot 使用旧字段 `slot_id` 而缺少 `slot_ref`，外加 `field_registry_ref.sha256` 需对齐 | **最低（推荐作为首期试点）** |
| `03-pku-graduate` | `3` / `CONTRACT_MISMATCH` | 同 HUNAU，停留在已退役的 `v1`，Registry sha256 为旧值 `6928e374...` | 高（需从 v1 重建 v2 样式合同） |

> **关键机制核实（`markers.py`）**：`template_extraction_eval/markers.py` 校验 DOCX Word Content Control 闭包时，比对的是 `slot.locator.value`（`w:tag`）与 `slot.field_id`（`w:alias`），并不强制 `w:tag` 等于 `slot_ref`。因此升级 NJAU 的 `slot_ref`（绑定原始模板 `source_entry_id + extent + source_snapshot_sha256 + field_id`）时，无需破坏 `gold/final-template.gold.docx` 已有的人工审核内容与批注，只需保证 `locator.value` 与 DOCX 内 `w:tag` 闭环一致。

### 1.4 三模块本地数据资产可用性盘点

| 模块 | 资产项 | 当前本机状态 | 备注 |
| --- | --- | --- | --- |
| **模板提取** | 三校原始输入模板 (`temp/manual-gold-preparation/gold/00-inputs/schools/*.docx`) | **就绪**（HUNAU 36KB / NJAU 98KB / PKU 728KB） | 可直接用于 NJAU `source_entry_id` 映射与 raw source sentinel 负例核验 |
| **模板提取** | `evals/fixtures/template-extraction/minimal-units-0820/` | **就绪**（6 单元输入包） | 用于阶段 checkpoint 与并发隔离验证 |
| **模板提取** | 历史真实 Actual 产物（如 `temp/template-image-evidence-cover-acceptance-20261002/output/` 等） | **就绪** | 可直接用于验证最新 Actual Fill Contract 能否通过评分器输入校验 |
| **用户内容提取** | `temp/manual-gold-preparation/student-content-real-student-001/002/003.docx` 及 `gold/20-student-assets/` | **缺失（BLOCKED）** | 预检脚本需明确报 `missing_local_assets` |
| **Final Word 生成** | `temp/final-generation-base-packages-20260816/` | **缺失（BLOCKED）** | 预检脚本需明确报 `missing_local_assets` |

---

## 2. Phase 0 实施计划（4 个有序步骤）

> **试点学校选择**：首选 **`02-njau-undergraduate`**，原因：已有 v2 样式合同与 `style_contract_set_digest`、距离当前评分器 schema 最近、本机原始源模板就绪，能以最小成本跑通“自比对 PASS + 负例 FAIL + 真实 Actual 可评分”的完整基线。

### Step 0.1：修复 `evals/template-extraction` 自身合成回归基线（S00–S13）

- **目标**：让独立评分工程自身先恢复全绿，证明评分器本身无坏损。
- **动作**：
  1. 排查 `evals/template-extraction/fixtures/S00–S13` 发生 `HASH_MISMATCH` 的具体原因（检查 `git log` / `fixtures/build_samples.py` 是否因 DOCX 重建或 schema 升级导致 contract hash 漂移）。
  2. 使用 `fixtures/build_samples.py` 重新同步 S00–S13 的 DOCX 与 contract hash（不放松任何 hash 校验）。
  3. 验证 `cd evals/template-extraction && uv run pytest -q`、`uv run ruff check .`、`uv run mypy --strict ...`、`uv lock --check` 全绿。

### Step 0.2：同步 `fill-contract.schema.json` 以兼容产品最新 `Fill Contract v2`

- **目标**：消除评分器 schema 与产品最新 `prepare-template` 输出之间的字段漂移，同时保持 `additionalProperties: false` 的严格校验。
- **动作**：
  1. 核对主仓库当前 Fill Contract v2 权威定义（`src/docfit/styles/contracts.py` / `src/docfit/template/artifact.py`），确认顶层 4 个字段与 `slotV2` 6 个字段的精确类型和可选性。
  2. 在 `evals/template-extraction/schemas/fill-contract.schema.json` 中显式补充这些可选字段定义（不把 `additionalProperties` 放宽为 `true`）。
  3. 新增契约单测：覆盖“含 style-property closure 扩展字段的 Fill Contract v2 合法通过”和“未知非法字段仍被 `SCHEMA_INVALID` 拒绝”。
  4. 用一份本地真实最新 Actual 产物（如 `temp/template-image-evidence-cover-acceptance-20261002/output/fill-contract.yaml`）验证 `load_fill_contract()` 不再报 `SCHEMA_INVALID`。

### Step 0.3：建立 `02-njau-undergraduate` 兼容当前合同的新 Gold Revision

- **合规红线**：
  - **绝不原地销毁历史 accepted Gold**：保留原 `2026-08-17` accepted 快照与 `approval-record.yaml`。
  - **绝不伪造 `human_accepted`**：机器迁移生成的新 revision 必须如实记录迁移来源与状态；在人工复核签字前，先以明确标记的新 revision 完成自比对/负例技术核验，人工复核通过后再晋升为正式 `accepted`。
- **动作**：
  1. 确定 revision 目录/版本组织方式（例如保留旧 `gold/` 只读留档，或在 `cases/02-njau-undergraduate/` 下按 `revisions/` 或新 case 目录建立 `r2` 兼容版本，避免破坏历史 hash 追溯）。
  2. 基于本机原模板 `njau-undergraduate__source-template.docx` 建立初始源对象清单，将 NJAU Gold 的 25 个槽位从旧 `slot_id` 精确映射到 canonical `slot_ref`（`source_entry_id=...;extent=...;source_snapshot_sha256=...;field_id=...`）。
  3. 同步 `field_registry_ref.sha256` 到当前 `content-fields-v0.5.yaml`（`e139059b...`），核对 `responsibility_policy`、`style_contract_set_digest`、`template_sha256` 与 `w:tag`/`w:alias` 标记闭包。
  4. 执行三项强制核验：
     - **自比对（Gold vs Gold）**：`run_eval.py` 返回退出码 `0`、`verdict == PASS`、总分 `100.0`、`responsibility_coverage == 100%`；
     - **已知负例 1（原始未清理模板哨兵）**：以 `njau-undergraduate__source-template.docx` 对比新 Gold revision，返回 `FAIL`（退出码 `2`，无 `INPUT_ERROR`），槽位维度全部准确报缺失；
     - **已知负例 2（受控破坏样本）**：篡改一处 protected 文本或删掉一个槽位，返回 `FAIL` 且精准归因到对应维度。

### Step 0.4：建立三模块只读资产预检入口（`preflight`）

- **目标**：在任何 Inspect Task 启动前，一键检查三模块本地资产与评分基线状态，缺包明确报 `BLOCKED` 而非静默跳过或中途炸错。
- **动作**：
  1. 新增只读预检脚本（如 `evals/preflight_assets.py`），输出机器可读 JSON 与人工可读摘要，检查项包括：
     - **模板提取**：三校原模板存在性 + SHA-256、`case.yaml` 与 Gold revision 是否通过 `contracts.py` 预检、0820 六单元输入包完整性；
     - **用户内容提取**：读取 `evals/student-content-extraction/case-inventory.yaml`，检查 `student-001/002/003` 源 DOCX、Registry、Gold 包及 hash（缺失报 `BLOCKED: missing_local_assets`）；
     - **Final Word 生成**：检查 `base_packages` 目录、NJAU quality gold 与 case 配置（缺失报 `BLOCKED: missing_local_assets`）。
  2. 为预检脚本补齐单元测试（覆盖全就绪、部分缺失、hash 不匹配、schema 不兼容四种状态）。

---

## 3. Phase 0 验收标准

| 验证维度 | 验收判据 |
| --- | --- |
| **评分对账与契约（`logic/contract`）** | 1. `evals/template-extraction` 独立工程：`uv lock --check`、`uv run ruff check .`、`uv run mypy --strict ...`、`uv run pytest -q`（含 S00–S13 全部用例及新增 v2 扩展字段用例）**全绿**。<br>2. `02-njau-undergraduate` 新 Gold revision 自比对返回 `PASS`（退出码 `0`，100 分，双覆盖率 100%）；受控负例返回 `FAIL`（退出码 `2`，精准归因，无 `INPUT_ERROR`）。<br>3. `evals/preflight_assets.py` 单元测试通过，在当前本机运行能准确报告：模板提取 NJAU 就绪（HUNAU/PKU 标注 `legacy_v1_pending`），用户内容提取与 Final Word 标注 `BLOCKED: missing_local_assets`。 |
| **真实回放（`real replay`）** | 1. `njau-undergraduate__source-template.docx` 对比 NJAU 新 Gold revision 跑通诊断哨兵，返回 `FAIL`（无 `INPUT_ERROR`）。<br>2. 至少 1 份最新产品产出的真实 `fill-contract.yaml`（如 `temp/template-image-evidence-cover-acceptance-20261002/output/`）通过 `load_fill_contract()` 校验，无 `SCHEMA_INVALID`。 |
| **Agent 闭环（`E2E agent loop`）** | 本阶段不跑新 live Agent 闭环（标注 `not_applicable`）。 |
| **最终产物验收（`product acceptance`）** | NJAU 新 Gold revision 在机器迁移完成后提交人工复核清单（展示 25 个 `slot_id -> slot_ref` 映射与 diff），经人工确认后方晋升为正式 `accepted`。 |
| **Phase 0 退出门禁** | 独立 Eval 工程全绿 + Schema 兼容最新产品 Actual + NJAU 新 Gold revision 自比对 PASS 且负例 FAIL + 资产预检可准确识别就绪与阻塞模块。满足后方可进入 Phase 1。 |

---

## 4. 风险与需提前确认的事项

1. **NJAU 新 Gold revision 的存放策略**：建议保留旧 `cases/02-njau-undergraduate/review/accepted-2026-08-17/` 与原 `gold/` 备份，不在未复核前直接覆写历史 accepted 状态；具体是采用同目录 `gold-v2/` 还是独立 `cases/02-njau-undergraduate-v2/`，在 Step 0.3 启动前确认。
2. **S00–S13 失修原因需先查明再重建**：在 Step 0.1 运行 `fixtures/build_samples.py` 前，先核查 git 历史确认 `actual-template.docx` 为何 hash 变化，避免掩盖真实代码 bug。
3. **本机缺失的学生源文档与 Final Word 基础包**：Phase 0 不强求恢复这两份受限数据（由预检明确报 `BLOCKED`），确保不阻塞 Phase 1 的一校模板提取 Inspect 试点；待进入 Phase 2 前再补齐本地受限资产。
