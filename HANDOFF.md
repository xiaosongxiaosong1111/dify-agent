# HANDOFF — Sierra（2026-11-29）

## 1. 工作入口和执行方式

开发克隆D=E:\workSpace\sierra-chatflow-offline；原项目/生产P=E:\workSpace\dify-agent；私有派单和Root独立QA S=E:\workSpace\sierra-delegation。main，原GitHub xiaosongxiaosong1111/dify-agent，不force。每命令明确workdir，先确认目录，读适用AGENTS、本第3节及docs/BACKLOG当前行。BACKLOG是唯一队列，一项完成并有提交才关闭再下一项；不通读项目/290KB历史，历史仅按编号。

用户持续委托$ds：Codex管需求、派单、完整diff与独立验收/具体返工/部署/Git；Claude Code经现有192.168.0.224:3010/deepseek-flash实现。技能C:\Users\Administrator\.codex\skills\ds\SKILL.md，脚本其scripts/ds.mjs。只给必要代码/公开案例，不发Key、客户资料、全库、供应商原文。用户明确网络波动可原网关重发，不换账号/模型。实际额度/信用不足立即停并尽可能整份写交接，不重试/购买/重置券；当前未观察实际Codex或开发网关额度失败。worker超时本身不当额度失败。无活动自动化或Codex内部子agent由本轮创建。

## 2. 当前交付与运行

当前产品0.414.0-7f8e4214fe8520a08ce5，298文件/PID40540，P/.runtime/snapshots/该build/backend；manifest SHA 0f7d4626449a8c2e5384daf9873ccc8485ba65b9d0793fa6c37637644361b041。源fe672ec56f2aaf8d48666bda46abc1adba9ec281。400分类节点规则/两类型例子/工具scope3已部署，Root95定向、260规则组合、实际新规则接口和快照/CIM核过；不证明真实分类准确率改善。旧scope2/token需重新核对，未自动重存真实策略。

27Task/10environment/2provider。目标1154f0c0-5e01-4492-b5c7-97bfbbbc2a61/r15/manual/run_completed，需求/配置确认true。预算五条SHA b2472f1c98a48418bded9a9a73c776a14cc0b56bf0a6f04c21d87b2fea94bad0；Task SHA256974bf094ec4d15a919f4c44083bf6e0ec528e6bb568744cc765b10c1268db，环境SHA46acc4c7abb665af8ae88f7581866a8902941d2b904feb51060a911eab37627c，策略SHA1048906e6c4dd8dbb395fb7c5ad00ce552c23c3c89ebac9a11bcfb9e27aa7779。policy2/18启动/45分钟/报价None，旧6+新12=18已满，不发第19次、不重置。固定专用环境202bfb35-2f92-47c1-bc1b-eac32082181d、空间c3306c18-ceb2-4bee-b2d1-796ce2048f17；现运行App e44031f6-99bb-46c8-8cf7-32f52fb4187f。所有旧App/Key加密归档保持。

398当前已审双图平台真实闭环通过：两版各6/6、14Service/14唯一原生轨迹/双ZIP，缺号先追问再同会话补DEMO-001成功。原版App0f3958c8-2107-4a0c-aa0f-ff7f6f9a0c19/r11；修改版App e44031f6-99bb-46c8-8cf7-32f52fb4187f/r15。两包在P/work/reviewed-order397/live-output/original.zip（SHA8717ccdc62de2b1b9ee2375d3144c6639b1755d185a90c6f5d3876edf01b0daf）和modified.zip（SHA32cd022be8e0cf75dcd3490e7b99e38d1d55a81552a6c46927abfa7cf9c167d9），各5成员含manifest，根逐成员SHA/字节/原生图核过。订单明确模拟。

399核清原需求FR34—38/§11允许有限小错修复、人工复核和手改后再验，不要求模型零错误一次原样。398来源manual及原模型错误必须保留，但不能因此否认合法已通过平台路径。普通使用流程、材料语义、客户环境/手改往返/自然到期等代表性真实质量仍有缺证，未宣称全项目完成。真实订单接入是后续接口依赖，当前模拟+替换指南已交付；不要求重复干净安装或所有平台/插件。清晰入口docs/delivery-status-20261129.md和remaining-acceptance-20261129.md，九组是核对/边界，不是九个未开发功能。

## 3. 当前任务与下一步

401文档已完成，源3ffd67e已存在，DS会话3754469c-66eb-4c81-bd83-851617922205正常0并按Root反馈返工1轮；Root核事实和本地链接。README头部已集中当前入口，保留历史回执/CHANGELOG。队列401关闭，402 pending：下一交DS做“真实OS进程中断后恢复”核对，这是本机可行动缺证，无需新增真实模型/Dify范围。

402设计边界：仅开发克隆临时目录SQLite、合成Task/Provider/假Key；新独立worker通过正常API实际进入模型规划预留pending和外部import/run pending，以假传输到达明确检查点。父进程只终止自己Popen创建且句柄/命令/目录已核的child，不按端口/PID扫描杀进程，不动生产PID40540。再全新进程对同一临时库走真实lifespan恢复，核planning interrupted/外部unknown、预算reserved→unknown且预留保留、旧操作/内容/费用保留、无自动模型/HTTP重发；不要擅自断言用户显式新操作一概禁止。外部同修订未知import应正常拒绝盲目重复。真实模型/HTTP/凭据/生产数据拷贝均0。Root设计具体派单到S后用ds do，正常API与子进程核对本身是验收，不加重复框架。只有发现实质源码bug才明确返工白名单，不接手DS实现。

当前无活动DS worker（401及400均结束）；下一先派402，更新本节worker/session/log和队列doing，不能把未执行写成通过。若当前上下文之后已有新worker，以文件/现有进程核实，不重启旧任务。所有实际计数/费用边界继续有效，402不能扩大产品模型或Dify范围。

## 4. 已消费真实批与封存（绝不重放）

391（旧reviewed-dual390）：用户call_90ac87674e9a4a4eb0fc35ea048b5314/q0批准；源f9aa9f0，plan1abf2fad/manifest505eee5f。实际13GET/登录1/各1资源/Service1，首例规则过，诊断前读取provider Key被旧Guard拒绝；技术stopped，不能重试。旧直接16文件加索引17，父909后926；P/work/reviewed-run391-seal-after-review.json SHA87ed9ec71d7487704d39360d723048d220bb64b81952e91e2ea9237493d2868f。

395（reviewed-remaining394）：用户call_0821a5e8b8c64956bc8d63d2acd7901c/q0新批准；源604e3c4，plan190f3572/manifest7aeb1bc0。实际26GET/登录1/5新Service/仅内存脱敏6，复用旧首例未重发；原版5/6后缺号首轮误走范围外，获准唯一4GET诊断后stopped，修改版/ZIP0。根审计/旧926保持，新直接17+索引18后944；P/work/reviewed-run395-seal-after-review.json SHA d8711a5a6fe2ed8203856476f0507b4c72db27a91f9fe499d864f62e81764083。

398（reviewed-order397）：用户call_8ae91f6235454db783362b93f807e6d2/q0精确新直接批准；S/reviewed-order397-direct-authorization.json及reviewed-run398-baseline.json保留。源e5b15d94fba223669d1b62532ce5375ce09a37a5，plan21fab1a796faa1e9115bd1faf9d5973a70f12b7ad8b5f2687693d9039a9df520/manifest0c86dae13ead847e8e4d79b78b6008798fb5c7e6ab6200c068abe71d49088809。正常approve/run各1，exec70834 exit0；实际80GET/1登录/各2资源/14Service/12启动/14Key仅内存脱敏/101HTTP；0Sierra模型/Task/库/失败诊断/重试。根独立审计全部轨迹/身份/两包图及成员、旧6run诊断和预算/旧密文资产、11隔离根/944保持。审计P/work/reviewed-run398-after-live-audit.json及D副本/log；新索引P/work/reviewed-run398-seal-after-review.json直接20（19canonical+audit）+自身21，合旧944后未来965，SHA aa71067432056b4750e7c2a7eb460fe6854b945bae7ccac598fc675992e94f27。后续必须核965逐成员，不只数数量或用旧944。

S/audit-reviewed-run398-success.py和seal-reviewed-run398-success.py已各成功一次；任何已成功审计/封存输出不得覆盖，不再prepare/approve/run成功包。冻结文件、旧失败、原始模型/unknown/预留全部保留。393 helper信任源bfc0c3b；396纯函数源26c2737，两版23节点24边仅classify instruction改变，新图2f2cc42643c83dd985e88a4e0bbe5fa931e36665bd2324a644ca0088c6c09f44/a046fd51b72806104db5fa05027b6dc372516e732f6c0f7e6b21d970f5528767，之间只原约定两处无答案句变化。

## 5. 数据、费用与部署保护

当前保守模型57/管理1733/登录53/App发布Key各31/Service154，模型估算账本3.355473652 USD。398新Dify估.100和391/395两笔.100及所有旧unknown/settled/预留不退借；398响应报告16492tokens/price0非完整账单或免费。95unknown.0188541等历史边界保持。无新产品模型/Dify调用批准可用；正常本机可逆开发和QA由用户常规委托覆盖，新真实范围先完成具体可审查方案再一次直接批准。

仅复用已保存加密凭据，不从聊天抄密码，不输出/提交秘密。助手provider9513f594-c256-46b7-882a-35d9871bf9d0/deepseek-flash、FAQ d12cf081-5c52-41e3-b869-e94e6f8d37b1/TopK3/无阈值不重排保持。当前运行连接registered_unverified标签不擅自改verified；已有实际Service回执另列。

400保护部署证据P/work/classifier-guidance400-deployment/before.json/preflight.json/after.json，D/work对应根日志；S/audit-classifier-guidance400-deployment.py capture/verify已各成功一次，不能复写输出。基线12逻辑根/965/27Task/预算密文资产与升级后完全相同，CIM实际执行文件/完整app-dir/298源与快照/健康和页面核过。日后部署先核当前PID40540归属/当前快照，使用原stop.ps1/start.ps1，不按端口杀进程；原start创建内容快照且隐藏窗口。后端停止时原start并等health200。工具/文档不必要重建前端或重跑全量。

## 6. Git与验收纪律

产品源fe672ec，400关闭39001d3，401文档源3ffd67e；实际HEAD和远端以git核，后续队列交接提交将包含本文。每push先根CHANGELOG、适用README/状态和整份HANDOFF，只stage必要文件，排除work/data/密文/原始响应/秘密，不add-A、不force；自主commit/push并ls-remote核一致，P干净才ff-only同步，保留用户未提交改动。P/.venv Python；Git safe.directory按命令/环境指定，不修改全局。需要E盘写入/网络/CIM/SQLite WAL时用已授权escalation，当前无自动审批拒绝。

不跑全量或与改动无关的重复测试；静态/替身/真实证据分开。旧历史编号和详细回执见各docs及S，不通读development-resume。没有pending时按原需求有界核可行动实质缺口；没有实际缺口则记录限制，不造微任务、不谎报额度耗尽或全项目完成。
