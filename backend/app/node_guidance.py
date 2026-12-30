"""Small versioned rule lookup; examples never become task configuration or approval."""
import copy
import hashlib
import json
import re

from fastapi import HTTPException
from .dsl import TARGET_DIFY_VERSION, DSL_VERSION
from .question_classifier import FALLBACK_NOTE as CLASSIFIER_FALLBACK_NOTE
from .after_sales_starter import COLLECT_CODE


KINDS = ('knowledge-retrieval', 'if-else', 'code', 'llm', 'start', 'parameter-extractor', 'question-classifier', 'assigner')
LABELS = {'knowledge-retrieval':'知识检索', 'if-else':'条件分支', 'code':'Python代码', 'llm':'文字大模型',
          'start':'开始入口', 'parameter-extractor':'参数提取', 'question-classifier':'问题分类', 'assigner':'会话赋值'}
RULES = {
    'knowledge-retrieval': [
        '问题来源须是明确的文字变量；检索 result 是对象数组，不能把它当问题文字直接继续检索。',
        'dataset_source=task 继承当前配置；node 必须提供明确非空的 dataset_ids，空选择不回退。示例库ID仅为占位。',
        '分数阈值与重排须明确选择；开启重排需要独立供应商和型号，不继承回答模型。检索无命中与检索失败分别处理。',
        '回答LLM须用context_variable_selector绑定检索result，并在system_prompt或user_prompt中精确引用{{#context#}}；只有绑定不会把资料自动插入提示。',
        '仅当需求明确要求区分“检索为空”与“有片段但证据不足”时采用分流示例：检索后先用代码校验result确为列表（非列表抛错，不当无命中），再按布尔结果分支；无命中以固定模板直接结束、绝不经回答LLM，非空才进入绑定原检索result的LLM。示例中无命中固定话术与LLM证据不足话术为同一句合成无答案文字，两处措辞均以用户确认为准、可分别修改；旁路模板不得读取检索result，技术失败不得套用无命中固定回复。',
        '按需检索须由正常业务意图分支显式到达（从开始节点经正常路径可达），不能只经参数提取等技术失败路径到达，也不能是孤立不可达节点；只有业务确有授权的回退才允许进入检索。技术失败不等于FAQ或普通意图，不可从失败分支读取业务值。',
    ],
    'if-else': [
        '每个case须有独立case_id、逻辑关系和类型正确的条件，并连接每个case及false出口。',
        '布尔比较的value须是真正JSON布尔值；字符串true不是布尔值，不静默转换。',
        '不能从兄弟分支读取变量。示例各支使用独立终点；合流需要显式聚合，不能在共用end重复声明result。',
    ],
    'code': [
        'Python入口按main(**inputs_obj)调用，节点variables名称须能按关键字绑定；显式缺必填或多余输入会拒绝。',
        '返回字典的字段与outputs声明须一致，实际返回值和业务样例仍需目标沙箱验证。',
        '这里只做语法、引用和可判定入口检查；动态入口可能未核实，不执行导入、装饰器、默认值或函数体。',
    ],
    'llm': [
        'system_prompt或user_prompt至少有一项非空；引用须来自已声明且当前路径可用的变量。',
        '未指定独立model时继承任务模型；独立型号及完整参数需逐项核对资源、规则、插件与费用。',
        '仅据检索资料回答时使用context_variable_selector绑定检索结果，并在system_prompt或user_prompt中引用{{#context#}}；占位也必须绑定来源，不能把验收期望或政策事实硬编码为补充资料。',
    ],
    'start': [
        'Chatflow本轮问题由sys.query提供，query和conversation_id是试跑传输保留名，不可声明为开始变量；没有额外输入时variables=[]。',
        'Workflow显式声明自定义开始输入，再使用[开始节点ID,变量名]；query可作为Workflow自定义名称，不套用Chatflow开始声明。',
        '变量选择器是JSON数组；提示文本中的{{#sys.query#}}不是可替代所有选择器字段的通用字符串。',
    ],
    'parameter-extractor': [
        'Workflow Plan参数提取使用query:[上游节点ID,文字变量]，不是query_variable_selector；reasoning_mode必须明确为prompt。',
        'parameters须逐项给name/type/description/required；required不保证提取成功或业务非空。只有__is_success/__reason/__usage免于成功边限制，其类型和作用域等仍须校验；其余业务字段的每个读取者都必须在移除精确guard-success_case_id-target成功边后从该提取所在作用域入口不可达。仅经过同一目标节点不够；入口绕过、间接汇合和失败路径都不允许。公共聚合只能读取分支处理结果，不能读取原始业务字段或默认值，公共code也不能重读；成功分支独占的聚合读取原字段是合法的，因为成功边对它是必经的。',
        'failure_policy明确explicit_success_branch、guard_node_id、success_case_id；守卫只有__is_success的number = 1一条条件，不能把它当boolean。',
        '提取成功后仍按业务要求另行检查空白或格式；此规则不替用户选择业务有效性条件，不猜编号或外部接口。',
        'guard声明的成功case和false出口都须连接，不得漏连；提取失败或其它技术失败不等于FAQ或普通意图，不得把失败分支当资料问答，也不可从失败分支读取业务值。',
        '如业务要求只查询本轮明确给出的订单号，不得凭空猜测或替换订单号；读取原字段前须先在成功分支内核对类型为文字、完整格式及本轮原文中的完整字面量（明确补号时trim后整句精确相等），不硬编码具体单号或强制所有业务都如此。',
    ],
    'question-classifier': [
        'query_variable_selector是文字选择器：Chatflow用[sys,query]，Workflow用[开始节点ID,query]或已声明的开始文字变量；不会自动选择问题，也不接受模板字符串代替选择器。',
        'classes为有序2—20个唯一类别，每项给id/name和可选label；id须为1—64字符字母／数字／下划线／连字符且不能是source／false／true；每个id必须对应source_handle并连接独立出口，不能共用默认出口。',
        'instruction是文字规则，最多10000字符，不支持动态模板、置信度输出或阈值；不编造threshold或error路由。',
        'unmatched_policy固定behavior=first_class、class_id为首项真实id。'+CLASSIFIER_FALLBACK_NOTE,
        '分类先判断本轮业务意图：必要字段缺失交下游参数提取／追问／守卫，不能把缺字段自动当范围外；明确区分业务词语与权限／接入需求，不因一句提及订单就等同要求连接真实系统。',
        '技术失败不等于FAQ或普通意图，不把提取等技术失败当作分类结果；按需检索须由正常业务意图分支显式到达，不能只经技术失败路径进入，只有业务确有授权的回退才允许。',
        '业务确需区分处理时，每个类别应显式走向各自处理路径（或先分别处理，再按需汇合）；确有类别共用直接目标时须明确下游如何用 class_id／class_name／class_label 区别，不猜默认连线；交付前按 edges 从入口和终点两向检查全部节点（含聚合节点），不能遗漏，也不能靠删除必须功能过校验。',
    ],
    'assigner': [
        '此条只提供Chatflow根层会话赋值；先明确conversation_variables的类型/初值/per_conversation及retain_current，不自动声明用户未确认的状态。',
        '每项完整给variable_selector:[conversation,状态名]、input_type、operation及value；variable来源使用value:[节点ID,变量名]，不是value_selector或模板宏字符串。',
        'over-write来源必须与目标标量类型一致且路径可用；每个变量全图唯一writer，同一assigner项列表不能读取正在写入的状态，不允许隐式并行竞争。',
        '不同变量可由各自唯一writer串行更新；这不授权同一变量多写、全局跨会话状态或未明确的业务转移算法。',
        'boolean会话状态可把互斥分支的boolean code输出经first_available变量聚合，再由同一个根assigner写入；false是有效候选、不跳过；不新增未明确的状态或业务规则。',
        '仅当业务已明确分别合并回复与会话状态时，才采用串联拓扑：两互斥分支各显式产出string回复与boolean状态，控制流只让两分支分别连入回复聚合（如merge_reply），再由merge_reply依次连状态聚合（如merge_state）、唯一assigner（如remember）和answer；两聚合均用first_available，两聚合的variables选择器各自引用两分支字段，无需两分支直连merge_state；answer引用merge_reply.output，assigner读取merge_state.output。',
        '聚合value配置不能代替控制流真实边；不得让无入边聚合与另一聚合并排指向writer，不得虚构默认生产者。若单一同类型状态值已确定覆盖每条写入路径，可直接引用，不额外造聚合；false是有效候选不得跳过，聚合须覆盖所有写入路径，不套用于未确认规则。',
        'Chatflow中template-transform的variables绑定会话状态时，必须显式声明value_type且与声明类型一致（例如boolean状态写value_type为boolean，不省略、不用string隐式转换）；Workflow不引入会话状态。',
    ],
}
LIMITS = {
    'knowledge-retrieval':'仅Sierra已适配的multiple查询；不证明库权限、索引、Embedding兼容、检索质量或真实费用。',
    'if-else':'此示例只演示文字contains和两支连接，不代表所有比较器、容器组合或业务路径已验证。',
    'code':'不包含独立受限代码样例执行；静态有效不代表可运行、输出类型正确或业务规则通过。',
    'llm':'文字样例不证明模型可用、生成质量或结构化/图像/工具能力。',
    'start':'仅合成开始入口示例；定时Workflow按已确认trigger-schedule规则，不用本例替换触发方式或用户类型。',
    'parameter-extractor':'只演示根层文字prompt提取、严格成功分支和两路处理结果的first_available合成，不证明模型提取质量或实际业务字段有效；合成结构不是固定业务流程。',
    'question-classifier':'只提供文字分类路由与合成例子，不证明模型分类准确性、模型可用性、置信度或真实业务分支已验收。',
    'assigner':'仅Chatflow根层标量状态演示，不提供Workflow根层赋值/容器写入或多writer支持，不证明真实会话持久性。',
}
ALIASES = {
    'knowledge-retrieval':('知识库','知识检索','检索资料','检索结果','knowledge-retrieval'),
    'if-else':('条件','分支','无命中','if-else'),
    'code':('代码','python','code节点'),
    'llm':('大模型','llm','回答','生成回复'),
    'start':('用户输入','开始变量','输入变量','query','start'),
    'parameter-extractor':('参数提取','提取明确','提取订单','提取号码','parameter-extractor','order_no'),
    'question-classifier':('问题分类','意图分类','分类路由','分类节点','识别意图','按意图','意图分流','question-classifier'),
    'assigner':('会话状态','每会话','标记','持久状态','assigner','会话赋值'),
}
NOTE = '当前已整理的专项规则；暂无条目不表示节点不受支持，根层示例不代表容器任意组合。示例是合成Workflow Plan，不是原生DSL或可直接导入的业务方案；占位资源必须由用户选择，不能自动采纳。'
RETRIEVAL_NO_HIT_TEXT = '当前资料不足以回答该问题，请补充更具体的信息。'


def _example(kind, mode):
    query = ['sys','query'] if mode == 'advanced-chat' else ['start','query']
    token = '{{#' + '.'.join(query) + '#}}'
    start = {'id':'start','type':'start','config':{'variables':[] if mode == 'advanced-chat' else [{'variable':'query','type':'text-input','required':True}]}}
    def terminal(node_id, source, field):
        if mode == 'advanced-chat':
            return {'id':node_id,'type':'answer','config':{'answer':'{{#'+source+'.'+field+'#}}'}}
        return {'id':node_id,'type':'end','config':{'outputs':[{'variable':'result','value_selector':[source,field]}]}}
    states = None
    if kind == 'start':
        echo = {'id':'echo','type':'template-transform','config':{'template':'收到：{{ text }}','variables':[{'variable':'text','value_selector':query}]}}
        nodes = [start,echo,terminal('done','echo','output')]
        edges = [{'source':'start','target':'echo'},{'source':'echo','target':'done'}]
    elif kind == 'parameter-extractor':
        extract = {'id':'extract','type':kind,'config':{'query':query,'reasoning_mode':'prompt',
            'parameters':[{'name':'order_no','type':'string','description':'提取明确给出的合成订单号，不编造。','required':True}],
            'instruction':'信息不足时不猜订单号。','failure_policy':{'behavior':'explicit_success_branch','guard_node_id':'check','success_case_id':'ok'}}}
        check = {'id':'check','type':'if-else','config':{'cases':[{'case_id':'ok','logical_operator':'and','conditions':[{'variable_selector':['extract','__is_success'],'varType':'number','comparison_operator':'=','value':'1'}]}]}}
        success = {'id':'success','type':'template-transform','config':{'template':'成功分支处理订单号 {{ order }}，不据此认定业务有效。','variables':[{'variable':'order','value_selector':['extract','order_no']}]}}
        failure = {'id':'failure','type':'template-transform','config':{'template':'请补充明确订单号。','variables':[]}}
        merge = {'id':'merge','type':'variable-aggregator','config':{'variables':[['success','output'],['failure','output']],'output_type':'string','selection_mode':'first_available'}}
        nodes = [start,extract,check,success,failure,merge,terminal('done','merge','output')]
        edges = [{'source':'start','target':'extract'},{'source':'extract','target':'check'},
            {'source':'check','source_handle':'ok','target':'success'},{'source':'check','source_handle':'false','target':'failure'},
            {'source':'success','target':'merge'},{'source':'failure','target':'merge'},
            {'source':'merge','target':'done'}]
    elif kind == 'assigner':
        states = [{'name':'input_present','var_type':'boolean','initial_value':False,'description':'仅演示本会话输入是否非空',
            'persistence_policy':'per_conversation','unwritten_policy':'retain_current'}]
        presence = {'id':'presence','type':'code','config':{'code_language':'python3','code':"def main(text):\n    return {'present': bool(text.strip())}\n",'variables':[{'variable':'text','value_selector':query}],'outputs':{'present':{'type':'boolean'}}}}
        assign = {'id':'remember','type':'assigner','config':{'items':[{'variable_selector':['conversation','input_present'],'input_type':'variable','operation':'over-write','value':['presence','present']}]}}
        nodes = [start,presence,assign,terminal('done','conversation','input_present')]
        edges = [{'source':'start','target':'presence'},{'source':'presence','target':'remember'},{'source':'remember','target':'done'}]
    elif kind == 'question-classifier':
        classes = [
            {'id':'order','name':'用户明确询问订单状态或物流进度','label':'订单咨询'},
            {'id':'refund','name':'用户明确申请退款或询问退款进度','label':'退款咨询'},
            {'id':'account','name':'用户明确询问账号、登录或权限开通','label':'账号咨询'},
        ]
        route = {'id':'classify','type':kind,'config':{
            'query_variable_selector':query,'classes':classes,
            'instruction':'按本轮业务意图选择一个已声明类别；必要字段缺失交给下游提取、追问或守卫，不要归入范围外，也不提供置信度。',
            'unmatched_policy':{'behavior':'first_class','class_id':classes[0]['id']}}}
        branches = [('order','branch_order','订单类咨询的合成示例分支。'),
                    ('refund','branch_refund','退款类咨询的合成示例分支。'),
                    ('account','branch_account','账号类咨询的合成示例分支。')]
        nodes = [start,route]
        edges = [{'source':'start','target':'classify'}]
        for class_id,node_id,text in branches:
            nodes.append({'id':node_id,'type':'template-transform','config':{'template':text,'variables':[]}})
            nodes.append(terminal('done_'+class_id,node_id,'output'))
            edges.append({'source':'classify','source_handle':class_id,'target':node_id})
            edges.append({'source':node_id,'target':'done_'+class_id})
    elif kind == 'if-else':
        route = {'id':'route','type':kind,'config':{'cases':[{'case_id':'match','logical_operator':'and','conditions':[{'variable_selector':query,'varType':'string','comparison_operator':'contains','value':'订单'}]}]}}
        yes = {'id':'yes','type':'template-transform','config':{'template':'订单分支示例','variables':[]}}
        no = {'id':'no','type':'template-transform','config':{'template':'其它分支示例','variables':[]}}
        nodes = [start,route,yes,no,terminal('done_yes','yes','output'),terminal('done_no','no','output')]
        edges = [{'source':'start','target':'route'}, {'source':'route','source_handle':'match','target':'yes'}, {'source':'route','source_handle':'false','target':'no'}, {'source':'yes','target':'done_yes'}, {'source':'no','target':'done_no'}]
    else:
        llm = {'id':'reply','type':'llm','config':{'system_prompt':('仅依据绑定的检索上下文回答；不得补充或编造未提供的资料。\n有检索片段但证据不足时，仅逐字回复以下引号内的内容（不含引号），不添加其他文字：\n“'+RETRIEVAL_NO_HIT_TEXT+'”' if kind == 'knowledge-retrieval' else '按已确认规则回答。'),'user_prompt':token}}
        if kind == 'code':
            node = {'id':'code','type':'code','config':{'code_language':'python3','code':"def main(query):\n    return {'result': query.strip()}\n",'variables':[{'variable':'query','value_selector':query}],'outputs':{'result':{'type':'string'}}}}
            nodes = [start,node,terminal('done','code','result')]
        elif kind == 'knowledge-retrieval':
            retrieve = {'id':'retrieve','type':kind,'config':{'query_variable_selector':query,'dataset_source':'node','dataset_ids':['EXAMPLE_DATASET_ID'],'top_k':3,'score_threshold':None,'reranking_enable':False}}
            collect = {'id':'collect','type':'code','config':{'code_language':'python3','code':COLLECT_CODE,
                'variables':[{'variable':'documents','value_selector':['retrieve','result']}],
                'outputs':{'has_result':{'type':'boolean'}}}}
            check = {'id':'check','type':'if-else','config':{'cases':[{'case_id':'has_result','logical_operator':'and','conditions':[{'variable_selector':['collect','has_result'],'varType':'boolean','comparison_operator':'is','value':True}]}]}}
            no_hit = {'id':'no_hit','type':'template-transform','config':{'template':RETRIEVAL_NO_HIT_TEXT,'variables':[]}}
            llm['config']['context_variable_selector'] = ['retrieve','result']
            llm['config']['system_prompt'] += '\n检索资料：\n{{#context#}}'
            nodes = [start,retrieve,collect,check,llm,no_hit,terminal('done_hit','reply','text'),terminal('done_miss','no_hit','output')]
            edges = [{'source':'start','target':'retrieve'},{'source':'retrieve','target':'collect'},
                {'source':'collect','target':'check'},
                {'source':'check','source_handle':'has_result','target':'reply'},
                {'source':'check','source_handle':'false','target':'no_hit'},
                {'source':'reply','target':'done_hit'},{'source':'no_hit','target':'done_miss'}]
        else:
            nodes = [start,llm,terminal('done','reply','text')]
        if kind != 'knowledge-retrieval':
            edges = [{'source':a['id'],'target':b['id']} for a,b in zip(nodes,nodes[1:])]
    result = {'schema_version':1,'nodes':nodes,'edges':edges}
    if states is not None:result['conversation_variables'] = states
    return result


def _entry(kind, mode):
    path = {'code':'backend/app/code_entry_contract.py','knowledge-retrieval':'backend/app/retrieval_settings.py','if-else':'backend/app/condition_settings.py','llm':'backend/app/workflow_plan.py',
            'start':'backend/app/workflow_plan.py','parameter-extractor':'backend/app/parameter_extractor.py','question-classifier':'backend/app/question_classifier.py','assigner':'backend/app/conversation_state.py'}[kind]
    sources = [{'kind':'sierra_adapter','path':path,'version':TARGET_DIFY_VERSION}]
    upstream = {
        'code':'api/core/helper/code_executor/python3/python3_transformer.py',
        'knowledge-retrieval':'api/core/workflow/nodes/knowledge_retrieval/knowledge_retrieval_node.py',
    }.get(kind)
    if upstream:
        sources.append({'kind':'upstream_tag','url':'https://github.com/langgenius/dify/blob/'+TARGET_DIFY_VERSION+'/'+upstream,'version':TARGET_DIFY_VERSION})
    value = {'id':'dify-'+TARGET_DIFY_VERSION+'/'+mode+'/'+kind+'/1','node_type':kind,'label':LABELS[kind], 'app_type':mode,
             'rules':copy.deepcopy(RULES[kind]), 'limitations':[LIMITS[kind]], 'sources':sources,
             'example_kind':'synthetic_plan', 'example_plan':_example(kind,mode),
             'example_configuration':{'dify_model_provider':'EXAMPLE_MODEL_PROVIDER','dify_model':'EXAMPLE_MODEL','temperature':0.2,'max_tokens':512},
             'example_note':'使用前须核对业务规则、所有变量和配置；示例不修改任务、不代表确认、执行或发布授权。'}
    value['content_sha256'] = hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return value


def lookup(app_type, node_types=None, dify_version=TARGET_DIFY_VERSION):
    if app_type not in ('workflow','advanced-chat','agent'):
        raise HTTPException(422,'请明确选择Workflow、Chatflow或原生Agent，不自动替换应用类型。')
    if dify_version != TARGET_DIFY_VERSION:
        raise HTTPException(422,'节点规则仅适配Dify '+TARGET_DIFY_VERSION+'，不会用其它版本规则代替。')
    if node_types is not None and (not isinstance(node_types,list) or len(node_types)>16 or any(not isinstance(k,str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,79}',k) for k in node_types)):
        raise HTTPException(422,'节点查询最多16项，每项须为不超过80字符的节点类型标识，不能有空项。')
    available = tuple(k for k in KINDS if k != 'assigner' or app_type == 'advanced-chat') if app_type != 'agent' else ()
    requested = list(dict.fromkeys(available if node_types is None else node_types))
    return {'schema_version':1,'app_type':app_type,'target_dify_version':TARGET_DIFY_VERSION,'target_dsl_version':DSL_VERSION,
            'verification':'static_guidance','runtime_verified':False,'complete_catalog':False,
            'available_node_types':list(available),'missing_node_types':[k for k in requested if k not in available],
            'items':[_entry(k,app_type) for k in requested if k in available],
            'notes':[NOTE] + (['原生Agent使用独立Agent Plan，首批节点规则不适用于它，不发送Workflow示例。'] if app_type=='agent' else [])
                + (['会话赋值条目仅提供Chatflow根层示例；Workflow容器使用独立有限契约，不用Chatflow示例替换。'] if app_type=='workflow' else [])}


def for_task(task):
    mode = task['app_type']
    if mode == 'agent':
        return lookup(mode, [])
    # Use only this task's current saved requirements and plan, never messages or other tasks.
    text = '\n'.join(v for v in task.get('requirements',{}).values() if isinstance(v,str)).lower()
    from .iteration import plan_nodes
    existing = list(dict.fromkeys(n.get('type') for n in plan_nodes(task.get('workflow_plan') or {}) if isinstance(n.get('type'),str)))
    available = lookup(mode,[])['available_node_types']
    kinds = [k for k in available if k in existing or any(word in text for word in ALIASES[k])]
    result = lookup(mode,kinds)
    result['missing_node_types'] = [k for k in existing if k not in available and k not in ('start','end','answer','template-transform')]
    result['selection'] = 'current_saved_plan_and_requirement_keywords'
    return result


def provenance(value):
    return {key:value[key] for key in ('app_type','target_dify_version','target_dsl_version','verification')} | {
        'items':[{'id':row['id'],'content_sha256':row['content_sha256']} for row in value['items']],
        'missing_node_types':list(value['missing_node_types']), 'runtime_verified':False,
    }
