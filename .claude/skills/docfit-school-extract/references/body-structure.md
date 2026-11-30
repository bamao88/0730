# 正文代表结构

## 用途

帮助 Agent 从学校模板中选择最小、真实、可复用的正文代表结构，保留学校展示的标题层级、正文段落、图表公式列表等样式能力，同时清理多余写作样例。

## 触发条件

- 当前 unit 为正文、正文样本、章节结构或图表公式列表，需要提炼可复用正文接口。
- 模板包含多个具名样例章，或 Word 样式名、编号外观与目录层级信号不一致。

## 核心判断规则

### 快速路由摘要

- 正文 unit 下钻先判断正文代表结构，不用通用文字分类替代正文成员、层级和代表块选择。
- 正文代表结构用有序 `body_structure` parts 表达；学校学科分支或编号体系差异写在 `reason` 或 `open_questions` 中。
- `parts` 必须按文档顺序逐一表达正文成员；重复成员类型也逐条列出，不压缩。
- 目录缓存、样式名或编号外观只能作为证据之一，不能单独决定正文层级。

### 代表块与层级选择

- **最小连贯代表块**：优先选择不绑定具体主题的通用演示；若无，则比较多个具名章，选择来自同一个物理连贯块的最小代表集合，不要跨章拼凑虚构结构。先保住每种关键版式的唯一承载依据，再清理其余写作样例。
- **标题层级判断**：综合显式编号、相对视觉层级、学校要求和上下文判断。常见中文论文在无相反证据时：`1 前言 / 2 ×××× / 5 结论` 为章标题，`2.1 ××××` 为一级节标题，`2.1.1 ××××` 为二级节标题，普通段与含引用段为普通正文，`（1）……` 默认属段内列表或普通正文（除非学校明确列为独立标题层级）。
- **按证据建成员**：图、表、公式、列表、引文等仅在本校材料确实展示时建立，不因词表存在字段就凭空创建。
- **外层复合对象规则**：一个表格、图片或公式整体只能建立一个相应正文成员接口。选择外层复合对象作为 `body_structure` 成员；表格单元格、图片内部绘图结构、公式内部片段只是识别该对象和样式的证据，应使用不带字段的实际角色表达，不能与外层复合对象同时成为字段接口。题注是独立可见正文位置时，可按词表绑定题注字段。

### 输出要求

- 正文代表结构必须落到具体 `source_entry_id` 的 `body_structure` parts，不得只写 `"outline1=..."` 类自然语言总结。
- 每个需要字段的 member part 只能使用当前 `field_id_vocabulary` 中 `usage_affordance.allowed_part_roles` 含 `body_structure` 的精确 `field_id`。
- 正常情况下按文档顺序为每个正文条目分别提交 judgment；同一正文成员的编号与标题文字不得拆成两个同字段的 `body_structure` part。若同一正文成员的连续占位被仅约束它的内联格式说明切开，将整个连续范围作为一个 `body_structure` part，并在 `reason` 中记录格式义务。只有同一源条目确实包含多个独立正文成员（如行内复合结构）时，才按原文顺序分别表达。
- 编号、空格、格式说明和固定文字仅在不切开正文成员接口时单独用 `fixed_label`、`style_only` 或 `cleanup` 表达。

示例（假定当前输入提供同一代表正文块中的五个源条目；ID 与占位字段名仅作说明，真实输出必须使用当前输入 ID 和词表精确 `field_id`）：

| source_entry_id | 输入原文 | 上下文支持的成员责任 |
| --- | --- | --- |
| `source-entry-body-chapter` | `2 研究设计` | 章标题 |
| `source-entry-body-intro` | `本章介绍研究设计。` | 普通正文 |
| `source-entry-body-section` | `2.1 研究方法` | 一级节标题 |
| `source-entry-body-subsection` | `2.1.1 数据采集` | 二级节标题 |
| `source-entry-body-paragraph` | `数据采集方法参见文献[1]。` | 普通正文 |

```yaml
- source_entry_id: source-entry-body-chapter
  parts:
    - text: "2 研究设计"
      role: body_structure
      field_id: 输入词表中的章标题成员字段ID
  reason: 学校上下文确认此处是章标题，编号和标题文字共同表达一个成员。
- source_entry_id: source-entry-body-intro
  parts:
    - text: "本章介绍研究设计。"
      role: body_structure
      field_id: 输入词表中的普通正文成员字段ID
  reason: 章标题后的普通正文段，作为正文段落的真实样式依据。
- source_entry_id: source-entry-body-section
  parts:
    - text: "2.1 研究方法"
      role: body_structure
      field_id: 输入词表中的一级节标题成员字段ID
  reason: 编号和上下文确认这是章内的一级节标题。
- source_entry_id: source-entry-body-subsection
  parts:
    - text: "2.1.1 数据采集"
      role: body_structure
      field_id: 输入词表中的二级节标题成员字段ID
  reason: 这是研究方法节下的下一层标题，与上一个条目分别承担成员责任。
- source_entry_id: source-entry-body-paragraph
  parts:
    - text: "数据采集方法参见文献[1]。"
      role: body_structure
      field_id: 输入词表中的普通正文成员字段ID
  reason: 引用出现在正文句子中，不改变该段的普通正文成员责任。
```

### 反馈修复

- 收到成员映射或可执行性反馈时，保持正确的学校语义，只修正受影响条目：外层与内部重叠时只保留外层复合对象字段；非成员条目改标实际非字段角色；词表不兼容时改选安全字段或返回 `needs_input`。
- `open_questions` 只保留会改变学校语义判断的问题；宿主实现、载体或物化能力问题不写入 `open_questions`。

## 反例

- 把“第 1 章”“第 2 章”等多个具名样例章都保留为独立可填写接口。
- 把 `2 ××××` 和 `2.1 ××××` 归到同一标题层级，或只凭 Word 样式名抹平层级差异。
- 从不同章节拼凑不存在于原模板的代表结构，或无依据凭空创建图表公式成员。
- 把同一标题的编号和文字拆成两个同字段 `body_structure` part，或只输出文字总结不逐条绑定。

## 不负责事项

- 不规定编辑动作、工具参数或对象包装实现。
- 不决定最终内容填写如何展开学生章节数量，也不保存具体学校的正文结论。
