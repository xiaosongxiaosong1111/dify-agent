# 428 固定总量内有限纠正例外方案（2026-12-08，待一次新直接批准）

- 文档编号：`bounded-remaining428-plan-20261208`
- 状态：**仅方案；未获新直接批准前不执行任何产品请求、不写生产、不新增批准。** 不是 425 续跑，不是已冻结执行包，不声称模型、主线或业务已通过。
- 角色：用户最终批准；Root 按正常页面执行、完整复核并留私有回执；DeepSeek 仅经既有开发网关做文档/代码开发，开发调用不混入产品账本。

## 0. 当前实际基线

| 项 | 当前值 |
| --- | --- |
| 唯一 Task | `ef7fa61b-9769-4b23-86e0-9be840effcdd`，`Sierra普通页面主线验收418` |
| 类型/环境/修订 | `advanced-chat` / `environment_id=None` / `r7` |
| 复核/确认 | 13 项 `agent_declared` 代理复核；`requirements_confirmed=true`；`configuration_confirmed=false` |
| 计划/产物 | 无正式 `workflow_plan` / `artifact` |
| 访谈 | 两条真实访谈已通过，**不重发** |
| 425 结果 | 已 stopped；原版规划 1 HTTP，完整可解析 JSON，同变量多根 writer 诊断 `needs_decision`，未形成有效图；候选、原失败与费用保持，**不重放** |
| 产品源/部署 | 源 `09d030ec8872c3a5eb05dcdae14eeedbe17e396f`；`0.420.0-8f52e785059c3f1c3f33` / 298 文件 / PID 26196（426 后） |
| Task 预算 | 上限 `0.300 USD`；3 条 settled 合计 `0.025534764 USD`；unknown `0`；reserved `0`；算术剩余 `0.274465236 USD` |
| 槽位 | 425 未派发 8 个产品模型 HTTP 槽 |
| 全局/助手 | settings `3/10/1`；Provider `9513f594-c256-46b7-882a-35d9871bf9d0` / `deepseek-flash`；单价 input `0.3` / cached `0.006` / output `1.2` USD 每百万 tokens |
| 保护 | 原 29 Task、总 30 Task、12 个保护根、965 文件、预算密文与环境配置保持；保守模型 90、估算账本 `4.255473652`、管理 1733、登录 53、资源各 31、Service 154 均不扩大 |

426 修复的是 FR-26 诊断定位（变量、两个冲突根节点、`items[真实索引].variable_selector`），7 项测试通过并已保护部署；**不是模型候选通过、不是业务验收**。427 正常候选链只读核查未发现确定性代码缺陷。

## 1. 新直接改授范围与旧记录保留

- 拟将 **425 未派发的 8 个产品模型 HTTP 槽**及原 `0.300 USD` 估算包内未用部分直接明确改授给本方案定义的真实执行批。
- `0` 新 Task、`0` 新模型槽、`0` 累计费用上界增量、`0` Dify 请求；不新增任务/执行器/模型脚本/UI 自动化脚本。
- 8 槽不是新配额，`0.274465236 USD` 不是已退款/已释放现金，也不是供应商账单硬限。
- 425 的原失败、候选、费用、`needs_decision` 状态不改判；不自动采纳旧 invalid 图；不原样网络重发。
- 用户持续开发、旧“继续”或旧批批准**不构成**本方案或本方案唯一纠正例外的新批准。

## 2. 唯一新增失败处理例外：single-writer 技术纠正

### 2.1 触发条件（必须全部满足）

本新批某个 plan 操作停止，且同时满足：

1. stop 原因是现有 `draft_plan` 对非 Python 语法校验失败给出的 `needs_decision`；
2. 至少一条诊断属于“同一个 conversation 变量被多个根 writer 写入”的 single-writer 规则，且**全部诊断均属于本同一规则**（426 后每条含变量、冲突的两个根节点、`items[索引].variable_selector` 定位；多个 writer 可产生多条成对冲突定位，不因多条同类诊断失效）；不得混入其它变量、类型、业务、来源、秘密或结构错误，也不得用多条同类诊断掩盖混合错误；
3. 供应商返回完整、可解析 JSON 计划；无截断、重复 JSON 键、超深结构、非法值；
4. 用量/费用已 settled 且已知；完成/中断后 unknown `0`、reserved `0`；
5. 完整 `last_candidate` 已保存；无网络/超时/认证/供应商错误；
6. 无其它业务、资源、秘密、来源、结构或修订/上下文失效错误；
7. 旧保护、30 Task、965 文件、settings/Provider/单价/环境配置未变化。

任一条不满足，例外不适用，按原规则停止。

### 2.2 允许的纠正动作（整批最多一次）

- Root 依既有委托，在**正常页面**做一次真实代理 full manual（全项）保存：`actor=agent_delegated`、真实 note，仅在当前标准中与 conversation 状态/图结构相关的既有答案或既有技术字段中，精确补充**不改变业务**的 single-writer 技术说明；其余答案逐字保留，不新增业务主题/答案。
- 技术说明只表达：同一 conversation 变量在一次图执行中只允许一个根 writer；不得删除分支、改业务规则/固定回复/资源/输入输出，也不得拆分或新增状态绕限制。当前已明确唯一 boolean `awaiting_order`，不得借技术纠正拆成多个状态或增加字段。由模型自行按契约重新组织图，Root 不固定旧模板、不手写图。
- **不发送追加访谈/澄清消息**；不手写整图；不自动采纳旧候选；不把原失败说成通过。
- 顺序固定：先核剩余槽 ≥ 4 与预算/时间，满足后才做上述一次 full manual；该次保存本身即完整全项复核，会生成新修订，**不再重复第二次 manual**。随后对新修订重新确认 requirements，再由正常页面最多发起**一个新的 plan 操作**。不得明知无槽仍改 revision。
- 新 plan 必须使用含该技术说明的新修订/新上下文，不能原样重发旧请求。Root 派发前须按执行前快照核对新修订已生成、技术说明确实进入规划上下文；若快照不符，立即停止并报告，不用其它未批准机制替代。
- 若新 plan 仍需改变业务、删除分支、猜资源、或再次违反 single-writer/出现其它错误，停止；**不做第二次纠正**。

### 2.3 边界

- 本例外可用于本新批 **original 或 modified 任一 plan，合计一次**；表中 2c 与 8c 共享同一唯一计数，已用则不能再纠正。不自动改 AGENTS 或旧 425 规则。
- 原 425 失败、候选、费用不改判；旧 invalid 图不自动采纳或重发。
- Root 不得声称模型原候选通过。
- 原版/改版修改范围保持：只改两处无答案句；single-writer 技术说明只督促模型按契约组织同一业务，不得把 modified 的新规划扩大为图重建；需改变业务或目标范围即停。
- 每版最多 1 次 424 已有的有限正常编辑：仅当结构/来源/预算有效且是明确小错时，保留原候选、前后 diff 和代理采纳声明，走正常后台校验；不把 invalid/needs_decision 旧图当有效，不手写整图，不合并 writer 绕门禁。唯一 writer 纠正例外是新的规划操作，不是人工采纳旧 invalid 图。节点模型选择不计业务图小修。
- `replanning_review` 是 424 已审的正常暂停控制流，**不计**本纠正次数，但须严格绑定：同 Task/修订、attempt `valid`、settled 且无 unknown、完整 `last_candidate`、`scope_change_summary` 可核、`stop_reason` 精确为 `replanning_review`；仍由 Root 完整语义复核。

### 2.4 已核源码路径与执行前快照

- `backend/app/intake.py:249-269` 的正常 `manual`：先 `h.invalidate(task,'人工需求准入复核前保存')` 使任务进入新修订，再 `self.save(task,review,'agent_declared')` 保存 `record.answers`、`review.checks[*].detail`、`review_actor`、`actor_note` 与 `source=agent_declared`；`summary`（:208-219）返回 `record=task.get('intake_review')`。
- `backend/app/main.py:728` 将 `intake_assessment=intake_summary(task)` 直接序列化进 `user_context`，因此该技术专项随新修订进入规划上下文。
- 执行前仅需按正常只读快照核对：新修订已生成、`intake_review.answers` 与 `intake_assessment` 中可见该技术专项、`requirements` 已替换、`context_token` 一致；不符即停，不发送消息、不手写图、不套用未批准例外。

## 3. 正常序列、最大操作数与 HTTP 剩槽门禁

| 阶段 | 正常动作 | 产品 HTTP 最大 | 派发前门禁（按本批实际已发计数） | 产物/通过 |
| --- | --- | --- | --- | --- |
| 0 | 只读预检：源/build/health/OpenAPI、settings/Provider/单价、Task r7、13 项/确认、预算/槽/保护 | 0 | — | 快照；任一项不符即停 |
| 1 | 现有全量复核/需求确认核对；如需复核按当前 `intake.standard` 全量答案，不重发访谈 | 0 | — | `agent_declared`、`requirements_confirmed=true` |
| 2 | 原版 `plan/generate` 一次 | 4（初次 + 最多 3 次旧受限格式修复） | 剩余 ≥ 4 | 完整计划保存，或按原规则停 |
| 2c | 如 original plan 触发 §2 例外：一次真实代理 full manual 技术说明 + 重确认 + 一个新 plan | 新 plan ≤ 4；与 8c 共享整批唯一计数 | 开始 manual 前剩余 ≥ 4 且预算/时间满足；新 plan 前同样 ≥ 4；8c 未用 | 新计划保存，或停止；不自动采纳旧图 |
| 3 | Root 完整语义复核；逐节点模型/参数；重新确认配置 | 0 | — | 所有实际 LLM/分类/提取节点同 provider/name/params；`configuration_confirmed=true` |
| 4 | 原版静态构建 + 原版 ZIP 先落盘 | 0 | — | 静态通过；ZIP/DSL/report/manifest 存本批新唯一目录并记字节/SHA |
| 5 | 只改 `no-answer` 样例期望，其它 5 例不变 | 0 | — | 前后 diff；6 例原文其余逐字不变 |
| 6 | 原 424 第三固定 message 全文一次 | 1 | **开始 message+modified plan 成对阶段前剩余 ≥ 5**；不足则停且不发 message | applied；不重发前两条 |
| 7 | 按当前 `intake.standard` 实际复核/需求重确认 | 0 | — | `requirements_confirmed=true` |
| 8 | modified `plan/generate` 一次 | 4 | 与阶段 6 同一 ≥5 门禁 | 保存新计划，或满足 §2.3 的 `replanning_review` 422 保留候选 |
| 8c | 如 modified plan 触发 §2 例外：一次真实代理 full manual 技术说明 + 重确认 + 一个新 plan | 新 plan ≤ 4；与 2c 共享整批唯一计数 | 开始 manual 前剩余 ≥ 4 且预算/时间满足；新 plan 前同样 ≥ 4；2c 未用 | 新计划保存或停止；不得把 modified 两处文案改动扩大为图重建或目标范围变化 |
| 9 | 正常读取保留候选→完整复核→主动载入草稿→后台校验保存→配置确认 | 0 | — | 仅 `replanning_review` 精确条件；不改旧确认/不宣称已更新正式图 |
| 10 | 改版静态构建 + 第二包 | 0 | — | 第二 ZIP 存新目录；两包不同、原版未覆盖 |

- 每个 plan 操作最多 4 HTTP（初始 1 + 旧受限格式修复最多 3）；内建修复只限可解析 JSON 格式或特定 Python 语句头缺冒号且 `preserves_scope`，不扩大业务/来源/资源修复。
- 8 是 Root 正常操作序列与每次派发最坏空间门禁的上界，**不是新增硬网关**；理论上 3 个 plan × 4 + 1 message = 13，本方案不申请 13，实际派发由下表门禁限制，整批实际总 ≤ 8。
- 每次 plan 派发前剩余 ≥ 4；message+modified plan 成对阶段开始前剩余 ≥ 5；纠正 plan 前同样 ≥ 4；费用/时间必须同时满足。门禁不足即停，不先浪费 message，不保证 8 内完成。
- 若初始 plan 用满 4 次只余 4，不能进入阶段 6+8 的 ≥5 门禁，停止且不发第三 message；其它真实用量导致空间不足也如实停。
- `reserved` 是正常在途：只等待原操作，不取消/追加/重发；完成/中断后仍 reserved 或 unknown 才停。
- 预算/时间同样预检：每 HTTP 最多 6000 输出 tokens / 120 秒；单个 planning run `max_minutes=10`；新批 60 分钟从获批后首次预检起，非旧 Task 创建时间。

## 4. 预算 Decimal 与调用参数

- Task 上限 `Decimal("0.300")`；已 settled `Decimal("0.025534764")`；unknown `0`；reserved `0`；算术剩余 `Decimal("0.274465236")`。
- 单次输出最坏 `Decimal("6000") × Decimal("1.2") / 1000000 = Decimal("0.0072") USD`；8 次输出合计 `Decimal("0.0576") USD`。输入/cached 由现有 `reserve_cost`/`usage_cost` 按实际消息与单价计入。
- 每次派发仍由现有预算引擎检查 `spent + reservation > 0.300` 即停；不新增累计费用上界，不以算术剩余冒充账单硬限。完成后 unknown/reserved 不为 0 即停。
- settings 保持 `3/10/1`；助手 `9513f594-c256-46b7-882a-35d9871bf9d0` / `deepseek-flash` / `openai-compatible` / `main`；单价保持 `0.3/0.006/1.2`。
- 节点模型仅**逐节点**配置，不声明任务级 `thinking=false`：
  - 实际供应商标识：`langgenius/deepseek/deepseek`
  - 实际型号标识：`deepseek-flash`
  - 完整参数：`{"temperature":0.2,"max_tokens":512,"thinking":false}`
  - 环境未绑定，`读取 Dify 实际模型` 不可用；必须手动填写。改供应商标识会清空型号/参数，按供应商→型号→JSON 顺序填写；只改草稿，保存后重新确认。

## 5. 第三固定消息逐字与六例

第三 message 只发送一次，逐字来源为 418 §7.3 / 424 第 4 节阶段 7：

```text
请只改两处提示：一是“空检索回复模板”，把“知识库暂无相关信息，请联系人工客服。”改为“知识库暂无相关信息，请联系人工客服并提供商品型号。”；二是“检索有片段但不足的回答提示”，同样把该无答案句改为新句。其它业务规则、固定回复、节点、连接和完整流程保持不变。
```

- 只把 `no-answer` 的 `expected` 从 `知识库暂无相关信息，请联系人工客服。` 改为 `知识库暂无相关信息，请联系人工客服并提供商品型号。`
- 其它 5 例逐字不变；不新增/改写案例；不把 expected 当政策事实或已执行结果。

## 6. 原版先落盘与双包后备

- 原版计划保存后先静态构建，原版 ZIP/DSL/report/manifest 先保存到本批新唯一目录，记录 revision、文件名、字节、SHA-256；后续改版不得覆盖。
- 正常页面 `下载当前交付包（ZIP）` 校验 `X-Sierra-Revision`、`application/zip`、`0 < size ≤ 18,000,000`。
- 页面下载失败时，允许 Root 用本机正常只读 `GET /api/tasks/{id}/delivery-bundle?revision={rev}` 取本批新包；不使用旧 422/r15 包替代，不新建脚本/执行器。
- 改版再构建、再取第二包；两包 revision/字节不同，原版保持；只有正常 UI 与只读 GET 均无法取得可核文件才停。

## 7. 业务验收、停止、保护与角色

### 7.1 业务验收必须满足

- FAQ 资料命中/未命中/范围外/订单命中/不存在/缺号追问/同会话补号覆盖；只有 FAQ 分支检索；订单/范围外不检索；FAQ 只用检索片段，不用样例 expected 当政策事实。
- 订单号：必须 string，trim 后非空且完整匹配 ASCII 首字符字母/数字、其余字母/数字/`_`/`-`、长度 1—64；非 string 属技术错误并停止，不新增业务文案或改期望。
- 同会话等待：唯一 boolean `awaiting_order` 初值 false、同字段单 writer；补号消费；新 FAQ/范围外清除；跨会话隔离，不继承。
- 当前知识库仍待联机核对；不以样例 expected 或政策文本冒充真实资料事实；不复制实际供应商候选、不扩新业务。
- 固定回复逐字：范围外、缺号、订单存在、订单不存在、无答案；句末标点与“（非真实订单）”等不改。
- 原版两处无答案句保留旧句；改版两处换新句；其它 5 例不变。
- 所有实际适用节点同 provider/name/`{"temperature":0.2,"max_tokens":512,"thinking":false}`；不声明任务级 thinking。
- 两版静态构建通过、两 ZIP 不同、原版未覆盖、static/network 标志保持、0 Dify。

### 7.2 立即停止

- 网络/超时/认证/供应商错误；截断、重复 JSON 键、超深结构、非法值、无用量/费用 unknown、完成后仍 reserved。
- 非本同一 single-writer 规则（全部诊断均属该规则）的 `needs_decision`、结构/来源错误、`invalid_format`、`scope_change`；格式修复超 3、单 plan 超 4。
- 旧保护/30 Task/965 文件/settings/Provider/单价/环境配置变化；修订或上下文失效；新费用/资源范围；60 分钟到期；剩槽/预留不足。
- 需改变业务、删除分支、猜资源、无法保持图/业务边界；不得为跑绿删除需求。
- `reserved` 在途只等待原操作，不取消、不追加、不重发；完成/中断后仍 reserved 才停。

### 7.3 保护与角色

- 原 29 Task 逐对象、总 30 Task、12 根 965 文件、预算密文、Provider/Environment/settings/专用连接、旧 413/409/419/425 停止状态与费用保持。
- 0 Dify 管理读取/登录/App/发布/Key/Service/知识库/生产外部写。
- Root 私有回执记录预检快照、每步 UI/响应/revision/账本、候选与 diff、422 条件、节点参数、两次确认/构建、两包字节/SHA、保护结果；不提交私有原文。
- DeepSeek 开发网关调用不混入产品模型 HTTP 槽或 Task 账本。

## 8. 一次最终批准问题

> 是否批准：将 425 未派发的 **8 个产品模型 HTTP 槽**及原 `0.300 USD` 估算包内未用部分（当前算术剩余 `0.274465236 USD`，非账单硬限）直接明确改授给本方案所定义的真实执行批；并批准本方案**唯一额外失败处理例外**——本批 original 或 modified 某个 plan 仅因“同一 conversation 变量多个根 writer”（可多条同类成对定位、无其它错误）停止且满足 §2.1 全部条件时，由 Root 经既有委托的正常 UI 做一次真实代理 full manual（本身即全项复核，技术说明不改变业务，唯一 boolean `awaiting_order` 不拆状态）、对新修订重新确认需求，然后最多再发起一个新 plan 操作；2c/8c 共享整批唯一计数、已用不得再纠正；不新增 Task/模型槽/累计费用上界/Dify，不重放 425、不改判原失败/候选/费用、不自动采纳旧 invalid 图、不手写整图/不合并 writer 绕门禁、不原样网络重发，保持 settings `3/10/1` 与既有保护？批准前未使用。

- 本方案本机准备零付费；未获一次明确指向本范围的新批准前，不执行任何产品请求或生产写入。
- 不声称：已批准/已冻结/已验证；模型一次正确；8 槽保证完成；`0.274465236` 已释放或为硬限；425 候选通过；真实 Dify 业务/Service 通过。

## 9. 已读来源与执行前快照

- 已读：`docs/reviewed-ui424-remaining-plan-20261208.md`、`docs/normal-user425-live-result-20261208.md`、`docs/workflow-plan-contract.md:1-70`（含 single-writer/独立 writer 段）、`backend/app/main.py:671-809`、`backend/app/planning.py:220-443`（`draft_plan` 受限期修复/停止规则）、`backend/app/intake.py:208-219,249-269`（summary/manual 新修订、record.answers、source=agent_declared）。
- 未读实际候选原文、生产 `work/data`、S 私有回执、Key/凭据/客户资料。
- 执行前快照核：当前 `intake.standard` 实际全量主题/答案只在 Root 本地；按 §2.4 已核源码路径核对新修订、`intake_review.answers`、`intake_assessment` 与 `requirements`；模型是否一次合规不保证；单 writer 纠正后仍可能因其它规则停止；8 槽在门禁下可能不足以完成双包，届时如实停。
- 本方案不含测试/真实质量通过声明；未执行任何命令或 Git 操作。
