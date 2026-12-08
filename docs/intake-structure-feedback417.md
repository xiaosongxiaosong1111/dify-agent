# 417 实施记录：intake_review 顶层结构反馈

日期：2026-12-07。范围：离线合同说明与固定诊断，不改业务功能、来源门禁或真实模型行为。

## 根因

413 的真实模型回复在 `intake_review` 顶层多出 `questions_note`。旧校验把“非对象／键集不等于三键／`schema_version` 非严格整数 1”合并为一个条件，统一报“需求检查须包含 schema_version=1、checks 和 questions。”。因此当三键齐全但存在额外字段时，反馈仍像缺字段，无法区分额外键、缺键、根类型错误和版本类型错误。原合同已写明“不增加其他字段”，本缺陷是诊断定位，不是合同缺失。

## 精确改动

- `backend/app/intake.py:18-19`：`model_review_outline` 增加静态 `review_fields=['schema_version','checks','questions']` 与简短 `review_rule`，说明严格整数 1、checks/questions 为数组、不增加注释字段、解释放根 message。仅此两键，无其它差异。
- `backend/app/intake.py:173-178`：`validate_review` 入口按固定顺序拆分：
  1. 非 dict → `intake_review 必须是 JSON 对象。`
  2. 缺键 → `intake_review 缺少必需字段：<白名单字段名>。`（先判缺失；同时存在缺失与额外键时仍报缺失）
  3. 额外键 → `intake_review 只能包含 schema_version、checks、questions 三个字段；不接受额外字段。`（不列出任何模型键名）
  4. `schema_version` 非严格 int 1（含 bool、float、其它整数）→ `intake_review.schema_version 必须为整数 1。`
- `backend/app/intake.py:179` 起至 `return copy.deepcopy(value)` 全部逐字未动，包括 checks 行、追问、来源、主题、缺口和合法深拷贝行为。
- `docs/intake-model-contract.md:1`：根合同补充“必须且只能包含三键”“严格整数 1”“checks/questions 为数组”“不增加其他字段（含注释字段）”“解释放在根 message”。原主题／引文／追问／来源规则未改，原有“不增加其他字段”事实保留。
- `backend/app/main.py:89`：FastAPI 应用版本仅由 `0.417.0` 改为 `0.418.0`，无其它差异。
- 新增 `backend/tests/test_intake_structure_feedback417.py`：公开合成响应覆盖额外 `questions_note`、未知恶意长键/内容、缺必需键、缺键与额外键并存、根为 list/str、`schema_version` 为 True／1.0／2，以及合法严格结构正例。全部走正常 `/api/tasks/{id}/messages` 与真实来源校验路径，单 fake 模型、临时 Store、禁止真实 HTTP/Dify/模型。
- `docs/deepseek-task417-intake-contract-20261207.md`：仅追加本报告链接与执行状态。

## 已有规则保持

严格三键、`schema_version` 仅整数 1、checks/questions 数组、主题数量与 ID、状态与 detail、证据逐字来源、追问 1—3 且对应 `needs_input`、缺口与确认门禁均未放宽。未删除、过滤、补齐或规范化模型返回；未增加自动重试、候选修复、JSON Schema 兼容或来源放宽。合法 review 仍正常保存，`intake_required` 不因此关闭。

## 检查与限制

- 新增测试断言：无效结构返回固定中文定位且不回显任意键/正文；原需求、正式 review、修订、确认状态与旧预算条目保持；新增失败 attempt 与 settled 费用留痕；无第二次模型请求；仍不能确认。正例断言 review 正常保存且 `intake_required` 保持。
- Worker无shell，实际检查由宿主执行，Root补录：`S/check-intake417.py`最终15 passed（新10+直接旧5），pytest4.76秒/进程5.252秒；回执`work/intake417-9a302b3148374a76bb4a91f57458de20`。Root独立直接来源/准入回归11 passed，pytest3.14秒/进程4.151秒，回执`work/intake417-root-1c7e4992de6d49a8841f06a40397f745`。两组无重复测试文件或案例，均保留一条既有依赖弃用提示，不跑全量。
- Root核完整差异、validate_review从rows起后半段逐字/其它函数AST不变、main仅版本、合同第一行后逐字不变。原29Task/12根965及预算密文资产保持；没有重放413。已验源3615cfda7fb3e96d28e7c19b0314af803f6d7c78已存在；原stop/start已保护部署0.418.0-4b130437bb962231a6fe/298文件/PID40732，health200/页面/源快照/所属进程及29Task/12根965/预算密文资产前后通过。唯一回执P/work/intake-structure417-deployment/before.json、preflight.json、after.json保留，不覆写。2026-12-08继续后新只读观察work/intake417-close-080a62cf289c45b48b77199ec437f404/result.json再次核health/29任务/965及413仍停止，不重复测试/真实调用。
- 真实 413 已消费停止，本任务 0 产品模型调用、0 Dify 写入、未读取生产 data/work、原始候选、凭据或私有基线。
- 仍未证明真实模型遵从新提示；此改动只保证合同说明与失败诊断可理解，不修复供应商侧行为，也不能声称真实质量已修好。
