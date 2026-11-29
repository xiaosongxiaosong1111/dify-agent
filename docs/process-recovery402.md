# 402 实际进程中断与恢复核对（2026-11-29）

本次关闭的是本机OS进程恢复的缺证，不是新增通用修复能力。DeepSeek仅实现两个隔离验证脚本；没有改产品源码、依赖或运行版本，仍0.414。固定命令：`E:/workSpace/dify-agent/.venv/Scripts/python.exe tools/check_process_recovery402.py`。

DeepSeek同会话30b2561f-8e8e-46f3-ad17-8f0613592a63初次宿主两次检查均因Windows venv启动器PID与实际worker PID不同而失败，未进入恢复验收。Root给具体返工：以父子PID/解释器/目录绑定身份，持有正确指针宽度的Windows同步句柄证明实际worker终止，再验证全新worker。失败目录8196162f…和c1e8ee72…保留；Root核旧worker已退出，未停止其它进程。返工宿主一次通过，Root另建独立用例再次通过。

## Root实际复现

- 用例56b15191-5fb3-4d7c-a607-12c5e4ff2f2a，仅D/work/process-recovery402内新合成SQLite、Task/Provider/假Key。两个正常API请求分别真实进入假模型和假Dify回调并挂起：规划operation running及费用reserved、外部import pending已提交到SQLite。
- 父进程只终止自己Popen创建的启动器18512；实际worker1636在终止前存活、随后句柄确认已退出。Windows Job使实际worker退出码报告0，启动器强制非零退出；结合挂起检查点、终止前存活及随后退出事实，未把0伪写为其它值。全新实际worker29064从同一库正常lifespan恢复。
- 模型规划变interrupted、Task paused；模拟费用预留0.139429保持unknown、charged_usd为空，未退还/结算0。外部import变unknown、Task error；原ID/修订/输入业务/记录数保持。
- 恢复时call_model、async/sync HTTP及socket计数全0；同修订未知import重新请求返回409且未新增派发；再次startup核业务/未知记录及预留幂等。没有新增“用户明确新规划也一律禁止”的规则。
- Root独立再读原始SQLite，并比对生产12逻辑根、965文件、27Task预算密文资产与400基线相同，生产PID文件40540与健康200保持。无真实模型/Dify/Key读取或生产重启。

Root日志work/process-recovery402-root-check.log；完整用例报告在上述UUID/report.json，独立证明work/process-recovery402-root-independent-audit.json。源脚本在tools，工作数据与原始日志不提交。

## 证据边界

夹具沿用legacy intake_required=False/移除plan_review_required，只用于隔离恢复；不是新用户准入或完整业务验证。本次是实际OS进程终止、同库新进程恢复，传输与模型均为假；不包含真实远端迟到结果/幂等查询、自然令牌到期、所有操作类型或真实Dify中断。失败没有暴露当前产品实质bug，改动只在验收脚本的Windows身份识别。工具不按端口/PID扫描杀进程，不删除旧目录，不复制生产库/凭据。
