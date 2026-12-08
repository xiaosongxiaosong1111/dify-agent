# 423 正常页面的代理受托复核身份与依据

用户要求任务连续推进，DeepSeek实施，Root验收。本项是419真实验收直接暴露的功能缺口，不是额外造测试：当前后端ManualRequest支持actor=agent_delegated与actor_note并留agent_declared；frontend/src/IntakePanel.tsx的正常表单没有身份/依据控件，save()不传这两字段，默认被记成local_operator/user_declared。Root没有保存该表单，不以代理操作冒充用户声明，已撤销草稿。419新Task保留r6/2次settled估算.011527764/0unknown，无plan/build/Dify，批停止不重放。

## 当前阶段仅调查
DeepSeek先窄核IntakePanel、backend/app/intake.py ManualRequest/manual、backend/tests/test_intake_actor.py和至多两个已有独立组件浏览器测试写法；最多6文件，不通读项目。返回具体缺口、既有后端身份/依据门禁、最小前端实现建议和真正验证请求payload/状态清除/错误保持的隔离UI测试方案。不要读任何work/data/S私有回执/实际模型候选/凭据，不运行命令或修改文件。

## Root拟定目标
补正常表单明确选择“本地操作者”或“代理受托复核（非人类签收）”，后者须填委托及逐项复核依据；保存时传后端原有actor/actor_note，不修改后端准入或自动认定已签收。默认保持原本地操作者；更改身份/依据/答案使ack失效；撤销、关闭、新任务/修订重置身份与依据，不能串到别任务；无依据代理不能保存；后端错误仍保留文字与错误，不自动转成用户声明或代发模型。保持原逐项完整答案/来源token/修订/确认失效语义。

调查后Root将精确限定源/新测试/报告；DS实施，Root完整差异/隔离UI真实payload及直接旧后端actor回归验收。只使用合成输入/假API/临时Store，0产品模型/Dify/生产写入，不放宽419失败规则或增加模型范围。新产品如需部署须新30Task保护快照及原PID归属校验，原29和新419均保留。实际通过且源提交存在才done，419仍按原停止封存。

## 实施与检查（2026-12-08，宿主已验，待源提交/部署）

- 实施/验证报告：[intake-actor-ui423.md](intake-actor-ui423.md)
- 已按本卡实现 `frontend/src/IntakePanel.tsx` 复核身份/委托依据控件与payload，`backend/app/main.py` 仅版本`0.419.0`，新增隔离脚本`tools/check_intake_actor423.cjs`；未改`backend/app/intake.py`、旧测试或其它文件。
- Root要求三处纠正已落实：提交前冻结已GET的sourceToken后再断言；fake成功同时`revision+1`并回填父组件；ack场景在每次身份切换前先check为true再验证清false。
- 脚本`argv3`仍要求项目`work`下不存在的新目录并由脚本创建；baseline通过`argv4`传入`work`下私有组件，预期因缺“复核身份”失败。
- 宿主实际：baseline旧组件同一脚本12.127秒退出1，proof“缺复核身份UI控件”，1合成GET/0POST/pageerror为空，非夹具/编译错，保留反例不算通过；新组件5.384秒退出0，8场景全过，捕获4真实浏览器POST（2成功+422/409各1），0外部/未知API/pageerror，payload六字段/提交前token/revision/8答案/actor/trim note逐项断言。
- 旧`backend/tests/test_intake_actor.py`一次8 passed（pytest2.03秒/进程2.797），0fail/error/skip，仅既有Starlette依赖弃用告警；使用`FLOWCRAFT_DATA_DIR`私有startup-data/pytest-temp，禁真实HTTP/模型。`npm run build`一次通过11.791秒含tsc/Vite，保留既有大chunk告警，未跑全量。
- Root核完整diff/脚本/三处修正，`backend/app/intake.py`逐字未改、`backend/app/main.py`仅0.418→0.419版本一处、无其它产品变更；原30Task（含419 r6）/12根965/预算密文资产保持；产品模型总仍仅419两次，开发检查模型/Dify为0。
- 新0.419尚待源提交/保护部署，不能写已部署或419完整主线通过；私有结果目录`work/intake-actor423-881bc9e289c14c4a89e1b524b3dc88d3`与`P/work/intake-actor423-deployment/before.json`/`preflight.json`保持，不读取/提交，后续部署由Root执行。
- 上轮do51568退出1可能为限时且无完成报告，不是已证额度耗尽；同网关99513续完正常0，未提高预算/超时或换账号/模型，不冒称上轮成功。

## Root关单

已验源c35162b存在且0.419.0-3d94eb7200243c039fb1/298/PID9688已按原stop/start保护部署；30Task/12根965/预算密文资产保持。423 done，自动进入424剩余主线方案；419仍stopped。详细Root实际部署见实施报告末节，前述待部署为历史阶段。
