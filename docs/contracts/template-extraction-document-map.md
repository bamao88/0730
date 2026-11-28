# 模板提取的文档地图

`document_map` 是 Agent 阅读学校 Word 原件时使用的索引，由
`docfit_evidence(focus="document_map")` 返回。它把原件中的文字、图片、表格和其他对象整理成有顺序、可引用的源条目，再附上理解这些条目所需的证据。Agent 据此判断功能区边界，Harness 沿同一个源条目 ID 找回原 Word 中的范围。

## 一级目录

| 内容 | 要回答的问题 | 在 JSON 中的位置 |
| --- | --- | --- |
| [1. 文档与返回范围](#1-文档与返回范围) | 读的是哪一版 Word？这次返回了多少内容？ | 顶层字段和 `summary.source_entry_window` |
| [2. 源条目](#2-源条目) | 原件里有什么？每处内容怎么读、怎么引用？ | `summary.source_entries[]` |
| [3. Word 结构与格式](#3-word-结构与格式) | 条目在哪里？被什么包含？Word 对它有哪些实际设置？ | 条目内的 `structure_context`、`layout_facts`、`word_format` |
| [4. 阅读辅助信息](#4-阅读辅助信息) | 有哪些容易忽略的字符、格式或判断线索？ | 条目内的字符统计、`style_summary`、`semantic_cues` |

实际 JSON 以一张平铺的源条目列表为主体。第 3、4 部分挂在每个条目下，按证据是否存在输出。包含关系里的关联条目是简要引用，完整条目仍可在外层列表按 ID 找到。

## 1. 文档与返回范围

这一部分由 DocFit 工具层生成。

| 内容 | 所含字段与生成方式 |
| --- | --- |
| 原件身份 | `refs.document` 是任务内的原件路径，`source_hash` 是原件文件的指纹。 |
| 返回信息 | `schema_version` 标明返回格式，`focus` 为 `document_map`，`status` 和 `failure` 表达调用结果。`risks` 在当前地图中返回空数组，检查阶段的风险另有记录。`untrusted` 标明学校原文的来源及其指令和配置权限。 |
| 条目总量与窗口 | `summary.source_entry_count` 是完整源清单的条数。`summary.source_entry_window` 包含请求起点 `offset`、请求条数 `limit`、实际条数 `returned`、总条数 `total`、剩余标记 `has_more`、下一起点 `next_offset`。DocFit 先取得完整源清单的阅读视图，再按请求返回一段。 |
| 本次条目 | `summary.source_entries` 是返回窗口中的源条目。当前 `evidence` 重复返回这一窗口，两处按一份列表理解。 |

窗口只控制一次传多少条。源清单顺序来自 Word 结构，物理页码来自页面渲染，功能区边界来自 Agent 对学校内容的判断。

[工具返回体](../../src/docfit/tools/service.py#L955) · [地图组装](../../src/docfit/tools/service.py#L1936) · [分页和重复传输诊断](../bugs/template-document-map-story-order-and-pagination-20261002.md)

## 2. 源条目

**OfficeCLI 提供底层事实。** 它返回段落、文字片段、图片和表格等对象的类型、位置、文字及格式。DocFit 检查 Word 包，给底层对象加文件绑定和对象引用，并在遇到 Word 兼容性分支时直接从原 XML 补读可见文字。

**DocFit 生成源条目。** 它先按 XML 位置重排对象，再按原有结构归组。段落和其中的文字片段可以成为同一个条目。图片与形状各有独立条目。

| 字段 | 来自哪里，如何形成 |
| --- | --- |
| `text` | 主要来自 OfficeCLI 查到的文字。归组时优先采用已有的段落全文，必要时按顺序拼接片段。兼容性分支的文字可由检查层从原 Word 补读。图片条目的正文 `text` 可以为空。 |
| `entry_type` | OfficeCLI 给出底层对象类型，DocFit 根据归组后的对象确定条目类型。例如段落和文字片段归为 `text`，图片保持 `picture`。 |
| `source_order` | DocFit 根据原 Word 的结构顺序生成，包含 `block` 和 `inline`。 |
| `source_entry_id` | DocFit 根据源文件指纹、条目内容、类型、顺序和底层来源生成。Agent 通过这个 ID 引用同一原始条目。 |

**南农封面的题目行。** OfficeCLI 给出一个段落和四个文字片段。DocFit 把它们组织成一个条目，条目文字仍是 `题    目:` 后接 36 个带下划线的空格。内部清单记录最后 36 个字符对应第 4 个 Word 文字片段，可用字符范围 `[7,43)` 找回。Agent 地图提供条目 ID 和整行原文，底层路径及片段映射由 Harness 保管。

[检查层](../../src/docfit/tools/inspection.py#L153) · [排序](../../src/docfit/template/source_order.py#L15) · [源条目构建](../../src/docfit/template/source_entries.py#L291) · [字符范围映射](../../src/docfit/template/source_entries.py#L657)

## 3. Word 结构与格式

DocFit 沿源条目的底层映射回读原 Word XML，把可确认的结构和格式事实转成 Agent 可读的字段。

| 字段 | 所含内容 | 如何生成 |
| --- | --- | --- |
| `structure_context` | `reading_note`、`ancestor_entries`、`descendant_entries`。每个关联项含自己的 `source_entry_id`、`entry_type`、`text`。 | 根据原 XML 节点的包含关系确定祖先和后代，再引用已有源条目的值。`reading_note` 是 DocFit 加入的固定说明。 |
| `layout_facts` | 显式换页、换栏、换行、段前分页、分节等可取得的事实。 | 检查源对象所在段落的 Word XML。必要时标明布局证据不可用。 |
| `word_format` | `story`（正文、页眉、页脚、脚注等），以及可用的 `paragraph_style`、`outline_level`、`list_level`、`numbering_format`。 | 读取源对象所属的 Word 内容区域，并结合原段落、样式和编号定义解析。取不到时可输出 `source_format_unavailable`。 |

**南农封面的校徽。** 清单第 2 条是承载校徽的段落，它的 `text` 为空。`ancestor_entries` 指向第 1 条封面表格，`descendant_entries` 指向第 3 条校徽图片，同层的 `word_format.story` 是 `body`。这些关系表达「表格包含段落，段落包含校徽」。三个对象各自有自己的 ID 和内容范围。

[包含关系](../../src/docfit/template/source_structure.py#L36) · [布局事实](../../src/docfit/template/source_layout.py#L64) · [Word 格式事实](../../src/docfit/template/source_word_format.py#L115) · [正式合同](template-extraction.md)

## 4. 阅读辅助信息

DocFit 在生成阅读视图时，从条目文字和底层格式提炼辅助信息。

| 字段 | 所含内容与生成方式 |
| --- | --- |
| 字符统计 | 按条目 `text` 计算 `text_length`、`leading_whitespace_count`、`trailing_whitespace_count`。存在首尾空白或渲染敏感字符时，可附上相应的 `*_codepoints` 描述。南农题目行里的空格来自原件，`U+0020 × 36` 是 DocFit 整理出来的说明。 |
| `style_summary` | 从阅读块内的底层对象提取字体、字号、对齐等值，再把摘要附到相关源条目。南农题目行可读到黑体 16 pt。判断某个单独片段的下划线时，需要查底层格式。 |
| `semantic_cues` | 根据条目文字、格式或对象类型生成提示，例如可能是签名区、说明文字或容器。Agent 结合这些提示与原件证据判断条目的实际用途。 |

地图中的图片条目可用于定位。单元取证时，工具沿原 Word 的图片关系取得内嵌像素。需要看位置和整体排版时，可以另外取页面画面。无论用哪种证据，功能区判断仍引用原 `source_entry_id`，条目内部可进一步指定文字范围。

[字符统计](../../src/docfit/template/reading_packet.py#L239) · [样式摘要和阅读提示](../../src/docfit/template/reading_packet.py#L384) · [图片取证](../../src/docfit/tools/source_picture.py#L43) · [页面取证](../../src/docfit/tools/service.py#L2154)
