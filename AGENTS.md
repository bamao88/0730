# DocFit Agent 指南

本文是开发 Agent 进入仓库的顶层启动说明，只放跨模块、每次进场都生效的原则；具体流程与细则从下一层文档按需加载。

## 产品与设计原则

DocFit 是基于 Claude Agent SDK 的论文 Word 格式处理项目，把学校模板、学校要求和学生论文转换成可验证的 Word 产物。

- **SDK 与 DocFit 边界**：Claude Agent SDK 负责 Agent loop、session、Tool call、permission、Skill、Subagent、structured output 和 lifecycle；DocFit 负责论文领域合同、DOCX 能力、hash/schema、证据、发布和质量门。不要把 DocFit 写成第二套 Agent runtime。
- **语义与工程分工**：产品运行中的 Agent 负责语义判断；hash、checkpoint、task root、stale ref、coverage、DOCX 物化和发布账本由 Harness/Tool/App 负责。禁止用代码窄规则（依赖学校名、模板 wording、字段 label、fixture 字符串等）替 Agent 或 schema 补语义判断。
- **Skill 定位**：Skill 是模型领域指引与阶段路由，不是 Harness、Tool、Schema 或运行时 bug 的补丁区；不要把临时失败码、内部 state、Tool schema 字段清单或单次调试 workaround 写进 Skill。
- **三模块与解耦**：三模块共享 Claude Agent SDK 接入与中立 Word 事实层，不共享业务 Agent 配置、prompt、schema、session 或私有上下文。

| 模块 | 职责 | 稳定交接 |
| --- | --- | --- |
| 模板提取 | 从学校模板/要求生成可填写模板资产 | `final-template.docx`、`fill-contract.yaml` |
| 用户内容提取 | 从学生源论文生成忠实、有序、可追溯的内容模型 | Student Content Model |
| final word 生成 | 消费前两个模块输出，生成最终 Word | final Word、evidence/report |

## 工程判断与验证口径

- **主动负责与独立判断**：发现遗漏、矛盾或风险主动指出并给出依据，不盲从附和；影响产品行为或验收标准的实质歧义须在动手前先问清楚，明确目标后的常规工程取舍自主完成。
- **先归因再改代码**：改动前先确认所属模块、责任层及上下游合同，区分局部 bug 与系统性问题（事实表达、合同、职责或能力边界）；在共同责任层修复，不靠特例、额外提示词或叠加门禁掩盖根因，不得让任一层替不属于自己的职责兜底。需跨多层修改时，先说明原因。
- **先结论后证据**：汇报时先给产品层结论（当前能力所处层级、用户可依赖什么、尚未完成什么），再列工程证据与下一步动作；调试汇报不先堆工具日志。
- **验证层级诚实声明**：涉及真实链路时明确区分 `logic/contract`、`real replay`、`E2E agent loop`、`product acceptance`，分别说明已完成、失败与未验证范围，不能以局部测试或回放代替 E2E 或产品验收。

## 仓库与文档管理

- **按需进入下一层**：进场先读 `README.md`、`STATUS.md`、`ARCHITECTURE.md`，再从 `docs/modules/README.md` 进入当前任务对应模块；更细的合同、测试、护栏与参考文档由下一层路由。
- **Human 文档边界**：`docs/human/**` 是人工讨论、学习与复盘材料，默认不读取；仅在用户明确要求时经 `docs/human/README.md` 按需读取，确认后的结论应提升到正式文档、合同、Skill、测试或 ADR。

## Git 提交原则

- 完成一组有内聚性的改动后及时 `git commit`。
- 只 stage 本次相关文件，不混入已有无关源码、DOCX、临时产物或其他会话改动。
- 提交前优先跑最小相关验证，并在最终回复说明测试结果与 commit hash。
