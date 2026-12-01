export type GuideAction={workspace?:string;section?:string;command?:string;label:string};
export type GuideStep={title:string;description:string;action?:GuideAction;blocked?:boolean;state?:'pending'|'done'|'info'|'external'};
export type GuideInput={workspace:string;section:string;hasProject:boolean;sourceCount:number;sourceIssues:number;hasNetwork:boolean;dataSaved:boolean;hasAnnual:boolean;balanceIssue:string;hasBaseline:boolean;model:string};
const route=(workspace:string,section:string,label='去完成'):GuideAction=>({workspace,section,label});
const source=route('data.source','源荷时序','去完成：导入源荷');
const network=route('data.network','电网拓扑','去完成：配置网架');
const ledger=route('data.resources','负荷与保供目标','去完成：设备与负荷');
const annual=route('scenario.workspace','极端保供场景','去完成：年度场景');
export function workspaceGuide(i:GuideInput):GuideStep[]{
 if(!i.hasProject)return [{title:'先建立或选择工程',description:'使用顶部工程列表打开已有工程，或新建工程后填写名称。输入数据、计算任务和结果均按工程保存。',state:'pending',blocked:true,action:{command:'project.new',label:'去完成：新建工程'}}];
 const steps:GuideStep[]=[];
 const add=(title:string,description:string,action?:GuideAction,blocked=false)=>steps.push({title,description,action,blocked});
 const input=()=>{if(i.sourceCount<2||i.sourceIssues)add('源荷输入尚未准备好',`当前有${i.sourceCount}条记录、${i.sourceIssues}项格式问题。导入时间、负荷、风电、光伏四列数据，核实功率单位为kW，检查缺值与重复时刻；年度背景需连续8760小时，15分钟及闰年数据须明确转换。`,i.workspace==='data.source'&&i.section==='源荷时序'?{command:'data.import',label:'去完成：导入源荷'}:source,true)};
 const net=()=>{if(!i.hasNetwork)add('请准备工程网架','节点与线路须先导入并应用到工程，核对端点、开关状态及容量，再保存工程。线路故障、逐设备调度与恢复路径均需要网架。',network,true)};
 const save=()=>{if(!i.dataSaved)add('源荷或网架尚未保存','先保存当前修改，再生成场景或冻结计算输入。设备台账在资源与负荷页面单独校验保存。',{command:'project.save',label:'去完成：保存工程'},true)};
 switch(i.workspace){
 case 'project.home':add('按工程进度完成分析','先准备并保存源荷和网架，再生成、保存并应用年度场景；随后进行平衡、配置及复核，最终在成果管理查看报告。',source);break;
 case 'data.source':input();add('导入后核实数据','通过导入入口选择历史数据，检查预览、单位与时间间隔后应用；核对全年曲线及来源记录，再保存工程。不要用短片段重复填满全年。',{command:'data.import',label:'去完成：打开导入'});save();break;
 case 'data.network':net();add('先核对连接，再编辑设备','导入或编辑节点、线路与开关，确认线路两端节点存在且状态正确。应用后保存工程，再到资源与负荷中关联设备节点。',ledger);save();break;
 case 'data.resources':net();add('补齐并独立保存台账','打开数据编辑器，填写电源、储能与负荷ID、节点及可用状态；区分储能功率kW和容量kWh。负荷需填写分类、保供比例与时长，完成后点击“校验并保存台账”。',ledger);add('保供场景仅作为配置起点','选择分类会同步极端库勾选；保供目标需明确应用到草稿并保存台账。分类标签可不设置，源荷和故障条件仍须单独配置。',route('data.resources','保供场景库','去设置保供场景'));break;
 case 'scenario.workspace':input();save();add('生成、保存、应用分步完成','先导入完整年度历史风光荷，通过日型聚类与月度状态转移生成近中远期8760小时常规场景，在年度联合场景页选择近期/中期/远期常规场景，添加极端保供场景并生成年度序列。查看结果后，明确应用集合才会进入平衡计算。纯常规年度可不选保供场景。');break;
 case 'balance.workspace':
  if(i.balanceIssue)add('当前尚不能提交此计算',i.balanceIssue+'。年度主流程请生成并应用年度集合；如使用历史36小时路径，请完成对应场景确认。',annual,true);
  if(!i.hasAnnual)input();if(i.model==='case33')net();
  add('核对任务输入后提交','从年度联合场景列表选择一项，核实计算方式、资源和外部供电；逐设备模式还需已保存台账及设备曲线。点击年度场景行内的提交年度计算，结果统一跳转成果管理查看，所有平衡任务在底部列表查看。',route('balance.workspace','模型与资源','去核对计算参数'));
  add('无结果时先选择已有任务','在底部平衡分析计算列表中查看任务结果与已归档年度曲线。失败或未完整任务请查看日志、时限及覆盖范围，修正后重新提交；关闭结果页不会取消任务。',{command:'layout.tasks',label:'查看计算任务'});break;
 case 'optimization.strategy':add('选择已完成平衡的年度场景','在本页选择已完成完整集合平衡的年度场景，点击策略生成，完成后跳转成果管理查看触发建议及同一年度输入的真实复算对比。尚无可选任务时先完成年度平衡。');break;
 case 'optimization.investment':
  net();add('选择年度场景后自动配置','在年度联合场景列表选择一项，点击计算最优源储配置。系统使用全部年度样本和已保存网架、负荷目标、待建源储与容量上限；本页不需要额外设置。缺少待建资源时先到数据准备补齐台账。',ledger);
  add('查看配置方案与求解状态','下方查看配置功率、储能容量和保供校核。只有完成最优性校核时显示最优方案；不可行、超限或未完成会显示具体原因。方案独立归档，不自动覆盖工程。');break;
 case 'research.disaster':
  net();add('选择场景后自动生成并分析','先在数据准备保存网架、设备和负荷台账，再从历史数据生成近期常规场景。本页只选择保供场景，点击生成序列并分析；系统读取场景故障和保供目标，不需手动填写曲线、分配比例或脆弱性。',route('scenario.workspace','常规场景生成','去准备常规场景'));break;
 case 'research.blackstart':
  net();add('先准备场景与设备输入','在极端库保存36小时源荷及故障场景，在资源与负荷中保存设备、负荷目标。回到本页选择场景，并填写真实台账ID分配比例、SOC和状态依据，再应用专项引用。',route('scenario.workspace','极端保供场景','去完成：保供场景'));
  add('补齐恢复操作条件后提交','选择启动电源与可操作负荷，核实开关、通信、涌流和时序约束，再生成恢复序列。部分恢复或未校核项需查看原因，不等同全部恢复。',ledger);break;
 case 'research.island':
  add('动态稳定计算暂不可使用','仍需电源与控制器动态方程、模型参数/权重、扰动工况，以及时域验证数据和通过阈值。资料须由模型维护人员配置并完成验证，导入源荷或保存运行点本身不会启用动态判别。',route('system.integration','算法接口','查看所需模型资料'),true);
  add('当前可先保存运行点','准备保供场景或年度样本，在本页选择场景与相对小时，保存源荷、故障及版本快照，再导出交接资料。',route('scenario.workspace','极端保供场景','去准备场景'));break;
 case 'results.workspace':
  add('查看年度结果、勾选导出或比较','计算结果页展示当前工程全部年度联合场景的已归档年度结果，可多选导出CSV；方案对比页选择两条不同计算结果进行指标对比。',route('balance.workspace','平衡结果','去完成：平衡分析'));break;
 case 'system.integration':add('先核对模块能否执行','可执行模块需已保存工程及所选场景或基准。显示暂不可计算时，需要对应模型、参数与验证资料，并由模型维护人员完成配置；当前可先保存、导出输入交接包。');break;
 case 'system.plan':add('按业务入口完成前置步骤','指南中的状态表示当前使用范围。暂不可使用的功能请查看“所需步骤”；需要外部模型资料时，可先保存工程与场景，等待模型配置后再校核。');break;
 default:add('先保存输入，再选择计算任务','核对当前工程、源荷、网架及业务参数。缺少场景或设备台账时先补齐，提交后在计算任务中查看状态。',source);
 }
 // Only an observed unmet prerequisite may present a completion action.
 const normalized=steps.map(step=>({...step,state:(step.blocked?'pending':'info') as GuideStep['state'],action:step.blocked?step.action:undefined}));
 if(i.workspace==='research.island')normalized[0].state='external';
 if(i.workspace==='data.source'&&i.sourceCount>=2&&!i.sourceIssues&&i.dataSaved)normalized.unshift({title:'源荷已准备并保存',description:`${i.sourceCount}条源荷记录格式检查通过，已与当前工程保存版本一致。`,state:'done',action:undefined});
 if(i.workspace==='data.network'&&i.hasNetwork&&i.dataSaved)normalized.unshift({title:'工程网架已应用并保存',description:'当前网架与工程保存版本一致；后续修改可通过原有编辑入口进行。',state:'done',action:undefined});
 return normalized;
}

export const canComplete=(step:GuideStep)=>!!step.action&&(step.state==='pending'||step.state==='external');
export function requirementState(row:{status:string}):GuideStep['state']{
 return row.status==='已实现'?'done':row.status==='待补模型'||row.status==='待开发'?'external':row.status==='部分实现'||row.status==='仅草稿'?'pending':'info';
}

export function requirementGuide(row:{menu:string;name:string;status:string}):GuideStep{
 const unavailable=['待开发','待补模型','仅草稿'].includes(row.status);
 if(row.menu==='离网稳定判别'||(/一二次|联合组网|动态/.test(row.name)&&unavailable))return {title:'需要模型资料与校核',description:'准备动态/联合计算模型、设备控制参数、扰动与时域验证数据，由模型维护人员配置并验证。当前可保存工程与运行点，无法仅靠补填表单启用计算。',action:route('system.integration','算法接口','查看所需资料'),blocked:true};
 const mapping:Record<string,[string,string,string]>={
 '工程工作台':['project.home','工程概览','选择或新建工程，填写名称并保存；按工程进度准备输入。'],
 '数据管理':['data.source','源荷时序','导入历史源荷并核实时间与kW单位；网架、资源及负荷另行编辑并保存。'],
 '保供场景生成':['scenario.workspace','极端保供场景','保存8760小时背景，按需配置并勾选保供场景，再生成、保存年度集合。'],
 '电力电量平衡':['balance.workspace','平衡结果','先应用年度集合，再核实计算模型和资源参数；提交后选择任务查看结果。'],
 '保供能力提升':['optimization.strategy','资源调整','先从计算档案加载基准结果，再调整资源、复算并比较。'],
 '源储协同配置':['optimization.investment','候选资源','先保存候选设备台账，选择场景并填写源荷分配，再设置目标、约束和阶段。'],
 '承灾极限分析':['research.disaster','承灾边界','先保存网架、设备台账及近期常规场景，再选择保供场景，自动生成序列并分析。'],
 '黑启动路径优化':['research.blackstart','启动资源','先保存保供场景与资源台账，再明确启动电源、可操作开关及通信约束。'],
 '方案与报告':['results.workspace','计算结果','查看全部年度计算结果、勾选导出CSV，或选择两条结果对比。'],
 '系统与接口':['system.integration','算法接口','保存工程和场景，选择目标模块与基准，再冻结并导出输入快照。'],
 '系统配置':['system.configuration','系统配置','核对当前工程与模型配置，修改后保存，并按业务页面重新校验。']};
 const target=mapping[row.menu];
 if(unavailable)return {title:'当前使用范围有限',description:(row.status==='仅草稿'?'当前可保存和导出参数。':'当前暂不可执行此项计算。')+'除业务输入外，还需要该功能对应的计算模型、参数及校核资料，由模型维护人员完成配置；可先查看模块条件并准备输入。',action:route('system.integration','算法接口','查看使用条件'),blocked:true};
 return {title:'完成前置步骤',description:target?.[2]||'先保存工程、准备该功能列出的输入，再到对应业务页面核实参数与校核状态。',action:target?route(target[0],target[1],'去完成'):route('project.home','工程概览','查看工程进度')};
}
