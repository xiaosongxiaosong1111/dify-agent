# HANDOFF — Sierra（2026-12-28）

## 1. 入口和约定

项目 P 为 E:\workSpace\dify-agent，开发克隆 D 为 E:\workSpace\sierra-chatflow-offline，私有派单及部署验收在 S 即 E:\workSpace\sierra-delegation。先确认路径与 Git，再看适用 AGENTS.md、这里第 3 节和 docs/BACKLOG.md 的首个 pending。一项一验，有源码提交和实际通过结果才记 done，提交队列后自动继续。只读必要文件，不通读项目和 290KB 历史，不跑全量。

用户确认只交付本机 Sierra 和本机 Dify，客户迁移另作后续。用户要求持续派单到全部完成或实际额度用尽。由 DeepSeek 实施与返工，Root 负责需求、派单、验收、记录、提交、推送和部署。用 C:\Users\Administrator\.codex\skills\ds\SKILL.md 的 ds.mjs，既有 192.168.0.224 网关 deepseek-flash，只发必要源码片段和公开合成业务。不得发送模型原文、客户资料、凭据或全库。仅普通网络波动可按用户指示在同网关继续。遇实际额度、信用或 worker 预算不足即停，尽量整份更新交接，不反复尝试、不换号、不涨预算。

## 2. 已部署

P 从 bb3a7f4 的 0.425.0-61c10d916d6ec6e7216f、PID 17192 干净快进到 5213f38。原 stop.ps1 / start.ps1 部署 **0.426.0-c4fe124b8f78309dc222**，当时 PID 24384。项目虚拟环境解释器、固定快照 uvicorn 命令和 SC-202405292011\Administrator 进程所属已核。健康 200，298 文件的源码和快照一致，两个构建 67 个文件相同。P\work\branch438-deployment 的 before、preflight 和 after 核对了 30 个任务、12 个保护根、965 份封存、账本和加密资产。下次须重新核基线、归属和保存 PID，不按端口杀进程。

- 438 / 439 / 440 源 966750c、8a0bf12、9859077，DeepSeek d751b65f。根层缺口补接、模板状态类型对齐和提取失败通向检索的路径提示。Node 23+11+14 过，构建过。Edge 合成图修正通过，原候选临时草稿修类型后 15→14 诊断，预览误接可恢复 6 节点且清楚显示仅通过失败出口可达。没有采纳。
- 441 / 442 源 fd84243、ff1e1fc，DeepSeek a8e23ef6。新售后草稿校验模拟单号格式及原文。最终四份定向 117 过。补交未知号而模型换成已发货号，原来误查一次，现为零查询并继续等待。下一轮正确号仅查一次。不能代替真实订单接口或判断多号语义。
- 443 源 06a21b4，DeepSeek 94cb6baa。七份定向 80 过。本机 r8 需求只读核对现能选中分类、提取、检索与会话指引。真实模型遵循情况未验。

## 3. 下一步

按[本机交付清单](docs/delivery-closeout-20261228.md)继续五组。当前进入 444，先做同一任务、修订和初始输入的验收样例路由核算，合计主模型、轻量升级与失败，区分未知账目。再接页面显示及定向验收，不擅自启用轻量或发真实请求。以最新队列、真实改动和进程为准，不重复派单。

[437 结果](docs/normal-user437-result-20261228.md)已核实封存，12 月 14 日真实一次 422，运行 f1ccd156-28f8-4bf1-94f4-e61410c69752。ef7fa61b-9769-4b23-86e0-9be840effcdd 仍 r8，未绑定环境，两次访谈、13 项复核和六例七轮保留，无正式图、配置确认或下载。累计 7 笔 settled 0.061158588 USD，unknown/reserved 0，任务估算限额 0.300。不要将失败口直接接知识检索，内存验证这样的副本可以结构过关，但正确意图路径仍不成立。禁止续跑 419/425/429/431/437，未派发两次及之前另两次均未改授。任何独立新真实批先给出明确方案和取得直接授权，持续开发不解除具体边界。

398 限定售后两版各 6/6、14 Service、14 原生轨迹和双 ZIP 已实测。任务 1154f0c0-5e01-4492-b5c7-97bfbbbc2a61 r15，启动 18/18 已满，App 0f3958c8-2107-4a0c-aa0f-ff7f6f9a0c19 和 e44031f6-99bb-46c8-8cf7-32f52fb4187f。人工修正与模拟订单标记保留。P\work\reviewed-order397\live-output、P\work\reviewed-run398-seal-after-review.json 和 422 原包证据保留，不代替普通页面验收。专用环境 202bfb35-2f92-47c1-bc1b-eac32082181d 仍 registered_unverified。

保守模型 90、估算账本 4.255473652 USD、管理 1733、登录 53、资源各 31、Service 154 均保持。旧失败、费用、unknown、预留及已消费批保留。只复用加密资料，不抄聊天密码或输出秘密。每次推送前更新根 CHANGELOG.md、适用 README、docs/development-status.md，整份改写 HANDOFF.md。显式 stage 排除 work/data 和秘密。原 GitHub main 非强推，核远端完整 SHA，P 干净快进。
