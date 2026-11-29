# 问题分类节点的规划规则（0.414）

400由DeepSeek实现，会话ea1712d8-a702-479b-8495-731f5764c771正常0，宿主定向检查一次通过；Root读完整6文件差异并独立运行95项通过。已按原start/stop完成保护部署：0.414.0-7f8e4214fe8520a08ce5 / 298文件 / PID40540，健康及实际两类型规则接口通过。12逻辑根/965封存、27任务及预算密文资产与升级前相同。

工作台的节点规则查询和正常规划上下文现在提供question-classifier条目：文字selector、类别顺序/ID/完整分支、instruction、原生首项回退条件，以及“先判断业务意图、字段缺失留给提取/追问/守卫”的说明。Workflow与Chatflow各有完整合成路由示例，使用现有占位配置；不自动采用示例替换真实任务。Agent不接收Workflow节点例子。

回退说明直接复用已适配的question_classifier.FALLBACK_NOTE，仅可解析JSON缺分类字段/未知标量ID会回首项，其它格式或供应商异常可能失败；不承诺置信度或阈值。Root接受单一常量导入，避免两份文字漂移，没有循环依赖或网络动作。

规则工具范围版本2升到3，旧版本/旧来源token不会静默获得新增条目；重新核对后才能启用。最多1本机查询/4节点类型/32KB结果、2次模型HTTP/各6000tokens与120秒、共用预算等原边界完全保持。升级没有改写任何真实策略、任务、模型、Key或消费账本。

Root检查：`python -m pytest backend/tests/test_node_guidance.py backend/tests/test_node_guidance_contracts.py backend/tests/test_planning_tools.py -q`，95 passed。覆盖真实编译器对selector/classes/分支的保留及错误拒绝、假模型实际规划上下文与provenance、旧scope拒绝等。另只读枚举Workflow98/Chatflow162种最多4类型组合，最大12195/12052字节，均小于32768；没有真实模型/Dify或Key读取。Root大小检查壳最初误传tuple并误读runtime_verified层级，纠正测试壳后通过，产品代码未因此修改。

这补齐已有分类节点在专项规则库的缺口；真实模型分类质量是否提高尚未观察，不把静态规则或合成响应当业务成功。398已经通过的两版App/ZIP、旧失败和965历史保持，原Task18启动已满，不重跑。
