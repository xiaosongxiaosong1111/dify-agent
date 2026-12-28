# HANDOFF — Sierra（2026-12-28）

## 1. 入口和约定

项目 P 为 E:\workSpace\dify-agent，开发克隆 D 为 E:\workSpace\sierra-chatflow-offline，私有派单及部署验收在 S 即 E:\workSpace\sierra-delegation。先确认路径与 Git，再看适用 AGENTS.md、这里第 3 节和 docs/BACKLOG.md 的首个 pending。一项一验，有源码提交和实际通过结果才记 done，提交队列后自动继续。只读必要文件，不通读项目和 290KB 历史，不跑全量。

用户确认只交付本机 Sierra 和本机 Dify，客户迁移另作后续。用户要求持续派单到全部完成或实际额度用尽。由 DeepSeek 实施与返工，Root 负责需求、派单、验收、记录、提交、推送和部署。用 C:\Users\Administrator\.codex\skills\ds\SKILL.md 的 ds.mjs，既有 192.168.0.224 网关 deepseek-flash，只发必要源码片段和公开合成业务。不得发送模型原文、客户资料、凭据或全库。仅普通网络波动可按用户指示在同网关继续。遇实际额度、信用或 worker 预算不足即停，尽量整份更新交接，不反复尝试、不换号、不涨预算。

## 2. 本机 0.428.0

P 从 4c9f165 干净快进到 5b36ad2。PID 9708 所属、解释器、命令和旧快照核对后用原 stop.ps1 / start.ps1 切换。运行 0.428.0-637b3fd09bbc5014195d，当时 PID 13840，健康 200，299 文件及首页一致，两份构建 67 文件相同。P\work\knowledge447-deployment 的 before、preflight、after 核验 30 任务、12 根、965 封存及预算和密文。下一次重新捕获基线、校验进程归属和快照，不按端口杀进程。

447 / 448 源 ee3bf4b、52166d6。DeepSeek a2b00f8f 实施和返工。Root 47 项后端、11+4 项前端、构建和 Edge 同名库、换源、拒绝更新、三项确认、到期、成功升版、慢响应及跨任务/修订过。无真实选配。

449 源 7b148ea，DeepSeek 34f39fef。Root 在隔离任务复现不同选择共享一次确认。修后错配 409，重新预览后成功，文件一致。七份定向 169 项通过。 另三份映射及模型对照 77 项通过。

450 源 89eb9cf。DeepSeek cc7d6c28 首轮写入三个文件后超时，无完成报告。Root 查出容器复核失败旧确认未清，6a52d82d 返修。Root 5 项逻辑、构建、9 个隔离 Edge 场景通过，含慢上传、错配保存、复核失败后主动预览、恢复再确认与正常应用。没有实际 Dify 手改、真实登录或产品模型调用。此前 438–445 的证据见根更新日志，未复跑。

## 3. 下一步

已验收并部署 447–450。当前第一项是 451，继续由 DeepSeek 实施。D 有三处未提交修改 backend/app/console_reauth.py、backend/app/dify.py、backend/tests/test_dify_reauth.py，未进本次发布，勿丢弃。首轮 e00795fb 核实迟到401会误报暂停，Root 另复现登录途中凭据被替换时迟到失败会实际暂停新连接。首轮 test_dify_reauth 48 过 2 失败，忘记保存资料的测试用了错误的字段；另有无 CSRF 到新增 CSRF 情况误暂停。已发 S 下 reauth451-fix-20261228.md，当前网关 TCP 未通，先看进程与实际 diff，网络恢复再按用户要求交同网关，勿重复并发写入。用 P 的虚拟环境在 D/backend 定向运行 test_dify_reauth、test_console_failures、test_saved_console_reconnect、test_knowledge_reauth、test_login_service_failure，另核对真实暂停和过时成功/失败不能覆盖、误暂停或重发。修完单独升版并保护部署，随后按[本机交付清单](docs/delivery-closeout-20261228.md)继续材料来源和冲突保护。

[446 普通页面独立方案](docs/normal-ui446-plan-20261228.md)仅更新部署绑定至 0.428.0，未授权且未派发。原 0.427.0 方案不执行。新三阶段须明确改授，版本、提交和预检全匹配才可执行。真实到期、远端迟到、手改回读、真实选配及 AT25 实测仍待取证。

[437 结果](docs/normal-user437-result-20261228.md)已核实封存，12 月 14 日真实一次 422，运行 f1ccd156-28f8-4bf1-94f4-e61410c69752。ef7fa61b-9769-4b23-86e0-9be840effcdd 仍 r8，未绑定环境，两次访谈、13 项复核和六例七轮保留，无正式图、配置确认或下载。累计 7 笔 settled 0.061158588 USD，unknown/reserved 0，任务估算限额 0.300。不要将失败口直接接知识检索，内存验证这样的副本可以结构过关，但正确意图路径仍不成立。禁止续跑 419/425/429/431/437，未派发两次及之前另两次均未改授。任何独立新真实批先给出明确方案和取得直接授权，持续开发不解除具体边界。

398 限定售后两版各 6/6、14 Service、14 原生轨迹和双 ZIP 已实测。任务 1154f0c0-5e01-4492-b5c7-97bfbbbc2a61 r15，启动 18/18 已满，App 0f3958c8-2107-4a0c-aa0f-ff7f6f9a0c19 和 e44031f6-99bb-46c8-8cf7-32f52fb4187f。人工修正与模拟订单标记保留。P\work\reviewed-order397\live-output、P\work\reviewed-run398-seal-after-review.json 和 422 原包证据保留，不代替普通页面验收。专用环境 202bfb35-2f92-47c1-bc1b-eac32082181d 仍 registered_unverified。

保守模型 90、估算账本 4.255473652 USD、管理 1733、登录 53、资源各 31、Service 154 均保持。旧失败、费用、unknown、预留及已消费批保留。只复用加密资料，不抄聊天密码或输出秘密。每次推送前更新根 CHANGELOG.md、适用 README、docs/development-status.md，整份改写 HANDOFF.md。显式 stage 排除 work/data 和秘密。原 GitHub main 非强推，核远端完整 SHA，P 干净快进。
