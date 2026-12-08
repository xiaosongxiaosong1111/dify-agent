# 会话状态多 writer 诊断（0.420.0 / 426）

## 范围

仅增强 `backend/app/workflow_plan.py` 中 `state_writers` 收集处对同一 `conversation.<name>` 被多个根赋值节点写入时的拒绝诊断。规则本身不变：同一次图执行中，同一个 conversation 状态只允许一个根 assigner 写入；互斥分支、串行路径也不放行。

诊断在保留原规则原句的基础上，补充：

- 出错变量名 `conversation.<name>`；
- 冲突的两个根赋值节点 ID；
- 当前检查到的赋值项位置 `当前节点 <id> 的 items[<真实行索引>].variable_selector`。

不复制配置值或代码正文，不猜测执行顺序，不自动合并、转换或改图。不同变量的合法串行 writer、同节点的其他赋值项以及原有遍历/收集/校验副作用语义保持不变。

## 合成诊断样例

同一状态 `topic` 由 `remember` 与 `remember2` 两个串行根 assigner 写入时：

```
首批同一状态在一次图执行中只允许一个根赋值节点，不猜多个写入节点的顺序或分支合并。冲突变量 conversation.topic：根节点 remember 与 remember2 同时写入；当前节点 remember2 的 items[0].variable_selector 指向该变量，请只保留一个根写入节点。
```

三个 writer 时逐对给出（`remember`/`remember2`、`remember2`/`remember3`）两条诊断，不遗漏节点；冲突位于 `items[1]` 时报告 `items[1].variable_selector`。以上均为公开自造合成小图，不含真实模型候选、客户资料或凭据。

## 新增测试

`backend/tests/test_state_writer_diagnostics426.py`：

- 同变量两个串行根 writer 被拒，诊断含变量、两个节点与真实 `items` 行位置；
- 三个 writer 逐对定位、无节点遗漏；
- 冲突位于非 0 行时报告准确行索引；
- 不同变量的串行多 writer 合法，且输入图逐字未被修改。

## Root实际宿主验收（2026-12-08）

Root已运行新文件4项，及旧test_scalar_conversation_state的single_writer两例、旧test_conversation_arithmetic的single_writer/parallel保护一项，共7 passed；pytest1.14秒/进程1.717秒，0失败或跳过，仅原Starlette依赖弃用提示。未跑全量/其它旧文件或前端构建。

Root完整读新测试和源差异，核Main仅0.419→0.420版本、validate_plan以外所有顶层定义AST不变；拒绝条件、遍历顺序和输入图不变。原30Task/12根965及全部预算密文资产保持，419/425仍stopped；无新增产品模型/Dify。私有work/state-writer426-be339eaf02b3457f928dc4f91b11f23c中的host/JUnit/root-review保留，不提交原文或凭据。源提交和部署尚待Root完成，此处不提前写已部署。

## 未执行边界

DeepSeek实施阶段未运行任何命令，Root实际检查见上节；未做真实模型调用、HTTP 平台验收或前端构建；前端无变化。以上测试仅证明本地合成图上的诊断定位与原有单 writer 规则，不代表真实 Dify 平台或业务验收。旧真实批 425 因模型违反 single-writer 已停止，未改动其回执、候选或重试。

## Root实际部署与关单

已验源09d030ec8872c3a5eb05dcdae14eeedbe17e396f存在，原P干净ff-only同步。先唯一捕获425之后30Task/r7/三settled新基线，实际核旧PID9688/管理员归属/项目解释器/完整0.419快照298文件，前端逐文件不变且不重建，原stop/start部署0.420.0-8f52e785059c3f1c3f33/298/PID26196。health200、页面、源/快照全哈希、所属精确命令/管理员及30Task12根965/预算密文资产前后一致，P/work/state-writer426-deployment回执保留。426据实际检查与源存在done，自动接427的有界正常候选入口核查；425停止/费用/候选不改判或重试。上文待部署是实施阶段历史。
