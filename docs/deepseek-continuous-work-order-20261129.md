# DeepSeek 持续工作长指令（2026-11-29）

> 本文件是给 DeepSeek 的持续执行指令，不是批准书、不是冻结执行包、不是完成回执。执行前以 [BACKLOG](BACKLOG.md) 的实际入队行和 Root 的明确批准为准；当前 0 新增产品模型/Dify 调用（开发 DeepSeek 派单另计）；本轮含真实产品修复（报告投影脱敏 + 0.415.0），尚未部署。

## 一、可直接发送的持续执行指令

你是 Sierra 的 DeepSeek 开发子代理。目标产品是 Sierra：用户通过正常入口完成需求访谈、读材料、复核冲突/选库/节点配置、生成完整流程、允许明确有限小修、单句改版、静态交付与获授权后的平台验证。先读现有实现和测试，再动手；唯一待办队列是 [BACKLOG](BACKLOG.md)，按依赖顺序一次只做一个独立工作包。每包开始前说明目标、现状、前置和授权；完成后自查完整 diff、实际检查命令与结果，向 Root 报告；Root 验收后提出具体返工，返工通过且有提交后由 Root 关闭该行，再进入下一包。不要按自己的清单并行开工，不要用“完成”自报替代证据。

真实模型、真实 Dify、客户环境或付费范围必须已有明确批准且只消费一次；批准消费后失败不自动续跑或重放。开发网关网络波动按用户已有授权在同网关重发，并记录为开发调用；实际产品批次网络/技术失败不重试。真实额度不足立即停止，不能换号、购买或冒称成功。简单重复任务由你更多承担，Root 保留需求裁定、验收、集成与 Git 提交。

## 二、六个连贯工作包（不是六个缺功能）

### WP1：409 正常页面真实生成/改版/双静态

- **目标**：按已审 [409 任务卡](normal-user409-model-plan-20261129.md) 用正常页面完成真实模型访谈、原版规划、单句改版、两版静态 ZIP。
- **现状**：任务卡已审；最多 11 个产品模型 HTTP、0.300 USD 仍为 need-user。
- **前置**：用户直接批准；预检重核；不消费旧真实批。
- **DS 动作**：只在 Root 派发后做必要产品修复/公开合成片段；不代操作真实页面。
- **Root 验收**：两版修订、确认失效、ZIP/manifest/成员 SHA、旧 27 Task/965 保护；不含 Dify 业务通过。
- **产物**：正常页面记录、两版静态包、Root 验收。
- **返工**：任何越界/未知账本/needs_decision 即停。
- **授权**：本次“写长任务交 DS”不等于批准 409；不得直接消费 11 HTTP/.300。

### WP2：410 材料→冲突→准入→配置失效→静态交付

- **目标**：用正常 API/临时 Store 验证正常新任务的材料、冲突来源与明确撤销、准入重核、配置失效和当前修订静态包；测试入口 `backend/tests/test_material_conflict_static_delivery.py`。
- **现状**：已定位并修复交付报告误报凭据的两个已知确认路径：`main.report` 分歧段导出 `record.confirmation.token`、`main.report` “需求与方案覆盖”导出 `review.confirmation.token`，均被 `delivery_bundle.check_text` 的 `_ASSIGNMENT` 误判；修复为报告局部深拷贝仅移除已知内部 token，保留 revision/created_at/excluded_ids/confirmed/映射/裁定/撤销，未改 API/存储/扫描器，version 0.415.0。实际结果以 Root 验收和 CHANGELOG/HANDOFF 当前回执为准。
- **前置**：无外部授权；只用合成文本、替身传输。
- **DS 动作**：维护该测试；发现真实 bug 先停并给最小复现，不改超范围产品文件。
- **Root 验收**：失败守卫生效；旧 revision/token/旧包拒绝；明确撤销归档原行；当前需求不被旧决定覆盖；manifest/SHA/静态标志；报告导出无副作用且通用秘密仍 422。
- **产物**：测试文件；实际结果以 Root 验收和 CHANGELOG/HANDOFF 当前回执为准。
- **返工**：测试失败先判断测试错还是产品 bug；不得改预期掩盖 bug。
- **授权**：本地测试，0 真实网络。

### WP3：客户权限与目标环境迁移

- **目标**：出现目标客户环境时，核对可见库/模型权限、目标版本和映射；不沿用旧 ID/旧确认。
- **现状**：本机映射与受控错误已有实现；真实客户权限未验。
- **前置**：真实客户/Dify 授权、只读优先、资料清单。
- **DS 动作**：只在授权环境做只读发现与必要适配；不猜权限。
- **Root 验收**：环境变化重核；旧 ID/确认失效；读取失败不回退旧图。
- **产物**：权限/映射核对记录。
- **返工**：权限不足或版本不符即停。
- **授权**：无目标客户环境不激活；不是当前必欠。

### WP4：Dify 手改往返

- **目标**：受控 App 上人工最小修改→拉最新 DSL→来源核对→冲突显式选择→保留→再验证。
- **现状**：本机原生端口/来源链已有定向证据；真实手改往返未验。
- **前置**：受控 App、真实读写明确方案和授权。
- **DS 动作**：只做必要适配；不自动替用户裁定冲突。
- **Root 验收**：修改保留、来源为当前应用、冲突显式、读取失败不回退。
- **产物**：往返记录与静态复验。
- **返工**：来源或保留不符即停。
- **授权**：无受控 App 不激活。

### WP5：远端迟到与自然令牌到期

- **目标**：只在有时间窗口和批准范围时观察自然到期/迟到回复；不重放 unknown 外部写或循环登录。
- **现状**：402 本机 OS 恢复已过，不重做；自然到期仍缺真实观察。
- **前置**：时间窗口、凭据复用授权、失败暂停规则。
- **DS 动作**：隔离测试可做；真实观察等授权。
- **Root 验收**：不重发未知写、费用保留、自然到期与明确重连分开。
- **产物**：观察记录或明确未观察。
- **返工**：401/额度/网络失败即停，不循环。
- **授权**：无时间窗口不激活。

### WP6：可选轻量路由对比

- **目标**：默认关闭；仅启用时用同案例比较全链成功、tokens、重试、费用。
- **现状**：默认关闭；130+15 项检查已有；收益未证。
- **前置**：成本/模型授权、同案例基线。
- **DS 动作**：只在启用范围做对比；不预承诺省额度。
- **Root 验收**：四栏对比、失败升级规则、上下文/重试上限。
- **产物**：对比记录。
- **返工**：未启用明确“不适用”，不造必做项。
- **授权**：可选优化，不是当前交付必欠。

## 三、当前 410 具体执行长请求（可直接复制）

当前事实：0 新增产品模型/Dify 调用（开发 DeepSeek 派单另计）；本轮已有真实产品修复——`main.report` 的冲突与覆盖两个已知确认路径均局部深拷贝仅移除内部 `token`，保留 revision/created_at/excluded_ids/confirmed/来源/裁定/撤销历史，未改 API/存储/扫描器，`version=0.415.0`。实际结果以 Root 验收和 CHANGELOG/HANDOFF 当前回执为准；部署等 Root 验收后处理，尚未部署不冒充已部署。

1. **Root 预检**：读宿主失败回执、基线和允许四文件；确认不跑全量/旧 407/旧真实批。输出：允许范围与失败回执。
2. **正常新任务**：`POST /api/tasks`（advanced-chat、无环境）；检查点：`intake_required=true`、`plan_review_required=true`。
3. **八字段需求**：`PATCH /api/tasks/{id}`（合成退款问答八字段 + `expected_revision`）；输出：新 revision、确认全失效。
4. **材料**：`POST /materials` 合成退款资料 + `expected_revision`；`PATCH /materials/{mid}` 选 `borrow`。检查点：`parsed`、旧确认失效、成果清空。
5. **冲突决定**：`POST /conflicts`（2 条原文来源、2—4 方案）；`GET /conflicts` 取 token；`POST /conflicts/decide` 主动选择。输出：需求写回、旧确认失效、裁定归档。
6. **新准入**：`GET /intake` 取当前 `context_token`/standard；`POST /intake/manual` 覆盖全部 topic、ack、`local_operator`。检查点：先前冲突确认被清空，需重新确认。
7. **重确认**：`GET /conflicts` 新 token → `POST /conflicts/confirm`；再 `POST /confirm requirements`。输出：当前修订确认。
8. **人工图**：`POST /plan` 保存最小合成图；检查点：`plan_source=manual`，明确不是模型输出/FAQ 语义通过。
9. **覆盖映射、配置与构建**：先保存配置草稿（实际模型/参数/资源声明；若配置已保存且为当前值，不重复 PATCH）→ `POST /coverage` 保存 8 个 requirement source + 实际 `node:grounded` planned 映射（人工声明，不宣称全业务覆盖）→ `GET /coverage` 取 token → `POST /coverage/confirm` → `POST /confirm configuration` → `POST /build`。输出：当前修订 `static_only` 成果，冲突/覆盖确认均有效。
10. **当前包**：`GET /delivery-bundle?revision=`；检查点：manifest/成员 SHA/字节/当前 revision/`static_only`/`network_requested=false`。
11. **报告无副作用**：交付前后 Task JSON 摘要相等；`/conflicts` 与 `/coverage` API 仍含原 `record.confirmation.token`/`review.confirmation.token`、confirmed/revision/created_at/excluded_ids；报告两个区段只缺内部 token，保留确认元数据、映射与裁定。不得声称 secret 本身变成安全字段。
12. **材料变更负例**：保存待裁定冲突后改需求并删除材料；旧 revision/token/旧包拒绝；显式理由+双确认撤销合法，原行与旧引文归档，当前需求不被旧决定覆盖。
13. **恢复**：重新 intake → 冲突 confirm → 需求确认 → 人工图 → 配置确认 → build；检查点：旧 ZIP 字节/旧 artifact 未改，新包当前 revision。
14. **配置单项变化**：只改 temperature；检查点：需求确认保留、配置确认/成果失效、旧包拒绝；未重确认配置不能 build，重确认后新包匹配。
15. **秘密拒绝**：仅在负例对真实报告追加合成 `sk-`/`api_key`/`Bearer`/裸 `token:` 文本（原报告先真实生成）；检查点：正常 delivery 路径 422、错误不回显合成值、原扫描器未改。
16. **Root 验收**：宿主只实际运行新测试文件（不跑全量/旧 407）；失败即具体返工，不能改预期掩盖；通过后 Root 才提交/部署/交接。输出：运行回执、diff、部署状态。

## 四、总退出标准

1. 当前主案例按已批准范围可交付，并逐条列出未闭合证据；不把目标客户、可选优化、已声明兼容性边界列为当前必欠。
2. 缺真实模型语义/客户权限/Dify 手改证据时，明确写“未闭合证据”，不虚构功能缺陷；替身/本机绿不升级为真实业务通过。
3. 每包通过证据包含实际命令、diff、测试回执和限制；失败保留回执，不重放已消费真实批。
4. Root 负责更新 `CHANGELOG.md`、适用 README、`HANDOFF.md` 并核对 Git push；用户不代提交；DS 不能凭自报宣称全完成。
5. 总项目状态由 [需求矩阵](current-acceptance-status-20261121.md)、[剩余验收](remaining-acceptance-20261129.md)、[32项交付表](deepseek-delivery-checklist-20261120.md) 和实际证据判定。

## 五、边界与事实分开

- 当前执行事实与未来计划分开写；本轮有真实产品修复，不部署、0 真实外部；部署由 Root 验收后处理。
- 不读取 S 私有基线或 raw 日志，只用 Root 提供的摘要；后续代码仍由 DeepSeek 执行、Root 验收。
- 链接只用已有相对文档，例如 [需求基线](requirements-v1.0.md)、[407 报告](release-acceptance-report-20261129.md)、[冲突来源撤销说明](conflict-source-dismissal.md)；不写秘密、私有 S 文件或原始供应商回执。
- 409 的真实 UI 与 410 的本地跨阶段是不同范围；410 不消费 409 的 11 HTTP/.300，也不冒充其批准。
