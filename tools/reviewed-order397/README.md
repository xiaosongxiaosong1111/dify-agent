# reviewed-order397 public checks and boundaries

本目录只实现 reviewed-order397 的本机隔离执行器与公开检查。入口固定为：

```
E:/workSpace/dify-agent/.venv/Scripts/python.exe tools/reviewed-order397/checks.py
```

## 检查覆盖

- 使用临时 SQLite 与进程内假 Dify，从已保存的真实形状开始：旧 App、八条旧 run 记录（5 条单轮通过 + 1 条只保存第 1 轮的多轮业务失败）、六份旧诊断、旧 policy1（12 启动/45 分钟/None，已 6 启动）、五项已结算预算与所选 provider 的假加密 Key。
- 通过正常产品 API 完成重连、policy 12→18 的唯一追加、两版 manual 计划保存/确认/构建、两个全新 App/发布/Key、六例七 Service、七诊断与双 ZIP。
- 校验真实假派发计数：14 新 Service、12 新启动、14 新诊断、2 ZIP、每类资源 2、假 provider Key 读取 14、≤80 GET、1 次登录；Task 最终 18 run/3 import/3 publish，旧 6 run 与 6 诊断前缀、旧模型字段、预算与旧 Key 密文保持。
- 校验关键拒绝：真实 `inspect_existing` 对旧多轮/旧记录/旧诊断/策略/预算/artifact 的错误；已接受 policy2 后回滚；旧 App runtime Key 归档写入在 BaseStore 前拒绝；源图仅初始化过渡；旧批准引用/字面量/已消费标记/伪 manifest/源文件漂移/944 同数换内容/越界链接；越界 Scope、provider Key 超限、模型 HTTP、旧 App/会话串用与假 Dify 身份错配；首个新 Service 技术失败、唯一业务失败有界捕获与第二轮失败。
- 进度写入必须是真实 `atomic_json` 并读回；set/NaN 等不可 JSON 值在落盘前拒绝；假 Dify 全拦截传输，`call_model`、`budgets.call` 与同步 HTTP 禁止，结束后恢复原 transport 与回调。

## 明确边界

- 只访问本机临时目录与仓库内可信纯函数/固定常量；不读取真实 P/data/work 原文，不接触真实 Vault、Key、Dify、模型或网络，不创建/修改真实 canonical 包。
- 静态合成图只证明计划结构、请求形态、计数与守卫；固定假 Dify 返回不证明真实模型分类质量、真实 Dify 导入、发布、检索或业务通过。
- 静态源码复用与 order-intent 纯函数按信任 Git 绑定校验；本文件不重写 helper/amender，也不放宽其冻结断言。
- 本检查通过不代表真实平台或业务验收，也不替代 Root 的源提交、完整 diff 与独立只读冻结。
- 宿主若只做 AST 语法校验，不等同于本文件完整运行通过；未实际运行的项目应在交付报告中逐项列出。
