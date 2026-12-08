# 422 隔离浏览器取件：实施卡、首次失败与最终 Host 通过（2026-12-08）

## 状态

- **最终受控复验由 Root 实际执行并通过：4.219 秒、退出 0。** 正常“下载报告”“下载当前交付包（ZIP）”按钮各 1 次点击/1 次请求；2 个 Playwright download 事件且均为 blob，真实 `saveAs` 文件存在。报告 344484 bytes、ZIP 60068 bytes。
- 最终 33 个本机 GET；非 GET/跨源/forbidden/unknown/非 200/pageerror/console 均为 0。固定 0.418 runtime、Task r15、advanced-chat、name、App 身份核过；`task-summaries` 仅保留目标 Task。报告/ZIP 请求各 1，未使用 API 直下。
- Root 在完整审查脚本与精确返工后独立复核：ZIP 5 成员逐一 hash/大小全符 manifest；manifest 固定 Task/r15/App，`platform_checked/business_verified/network_requested/task_changed` 四 flags 均为 false；ZIP 内 DSL 与旧 398 修改版逐字一致，SHA-256 `979060a14c8d053ea353a72fdcce131847f3fdb9053663244ada1c0c1c8b8f9e`。两份报告 header/type/r15/task_id/task_revision=15 核对通过；整份字节不同，不称相同 SHA（`backend/app/main.py:1610` 的 `captured_at` 动态）。
- Root 新增只读报告差异核对（`report-diff-review.json`）：两份报告各有 3 处 `captured_at`；仅将这类完整 ISO 捕获时间归一后，整份文本相同；原始字节确实不同，未改文件或时间戳；原文未发送模型。
- **首次初检 3.493 秒、退出 1 的零下载失败保留，不计入本次命令/事件数。** 失败为 `no_fatal_before_click`/`target_query`，原因是夹具把 `frontend/src/TaskNextStep.tsx:15` 的 `next-step?revision=...` 误归入无 query；`backend/app/task_next_step.py:75-83` 仅本机 store/environment/`has_secret` 布尔读取，不发 Dify、不取明文 Key。修正后第二次 `files2` 成功；第一次 `files` 与 `first-precheck-root` 封存。
- 本次无产品改动/部署/真实模型/Dify/生产写入/重建；复用同一 421 独立 dist；旧 420 CUA 未重放，用户浏览器未动。29 Task/12 根 965/预算密文资产保持。
- 首次执行前 Root 审查已修正：原始 `argv[3]/argv[4]` 必须存在且绝对，output 严格在项目 `work/` 下且非 work 根，dist 仅 `frontend/dist` 或 `work/` 子目录；report/ZIP 一次性许可在发 proxy 前消耗，`abortRoute` 安全返回。该修正不改变最终通过范围。
- 新增脚本：`tools/check_browser_delivery422.cjs`；新增本文。未修改产品、既有测试、版本、队列、README、CHANGELOG、HANDOFF；DeepSeek 未提交、未运行命令；两次初检均由 Root 执行。
- 420 的 CUA `waitForEvent` 丢会话事件不重放，不算通过，也不据此判定产品 bug；本次隔离 Edge 结果不能冒充原用户浏览器会话恢复，也不外推所有浏览器兼容。

## 目标与页面入口

- Task `1154f0c0-5e01-4492-b5c7-97bfbbbc2a61`，r15，`advanced-chat`，name `Sierra售后自主验收337`，App `e44031f6-99bb-46c8-8cf7-32f52fb4187f`。
- 只进入“构建”页；只点击“下载当前交付包（ZIP）”和“下载报告”各一次。不进入配置/流程/运行页，不打开设置或环境对话框，不点构建/导入/运行。
- 复用已有独立前端快照 `work/navigation421-95432b46228d439191cb8a9d6b628a8e/dist`（只作为 `argv[3]` 路径，不读取该目录的私有回执/原始输出，不重新构建）。
- 静态服务只绑定随机 `127.0.0.1` 端口；上游固定 `http://127.0.0.1:8765`。

## 本机 GET 精确白名单

`ID` 为上述 Task ID，`REV=15`。所有 API 请求必须为 `GET`、同源（静态随机端口），并按下述条件放行；其余一律 abort 并计数。

全局固定（不得带 query）：
- `/api/meta`
- `/api/settings`
- `/api/providers`
- `/api/environments`
- `/api/task-summaries`
- `/api/runtime`

目标 Task 固定：
- `/api/tasks/ID`，仅允许无 query 或唯一 `workspace_view=compact-v2`。
- `/api/tasks/ID/acceptance`
- `/api/tasks/ID/planning`
- `/api/tasks/ID/interviews`
- `/api/tasks/ID/execution-limits`
- `/api/tasks/ID/execution-limits/preflight?revision=15&requested_runs=N`（N 仅 1—100 的规范整数，无重复/额外 query；本机预检，不保留槽）
- `/api/tasks/ID/assistant-routing`
- `/api/tasks/ID/planning-tool-policy`
- `/api/tasks/ID/budget`
- `/api/tasks/ID/reference-dsl`
- `/api/tasks/ID/intake`
- `/api/tasks/ID/configuration-proposal`
- `/api/tasks/ID/case-proposal`
- `/api/tasks/ID/conflicts`
- `/api/tasks/ID/coverage`
- `/api/tasks/ID/dsl-merge/draft`
- `/api/tasks/ID/failure-watch`
- `/api/tasks/ID/resource-progress`
- `/api/tasks/ID/execution-costs`
- `/api/tasks/ID/run-input-schema`
- `/api/tasks/ID/test-cases/editor`
- `/api/tasks/ID/test-cases/draft`

除 `execution-limits/preflight` 的固定 query 外，上述目标后缀均不得带 query。另：
- `/api/tasks/ID/next-step?revision=15`：唯一 `revision=15`，无重复/额外键；否则 abort 并计数。不得用通配 query 放宽。
- `/api/tasks/ID/report`：无 query，最多 1 次，且仅在点击“下载报告”前由脚本置一次性 armed 许可；初始拒绝。
- `/api/tasks/ID/delivery-bundle?revision=15`：唯一 `revision=15`，最多 1 次，且仅在点击“下载当前交付包（ZIP）”前 armed；初始拒绝。

明确拒绝：
- `runtime-key`、`runtime-key-creations`；
- 任何 `/api/environments/{id}/...` 子路径；
- `/tools`、`/ds`、`/run` 及 `/api` 下的同类路径；
- 任意其它 Task ID；
- 任意非 GET、跨源请求、未列出 API、带额外 query 的请求。

## 严格条件

- `route.fetch` 仅到 `http://127.0.0.1:8765`，`maxRedirects:0`、`maxRetries:0`、`timeout:5000`；非 200 或内容/身份不符即失败；不代理重定向，不二次请求，不换端口。
- `/api/task-summaries` 使用真实 JSON，但只保留唯一目标 Task 的摘要，检查目标唯一存在，保留顶层协议 schema；不输出其它 Task 正文。完整 Task 详情只在浏览器/进程内存校验，不保存、不打印。
- `/api/runtime` 的 `build_id` 必须为 `0.418.0-4b130437bb962231a6fe`；未核端口时该检查失败即停止。
- Task 详情严格核 `id`、`revision=15`、`app_type=advanced-chat`、`name`、`dify_app_id`；不修改详情或下载字节。
- `/api/tasks/ID/next-step` 只允许唯一 `revision=15` query；无重复/额外键，否则 abort 计数。依据 `frontend/src/TaskNextStep.tsx:15` 与 `backend/app/task_next_step.py:75-83`：该 GET 仅本机 store/environment/`has_secret` 布尔读取，不发 Dify、不取明文 Key。
- 页面只使用构建页；下载前等待本机初始读取稳定、按钮禁用解除，并核 `h1`、`修订版 v15`、侧栏 active 行。
- 下载用 Playwright 进程内 `download` 事件，点击前及时设置 promise 的 catch；等待真实 `download` 事件并 `saveAs` 到固定 safe 名（`report-r15.md`、`delivery-r15.zip`），再记录 SHA-256/字节/实际建议文件名。不得用 API 直下替代按钮。report/ZIP 的 armed/duplicate/query 校验通过后、在发 `proxyGet` 之前即消耗 armed 并计为已派发尝试；200 后不再增量。重复请求或失败均不再次转发，失败封存，不重试。
- ZIP 前端仍执行原 `X-Sierra-Revision`/`content-type` 校验；代理只 `fulfill({response})`，不重写/制造响应头。
- 失败写 `proof.json` 并非 0 退出，只写错误类别/断言，不反射响应内容；`finally` 关闭自有浏览器/服务器，不操作用户浏览器或其它进程。
- 不把“18 次启动用尽”类提示当错误，只记录告警数量；严格检查 pageerror、console error 与下载组件错误。

## `proof.json` 最少字段

- 文件：报告/ZIP 的路径、bytes、sha256、实际建议文件名、事件来源（Playwright download 事件，blob）。
- 请求：ZIP/report 各 1 次；请求路径计数（不含 body）；`mutating/foreign/forbidden/unknown` 均为 0。
- 身份：runtime build、页面身份、Task/r15/App 字段；`local_readonly_mirror=true`、`summary_filtered=true`。
- 推导标志：`product_model_dify_writes=0`（由严格白名单与零 forbidden/unknown 推得，不是伪造账单）。

## Host 执行与后续校验

- 第一次初检已由 Root 执行并失败封存；只修正 `next-step` 精确夹具条件后，第二次受控初检 `files2` 通过（4.219 秒、退出 0）。第一次失败不累加命令数或事件数，不重放、不循环。
- 最终实际：报告 344484 bytes、ZIP 60068 bytes；按钮各 1 次点击/1 次请求；2 个 Playwright download 事件且均为 blob；真实 `saveAs` 文件存在；33 本机 GET；非 GET/跨源/forbidden/unknown/非 200/pageerror/console 均为 0。
- Root 独立复核：ZIP 5 成员逐一 hash/大小全符 manifest；manifest 固定 Task/r15/App，四个 static flags 均为 false；ZIP 内 DSL 与旧 398 修改版逐字一致（SHA-256 `979060a14c8d053ea353a72fdcce131847f3fdb9053663244ada1c0c1c8b8f9e`）；两份报告 header/type/r15/task_id/task_revision=15 通过，整份字节不同，不称相同 SHA。
- 命令由 Root 提供：`node tools/check_browser_delivery422.cjs <绝对Playwright模块> <已有独立dist> <项目work/下唯一空目录>`。Root 控制总进程 90 秒；不自动重试、不换端口、不直下文件。
- 脚本不解析 ZIP、不读取旧 398 包；Root 执行后另用只读 Python 核：ZIP manifest 每成员 hash/大小、Task/r15/App、static flags；ZIP 内所有成员按 manifest 逐字节核对，ZIP 内 DSL 与旧 398 修改版逐字相同；报告 header/Task id/r15 与内容身份一致。**独立报告与 ZIP 内报告不要求整份同 SHA**：`backend/app/main.py:1610` 的 `grouped_usage` 每次调用都写 `captured_at=now()`，两者可能仅因捕获时间不同而字节不同；核 Task/r15/内容身份即可，不伪造报告时间戳、不修改响应字节。
- 本卡至此记录**最终 Host 通过**；通过范围仅限本次隔离 Edge/真实本机只读镜像/既有 r15，不外推原 420 内置浏览器会话或所有浏览器兼容。

## 数据保护与私有输出

- Root 私有输出目录为 `work/browser422-e78a272374374238b7b4ad99067a6452`；其中 `before.json`、`first-precheck-root.json`、`files/proof.json`（首次失败）、`files2/proof.json`（最终）、`host2.json`、`root-review.json` 等均不提交、不读取、不发送下载原文。
- 报告/ZIP 字节只留本机私有输出；本文只记录 Root 实际摘要的 bytes、SHA 与身份结论，不包含正文/密钥。
- 29 Task/12 根 965/预算密文资产保持；本次无产品改动、部署、真实模型、Dify 或生产写入。

## 已知风险

1. **Dify 触发**：环境 models/model-parameters/datasets 会调用 Dify；脚本已明确拒绝，且只进构建页，不触发配置页选择器。若出现即失败封存。
2. **端口/后端身份**：本次经固定 8765 读到 0.418 runtime 并核 build；端口或部署变化仍 fail-closed。
3. **未列 GET**：真实任务可能请求 421 合成集之外的本机端点；脚本 fail-closed，不静默放行、不循环重试。
4. **下载事件**：本次隔离 headless Edge 已实际产生 2 个 blob download 事件并 `saveAs` 成功；只证明本次环境，不外推所有浏览器或原 420 CUA。
5. **5 秒代理上限**：ZIP/报告若打包超过 5 秒会失败；这是本次固定边界，不自动放宽。
6. **报告无修订头**：报告 GET 不带 revision、响应无 `X-Sierra-Revision`；身份只能从正文与页面 r15 身份核对。
7. **内容边界**：下载字节只存项目 `work/` 下私有输出；不打印/报告正文，不执行 ZIP 内代码，不递归扫盘。
8. **报告捕获时间**：每次 `/report` 调用的 `captured_at=now()` 不同，独立报告与 ZIP 内报告可能字节不同；只核 Task/r15/内容身份，不要求整份同 SHA，也不伪造时间戳或改写响应。
9. **next-step query**：首次失败源于夹具把该 GET 当作无 query；现独立要求唯一 `revision=15`。若实际请求不是该唯一键值，继续 abort 计数，不放宽为通配 query。

## 文件

- `tools/check_browser_delivery422.cjs`（本卡实施脚本）
- `docs/browser-delivery422-result-20261208.md`（本卡，首次失败与最终 Host 通过）
- `docs/deepseek-task422-browser-file-closeout-20261208.md`（追加实施说明）
