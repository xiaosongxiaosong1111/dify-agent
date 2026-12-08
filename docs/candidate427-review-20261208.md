# 427 正常保留候选与草稿链有界复核（2026-12-08）

结论：本轮未确认新的确定性代码缺陷；不以此声称普通真实生成/改版主线或全部产品验收完成。不重复415/421、不新增预防性缓存改动或测试凑数。

DeepSeek在既有网关会话6aa8e515-1e92-421b-badc-ef3c406b8271执行find67528，正常0，无源修改或命令。最初限定4源码，实际必要定位涉及App、RetainedPlanCandidate、PlanDraftPanel、PlanningProgress，以及plan_drafts/retained_plan两个后端文件（含Grep定位）；如实记6路径，不伪称只读4份。

Root独立核实：

- App的编辑器回读受planDirtyRef与当前任务/修订/选择守卫约束；原模型请求失败后读回原Task和planning记录，没有自动采用候选或把旧回复写到新任务。
- RetainedPlanCandidate仅读取组件状态，核Task/run/输入与当前修订/type/字节/SHA和未验证标志；epoch失配回执不采用。App载入前再次拒绝有草稿/忙态/错Task或修订。
- PlanDraftPanel读取/保存失败保留编辑器，保存发送当前修订和草稿版本；plan_drafts在写入前核revision/draft_revision，冲突不合并重试，持久草稿不替正式图或费用。
- retained_plan只接受paused/interrupted且有完整对象的当前记录，明确input_revision=run.revision/current_revision=task.revision；PlanningProgress的候选入口使用相同状态和run身份。
- 425实际页面曾显示paused/r7、“查看待处理问题”的真实程序诊断及“读取保留流程候选原文”按钮，与上述状态一致；未在停止批里读取并采纳候选、保存计划或继续后续阶段。

当前源09d030e及后续仅文档fac40f1存在。Root只读保护检查实际通过30Task/12根965/预算密文资产保持，0新测试/构建/产品模型/Dify或生产写入。未重做浏览器全链、未证明所有晚到组合或真实模型质量；两个GET没有显式no-store只是观察，未复现错内容，不据此新增源码修改。

426已交付后自动接续本项；本项有界核实完成后，下一428由DeepSeek编制固定余8槽/原累计预算内的剩余主线方案，拟申请仅一次已知用量writer技术纠正例外。只是可审查方案，旧425余槽/费用不自动借退，真实执行需明确范围。
