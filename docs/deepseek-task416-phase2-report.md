# 416 阶段二报告：材料证据→正常访谈/规划→交付及材料替换失效（2026-12-07）

状态：DeepSeek实施和具体返工已完成，宿主固定检查与Root完整验收通过；以下第6节由Root依据实际回执补录。本轮未修改产品源码。

## 1. 已有覆盖（复用，不重写）
- 410：`test_material_conflict_static_delivery.py` 已覆盖正常 API 材料上传/参考方式、冲突保存/裁定/确认、`/intake/manual` 人工访谈、人工计划、coverage、配置、静态 ZIP、材料删除及旧 token/旧 ZIP 拒绝。它没有覆盖正常模型访谈/规划，因为该文件同时禁止 `main.call_model`。
- 414：`test_cross_stage_delivery_414.py` 已覆盖空 Workflow 正常模型访谈→模型计划→第一次/第二次静态 ZIP、单句改版后的 `replanning_review` 候选保留与主动采纳、失败保护；全程不调用 `/materials`。
- 412：来源失败反馈与逐字引文/来源目录已有定向覆盖。
- 材料上下文：`intake.model_sources`/`/messages` 给 material id、sha256、正文节选、`full_text_length`、`excerpt_truncated`；规划上下文给 `reference_materials`、`intake_assessment`、`coverage_scope`、`configuration`。
- 冲突 summary 的实际公开结构是 `record.review`（410 的用法），不是顶层 `review`；首版合成测试误用顶层键，已按真实契约修正。

## 2. 新增组合（同一新测试文件，正常 HTTP API）
组合 A：公开合成 TXT 资料 A（现行政策）/B（旧草稿，含故意冲突并超过 12000 字）→ 正常 `/messages` fake 模型访谈，完整 review 只引用原始 user message 或真实 material id/逐字 quote → 冲突正常保存/操作者明确选择 A/确认 → 裁定改变需求后旧 intake stale、再次正常模型访谈并确认 → 显式合成模型/参数/库 ID 的配置 → 正常 `/plan/generate`，fake 规划实际收到 A/B 的 id/sha/节选/截断、当前需求/配置、`intake_assessment`、`coverage_scope` → coverage 保存/确认 → 配置确认 → build/ZIP。
组合 B：删除交付链中的原材料 B → 旧 intake token/stale、coverage/conflict 旧 `review_token`、需求/配置确认、旧 ZIP 按真实行为失效；历史版本、artifact、冲突裁定审计、旧预算账本保持 → 上传新 ID/sha 的替换材料 B2，正常再次访谈/冲突复核/确认 → 第二次模型规划产生 `replanning_review` 候选，保留原正式图和候选摘要，经 candidate 读取后 `POST /plan` 明确主动采纳 → 新 coverage/配置确认/build/第二 ZIP。

模型/规划均为 fake；冲突选择通过现有 `/conflicts/decide` 的明确 acknowledge 字段记录，测试动作是合成操作者操作，不声称真实人类签收或模型验证。

## 3. 产品源修复
无。未修改任何产品源文件。首轮宿主独立固定的首错是 `conflict_state['review']` KeyError；已核对 410 成功用法，改为 `conflict_state['record']['review']`。第二次 `plan/generate` 按现有真实机制返回 422+`replanning_review`，测试改为保留候选、读取候选并由正常 `POST /plan` 主动采纳，没有放宽为任意 200/422，也没有直接写 Store 新图。

## 4. 材料与 revision/token 流
- 访谈上下文：`materials[*].id/source_sha256/reference_mode/text/full_text_length/excerpt_truncated`；`intake_response_outline.material_sources` 使用真实 material id。
- 规划上下文：`reference_materials[*].id/source_sha256/reference_mode/excerpt/full_text_length/excerpt_truncated`。
- intake review 的 quote 必须逐字存在于原始 user message 或当前解析 material 正文；文件名不能替代 material id；本轮 `requirements_patch` 不能自证用户决定。
- 冲突选项 A 写回 `rules`/`knowledge`，使 intake digest 变化；第二次访谈必须重新通过来源校验，旧 intake review 不能沿用。
- coverage 同时保留八类 requirement source，并额外保存 material source 项；报告/manifest/DSL 均绑定当前 revision。
- 删除材料触发 revision 增加；旧 coverage/conflict token 与旧 ZIP 被拒绝，旧版本、artifact、conflict_decisions 和预算 entries 保留。

## 5. 拒绝与保护（测试内断言）
- 未决冲突时 `POST /confirm requirements` 为 422。
- 冲突裁定后 intake stale/can_confirm=false，再确认需求为 422；重新模型访谈后才可确认。
- 删除材料后：intake stale、coverage stale/unconfirmed、conflict stale/unconfirmed；旧 coverage/conflict token 为 409；旧 revision 需求确认为 409；旧 revision ZIP 为 409；旧 artifact 仍在 versions 中，冲突裁定与预算 entries 不变。
- 第二次规划保留原 FIRST_PLAN，候选 `last_candidate` 为 SECOND_PLAN，`scope_change_summary.verification=replanning_review_summary`；只有 `POST /plan` 明确采纳后才替换正式图。
- 全程 autouse 禁止 httpx/DifyClient/真实 `call_model` 传输；只使用临时 Store。

## 6. 实际命令与结果（Root补录）

- DeepSeek阶段一会话 `868ec494-d6d8-46f4-b71a-7788c18c24e3`；首个do约540秒后无完成输出退出1，留下测试文件，未观察额度失败。用户已授权普通网关波动同网关续发，Root保留文件后以具体失败反馈续派，未代写应用或测试。
- Root初次固定检查 `work/material416-be3086dd03564834bd892dc6d5034e69`：1 failed，`record.review`契约偏差；回执保留，不计入最终通过。
- DeepSeek返工后do退出0，宿主固定命令 `E:\workSpace\dify-agent\.venv\Scripts\python.exe E:\workSpace\sierra-delegation\check-material416.py` 实际一次通过。最终 `work/material416-fca162315d5940e79ce00e4aeedb0fcb` 含result/pytest.log/JUnit：**1 passed、0 failed/error/skipped，pytest3.42秒、进程4.009秒**。这是一个连续测试内的两个组合，不算两条pytest，也不累计旧410/414或初版结果。保留一条已有依赖弃用提示，未跑全量。
- 三次访谈/两次规划均为fake，五条模拟账本settled并保留原前缀；Dify和外部httpx意外传输均fail。原始合成用户消息/material ID逐字证据经过正常来源校验；第二规划422候选未自动覆盖，经正常读取和主动采纳成为manual计划。
- Root独立验收 `work/material416-root-3d660cbcc1ae42aeb58418677d49d1cb/result.json`：完整新测试/范围差异、合成图仅撤回提示变化、政策30/7/仅未拆封、引文原样、无业务Store种子、产品源码未变；生产28Task/12逻辑根/965封存及预算密文资产完全保持。
- 无应用修复、无部署，运行仍0.417；0真实产品模型/Dify/生产Task/Key。开发DeepSeek网关派单另计，不占用或改授413产品范围。

## 7. 完整 diff（文件级）
- 新增 `backend/tests/test_material_planning_416.py`。
- 新增 `docs/deepseek-task416-phase2-report.md`。
- 仅在 `docs/deepseek-task416-material-planning-20261207.md` 追加执行记录/报告链接。
- 未改产品源、旧测试、BACKLOG、CHANGELOG、README、AGENTS、Git 或生产服务。

## 8. 真实缺证
- fake 模型只证明程序数据流、来源检查和门禁，不证明真实模型理解、材料语义质量、选库质量或检索命中。
- 合成库/模型 ID 未进入真实 Dify 目录；没有真实建库、导入、发布、运行或客户权限验收。
- 冲突裁定由合成操作者通过现有 API 完成，没有真实人类签收；intake review 来源是模型，不是专业人士核对。
- 未读取生产 `work/data`、真实候选、供应商原文、Key 或旧真实运行记录；0 真实产品模型/Dify/生产 Task 请求。
