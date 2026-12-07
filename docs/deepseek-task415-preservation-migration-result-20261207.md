# DeepSeek任务415阶段二：保留与迁移两组合实施报告（2026-12-07）

基线：`a1391c37e514202077b6113d084367a203beb417`。工作范围仅新增本报告与
`backend/tests/test_preservation_migration_415.py`，并在原任务MD末尾追加执行记录；
未改产品源、旧测试、`HANDOFF.md`、`docs/BACKLOG.md`、日志或Git。全部数据来自临时
Store 的公开合成DSL/环境/映射输入，未读取生产 work/data、真实候选或凭据，未请求
真实 Dify/模型。

**夹具披露**：`test_dsl_roundtrip.prepared` 与 `test_workflow_mapping_drafts.ready`
是既有受控下游种子：prepared 显式写入 `dify_app_id`、导入回执和 `dsl_baseline`；
ready 复用 prepared 并保存本机目标映射草稿。它们不是“从空任务模型准入”的完整链；
414 已覆盖空任务正常页链，本包不重跑。两个新场景的业务变化均走正常
POST/PATCH/restore/merge/mapping 入口；本文件只读取临时 Store，不新增任意
`store.put` 造业务。

## 1. 已有可复用覆盖

- `backend/tests/test_dsl_latest_source.py`：最新可信导入回执选取、来源环境/版本/
  应用类型/结果未知等拒绝、读取期间来源变化 409、读取失败不回退旧缓存。
- `backend/tests/test_dsl_roundtrip.py`：手改代码与布局经 merge/apply 保留到 build，
  冲突必须显式选择，过期 preview/apply 拒绝，读取期间修订/环境变化拒绝，源草稿在
  导入前变化不派发，导入前源核对失败保留 reference/artifact。
- `backend/tests/test_version_restore.py`：restore-preview 只读且不回显值；restore 生成
  新修订并保留旧 versions/runs/messages/账本；确认、artifact、dify_app_id 失效；
  旧 review token 重放 409；重新确认/构建不复活旧运行通过。
- `backend/tests/test_workflow_environment_mapping.py`：逐节点模型、知识库、重排、
  插件依赖不可遗漏或静默合并；目标容器复核须绑定目标文档；API 仅本机、来源与目标
  连接受绑定。
- `backend/tests/test_workflow_mapping_drafts.py`：只保存映射输入与摘要，不保存旧输出
  DSL；`draft_revision` 并发/幂等/历史归档；来源文档、目标 connection/base/version、
  task revision 变化后草稿只读 stale；损坏/孤儿/事务失败不覆盖。
- `backend/tests/test_delivery_bundle.py` 与 `test_cross_stage_delivery_414.py`：通用
  manifest/README/report 字节校验与 414 正常页双交付；本包不重跑 414。
- `backend/app/environment_mapping_copy.py` 及 `test_environment_mapping_copy.py`、
  `test_mapping_copy_history.py`：现有Agent独立本机复制终点；本包不新造整套 copy。

## 2. 新增两个组合

### 组合A：恢复携带真实创建引用/overlay 的快照→重新合并/确认/build→静态交付

`prepared` → `capture` 手改 code(`upper()`)+布局 → 正常 `dsl-merge/apply` → 确认/
build，形成同时含 `dsl_reference`、`dsl_overlay`、物理DSL、versions/runs/messages/
账本的历史快照。随后正常 `PATCH configuration` 形成后续修订，再
`GET /restore-preview`、`POST /restore` 恢复该快照。断言：

- 新 revision；旧 versions（含原快照及后续修订快照）、runs、messages、confirmations、
  task_budget 原样保留；原 reference 记录与旧物理 artifact/preserved 文件字节不变。
- 恢复后 `requirements_confirmed/configuration_confirmed=False`，artifact/dify_app_id
  为None；旧 restore token 重放 409 且任务不变。
- 实际契约：`POST /confirm kind=configuration` 在 main.py:490 先调用
  `require_dsl_preservation`，stale overlay 在此即 422（含“保留”“重新分析”）；本测试
  同时保留 early build 422/无 artifact，不伪造 build 文案。阶段一实施卡原写“build
  精确阻断”，按真实契约修正为“配置确认处先阻断，build 继续不可用”；未改产品。
- 再走正常 `dsl-merge/apply` 后确认/build；最终 artifact 的 code 含 `upper()`、布局
  逐字段等于合成手改；delivery-bundle manifest 的 revision/task_id/app_type/
  environment_id/static flag/artifact sha 正确，report 含“实际 DSL 保留来源”、当前
  reference id、overlay filename 和当前修订；旧 revision bundle 仍 409。

### 组合B：来源环境切换→草稿 stale/旧token拒绝→discard→上传→新目标草稿

`ready` 在E1保存引用并保存目标E2的 workflow mapping draft r1；正常
`PATCH /api/tasks/{id}` 将 `environment_id` 切到E3。断言：

- task revision+1；requirements/configuration 确认与当前 artifact/dify_app_id 按真实
  契约失效；原 `dsl_reference` 元数据与 store 中 reference 记录保留，runs/messages/
  账本不变；修改前快照含旧 reference。
- `GET .../workflow-mapping/draft` 200 但 stale/readable/not-restorable，record 仍为r1，
  blocker 可定位（实际先命中 revision 变化）；旧 revision PUT 409；用当前 revision 但
  旧 `preview_token` 的 PUT 422；这两种拒绝均不写记录/任务/账本。上传新来源后，再用
  当前来源/目标但错误 `preview_token` 的 PUT 409，同样不写。
- `GET /dsl-merge` 422，中文详情含“DSL 来源环境已变化”和重新读取/放弃提示。
- 固定 seed 前提显式断言：`old_reference.source_app_id` 非空且等于 `prepared` 的
  `APP`；`old_task` 在 E1 存在同一 APP 的成功导入回执；E3 不含该 APP 或任何匹配
  导入回执。只有这些前提成立，下面的 422 才是固定回归期望。
- `discard` 前探针为固定回归，只接受 422，详情精确含“没有匹配源应用和环境的真实
  导入基线”。这是 E1 旧 APP 在 E3 没有匹配导入回执时、要求先显式 discard 的既有
  基线保护；不是产品 bug，也不允许改成上传直接通过。拒绝后 Task/旧引用列表/draft
  r1/账本精确不变。首版探索曾允许双分支仅用于查契约；最终固定回归不再接受相反的
  200 行为。
- 正常 `discard(acknowledge_loss)` → E3 显式上传合成DSL → 新 target E4 的
  `workflow-environment-mapping/preview` 200 → 正常保存 draft r2。旧 `history task:1`
  等于旧r1记录，旧 reference 记录/任务/账本保持；r2 的 `source_revision`、
  `source_document_token`、`preview_token`、`target_document_token`、
  `target_context_token`、`target_environment_id=E4` 与实际预览一致。
- 草稿状态 `can_apply=False`、`confirmed=False`，note 明确“不保存旧输出DSL；任务、
  凭据与审批不变”，只证明可继续的本机输入，不写成已完成真实迁移。

## 3. 确实修复的源

无。未改 `backend/app/main.py` 或其他产品源。组合A的“配置确认处先阻断”是既有更严格
契约，不是新修复；组合B的固定 seed 422 是“需要先显式 discard 的既有基线保护”，
不是产品 bug，无产品修复。首版探索的双分支仅用于查契约；最终回归已收紧为只接受
上述 422。只有真实契约前提与固定 seed 断言不符时（例如 E3 意外存在同 APP 导入回执
或旧引用 `source_app_id` 为空），才按真实失败回传 Root，不在未准许文件上修改。

## 4. 端点与关键 revision/token 流转

- 当前来源：`POST /api/tasks/{id}/dsl-reference`。先锁 `revision` 与
  `environment_fingerprint=[base_url,version]`；上传/在线读取成功后 `invalidate`
  生成新修订、清需求/配置确认，保存 `dsl_reference` 元数据与 base/current；旧引用
  记录不删除。
- 合并：`GET|POST /api/tasks/{id}/dsl-merge(/preview)` 返回
  `merge_token=digest(revision,reference_id,base,current,generated,parallel_reviews,
  loop_reviews)` 与 `document_token=digest(merged root)`；
  `POST /dsl-merge/apply` 必须同时匹配 `revision`、`reference_id`、`merge_token`，
  成功后写 `preserved-r{new revision}.yaml`，`dsl_overlay.revision` 绑定新修订。
- 恢复：`GET .../versions/{version_id}/restore-preview` 的 `review_token` 绑定当前
  revision/current projection/current_state、version id/历史 projection；
  `POST /restore` 需 `acknowledge_restore` 且 token 精确匹配；内部 `invalidate`
  先保存恢复前快照并 revision+1，再应用历史 keys、清确认/artifact/dify_app_id。
- 目标映射：`POST .../workflow-environment-mapping/preview` 的 `preview_token`
  绑定 revision、来源 `document_token`/`merge_token`/`reference_id`、
  `target_context_token=digest({environment,connection_revision})`、完整 output 与
  目标容器复核；`GET|PUT .../workflow-environment-mapping/draft` 用 `draft_revision` 做乐观并发，
  保存/恢复前重新 prepare 并比对 `preview_token`/`target_document_token`/
  `target_context_token`。
- 交付：`GET .../delivery-bundle?revision=` 只打包同一修订的 artifact/report/
  integration-guide/README/manifest；旧 revision 继续 409，不提供历史ZIP重下载。

## 5. 正反例、拒绝后的数据与费用保持

- 组合A正例：restore→重新 merge/apply→确认/build→新 revision 交付包，手改与布局
  保留。反例：stale overlay 下配置确认 422、early build 422、旧 restore token 409、
  旧 revision bundle 409；旧 artifact/preserved 文件字节、versions/runs/messages/
  confirmations 与 `task_budget` 深比较保持。
- 组合B正例：discard→E3上传→E4目标preview/保存r2。反例：固定 seed 下 discard 前
  上传 422（精确匹配旧 APP 在 E3 无导入回执）、draft stale、旧 revision 409、旧
  preview token 422、错误 preview token 409、`dsl-merge` 422；旧 draft r1、
  `history task:1`、旧 reference 记录/列表、任务与 `task_budget` 深比较保持。
- 账本按原对象深比较：本夹具为 None 时仍断言 None，不重建为空对象，也不清空
  unknown 或历史条目。
- 所有拒绝路径未新增外部读/写；autouse fixture 令任何意外 `httpx` 传输、
  `DifyClient.request/export_dsl/import_new` 或 `main.call_model` 直接失败。

## 6. 真实检查结果与路径

- 宿主固定`S/check-preservation415.py`最终实际8项通过：新2组合+直接旧6例，pytest7.22秒/进程7.692秒，保留一条既有Starlette弃用提示。最终日志/JUnit：开发`work/preservation415-d5ed448b024a4a328ea25793ae8f500a`。初版8项仅中间结果，不累加。
- Root完整两新场景与前提/拒绝/正路已审；实际最终回归只接受已知E1旧App在E3无基线的422，无200宽松分支。Root独立核产品源未改、原28Task/预算/密文资产/12根/965精确保持，回执`work/preservation415-root-6d6e0edf66a141bc8636c81619551fad/result.json`。
- worker没有shell，以上执行来自宿主，由Root检查JUnit/退出码和实际源码后接受；没有伪造worker自报运行。产品真实模型/Dify/生产Task/Key读取新增0，不需部署、未跑全量。

## 7. 完整 diff 摘要

- 新增 `backend/tests/test_preservation_migration_415.py`：两个跨阶段测试 + 假传输
  夹具 + 包解压/账本辅助函数；无产品代码。
- 新增本报告。
- 修改 `docs/deepseek-task415-preservation-migration-20261207.md`：仅在末尾追加阶段二
  执行/报告链接，不改原目标、边界或检查点。
- 未改：产品源、旧测试、`HANDOFF.md`、`docs/BACKLOG.md`、日志、Git；未运行
  `git add/commit/push` 或 reset/clean。

## 8. 真实缺证与夹具 legacy 边界

- prepared/ready 使用受控下游种子（显式App身份、导入回执、生成基线、映射预览），
  不能称“从空任务模型准入全链”；414 的空任务链不在此重跑。
- 上传DSL是作者合成YAML，不是真实Dify导出；restore 不撤销任何外部副作用，也不把
  旧运行结果当新通过；目标映射只保存本机输入草稿，`can_apply=False`，不证明目标
  模型/资料/插件/凭据/权限可用。
- 未验证真实Dify手改往返、客户权限、目标资源等价、真实模型质量或供应商费用；
  没有真实平台验收、旧ZIP重下载或任意跨客户无损迁移承诺。
- 组合B最终固定回归只接受 422：E1 旧 APP 在 E3 无匹配导入回执时，既有
  `baseline_for` 契约要求先显式 discard；不把这一有意保护改写成产品缺陷，也不让
  上传直接通过。首版探索的双分支仅用于查契约，不再作为最终夹具期望。
- `can_apply=False` 的映射草稿只是可继续的本机输入，不称真实迁移完成、目标资源
  已验证或业务通过。
