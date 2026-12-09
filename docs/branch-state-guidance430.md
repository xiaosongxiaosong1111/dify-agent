# 430 规划可见的布尔分支聚合→唯一状态writer完整示例

## 实际问题

真实主线规划把“互斥分支产出布尔状态、合流后由唯一根 assigner 写入同一已声明布尔会话状态”误当作需要新增业务批准。既有编译器已支持 boolean `variable-aggregator`、false 作为有效候选、每变量唯一根 writer；本单不改编译器、聚合器、API 或业务规则，只补一套公开合成例子，并新增测试用于在运行时证明编译和实际规划请求携带该例子。该例子不能保证真实模型一次生成正确；本次未运行测试，见下。

## 变更文件

- `docs/workflow-plan-contract.md`
  - 在顶部会话状态/writer 说明（0.364 说明及 routing 段）之后新增标题 `## Complete Chatflow branch-state merge example`，含一段边界说明和一个完整 Chatflow JSON：`query == wait` 的互斥两分支，各 `code` 输出真实布尔 `True`/`False`；`variable-aggregator` 使用 `output_type=boolean`、`selection_mode=first_available`；唯一根 `assigner` 写已声明 `waiting` 布尔状态；`answer` 结束。无 LLM、知识库或外部服务。
  - 说明已确认业务可经这些中间节点无歧义实现时不要求重复业务批准，新增图可自行选择合法构造；只允许业务已明确的状态变化，技术异常不暗写状态值、不转成业务回答；例子不是固定售后模板、不默认替换已有图；`existing_plan_context` 仍是完整保留基线，单句改版不能为跟随本例自动重构。
  - 该块使用 `~~~json` 围栏而非 ```json：独立 Chatflow 示例由本单新增测试实际编译验证，不强行改变既有仅按 Workflow 编译合同示例的测试；Root 已接受该合法 Markdown 围栏，且首轮已连同旧 `backend/tests/test_planning_contract_current.py` 实际通过，不需要重构旧解析器。
- `backend/app/node_guidance.py`
  - 仅在既有 `RULES['assigner']` 内增加一句：boolean 会话状态可把互斥分支的 boolean code 输出经 `first_available` 变量聚合，再由同一个根 assigner 写入；false 是有效候选、不跳过；不新增未明确的状态或业务规则。未新增 node kind、未改 `KINDS`/provenance/schema/既有 `_example`。
- `backend/app/main.py`
  - 仅将 `app.version` 从 `0.420.0` 改为 `0.421.0`；未改系统提示或 API 逻辑。
- `backend/tests/test_branch_state_guidance430.py`
  - a. 从合同标题后提取完整 JSON，按 `app_type=advanced-chat` 交给真实 `compile_workflow_plan`；核原生聚合 `output_type=boolean`、`advanced_settings` 关闭分组、会话变量 `value_type=boolean` 且初值 false、唯一 assigner 目标 `conversation.waiting` 且来源 `['merge','output']`；在测试进程内执行合同中的两段合成 code，确认返回 `True`/`False` 且 `type(value) is bool`，不模拟或声称 Dify 运行。
  - b. 三类负例均以有效合同例子为对照、深拷贝后修改并保持原计划不变：互斥分支各放 writer 被严格拒绝且错误定位 `conversation.waiting`、两个 writer 节点和 `items[0].variable_selector`；string 分支输出冒充 boolean 聚合候选被拒绝；writer 直接引用兄弟支输出被 dominator 规则拒绝。
  - c. 通过正常隔离 API 以 `filled=False` 新建 advanced-chat Task，正常 PATCH 完整八项公开合成需求（goal/audience/input/output/rules/knowledge/exceptions/tests），全部与例子一致；manual 保存 13 项，其中 memory/dialogue/retrieval/external/conversation_state 给出明确声明，并断言 manual 前后 requirements 与八项一致。再构造一次 `plan/generate`；拦截 `call_model` 仅返回合同例子。核实际 system 消息含同一完整例子、`existing_plan_context` 说明，用户上下文 requirements 与当前 Task 严格一致、无遗留大写/ABC 文本、`existing_plan_context` 为 null、assigner guidance 含新增组合句；随后正常确认配置、构建（`draft_ready`/`static_only`，无 `dify_app_id`/`runs`）、下载 DSL 并核同一原生结构。Store 由既有 `client` fixture 隔离，未种生产 Store、未绕准入。

## 验证命令与结果

DS 本机未自测：本次实施会话未提供命令执行工具（只有只读/编辑文件工具），未产生返工后的 pytest 通过/失败计数、耗时或部署结果；不得把本文件当作最终验收证据。

命令：

```text
PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 E:\workSpace\dify-agent\.venv\Scripts\python.exe -m pytest backend/tests/test_branch_state_guidance430.py backend/tests/test_state_writer_diagnostics426.py backend/tests/test_branch_output_guidance.py -q
```

Root 首轮实际运行（首轮实现，非本次返工后）：上述命令实际通过，pytest 3.03 秒／宿主 3.723 秒，唯一既有 Starlette 提示；Root 完成完整 diff 与 17 项定向检查。该结果不包含本轮 `filled=False`、完整八项需求、13 项 manual 修正。

返工后最终结果待 Root 重跑上述同一命令；本文件不冒称返工后已通过或最终验收。

## 边界

- 未调用真实模型、Dify、HTTP 或任何外部服务；未读取生产数据、密钥、真实候选或私有 S 目录；未部署、未提交、未 push、未 reset/clean。
- 静态编译和隔离 API 桩验证不等于真实模型一次规划成功，也不证明 Dify 运行时 false 分支选择、持久化或业务验收。
- 未运行真实主链，未观察 quota/worker 预算或网络状态；未猜测计数、时间或部署。
- 若真实模型仍不遵从合同例子，应作为模型生成质量问题另行定位，不据此放宽 single-writer、聚合类型或规划校验。


## Root 最终验收（2026-12-09）

DeepSeek首版API夹具仍沿用文本转大写的八项需求，Root退回后由同一DeepSeek会话改为完整一致的状态演示需求/13项准入；保留首轮17过但不累加。返工后Root实际重跑上述四文件命令：**17 passed，pytest 2.57秒，宿主3.135秒**；仅既有Starlette TestClient httpx弃用提示。完整新测试/产品合同差异已复核，main只改版本、编译器/聚合器/前端不改，30生产任务/12保护根965与预算密文资产保持。私有工作回执不提交。

这是本机组合与规划上下文/正常静态构建验证，不是实际模型遵从、Dify false运行分支或普通页面两版交付已通过。430源已验收，提交与保护部署另按实际记录关闭；429原失败不改判。


## 保护部署与提交（Root）

已验源54d2d3bb8972841f2a2d9f85fd5ea938fcda3de4已推原GitHub main，远程完整SHA核过。P干净fetch/ff-only同步后，核旧PID26196/项目解释器/0.420快照精确命令及管理员，原stop/start部署**0.421.0-6e0cc72fdae93c11f7dd /298文件/PID47132**。Root核health200、页面、全部源/快照SHA、精确新PID/exe/管理员SC-202405292011\Administrator，30Task/r8五settled/12根965及预算密文资产前后保持。

私有P/work/branch-state430-deployment的before/preflight/process-before/after/owner-after与D/work/branch-state430-root/final/root-review回执保留，不提交、不覆盖。429未重放，430无真实产品模型或Dify请求。普通页面双版生成尚未通过；431仅拟改授旧6槽，未批准不执行。
