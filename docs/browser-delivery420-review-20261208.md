# 420 浏览器正常页面取件：工具阻断与当前进度（2026-12-08）

本报告只依据 Root 提供的实际事实与本轮已读应用源码，不读取生产 `work/data`、实际候选/模型原文/Key/私有 S 基线，不重放模型或 Dify，不运行 pytest。本报告不写“420 原内置浏览器调用已通过”，也不写“0.418 源码缺陷已修复”；422 的独立隔离 Edge 补证另列，且不外推 420 原会话或所有浏览器。

## 结论

- 正常页面入口已经存在并可点击：构建页“下载 artifact”“下载报告”“下载当前交付包（ZIP）”，运行页“下载当前交付说明”“下载当前交付包（ZIP）”。本轮只读源码未发现已确认缺陷，未改源。
- 420 原调用未取得 download 对象或文件路径；具体工具失败根因尚未定位，保留 blocked 记录。它不证明 GET 未发生、文件未落盘，也不证明产品失败；422 另行以独立隔离 Edge 补证。
- 403 已有的本机 API 200 和 398 主案例证据保持有效，但不能替代本次正常页面取件；两者不能互相冒充。
- 422 后续已在**独立隔离 Edge + 真实本机只读镜像**中取得 ZIP/报告实际文件，补齐一般浏览器文件证据；但 420 原内置浏览器会话未恢复、该工具具体根因仍未定位，不能写 420 原调用成功或所有浏览器兼容。
- 当前 0.418 页面、29 Task 与数据保护基线保持；419 仍未批准，本次 0 新产品模型/Task/Dify/构建/发布/试跑。

## 422 后续补证（独立隔离 Edge，2026-12-08）

- 422 最终 Host 实际通过：4.219 秒、退出 0；报告 344484 bytes、ZIP 60068 bytes；正常“下载报告”“下载当前交付包（ZIP）”各 1 次点击/1 次请求；2 个 Playwright download 事件且均为 blob，真实 `saveAs` 文件存在；33 本机 GET；非 GET/跨源/forbidden/unknown/非 200/pageerror/console 均为 0；固定 0.418 runtime、Task r15、advanced-chat、name、App 核过；摘要仅目标 Task。
- Root 独立复核：ZIP 5 成员逐一 hash/大小全符 manifest；manifest 固定 Task/r15/App，四个 static flags 均为 false；ZIP 内 DSL 与旧 398 修改版逐字一致（SHA-256 `979060a14c8d053ea353a72fdcce131847f3fdb9053663244ada1c0c1c8b8f9e`）；两份报告 header/type/r15/task_id/task_revision=15 通过，整份字节不同，不称相同 SHA（`backend/app/main.py:1610` 的 `captured_at` 动态）。
- 422 首次初检 3.493 秒零下载的夹具失败保留，不累加；最终 `files2` 成功。复用同一 421 独立 dist；旧 420 CUA 未重放，用户浏览器未动；无产品改动/部署/真实模型/Dify/生产写入/重建；29 Task/12 根 965/预算密文资产保持。
- 范围边界：这是独立隔离 Edge 的取件，不是恢复 420 原内置浏览器会话；不能据此声称 420 原调用成功，也不外推所有浏览器。Root 可据新证据关闭“一般浏览器文件证据”缺口，但 420 的失败与未知原因保留。详见[422实际](browser-delivery422-result-20261208.md)。

## Root 实际事实（唯一依据）

- 实际操作 0.418 页面 / 29 Task；正常点击已有 Sierra 售后自主验收 337，等待正确 heading 后，r15“下载当前交付包（ZIP）”按钮 `enabled=true`。先前一次切换后立即换 panel 仍停旧任务；按真实旧页面重读后单独点击任务切换成功；无写操作，不因竞态推断产品 bug。
- Root 用文档公开的 `waitForEvent('download')` 在点击前创建等待，对正常 ZIP 按钮尝试一次；调用工具请求 `timeout_ms 35000`，实际工具回执 walltime `3079.6592` 秒后失去 node_repl continuation。没有返回 download 对象/路径；不证明 GET 已发生、产品失败或文件未落盘。未重复点击，未用 403 已有 API 包替代本次页面证据。
- 恢复轻量库存时能看到原 IAB 标签仍存在；两个常见下载目录未见目标名前缀，只说明**未定位**，不代表全机无下载；未做全盘搜索，也未更改产品来迎合工具。
- `D/work/browser420-e87fccd4c1be4921883846fb43b6ef09/before.json`、`after.json` 仅为 Root 私有基线/结果（本报告不读取该目录）；前后原 29 Task/12 根 965/预算密文资产完全保持。本次 0 新产品模型/Task/Dify/构建/发布/试跑，主任务 18/18 不重置。
- DeepSeek 会话 `find92421/session6cda7180-a83f-43b9-bb92-a9446849b90e` 已正常返回；Root 已核正常入口。
- 419 仍未批准；用户“按任务进度，做完自动下一项”的澄清不被解读为 419 授权；刚才仅只读核对，无 419 Task/产品模型。

## 已读源码入口与请求链

| 页面 | 按钮 | 请求 | 源码 |
| --- | --- | --- | --- |
| 构建页 | 下载 artifact | `GET /api/tasks/{id}/artifact` | `frontend/src/App.tsx:419`、`:326` |
| 构建页 | 下载报告 | `GET /api/tasks/{id}/report` | `frontend/src/App.tsx:419`、`:326` |
| 构建页/运行页 | 下载当前交付包（ZIP） | `GET /api/tasks/{id}/delivery-bundle?revision=N` | `frontend/src/DeliveryBundleDownload.tsx:14`、`:25`；`App.tsx:419`、`:422` |
| 运行页 | 下载当前交付说明 | `GET /api/tasks/{id}/report` | `frontend/src/SavedAppProgress.tsx:23`；`App.tsx:421` |

后端路由与响应：

- `backend/app/main.py:1571-1572` 的 `report()` 调用 `get_task(item_id)`，只从本机任务存储读取；导入/成功运行数仅由本机 `runs` 记录统计。响应在 `backend/app/main.py:1685`，仅 `Content-Disposition: attachment; filename="report-r{revision}.md"`，没有 `X-Sierra-Revision`。
- `backend/app/delivery_bundle.py:45-48` 的 `download()` 先 `h.require_revision(task, revision)`；`backend/app/main.py:121-123` 不符时 409“方案已变化”。`delivery_bundle.py:89-117` 在内存组装 ZIP 并返回 `media_type='application/zip'`、`Content-Disposition` 与 `X-Sierra-Revision`。
- `backend/app/main.py:1554-1561` 的 artifact 响应带 `X-Sierra-Revision`，但前端 `App.tsx:326` 的 `dl('artifact')` 未做该头或 content-type 核对。

## 纯本机读取与修订/App 绑定

- 纯本机：`delivery_bundle.py:1` 模块注释明确“One local snapshot for artifact/report delivery; never dispatch external work.”；路由在 `store.lock` 内读取任务与本机产物文件，工件路径校验在 `delivery_bundle.py:58-67`；打包前后用 `task_digest` 比较（`:76`、`:87-88`），未写任务、未调用模型或 Dify。
- 修订绑定：ZIP 由前端传入 `revision`，后端 `require_revision` 校验，响应头回传 `X-Sierra-Revision`，前端 `DeliveryBundleDownload.tsx:17` 再核对；manifest 记录 `revision`、`task_snapshot_sha256`、`artifact_integrity_basis`（`delivery_bundle.py:92-101`）。
- App 绑定：manifest 的 `app_id` 取自 `task.dify_app_id`（`delivery_bundle.py:93`）；报告正文的导入/运行统计按当前 `dify_app_id` 与当前 `environment_id` 过滤（`main.py:1576-1579`）。报告下载本身不带 revision 参数，服务端按任务当前修订生成，响应无修订头；这是已读事实，未确认为缺陷。

## 错误回退与浏览器落盘能力

- ZIP 前端有明确错误显示：非 2xx 读取 `detail` 或回退“交付包准备失败，请核对已保存修订。”；头/类型不符“交付包响应与当前修订不符，未下载。”；大小不在 `1..18,000,000` 字节“交付包大小无效，未下载。”；`catch` 通过 `role="alert"` 显示（`DeliveryBundleDownload.tsx:16-22`）。20 秒 `AbortController` 超时，`epoch` 防旧回执覆盖。
- 报告/artifact 前端通过 `api()` 抛错显示 HTTP 状态或 `detail`（`App.tsx:105`），但 `dl()` 在 `anchor.click()` 后立即 `revokeObjectURL`，没有“已交给浏览器/请查看下载列表”提示，也没有下载完成或保存失败回调。
- 所有入口都是 `URL.createObjectURL(blob)` + `anchor.download`（`App.tsx:326`、`DeliveryBundleDownload.tsx:20-21`）。页面源码本身不向脚本提供实际保存路径，也没有下载完成回调；这是普通网页行为。本次使用的是独立浏览器自动化接口的 download 事件/对象，该接口本次没有返回对象或路径，**具体工具失败根因尚未定位**。不能因为页面不提供路径回调，就把本次自动化接口未返回归因于页面设计；两者是不同层的问题。因此浏览器文件路径证据仍无法由页面源码取得，需由外部浏览器/自动化工具取证。

## 尚缺什么

1. 本次正常页面 ZIP 按钮点击后浏览器实际产生的 download 对象、文件名与落盘路径。
2. 该文件在文件系统侧的实际字节、成员摘要与 manifest 修订/静态 flags，且需与 398 已保存修改版 DSL 一致（本轮未执行、未声称）。
3. 报告按钮在正常页面的同类浏览器取件证据（403 仅覆盖本机 GET 200 与页面可点）。
4. 普通使用者完整体验、代表性真实场景、客户环境、真实 Dify 手改往返与自然令牌到期等真实条件证据，见[剩余验收清单](remaining-acceptance-20261129.md)。

422 后续已在独立隔离 Edge 中对第 1—3 项取得实际 ZIP/报告文件与 manifest 身份证据；第 1 项的**原始 420 内置浏览器会话**仍未取得，不删除该失败历史。以上其余真实条件仍不能由 403 已有 API 200、420 超时或 422 隔离取件替代。

## 数据保护

- 未读取生产 `work/data`、实际候选/模型原文/Key/私有 S 基线，未读取 Root 私有 `D/work/browser420-…/before.json`/`after.json`；也未读取 422 私有输出 `work/browser422-…` 的 proof/files/root-review。
- 未重放模型或 Dify，未 pytest，未执行 ZIP 内代码或外发其内容；本次 0 新产品模型/Task/Dify/构建/发布/试跑；主任务 18/18 不重置。
- 依据 Root 事实，前后 29 Task、12 根 965、预算密文资产保持；本报告不新增资源、不恢复版本、不修改确认。

## 有界剩余建议（依据已读现行剩余清单）

- **具体可独立代码缺口**：未确认。已读入口、请求、错误回退均存在；`dl('artifact')`/`dl('report')` 未核对修订响应头以及浏览器无落盘回调，是观察到的实现差异，但本轮无证据证明其为产品缺陷，不列为新功能需求，也不在无 Root 限定写范围前修改。
- **需真实模型/客户/平台/工具条件**：
  - 正常浏览器取件：422 已在独立隔离 Edge/真实本机只读镜像取得 ZIP/报告实际文件；原 420 内置浏览器会话仍未恢复、具体根因未定位，且不外推所有浏览器。
  - 第 1 组普通使用者完整体验：本机页面/API 走查可做，真实模型复验需新授权。
  - 第 2 组材料/冲突/多库/配置语义质量：需真实模型与代表性客户材料。
  - 第 3 组客户权限与目标环境：需客户只读账号、环境清单与授权。
  - 第 4 组 Dify 手改往返：需真实 Dify 读写授权与受控应用。
  - 第 5 组真实远端/自然令牌到期：需 Dify 授权与真实时间窗口，402 本机恢复不替代。
  - 第 6 组轻量路由收益：需真实模型调用与明确费用边界；默认关闭时不适用。
  - 第 7 组真实订单接口：依赖具体接口资料与业务授权，当前无。
  - 第 8 组安装启动：已有受控 Windows 证据，无新增动作；非 Windows/所有网络环境仍为边界。
  - 第 9 组能力边界：仅当具体业务出现未适配项时再形成缺口。
- 不为维持循环造测试或新验收准备；不承诺无法完成的外部条件。

## 边界声明

本报告证明的是：正常入口与请求链已读、纯本机读取与修订/App 绑定成立、ZIP 有前端错误回退；420 的原始工具调用未取得 download 对象/路径。422 后续独立隔离 Edge 已取得实际 ZIP/报告并核 manifest/身份，因此可关闭“一般浏览器文件证据”缺口；但 420 原内置浏览器会话未恢复、工具具体根因未定位，仍保留失败记录。上述均不证明 0.418 无缺陷、业务通过或全部产品完成，也不外推所有浏览器兼容。
