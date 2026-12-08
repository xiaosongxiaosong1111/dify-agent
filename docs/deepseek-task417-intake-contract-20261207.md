# DeepSeek任务417：访谈JSON合同的精确说明与拒绝定位

用户模式：DeepSeek调查/实施/自查，Root需求/验收/具体返工。413真实批已消费停止，不重试；本任务是离线开发，不是新产品模型/Dify授权。原29Task/旧账本/密文/965保持。

## 已确认事实（仅结构摘要）

413第二次真实需求检查返回完整顶层message、requirements_patch、intake_review；review包含schema_version整数1/checks数组13项/questions数组2项，另有questions_note字段。app/intake.py validate_review要求精确三键，正常拒绝，候选未应用。本批实际2HTTP/settled估算0.010426992/0unknown，0计划/ZIP/Dify。当前反馈是“需求检查须包含 schema_version=1、checks 和 questions。”，没有说明是多余字段。原候选仍须拒，不能过滤额外字段、补字段或恢复真实失败。

## 阶段一：只读调查并返回实施卡

只读本任务、当前intake.model_review_outline/validate_review、正常messages系统提示和相关专属测试，最多10必要文件/片段。不要读生产work/data、真实候选、供应商原文、私有S基线或凭据，不通读项目/历史。Root已给结构摘要足够，不索取实际原文。

核：系统提示/当前task outline是否准确说明review精确字段/类型与不得增加注释字段，模型为什么可能产生多余字段只能区分证据与推测；校验错误是否把多余字段统称缺字段，可否在不反射任意模型字段名/正文的前提下给固定中文精确定位。

提交最小产品源/测试范围卡：保持严格三键、schema_version精确整数1、checks/questions及主题/证据现有规则全部不变，正常有效回复仍可应用、坏结构不修改需求/确认/费用不丢。若原提示已经完整，不发明新结构框架或声称能保证模型遵从。Root核准后阶段二由你做，不先改任何文件。

## 验收/硬边界

目标是明确合同和正常失败路径可理解，绝不通过允许questions_note、静默清除/修复字段、自动重试或放宽来源校验换绿。以公开合成响应复现额外字段/缺字段/错类型与合法结构，正常messages入口核候选未应用/同Task旧需求和历史/账本保留、无第二模型请求；既有图/业务不改，不跑全量。新测试须针对真实缺陷，不能只镜像提示文案。

只在Root给出精确do写范围后编辑应用；本地普通修复无需再问用户。所有模型传输fake，0生产写入/真实产品模型/Dify；开发网关派单另计。报告真实模型遵从仍未通过，已消费413不可重放。

## 执行记录（2026-12-07）

阶段二已按Root核准的唯一写范围实施，报告见 [intake-structure-feedback417.md](intake-structure-feedback417.md)。Worker无shell，宿主实际15项/Root独立11项均通过，完整源差异与29Task/12根965保护已验，详报告；源3615cfda7fb3e96d28e7c19b0314af803f6d7c78存在且0.418保护部署验证通过，417队列已关闭。
