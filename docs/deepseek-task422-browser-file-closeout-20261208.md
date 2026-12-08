# DeepSeek任务422：既有成果的浏览器ZIP与报告取件

2026-12-08；紧接421关闭自动推进。420因内置浏览器download事件工具丢会话未取得路径，旧失败必须保留，不重用该CUA等待、不操作用户已开的浏览器或桌面宿主。现有项目UI检查使用已安装Playwright CLI；本项尝试用全新隔离Edge浏览器验证同一个已保存成果的下载，不是恢复旧真实模型/Dify批。

## 范围
只针对已有Task1154f0c0-5e01-4492-b5c7-97bfbbbc2a61/r15/Sierra售后自主验收337，App e44031f6-99bb-46c8-8cf7-32f52fb4187f；原18/18启动已满，绝不新运行/修改/构建/发布/登录/模型/Dify。0生产写入，只允许必要本机读取。旧29Task/12根965/预算密文资产保持；419仍need-user，不借任何旧槽。

## 阶段一只读调查
DeepSeek读取本任务、420已审报告及正常UI ZIP/报告入口、backend/app/delivery_bundle.py、报告GET路由最小片段、既有tools/check_flow_plan_guidance.cjs（只参考服务器/本机GET限制）和421脚本。最多8个相关文件，不通读项目，不读P或D的work/data、S私有检查点、实际模型原文/候选/凭据。查明准确GET白名单、下载按钮/文件名/修订身份、ZIP manifest及报告身份字段。给出固定路径列表和风险；现在不写代码、不运行命令。

## 待Root限定的实施
全新隔离前端静态镜像与浏览器，使用421已有独立dist，不再构建；所有请求严格仅本机127.0.0.1，非GET/不在白名单/其它Task/任何外部请求必须阻断计数。只读镜像可以将摘要列表筛为本项已有Task避免读取其它真实正文，保留真实r15详情/ZIP/报告字节不改。报告须如实注明隔离镜像与真实本机GET，不称恢复原内置浏览器会话。

普通用户同样按钮click触发download，最多ZIP和报告各一次，真实文件saveAs到D/work唯一空目录。禁止用API直接下载替代按钮、禁止等待原420对象或递归扫盘；单事件10秒、Root总进程90秒上限，技术失败封存输出，不循环重试。下载内容/供应商原文只留本机私有work，不输出或发送DS；报告仅哈希/字节/身份校验结论。DS只实现脚本/报告，Root执行和解压验证，不让DS读实际内容。

若GET路径无法明确证明本机读取而可能触发Dify则先报告并不执行；不为了“通过”放宽白名单。Root将指定允许的新脚本/报告文件，未获限定前不改产品或既有测试。

## 验收
正常页面实际下载的两个文件路径/字节真实存在；ZIP manifest task/r15/App/static标志核对，内DSL与旧398修改版逐字哈希相同；报告Task/修订与对应成果一致。所有其它请求/副作用零且旧保护全过。不得以403旧API响应或文件已存在替代本次浏览器取件，普通新浏览器结果不外推所有浏览器。实际通过且源提交存在才done，420以新证据说明补齐或保持blocked。

## 实施卡（2026-12-08，最终 Host 通过；首次失败保留）

按 Root 限定新增 `tools/check_browser_delivery422.cjs` 与[实施卡](browser-delivery422-result-20261208.md)，仅实现脚本/文档，DeepSeek 未提交、未运行命令、未改产品/既有测试/版本/队列/README/CHANGELOG/HANDOFF；首次与复验均由 Root 执行。

Root 预执行审查修正：原始 `argv[3]/argv[4]` 必须存在且绝对；output 严格位于项目 `work/` 下且不等于 work 根；dist 仅项目 `frontend/dist` 或 `work/` 子目录；report/ZIP 一次性许可在发 proxy 前消耗并计为已派发尝试；`abortRoute` 安全返回并吞掉 abort 拒绝。

首次本机初检（Root 执行）3.493 秒、退出 1，失败断言 `no_fatal_before_click`/`target_query`：29 GET、固定 Task 详情 2 次，report/ZIP 请求/事件/按钮点击均为 0，非 GET/跨源/未识别/非 200/pageerror 均为 0，forbidden 1/console 1；未触发下载或外部调用，不是已证产品 bug。Root 已封存原始 files 输出与 first-precheck-root；29 Task/12 根 965/预算密文资产保持。

Root 源码定位为夹具错误：`frontend/src/TaskNextStep.tsx:15` 正常 GET `/api/tasks/${id}/next-step?revision=${revision}`，`backend/app/task_next_step.py:75-83` 要求 `revision:int Query(ge1)`，仅本机 store/environment/`has_secret` 布尔读取，不发 Dify、不取明文 Key。脚本已将 `next-step` 从无 query 集合移出，独立要求唯一 `revision=15`；其它白名单与严格条件不变，不放宽为通配 query。Root 决定保留第一次失败、不循环重发，仅允许复审后一次新的受控初检；不新建任务、不消耗旧外部槽、不放行外部。

最终受控复验 `files2` 在 Root 完整审查脚本与精确返工后实际执行并通过：4.219 秒、退出 0；报告 344484 bytes、ZIP 60068 bytes；正常按钮各 1 次点击/1 次请求；2 个 Playwright download 事件且均为 blob，真实 `saveAs` 文件存在；33 本机 GET；非 GET/跨源/forbidden/unknown/非 200/pageerror/console 均为 0；固定 0.418 runtime、Task r15、advanced-chat、name、App 身份核过；摘要仅目标 Task。Root 独立复核 ZIP 5 成员逐一对 manifest hash/大小、manifest Task/r15/App 与四 static flags false、ZIP 内 DSL 与旧 398 修改版逐字一致（SHA-256 `979060a14c8d053ea353a72fdcce131847f3fdb9053663244ada1c0c1c8b8f9e`）；两份报告 header/type/r15/task_id/task_revision=15 通过，整份字节不同，不称相同 SHA。第一次 3.493 秒零下载失败保留，不累加命令/事件。私有输出 `work/browser422-e78a272374374238b7b4ad99067a6452` 及其 proof/root-review 等不提交、不读取。29 Task/12 根 965/预算密文资产保持；无产品改动/部署/真实模型/Dify/生产写入/重建。

- 只进构建页，只正常点击“下载当前交付包（ZIP）”和“下载报告”各一次；全新 msedge/headless、随机 127.0.0.1 静态端口、`acceptDownloads=true`、`serviceWorkers=block`。
- 上游固定 `http://127.0.0.1:8765`，代理 GET `maxRedirects:0/maxRetries:0/timeout:5000`；全局 GET 无 query，目标 Task 仅固定后缀；`next-step` 独立要求唯一 `revision=15`；report 无 query、delivery-bundle 仅 `revision=15`，各一次性 armed，初始拒绝。
- 明确拒绝 runtime-key、environment 子路径、`/tools`、`/ds`、`/run`、其它 Task、非 GET、跨源与未列 API；非 200/身份不符失败，不代重定向或重试。
- 详情严格核 Task/r15/advanced-chat/name/App；runtime build 必须 `0.418.0-4b130437bb962231a6fe`；报告/ZIP 保存到项目 `work/` 下唯一空目录固定 safe 名，记录路径/bytes/SHA-256/事件来源，不打印正文、不执行 ZIP。
- 最终复验已通过；首次失败保留，不重放、不累加。通过范围仅限本次隔离 Edge/真实本机只读镜像/既有 r15，不外推原 420 内置浏览器会话或所有浏览器兼容。420 CUA 事件不重放。
