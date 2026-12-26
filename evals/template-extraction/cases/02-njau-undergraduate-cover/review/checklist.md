# 南京农业大学本科论文封面 r1 审核清单

本候选用于独立封面的模板提取评测。请在 Word 打开[带批注的候选](../gold/final-template.gold.docx)，对照原件核对封面职责、八个填写位置及其值样式。当前状态为 `candidate_pending_human_acceptance`。

## 审核对象

- 源文件为 `temp/manual-gold-preparation/gold/10-school-assets/02-njau-undergraduate/logical-pages/01-cover.docx`，与本地历史任务中保存的封面输入字节一致。源 SHA-256 为 `8b2e3b15d9d85ef81e4d1e84dae1764b6eca636c5992932b465299ce68bd8268`。本地封面输入未附独立的学校要求文件。
- 候选以原封面的文字、格式和位置为依据。沿用整校旧 Gold 对应封面的人工审核记录，核对页面用途和字段职责。整校记录与双件按原版本留档。 [整校历史审核记录](../../02-njau-undergraduate/review/accepted-2026-08-17/approval-record.yaml)
- 初始清单的对象顺序版本为 `docfit-word-story-order/v1`，清单摘要为 `3ba3d3b9c32c903a2d3a26baef2b57ae1ef9a831b016961b3b57aec223089610`。当前 Registry 为 `0.5.0`，摘要为 `e139059b03883d5fbb07ebc1a35d5dffac654fad7241a61d520d7ecd4dac7ffd`。

## 请核对的判断

- [ ] 两幅学校标识图、固定论文标题、表格和各行标签按原件保留。请核对空白布局、分节和页眉页脚策略。正文只有八个填写控件。候选沿用源文件中的日期掩模和下划线，在实际写入字段时替换控件内原值。
- [ ] 题目首行只有一个 `thesis.title.zh` 槽，承载完整标题。第二条空白下划线作为受保护的排版内容暂予保留。用长题名直接替换临时副本中的控件文字时，Word 在第一段内另换一行，原第二条下划线仍空置，文件出现一页空白尾页。请确认长题名如何使用原续行并保持封面一页。
- [ ] 指导教师姓名和职称分别填写，固定的「职称」文字由学校模板保留。候选沿用历史封面 Gold 的必填口径。临时副本直接填入两值后，姓名、固定标签和职称相邻过紧。请确认缺少职称时的处理，以及填值时应保留的下划线宽度和标签间距。
- [ ] 日期掩模将「20　年　月　日」作为同一个槽。Registry 对 `submission.date` 的定义为提交或定稿年月。请确认学校是否要求日，以及来源只有年月时应如何显示。
- [ ] 逐槽确认文字、字体、字号、下划线和段落样式。单元格换行和垂直对齐仍保留在原学校表格中。槽值样式合同记录对应 run 与 paragraph 属性。

## 逐槽来源

下表偏移基于原件初始清单的文本，起点包含、终点排除。完整 `slot_ref`、源 Word 片段及样式引用见[候选填写合同](../gold/fill-contract.gold.yaml)。

| 填写位置 | Registry 字段 | 初始 `source_entry_id` | 原文范围 |
| --- | --- | --- | --- |
| 题目首行 | `thesis.title.zh` | `source-entry-7c9440a5ac0ec625fbd72817` | `[7, 43)` |
| 姓名 | `author.name.zh` | `source-entry-164ac9cc97644bab213b713b` | `[7, 43)` |
| 学号 | `author.student_id` | `source-entry-78943236b57f45bdfd859c30` | `[7, 43)` |
| 学院 | `author.department` | `source-entry-e5c6edc51bf9eec92e0a6c17` | `[7, 43)` |
| 专业 | `author.major` | `source-entry-2e1ed674c6c0699c1e42b033` | `[7, 43)` |
| 指导教师姓名 | `advisor.name.zh` | `source-entry-d872b2ae2002a1e964c64909` | `[5, 22)` |
| 指导教师职称 | `advisor.title` | `source-entry-d872b2ae2002a1e964c64909` | `[24, 39)` |
| 提交日期 | `submission.date` | `source-entry-859a3a4b315f70256357ec85` | `[0, 14)` |

## 候选检查与签核

- Microsoft Word 打开原件与候选。关闭审阅标记后，两份文件均为一页，校徽、书法校名、论文标题、固定标签和日期掩模可见。导出的页面文字一致，130 DPI 页面图像逐像素一致。开启审阅标记可见 Word 原生批注。Bundled LibreOffice 的近似渲染中，两份都缺少部分中文文字，并显示出不同的下划线。采用 Word 的实机结果核对本次版式。
- 仅在临时副本直接替换控件内容，检查短题名、长题名与导师栏。短题名保留一页，长题名和导师栏发现的问题见前面的审核项。此检查验证直接写入的效果，正式填写流程与本次未填写候选的审批各自记录。
- `officecli validate` 通过。Word 中有 12 条对象批注和 11 条覆盖批注，其中一条总览页眉页脚。自动检查覆盖全部 10 个可见正文块，无缺口。第二条题目下划线另有对象批注。
- 候选合同、双件摘要和八个字段标记通过只读检查。原学校封面哨兵返回预期 `FAIL`，32 条槽位断言失败，268 条保留断言通过。正式评分等待本次签核。
- 候选 DOCX SHA-256 为 `54acae766b50fcee7c22781d15bb2ee062ccd2b5584a04fd9189ce5ed7f804e2`。
- 候选填写合同 SHA-256 为 `aeb11e7e432dcc63503a4e54b734d2d03ad0bd8110a52ba52db188df54a24ab1`。 [候选 case](../case.yaml)

签核时请记录审核人、时间、上述判断的处理结论和批准的双件。通过后按 `docfit-template-extraction-gold-approval/v1` 登记独立 `approval-record.yaml`，固定 `case_id`、`gold_revision`、`approved_by`、`approved_at` 与 `gold_pair.template`、`gold_pair.contract` 的相对路径及最终 SHA-256。合同状态变为 `accepted` 后须重算合同摘要，同步绑定 case 与批准记录。
