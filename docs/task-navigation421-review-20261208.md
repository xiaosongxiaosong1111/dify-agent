# 421 单一观察的可控浏览器验证：快速切换任务后进入“运行”页

日期：2026-12-08

## 状态

最终宿主 ui3 实际通过：3.303 秒、退出 0，37 个唯一断言全部通过。结论是本次单一合成延迟没有复现产品错误，任务切换期间的 busy/标题身份保护成立；原真实工具事件原因仍未知。

前两次宿主运行未通过，均属测试侧问题且已修正：第一次是合成夹具缺两个 GET 端点、未到门控（2.322 秒）；第二次已到达门控并通过前置断言，失败于对 `fieldset` 误用 Playwright `locator.isDisabled()`（1.976 秒）。两次失败保留，最终通过不累加数目。

本会话只修改以下两个新文件，未修改产品、版本、既有测试、任务队列、README、CHANGELOG 或交接文档：

- `tools/check_task_navigation421.cjs`
- `docs/task-navigation421-review-20261208.md`

本文区分“源码推断”“脚本预期”和“实际结果”。通过范围仅限这个单一合成场景，不外推。

## 目的与边界

只回答一个具体已观察症状：快速点侧栏任务 B 后立即进入“运行”页，界面是否会把旧任务 A 的内容当成 B，或向 A 派发写操作。

- 只使用公开合成任务 A/B 和完全假 API 传输；不调用后端、模型、Dify 或生产 Store，不复制真实 Task 内容。
- 不运行全量测试，不新增功能，不重构。
- 只有一个连贯场景、两个阶段：加载 A；门控 B 的完整详情读取，点 B 后在门控未放行时点“运行”页。
- 不做 B 慢→C 快的额外迟到扩展；不扩大为全异步回归。
- 若脚本发现产品错误，保留反例；不修改产品或放宽断言。

## 源码推断（本轮只读结论，未据此修改）

- `refreshOne` 在切换时递增选择世代并设置目标，只有响应仍匹配世代、目标 id、任务 id 且修订未过期时才 `acceptTask`；迟到响应返回 `null`，错 id/旧修订不进入当前工作区（`frontend/src/App.tsx:237`）。
- 来源身份同时校验已保存任务 id、选择目标和世代（`frontend/src/App.tsx:216`）；任务行另按修订/状态序列拦截旧摘要（`frontend/src/TaskListState.ts:13-20`）。
- 切换期间 `busy` 由 `withBusy('正在切换任务')` 和 `taskLoading` 双重维持（`frontend/src/App.tsx:141,235`）；忙状态按 ticket 所有权清除，旧操作不能清掉新操作的忙提示（`frontend/src/useActivityOwnership.ts:16-17,24-29`）。
- 侧栏点击成功后会把页面切回“需求”（`frontend/src/App.tsx:411`）；步骤页签只调用 `setPage`，没有禁用或身份判断（`frontend/src/App.tsx:413`）。
- 运行页主体位于按 `busy` 等状态整体禁用的 `fieldset.task-controls` 内（`frontend/src/App.tsx:416`），运行按钮自身也按 `busy` 禁用（`frontend/src/App.tsx:446`）。
- `run()` 捕获来源任务 id 与世代，回执必须属于同一来源才被采用（`frontend/src/App.tsx:328-345`）；但发 POST 前没有再次调用 `sourceStillCurrent`，保护依赖按钮禁用与忙态。

因此当前源码更支持“切换尚未完成时的正常旧内容窗口”，不支持“错误采用/错误写入”。这只是源码推断，仍需本次单场景脚本验证。

## 脚本设计（预期，不是结果）

`tools/check_task_navigation421.cjs`：

- 参照 `tools/check_flow_plan_guidance.cjs` 的静态服务器与 `require(process.argv[2])` Playwright 写法。
- 静态服务器只绑定 `127.0.0.1` 的随机端口；所有 `/api/**` 请求由本进程合成响应，绝不 `route.fetch`，绝不访问 8765 或其它真实服务。
- 所有非 GET 请求在路由层计数并 `abort`，不真正发送；所有非同源请求同样计数并阻断。
- 未知 API 返回明确的 404 占位并记录；最终列表非空即失败，不以静默回退造成假通过。
- 浏览器使用已有 `msedge`、headless；页面默认超时和关键等待均为 10 秒。总进程 90 秒由 Root 控制，脚本不自建替代性总超时。
- 不使用 download，不操作用户浏览器。
- `argv4` 必须是仓库 `work/` 下不存在或为空的唯一输出目录；`argv3` 必须是 `frontend/dist` 或 `work/` 下的独立构建。

阶段一：

1. 用合成 `meta/settings/providers/environments/task-summaries/runtime` 和最小合法任务字段打开 A；A 配置为不可运行（无 Dify App、不可启动）。
2. 断言页头与侧栏 active 均为 A、修订为固定值。
3. 断言真实可用的任务编辑按钮“修改任务名称”未禁用。不把 A 本来不可运行当成“加载中写操作被禁用”的证据。
4. 断言本阶段非 GET 为 0、无 pageerror、无 console error、无未识别 API、无可见错误告警。

阶段二：

1. 门控 `GET /api/tasks/<B>` 的完整详情读取；必须等门控实际进入，绝不以固定睡眠代替。
2. 点击侧栏 B，确认请求进入门控后，不等待标题，立即点步骤页签“运行”。
3. 断言页头、侧栏 active、修订仍为 A；显示“正在切换任务”；“修改任务名称”禁用；运行按钮禁用；`fieldset.task-controls` 禁用。
4. 对该禁用运行按钮做一次程序化 `click()`，断言仍无非 GET 请求（若真派发会被路由阻断并计数，测试失败），以直接覆盖“错误任务写入”。
5. 放行 B 后等待标题 B、侧栏 active B 与修订值 B；断言页面按现有侧栏行为回到“需求”，忙提示消失，编辑按钮恢复可用。
6. 最终断言 0 非 GET、0 非同源请求、0 未知 API、0 pageerror、0 console error、0 可见错误告警；记录 A/B 完整详情读取次数。

## 首次实际运行与夹具修正（2026-12-08，宿主提供）

首次实际运行未通过：进程约 2.322 秒、退出码 1，失败断言为 `phase1_no_console_error`。已通过的阶段一断言包括 A 标题、侧栏 active、修订 v4、编辑按钮可用、零写入、pageerror 为空。共 24 个 GET；两个未识别 API 导致 404 与 1 个页面告警：

- `GET /api/tasks/11111111-1111-4111-8111-111111111111/planning`
- `GET /api/tasks/11111111-1111-4111-8111-111111111111/interviews`

这不是产品 bug，且未到达门控阶段。原因是对应前端请求的最小合法空响应没有合成。本次只补这两个端点，不把未知 API 改成模糊通配，不移除严格未知/console/告警检查，不改产品。

补充依据与实际最小响应：

- `frontend/src/App.tsx:288` 以 `api<{runs:PlanningRun[]}>` 读取 `/tasks/:id/planning`，取 `runs.at(-1)||null`；合成 `{runs:[]}` 即可表示无规划记录。
- `frontend/src/InterviewProgressPanel.tsx:4,10,12` 要求访谈状态含 `task_id`、`revision`、`operations` 数组和 `note`；合成 `{task_id,revision,active_operation_id:null,operations:[],note:"公开合成任务没有访谈记录。"}` 即可表示无访谈记录。
- 两个响应按 A/B 各自的任务 id 与修订返回，A、B 切换后复用同一合法结构。

同时修正失败回执：此前 catch 分支未更新 `proof.response_modes`，即使已有合成 GET 响应仍显示为 0。现在失败 `proof.json` 使用实际 `syntheticFulfilled` 与 `routeFetchCalls` 计数，后端/Dify/模型 HTTP 仍为结构上的 0。失败回执另记录 `alert_roles`。

首次运行只验证到阶段一，因此阶段二涉及的运行页端点（如执行费用、资源进度、样例编辑器/草稿、运行输入 schema、上限预检）在首次失败时尚未覆盖；这些端点在第三次 ui3 的 49 个合成 GET 中已一并满足并通过，但仍只属于本场景覆盖。

## 第二次实际运行与测试 API 修正（2026-12-08，宿主提供）

第二次 ui2 运行约 1.976 秒、退出码 1，失败断言为 `phase2_task_controls_fieldset_disabled`。此前已通过：阶段一 A 的全部断言、B 完整详情门控实际进入、“运行”页签激活、页头/侧栏仍为 A、修订 v4、切换忙提示、编辑按钮禁用、运行按钮禁用。共 30 个 GET、29 个合成响应已返回；零未知 API、零页面告警、零 console error、零 pageerror、零非 GET、零非同源请求。

这是测试 API 用法错误，不是已证明的产品 bug。根因（仅依据 Root 已读的本机 Playwright `coreBundle.js` 证据）：`isNativelyDisabled` 使用的 `isNativeFormControl` 只覆盖 `BUTTON/INPUT/SELECT/TEXTAREA/OPTION/OPTGROUP`，不包含 `FIELDSET`；因此把 `locator.isDisabled()` 直接用于 `fieldset` 不会检查其自身的 `disabled` 属性。同一阶段已用 `button.isDisabled()` 通过运行按钮禁用检查，成员按钮禁用成立。

修正：不再对 `fieldset` 使用 `locator.isDisabled()`，改为在同一断言中读取 DOM 元素并记录 `{tagName, disabled, hasDisabledAttribute}`，仅当 `tagName === 'FIELDSET'`、反射属性 `disabled === true`、且 `hasAttribute('disabled') === true` 时通过。断言未删除；`button.isDisabled()` 检查保留；忙态与产品代码未改，其它预期未扩。

## 第三次实际运行（ui3，最终通过）

宿主使用同一 `tools/check_task_navigation421.cjs`、同一独立 dist 与全新 ui3 输出目录运行，未重复构建。结果：

- 3.303 秒，退出码 0。
- 37 个唯一断言全部通过。
- 49 个 GET 全部由脚本合成响应；A、B 完整详情各读取 1 次。
- 0 非 GET、0 非同源请求、0 未识别 API、0 pageerror、0 console error、0 页面告警。
- `fieldset.task-controls` 的 DOM 检查三项全为真：`tagName === 'FIELDSET'`、`disabled === true`、`hasAttribute('disabled') === true`。
- 切换 A→B 后按现有侧栏行为回到“需求”页，忙提示清除，任务编辑按钮恢复可用。
- 阶段二覆盖到运行页（执行费用、资源进度、样例编辑器/草稿、运行输入 schema、上限预检等）均由合成响应满足；本次仍只有一个场景。

独立构建与静态检查（Root 执行）：

```text
npm run build -- --outDir <work/navigation421-95432b46228d439191cb8a9d6b628a8e/dist>
```

该构建此前通过，仅有原有大 chunk 警告；第三次 ui3 复验沿同一 dist，未重复 build。`node --check`、`diff --check` 也通过（宿主未提供完整命令行细节）。

Root 独立读取了完整脚本与两轮精确差异，核对：37 个唯一断言、49 个合成响应、原 29 Task／12 根 965／预算密文资产及运行 `0.418.0-4b130437bb962231a6fe` 保持不变；无产品源码修改、部署或产品真实模型/Dify 调用。

私有结果目录为 `work/navigation421-95432b46228d439191cb8a9d6b628a8e`，Root 审计 `root-review.json`；本文不读取该私有目录内容。

## 脚本回执说明

脚本成功时写 `proof.json`（`state: "passed"`），包含实际断言、请求计数、仅合成传输和无生产调用的标志；任一断言失败时 `proof.json` 为 `state: "failed"`，记录失败的断言名、错误、pageerror/console error/未识别 API 列表，并以非零退出。

## 结论（本次，限定范围）

- 本次单一合成延迟没有复现产品错误；任务切换期间的 busy 提示与标题/侧栏身份保护成立。
- 原真实工具事件（420 观察）的具体原因仍未知，不能声称已证明其点击/等待时序根因。
- 不声称所有任务隔离、全部异步编辑或 419 真实模型范围已通过。
- 该通过只覆盖这一个合成场景；若后续要扩大到其它异步操作，需要新的、明确限定的验证。

## 实际结果

- 第一次宿主运行（ui）：未通过，合成夹具缺端点，未到门控；2.322 秒，不是产品错误证据。
- 第二次宿主运行（ui2）：未通过，失败于 `fieldset` 的测试 API 误用；1.976 秒，门控与前置身份/禁用断言实际通过，不是已证产品 bug。
- 第三次宿主运行（ui3）：通过，3.303 秒、退出 0、37 个唯一断言全过、49 个 GET 全合成、零非 GET/foreign/未知 API/pageerror/console/页面告警。
- 三次运行不累加数目；前两次失败保留为测试侧历史。
