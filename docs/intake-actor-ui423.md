# 423 正常复核身份与委托依据实施报告

日期：2026-12-08。状态：**宿主已验，源 c35162b 已提交并完成0.419保护部署；419完整主线未通过**。

## 范围

本次仅按 423 实施卡改动以下文件：

- `frontend/src/IntakePanel.tsx`：新增复核身份/委托依据状态、控件、payload、ack 失效与 reset；未改其它组件行为。
- `backend/app/main.py`：仅 FastAPI 应用版本 `0.418.0` → `0.419.0`，无其它差异。
- 新增 `tools/check_intake_actor423.cjs`：隔离真实组件 UI 与 POST payload 检查。
- 新增本报告；`docs/deepseek-task423-intake-actor-ui-20261208.md` 仅追加实施/检查说明及本报告引用。
- 未改 `backend/app/intake.py`、旧测试、后端契约、App、依赖/配置、队列/README/CHANGELOG/HANDOFF；实施时未提交、未运行命令、未读 work/data、S 私有回执、actual 419 候选或凭据；宿主实际结果见下。

## 前端实现

`IntakePanel` 新增两个受控状态：

- `actor` 默认 `local_operator`。
- `actorNote` 默认空。

表单新增：

- `复核身份` 下拉，选项精确为 `本地操作者`（`local_operator`）与 `代理受托复核（非人类签收）`（`agent_delegated`）。
- 仅代理时显示 `委托与逐项复核依据` textarea，`maxLength={1000}`，提示“依据不能代替逐项答案，不是模型验证或人类签收；不要填写秘密”。

保存 payload 始终显式发送：

```json
{"revision":"当前任务修订","context_token":"当前标准token","answers":"全部逐项答案","acknowledge_review":true,"actor":"local_operator|agent_delegated","actor_note":"local为空串；agent为trim后依据"}
```

行为：

- 默认本地操作者，不自动升级为代理，也不自动 fallback 为用户声明。
- 身份切换、依据变动、任一答案变动都清 `ack`。
- 代理依据为空或纯空白时，即使 `ack` 勾选也不能保存。
- `open`、撤销、任务 ID/修订/消息数变化重置身份、依据和 `ack`，避免串任务。
- 保存失败 `catch` 只显示原错误，不清文字/身份/依据/编辑态，不自动重试或发送模型。
- 原 `context_token`、`revision`、全答案、来源和确认失效语义不变；保存不自动确认需求。

## 隔离 UI 脚本

`tools/check_intake_actor423.cjs`：

- `require(process.argv[2])` 加载绝对路径 Playwright 模块；`argv3` 为项目 `work` 下唯一新输出目录；可选 `argv4` 为被测 `IntakePanel` 绝对路径，默认真实组件，显式替身仅允许 `work` 下文件。
- 动态 import 本机 `frontend/node_modules/vite` 与 `@vitejs/plugin-react`，`configFile:false`，显式 `proxy:{}`，不使用真实 8765 proxy；服务仅绑定 `127.0.0.1` 随机端口，`msedge`/headless。
- 生成私有 `work` fixture HTML/TSX，只挂载真实 `IntakePanel` 与稳定 `useCallback` 父组件；合成 8 基础主题/需求。
- React alias 到 `frontend/node_modules`；真实源码或 `work` 下 baseline 的 3 个相对文件可正常解析。
- 所有 `/api` 仅由 `route.fulfill` 合成；只接受假 GET 合成 Task 的 `/intake` 与假 POST 同 ID 的 `/intake/manual`；其它 API/写与跨源全部 abort 并计数；不使用 `route.fetch`、不启动真实后端/Store/模型。
- 使用真实 UI 按钮/下拉/textarea/ack，捕获 `route.request().postDataJSON()` 与字段集，不直接调用组件 `save()`。

### Root 要求的三处纠正

1. **提交前冻结 token**：`taskInfo()` 快照现在同时捕获当时已 GET 的 `sourceToken`；`assertPayload` 比较该冻结 token，不再在 `await getWait` 后调用 `lastToken`，避免新 GET token 造成误判。token 断言保留。
2. **fake 成功递增 revision**：`manualResult` 成功时同时 `revision += 1`、`message_count += 1` 并更新 token，返回给父组件；下一真实 GET 与父 props 修订一致，提交前 revision 断言保留。
3. **身份清 ack 正对照**：在每次身份切换前重新 `check()` 到 true，再验证切换后为 false；答案/依据变动的正对照保留，不再有空断言。

### 覆盖场景

- 默认 `local_operator` payload（含 8 答案、token、revision）。
- 代理空/纯空白依据禁用且 0 新 POST。
- 有效代理 payload 含 trim 依据，并回显代理来源 `agent_declared`。
- 答案、身份、依据修改分别清 ack。
- fake 422 与 409 各 1 POST 后错误、原文、身份、依据保留，无自动第二 POST。
- 撤销/重开及 Task A→B、同 Task 修订、消息数变化后身份/依据/ack 不继承。
- 保存后 `requirements_confirmed` 保持 false，不自动确认。
- `proof.json` 记录 scenarios、假 API GET/POST 数、payload、外部阻断数、未知 API 阻断数、pageerror；失败非 0。

## 宿主实际结果

Root 同一脚本完成 baseline 与新组件对照，并独立执行旧后端与前端构建：

| 项 | 结果 |
| --- | --- |
| baseline 旧组件 | 12.127 秒退出 1；proof 明确“缺‘复核身份’UI 控件”；1 合成 GET / 0 POST / pageerror 为空；非夹具或编译错误。该反例保留，不算通过场景。 |
| 新组件 UI | 5.384 秒退出 0；8 个连贯场景全部通过；捕获 4 个真实浏览器 POST（2 合成成功 + 422/409 各 1）；0 外部/未知 API/pageerror；payload 六字段、提交前 token、revision、8 答案、actor、trim note 逐项实际断言。 |
| 旧后端 actor 回归 | `backend/tests/test_intake_actor.py` 一次 8 passed，pytest 2.03 秒 / 进程 2.797 秒，0 fail/error/skip；仅既有 Starlette 依赖弃用告警；使用 `FLOWCRAFT_DATA_DIR` 私有 startup-data/pytest-temp，禁真实 HTTP/模型。 |
| 产品构建 | `npm run build` 一次通过，11.791 秒含 tsc/Vite；保留既有大 chunk 告警；未重跑全量。 |

Root 另完整读前端 diff、完整新脚本及三处集中修正，核 `backend/app/intake.py` 逐字未改、`backend/app/main.py` 仅 `0.418.0`→`0.419.0` 一处、无其它产品变更。原 30 Task（含 419 r6）/12 根 965/预算密文资产保持；产品模型总仍仅 419 两次，开发检查模型/Dify 为 0。

## 状态与后续

- 新 `0.419` 尚待源提交/保护部署；**不能写已部署，也不能写 419 完整主线通过**。
- 私有结果目录 `work/intake-actor423-881bc9e289c14c4a89e1b524b3dc88d3` 中 baseline-ui/ui proof、backend/build host 与 junit、root-review.json 保持，不读取/提交。
- 已保存 `P/work/intake-actor423-deployment/before.json`、`preflight.json` 的新 30 Task 基线；后续部署由 Root 执行。
- 上轮 do51568 退出 1 可能为限时且无完成报告，不是已证额度耗尽；同网关 99513 续完正常 0，未提高预算/超时或换账号/模型，不冒称上轮成功。

## 边界

宿主已执行的是隔离 UI、旧后端 actor 回归与一次 build；未执行全量测试、未部署 0.419、未调用产品模型/Dify、未读生产 `work/data`、S 私有基线、actual 419 候选或凭据。隔离脚本只使用公开合成 DOM 与 payload，不证明真实业务或平台通过；源提交存在前不替 Root 关单。

## Root实际部署验收（2026-12-08）

源c35162b已存在；P干净fetch/ff-only同步，已验D/dist按绝对目录检查后归档旧P/dist并逐文件核新67个构建文件一致。停止前实际核旧PID40732、项目解释器、完整0.418快照298文件与管理员归属；原stop/start切换0.419.0-3d94eb7200243c039fb1/298/PID9688，health200、页面index、源/快照全298哈希/完整命令及新管理员归属实际通过。P/work/intake-actor423-deployment的before/preflight/dist-transfer/after/owner-after保留，30Task/12根965及所有预算密文资产前后完全保持，0新增产品模型/Dify。此前“待部署”段落为实施阶段记录，本段更新当前状态。Root据实际检查及源提交关闭423，继续424剩余主线方案；不重放419。

Root补充实际正常页面核对：刷新后服务显示0.419，现有419Task仍r6；打开逐项表单默认本地操作者，切代理后依据栏可见、空依据保存按钮disabled。随后撤销草稿，未提交manual/需求/预算或付费请求；独立读库核30Task/12根965及预算密文资产仍完全保持。该检查验证部署后的入口，不代表419或新425完整主线通过。
