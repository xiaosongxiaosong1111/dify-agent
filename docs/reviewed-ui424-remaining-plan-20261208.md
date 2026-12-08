# 424 已通过访谈后的正常页面剩余主线方案（2026-12-08，待一次新直接批准）

- 文档编号：`reviewed-ui424-remaining-plan-20261208`
- 状态：**仅方案，真实执行未批准；不是 419 续跑，不是已冻结执行包，不声称模型/主线/业务已通过。**
- 角色：用户要求实际 DeepSeek 实施、Root 验收；本方案只定义可审查的剩余正常页面路径与边界。

## 0. 一页范围算术

| 项 | 值 |
| --- | --- |
| 419 已用产品模型 HTTP | 2 / 11 |
| 419 未派发槽 | 9 |
| 424 拟正常剩余序列 | 3 HTTP（原版 plan 1 + 第三固定 message 1 + 改版 plan 1） |
| 424 拟最多 | 9 HTTP（plan 4 + message 1 + plan 4） |
| 单 Task 累计估算预算 | `0.300 USD`（不新增总上界） |
| 419 已 settled 估算 | `0.011527764 USD`（已含在 0.300 内） |
| 算术剩余估算空间 | `0.288472236 USD`（不是释放/退款，不是账单硬限） |
| 保守模型计数 | `90` 保持 |
| 模型估算账本 | `4.255473652 USD` 保持 |
| Task 总数 | 30 保持（不新建 Task） |
| 全局 settings | `3/10/1` 保持 |

本批**拟申请直接明确改授** 419 未派发的 9 个 HTTP 槽和原 0.300 估算包内未用部分给本方案所定义的真实执行批；批准前未使用。方案编号 424 只指本方案，真实执行另立队列行，版本/原 Task 引用固定；不新增 Task、模型槽或费用总上界。9 槽不是新配额，0.288472236 不是已释放现金。

## 1. 旧 419 停止事实与新直接改授的区别

- 419 已消费停止：两次需求 message 各 applied 一次且结构/来源有效，共 2 次产品模型 HTTP、settled `0.011527764 USD`、0 unknown/0 reserved；随后因正常逐项表单缺代理身份控件停止。未保存 manual、未确认需求/配置、未规划、未构建、未生成 ZIP、未请求 Dify；前两次访谈不得重放，也不能把停止说成模型结构失败。
- 419 的 9 个未派发槽和全部费用历史保持；旧停止状态不因本方案自动恢复。
- 424 是新的独立批，需新的直接批准；**拟申请直接明确改授**上述 9 槽与原 0.300 包未用估算，批准前未使用；不复制 419 已发请求、不重放两次访谈、不新建 Task。方案编号 424 只指本方案，真实执行另立队列行。
- 用户持续开发、旧“继续”或旧批批准不等于 424 已批准；424 批准前任何产品模型/预算动作均为 0。

## 2. 固定 Task 与不变量

- 唯一 Task：`ef7fa61b-9769-4b23-86e0-9be840effcdd`，名称 `Sierra普通页面主线验收418`，`advanced-chat`，`environment_id=None`，当前 `r6`。
- 8 个业务字段齐全；6 个验收样例、7 轮已保存；当前已知 `knowledge`／`retrieval`／`conversation_state` 为 `needs_input`，实际标准以正常本机 `GET /api/tasks/{id}/intake` 返回的 `standard` 字段（下称 `intake.standard`）为准（419 公开 13 checks，不硬编码 3/11）。实际 needs_input 文字与模型候选只在 Root 本地；本方案不读取、不引用原文。
- 当前无 `workflow_plan`／`artifact`；旧主链 `r15` 18/18 满，不碰。
- 原 29 Task 逐对象保护；当前总 30 Task、12 个保护根、965 文件、预算密文旧资产、Provider/Environment/settings/专用连接保持。
- 允许现有 Task 正常产生新修订、代理复核、确认、计划、节点配置、静态产物、预算和正常消息；不要求整个主 data 根不变。
- 413/409/419 旧停止状态、旧 unknown/settled/预留、旧槽位保持；不重放、不改判。

### 2.2 源与 runtime 基线

- 已部署产品源：`c35162b6df98a31eaefcabce32251895527e497e`（短标识 `c35162b`）；build `0.419.0-3d94eb7200243c039fb1`／298 文件／PID `9688`。
- 允许只含文档的后续 Git 提交使 HEAD 前进，不因此停止；执行前核运行快照所含产品文件与源/固定 build 一致。

### 2.3 源或 runtime 变化即停

- 实际运行产品源/build/manifest 内容不同，或 health/OpenAPI/settings/Provider/单价/旧对象保护/新 30 Task 基线变化，停止并重核；不能只因子文档提交导致 HEAD 不同而停。

## 3. 执行前只读预检（60 分钟从此开始）

新直接批准后，Root 先做本机只读预检；本方案撰写/准备零付费。任何一项不符即停止，不创建付费动作：

1. **源与 runtime**：源 `c35162b6df98a31eaefcabce32251895527e497e`（短标识 `c35162b`，423 部署）；build `0.419.0-3d94eb7200243c039fb1`／298 文件／PID `9688`；manifest 所含产品文件与源/构建一致；health 200、OpenAPI 版本可核。允许只含文档的 Git HEAD 前进；实际运行产品源/build/manifest 内容不同才停。
2. **全局与助手**：settings `3/10/1` 与来源 token；Provider `9513f594-c256-46b7-882a-35d9871bf9d0` / `deepseek-flash` / `openai-compatible` / `main`；`has_api_key`；单价 input `0.3` / cached `0.006` / output `1.2` USD 每百万 tokens；Task 的 assistant_provider_id 与配置值一致；不读取明文 Key。
3. **Task 基线**：唯一 Task 存在、名称/类型正确、`environment_id=None`、`r6`、8 字段齐全、6 例 7 轮、无 workflow_plan/artifact；当前已知 needs_input 只是线索，实际标准以 `intake.standard` 为准（419 公开为 13 checks），不硬编码 3/11 项，实际文字由 Root 读当前 Task，不写入本方案。
4. **账本与槽**：Task 预算 `0.300`；2 条 settled 合计 `0.011527764 USD`；0 unknown、0 reserved；9 个 419 未派发槽与全部费用历史保持；保守模型 90、账本 4.255473652 不变。
5. **旧保护**：原 29 Task 逐对象、12 根 965 文件、预算密文旧资产、Provider/Environment/settings、专用连接、旧 413/409/419 停止状态不变；总 30 Task。
6. **材料/确认**：如 Task 有材料，必须已解析且 reference_mode 合法；8 字段无空白/占位/unknown；否则先停，不派发规划。
7. **无 Dify**：不读取 Dify 管理目录、不登录、不创建/发布 App、不建 Key/Service/知识库；不点环境或数据集目录。

## 4. 正常 UI 顺序（按钮/入口均按当前源码）

> 所有动作走正常页面；不新建执行器、模型调用脚本或 UI 自动化脚本。每步前后只读核对 Task/revision/预算/账本/确认状态。

### 阶段 0：打开现有 Task、核对 r6

- 从任务列表点击 `Sierra普通页面主线验收418`（`frontend/src/App.tsx:411` 的任务项按钮）。
- 核对右侧 `r6`、6 例 7 轮、8 字段、无 workflow_plan/artifact、当前已知 needs_input（实际以 `intake.standard` 为准）；不新建 Task，不切换类型/环境。
- 如存在未保存草稿，先按正常页面处理；不直接改内部状态。

### 阶段 1：逐项代理复核（不调用模型）

- 需求页点击 `逐项人工复核`（`frontend/src/IntakePanel.tsx:19`）。
- `复核身份` 选择 `代理受托复核（非人类签收）`；出现 `委托与逐项复核依据` textarea（`IntakePanel.tsx:23`）。
- note 必须真实写明委托及逐项复核依据，非空、trim 后非空、≤1000、含秘密即停；note 不能代替任何答案。
- 先读取 `intake.standard` 的当前全量主题（`context_token` 取同一响应）；answers 必须覆盖 `expected` 全部主题，后端要求 `set(answers)==expected`（`backend/app/intake.py:30-53,225-269`，BASE/SPECIAL/manual）。不能只按八字段+三个 needs_input 填；419 公开结果为 13 checks，当前专项以实际 standard 为准，不硬编码 3 项/11 项或固定专题。其它已明确主题也要保留并核答案；专项答案进入 review，不替换基础需求字段。答案须基于当前 Task 已保存说明/消息，不捏造新业务。
- 若本轮填写触发新的专项，或标准/token 已变，先停止，不强行补答案猜业务。
- 身份、依据或任一答案变化都会清 ack；必须重新核对勾选，不能沿用旧 ack。
- 勾选 `我已逐项核对所有说明及专项答案…`；点击 `保存人工复核与需求`。
- 通过：`intake_review.source=agent_declared`、`review_actor=agent_delegated`、note 为 trim 后原文、当前 standard 全量主题均有明确答案、无 needs_input/blockers、无模型 HTTP。422/409/主题/来源不符即停（此人工保存无 replanning_review 例外）。

### 阶段 2：确认需求

- 需求页点击 `确认需求`（已确认过则按钮为 `重新确认`；`App.tsx:417`）。
- 通过：当前 revision 的 `requirements_confirmed=true`；无模型 HTTP。

### 阶段 3：原版完整规划

- 流程页点击 `请求模型生成流程建议`（当前无已保存计划时使用该标签；`App.tsx:419`）。
- 等待完整计划或明确停止。每次 plan 上限 4 HTTP（初次 + 最多 3 个现有受限格式修复）；单 HTTP 6000 tokens/120 秒；全局 `max_minutes=10`。
- 内建修复仅沿用现有受限规则：可解析 JSON 格式，或特定 Python 语句头缺冒号且 `preserves_scope`；重复键、超深结构、用量/费用 unknown、业务/结构 `needs_decision` 不修复，按原规则停；不扩大业务/来源/网络修复（简明引用 418 §4.2，不抄整段）。
- 记录 operation attempts、修复轮次、账本条目。
- `reserved` 是正常 inflight：等待原操作完成，不追加、不取消、不重启；只有完成/中断后仍 `reserved`、`unknown` 或费用不明才阻止下一阶段。
- 通过：完整 `workflow_plan` 保存、无 `needs_decision`、无 unknown、无超限；图覆盖 FAQ 检索/未命中/范围外/订单命中/不存在/缺号追问/同会话补号。
- 失败：`needs_decision`、格式修复超 3/单 plan 超 4、结构缺分支、来源/合同无效、完成/中断后仍 unknown、超时、费用不明 → 停。完成/中断后仍 reserved 也停。

### 阶段 4：原版候选复核、有限人工修正、节点模型

- Root 实际完整读取候选；原候选、前后 diff、代理采纳声明分别留痕。
- 每版最多 1 次正常明确人工编辑；只修明确小错。不得重设计、删分支、改业务、改资源或补造来源；不得由 Root 手写整图。
- 流程页 `逐节点模型与参数` 对实际存在的全部 LLM／问题分类／参数提取节点（含受支持嵌套）：
  1. 选择 `独立选择节点模型`；
  2. 展开 `手动填写实际标识与完整参数`；
  3. `实际供应商标识`：`langgenius/deepseek/deepseek`；
  4. `实际型号标识`：`deepseek-flash`；
  5. `完整 completion_params JSON`：`{"temperature":0.2,"max_tokens":512,"thinking":false}`。
  - 环境未绑定，`读取 Dify 实际模型` 按钮不可用（`ModelSelector.tsx:21` 依赖 environmentId）；不得依赖目录读取。
  - 修改 `实际供应商标识` 会清空型号与参数（`NodeModelPanel.tsx:15`）；先供应商、再型号、最后 JSON。
  - 面板只改草稿；点击 `后台校验并保存计划`（`App.tsx:419`）后，到配置页点击 `确认配置与计划`（`App.tsx:418`）。
- 通过：计划中实际存在的适用节点均显式同 provider/name/完整参数；任务级 `thinking=false` 不成立；配置确认绑定当前 revision。

### 阶段 5：原版静态构建、原版成果先落盘

- 构建页点击 `请求后台静态校验并构建`（`App.tsx:419`），等待 `静态检查通过`。
- 正常页面点击 `下载当前交付包（ZIP）`（`DeliveryBundleDownload.tsx:25`）；组件请求 `/delivery-bundle?revision=…` 并核 `X-Sierra-Revision`、`application/zip`、`0<blob.size<=18,000,000`（`DeliveryBundleDownload.tsx:14-25`，零字节无效）。
- 若正常页面下载失败，允许 Root 用本机正常只读 `GET /api/tasks/{id}/delivery-bundle?revision={rev}` 取本批新包；不发模型/Dify，不是 API 预置或新执行器。纯 UI 取件与只读 GET 取件分开记录。
- 原版 ZIP/DSL/report/manifest 先保存到本批新唯一目录并记录 revision、文件名、字节、SHA-256；不能用旧 422/r15 包替代，后续改版不得覆盖这些文件。
- 只有正常 UI 与正常只读 GET 都无法取得可核文件才停。
- 通过：static_only、network_requested=false 等原标志；无 Dify 请求；原版 ZIP/DSL/report/manifest 可核。

### 阶段 6：只改 no-answer 期望

- 运行页完整样例 JSON 编辑器；只把 `no-answer` 的 `expected` 从 `知识库暂无相关信息，请联系人工客服。` 改为 `知识库暂无相关信息，请联系人工客服并提供商品型号。`。
- 其它 5 例（含 `missing-then-order` followup）逐字不变；保存；记录前后 diff；0 模型 HTTP。
- 六例继续沿用 418 §8 的既有原文，不新增/改写其它案例。

### 阶段 7：第三固定 message（唯一新增需求消息）

- 先确认原版成果已落盘、当前确认状态；第三条消息只发送一次，不重发前两条。全文逐字取自 418 §7.3：

```text
请只改两处提示：一是“空检索回复模板”，把“知识库暂无相关信息，请联系人工客服。”改为“知识库暂无相关信息，请联系人工客服并提供商品型号。”；二是“检索有片段但不足的回答提示”，同样把该无答案句改为新句。其它业务规则、固定回复、节点、连接和完整流程保持不变。
```

- 等待正常 applied；记录实际 HTTP/账本。第三 message 只 1 次，不追加澄清/建议。
- 如返回 needs_input，先重新读取 `intake.standard` 与当前 record/来源（`context_token` 同一响应）；仅当可由原说明覆盖时才走一次全项代理复核（真实 note、answers 覆盖全部当前主题；触发新专项/业务缺失/冲突即停），不新增消息。若 review 已 complete 且来源有效，不做无意义 manual。合同/来源无效、needs_decision、完成/中断后仍 unknown、费用不明即停。
- 第三条消息导致需求变化，旧需求/配置确认应失效；不提前宣称仍有效，按后续正常确认重新绑定。

### 阶段 8：第三 message 后的实际复核与需求确认

- 实际读取当前 `intake.standard`、record、来源与 context token（同一响应）；Root 核对完整性，不按计划编造新问答。
- 若 review 已 complete、来源有效、无 needs_input/blockers，**不强制无意义的代理 manual 保存**，直接走需求重新确认。
- 仅当确有 needs_input 且可由当前原始说明覆盖时，才执行一次完整 `逐项人工复核`：`复核身份=代理受托复核（非人类签收）`，真实委托/逐项 note，answers 覆盖当前全部主题（`set(answers)==expected`）；身份/依据/答案变动重新 ack；note 不代替答案、不是模型验证或人类签收；新专项/业务缺失/冲突即停。
- 需求页 `确认需求`/`重新确认`；通过后 `requirements_confirmed=true`。代理复核若发生，仍只记代理声明，不冒充用户/模型验证/人类签收。

### 阶段 9：改版完整规划

- 流程页点击 `需要新方案时，请求模型重新生成`（已存在原版计划时的标签；`App.tsx:419`）。
- 每次 plan 同样最多 4 HTTP，内建修复范围同阶段 3，不扩大业务修复；等待完整候选或明确停止。
- **唯一正常 422 例外**（`backend/app/main.py:774-802`）：仅当前操作同 Task/输入修订绑定、attempt `valid`、费用 settled 且无 unknown、完整 `last_candidate` 存在、`scope_change_summary` 可核、`stop_reason` 精确 `replanning_review` 时，完整候选已通过且与旧计划不同，HTTP 422 属正常保留候选控制流。此时可只读候选→Root 完整审→主动载入草稿→校验保存；不重发 plan、不宣称正式图已更新。其它 422／`needs_decision`／`invalid_format`／`scope_change` 仍停，不以此例外掩盖。
- 初次原版若已直接保存，不要求不存在的 `RetainedPlanCandidate` 入口；仅真实保留候选时走正常页面：
  1. `读取保留流程候选原文`（`RetainedPlanCandidate.tsx:23`）；
  2. `放入未保存流程草稿`（`RetainedPlanCandidate.tsx:27`）；
  3. `后台校验并保存计划`（`App.tsx:419`）。
- 不得自动采用未读候选。Root 实际完整读候选并记录；候选若与已存计划完全相同，则两处文案未变，停止。
- 每版最多 1 次有限人工小修；只允许两处无答案提示变化；其它节点、连接、代码、资源、输入输出、业务规则、固定回复、节点模型保持不变。
- 节点模型按阶段 4 同样配置/核对；`后台校验并保存计划` → `确认配置与计划`。

### 阶段 10：改版静态构建与双包验收

- 构建页 `请求后台静态校验并构建` → `静态检查通过` → `下载当前交付包（ZIP）`；页面下载失败时按阶段 5 的本机只读 GET 后备取本批改版新包，分开记录纯 UI/GET 取件。
- 记录改版 revision、文件名、字节、SHA-256；原版文件保持，不覆盖；0<size≤18,000,000。
- 双包正常路径与公共边界见 §6。

## 5. 业务语义通过/失败与有限手修边界

### 5.1 通过必须满足

- 代理复核：`agent_declared`、note 非空/trim/无秘密、`intake.standard` 当前全量主题明确（419 公开 13 checks，不硬编码 3/11；已 complete 主题也核答案）、无 needs_input/blockers；不改写成用户声明或人类签收。若 review 已 complete 且来源有效，不强制无意义 manual。
- 规划：完整图覆盖 FAQ 资料命中/未命中/范围外/订单命中/不存在/缺号追问/同会话补号；只有 FAQ 分支检索；订单/范围外不检索；FAQ 只用检索片段，不用 6 例 expected 当政策事实；等待订单状态只同会话、消费/不继承；order_no 非 string 技术错误、trim 后空/格式不符用缺号句；订单格式 ASCII 首位字母/数字，其余字母/数字/`_`/`-`，1—64 完整匹配。
- 固定回复逐字：范围外、缺号、订单存在、订单不存在、无答案；句末标点和 `（非真实订单）` 等不改。
- 两处无答案句：空检索回复模板、检索有片段但不足的提示；改版两处都换新句；原版保留旧句；其它 5 例逐字不变。
- 节点：所有实际 LLM/分类/提取节点同 provider/name/`{"temperature":0.2,"max_tokens":512,"thinking":false}`；任务级 thinking 不声明；环境未绑定不读目录。
- 静态：两版静态构建通过、两 ZIP 不同、原版保持、原标志保持、无 Dify。

### 5.2 失败/立即停止

- 代理 note 为空/空白/含秘密；用 note 代替答案；把代理当用户/模型验证/人类签收。
- 合同/来源无效、额外字段、旧 revision/context_token、主题变化、答案占位/未知。
- 模型 `needs_decision`、完成/中断后仍 unknown；完成/中断后仍 `reserved` 或费用/用量不明；格式修复超 3、单 plan 超 4、超 60 分钟。`reserved` 本身是正常 inflight：等待原操作，不追加/取消/重启；只有完成/中断后仍 reserved 才停。
- 需重设计/删分支/改业务、候选缺分支、检索进入订单/范围外、expected 当事实、等待状态全局/不消费 → 停。
- **可单次明确小修 vs 需重设计**：仅当完整候选已通过结构/来源/预算，且问题可在每版一次明确人工编辑内精确纠正（如一个显然错字、指定句精确同步）时，允许一次正常编辑并重新静态+语义核；修正后仍不符、需删分支/改业务/重设计立即停。不得把 `needs_decision`/结构来源失败当小修绕过。
- 唯一正常 422 例外仅限阶段 9 的精确条件（同 Task/修订、attempt valid、settled 无 unknown、完整 last_candidate、scope_change_summary 可核、stop_reason 精确 `replanning_review`）；其它 422／`needs_decision`／`invalid_format`／`scope_change` 停。
- 节点参数缺失/不适用节点无入口、组件不可用、需要后台注入/API 预置。
- 构建失败、双包不符、原版被覆盖、static 标志不符、Dify 请求、旧保护变化。
- 任一失败保留候选/费用/账本/旧成果，不重试、不跨阶段继续、不自动改判。

### 5.3 有限人工修正

- 每版最多 1 次正常明确人工编辑；只修明确小错，保留原候选、前后 diff、代理采纳声明；仅当完整候选已通过结构/来源/预算且可在一次编辑内精确纠正（如一个显然错字、指定句精确同步）时允许；需重设计、删分支、改业务/资源/来源或修正后仍不符即停；不得把 needs_decision/结构来源失败当小修。
- 节点模型正常选择不是业务重写，不增加 HTTP。
- Root 不得手写整图替代模型候选。仅真实保留候选时才走 `读取保留流程候选原文` → `放入未保存流程草稿` → `后台校验并保存计划`；首次原版已直接保存则完整审当前正式图，必要允许的有限小修走正常流程 JSON 草稿编辑 + `后台校验并保存计划`，不要求不存在的保留入口。

## 6. 双包校验正常路径与 8 项公共边界

正常路径：两次均在构建页 `请求后台静态校验并构建` → `静态检查通过` → `下载当前交付包（ZIP）`；组件按当前 revision 请求 `/delivery-bundle` 并核响应修订/zip/`0<size<=18,000,000`（`frontend/src/DeliveryBundleDownload.tsx:14-25`）。原版先下载到本批新唯一目录并另存，改版后再次下载；页面失败时按阶段 5 的同一正常只读 GET 后备，不新建脚本、不自动构建全 App。

8 项公共验证边界：

1. **runtime/source/build**：health、OpenAPI、源 `c35162b6df98a31eaefcabce32251895527e497e`、build `0.419.0-3d94eb7200243c039fb1`/298/PID `9688`、manifest 一致；只含文档的 Git HEAD 前进不算变化。
2. **settings/provider/pricing/token**：全局 `3/10/1`、Provider/模型/单价/Key 状态、settings 来源 token；变化即停。
3. **Task 基线**：唯一 Task、`r6`、8 字段、6 例 7 轮、无原计划/artifact；当前标准以 `intake.standard` 为准（419 公开 13 checks，不硬编码 3/11 项/固定专题）。
4. **账本/槽**：执行前 2 settled `0.011527764`、0 unknown、0 reserved、9 未派发槽、保守 90/账本 4.255473652；执行中 reserved 是正常 inflight，完成/中断后仍 reserved 才停。
5. **原版成果**：完整候选/attempts、节点参数、需求/配置确认、静态构建、ZIP/DSL/report/manifest/字节/SHA；纯 UI 与只读 GET 取件分开记录，原版保存到新唯一目录，不用旧 422/r15 包替代。
6. **第三消息与复核**：第三条原文仅一次；review 已 complete 且来源有效时不做无意义 manual；确需复核时按当前全量 standard、真实代理 note、需求重新确认、改版候选/采用路径。
7. **双包**：两 revision、两 ZIP 字节不同、各成员 SHA/字节、原版未覆盖、static_only/network_requested=false、仅两处文案变化；页面失败时同一只读 GET 后备。
8. **旧保护/零 Dify**：原 29 逐对象、12 根 965、密文预算、Provider/Environment/settings、总 30 Task；Dify 读取/登录/App/发布/Key/Service/新库/生产外部写 0。

## 7. 停止、保护与回执

停止条件：预检任一项不符；Task 非 r6/8 字段/6 例或当前 `intake.standard` 变化；代理 note/答案/来源不符；任何产品 API 失败（唯一 `replanning_review` 例外仅按阶段 9 精确条件）、`needs_decision`、完成/中断后仍 unknown、`reserved` 或费用不明；plan 修复超 3/单 plan 超 4；图/业务需重设计；节点入口不可用；构建/双包/保护不符；Dify 请求；60 分钟到期。其它 422／`invalid_format`／`scope_change` 停，不以例外掩盖。

- `reserved` 是正常 inflight：等待原操作，不追加、不取消、不重启；仅完成/中断后仍 reserved 才停。
- 可单次明确小修 vs 重设计：仅完整候选已通过结构/来源/预算且一次明确编辑可精确纠正（如显然错字/指定句同步）时允许，并重新静态+语义核；需删分支/改业务/重设计/仍不符即停；不得以 needs_decision/结构来源失败当小修。

停止后：保留原候选、代理 note、计划、费用、账本、原版 ZIP/DSL/report/manifest 和旧保护；不重试、不重发、不跨阶段续跑；未派发槽不自动改授或释放。

Root 私有回执应含：预检快照（源 `c35162b6df98a31eaefcabce32251895527e497e`/build/PID/manifest/health/OpenAPI/settings 来源 token/Provider stamp/单价/Key 状态）；Task r6/6 例/8 字段/当前 `intake.standard` 全量主题（419 公开 13 checks，不硬编码 3/11）；执行前预算 2 settled/0 unknown/0 reserved/9 槽，执行中 reserved 作为 inflight 记录、完成/中断后仍 reserved 才异常；每步 UI 动作/响应/revision/账本；代理 note 与当前全量主题答案；两版候选/attempts/diff/`replanning_review` 例外条件；节点参数；两次确认；两次构建报告；两 ZIP/DSL/report/manifest 字节/SHA；纯 UI/GET 取件分开；8 边界与旧保护结果。回执留 Root 私有，不提交、不外发、不读取私有原文给 DeepSeek。

## 8. 单一批准问题与非声明

> 是否批准将 419 未派发的 9 个产品模型 HTTP 槽和原 `0.300 USD` 估算包未用部分（算术剩余 `0.288472236 USD`）**拟直接明确改授**给本方案所定义的真实执行批（计划编号 424 仅指本方案，不代替后续执行编号；真实执行另立队列行，版本/原 Task 引用固定），在现有 Task `ef7fa61b-9769-4b23-86e0-9be840effcdd` 的 `r6` 上按本方案执行一次；不新增 Task／模型槽／费用总上界，不重放 419 两次访谈，不改变全局 `3/10/1`？批准前未使用。

- 旧“继续”、旧批批准或持续开发要求不构成 424 新批准；需一次明确指向本方案新范围的直接批准。
- 本方案本机准备零付费；未获新批准前不创建 Task、不派发模型、不写 Dify、不产生产品费用。
- 不声称：已冻结/已验证/已批准；模型一次正确；419 完整主线通过；真实 Dify 业务或 Service 通过；两包已生成；0.288472236 已释放/退款或账单硬限；9 槽为新增配额。

## 9. 已读必要来源与未决点

### 9.1 窄读来源

- `docs/normal-user418-model-plan-20261208.md`：§0、§2.2/2.3、§5/§5.1（reserved inflight）、§6.1、阶段5/7/8、§7.3、§8、§9.2。
- `docs/normal-user419-live-result-20261208.md`（Root 另给公开摘要：当前复核曾为 13 checks）。
- `frontend/src/IntakePanel.tsx:12-23`（actor/note、payload、reset、ack）。
- `backend/app/intake.py:30-53,225-269`（BASE/SPECIAL 标准、`ManualRequest`、manual、代理门禁/来源/`set(answers)==expected`）。
- `backend/app/main.py:671-790`（`plan/generate`、prompt、existing_plan_context、候选保留、budget/max_retries 关联）；`backend/app/main.py:774-802`（候选不同时 `PlanningStopped` → HTTP 422）；`backend/app/main.py:2529`（settings 默认）。
- `frontend/src/NodeModelPanel.tsx:13-18`（节点模型面板/手填/清空规则）；`frontend/src/ModelSelector.tsx:21,28`（未绑定环境不可读取、采纳只填草稿）。
- 补充公开路径：`frontend/src/App.tsx:320-330,390-419`（任务/确认/生成/保存/构建按钮）；`frontend/src/RetainedPlanCandidate.tsx:22-27`（读取/放入草稿）；`frontend/src/DeliveryBundleDownload.tsx:14-25`（ZIP 下载校验，`:19` 零字节无效）；`frontend/src/PlanDraftPanel.tsx:13`（草稿不替代正式方案）；`backend/app/planning.py:303,312,390-440`（plan 修复/停止规则）。

未读实际 419 模型候选、生产 `work/data`、S 私有回执、Key/凭据/客户资料。

### 9.2 未决点

- 当前 `intake.standard` 的实际全量主题、needs_input 文字与逐项答案只在当前 Task/Root 本地；本方案不引用原文，执行前由 Root 实际核对并按真实说明填写。419 公开曾为 13 checks；当前不硬编码 3/11 或固定专题。
- 第三 message 后是否仍返回 needs_input、改版候选是否触发 `replanning_review`，取决于真实模型；若已 complete 且来源有效，不强制 manual；若候选不同且满足阶段 9 精确条件，按正常只读候选→审→载入→保存，不重发 plan。
- 源 `c35162b6df98a31eaefcabce32251895527e497e`（短标识 `c35162b`）；允许只含文档的 Git HEAD 前进；执行前须由 Root 核完整部署 manifest/PID/文件数与 298 及 build 内容一致，实际产品源/build/manifest 不同才停。
- `0.288472236 USD` 是算术剩余，不是预留保证；实际预留不足、完成/中断后仍 unknown 或 reserved 即停。
- `reserved` 在调用中是正常 inflight；不得因刚预留就误停或取消/重发。
- 正常页面 ZIP 下载失败时，本机只读同一 `/delivery-bundle?revision=` 是允许后备；原版必须存本批新唯一目录，不能用旧 422/r15 包替代；只有 UI 与 GET 均无法取得可核文件才停。
- 按已读源码未发现拟序列的硬阻断；环境未绑定导致 `读取 Dify 实际模型` 不可用，因此节点参数必须手填。若实际 plan_review/材料/组件状态与源码不符，执行前停并报告确切障碍，不改产品绕行。
- “8 项公共边界”为本方案定义的可见核对面；Root 若采用不同命名/数量，应在批准前明确，执行中不擅自增加隐藏检查。
