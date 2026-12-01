"""Create an inspectable local example through public APIs; never touch other projects."""
import argparse, copy, io, json, math, time, urllib.request, urllib.error
from pathlib import Path
import pandas as pd

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'docs/阿拉山口示例工程_20261124'
OUT.mkdir(exist_ok=True)
MANIFEST=OUT/'示例工程索引.json'
BASE=__import__('os').environ.get('POWER_PLATFORM_URL','http://127.0.0.1:8857')

def api(path,body=None,method=None):
 data=None if body is None else json.dumps(body,ensure_ascii=False).encode()
 req=urllib.request.Request(BASE+path,data=data,method=method,headers={'Content-Type':'application/json'})
 try:
  with urllib.request.urlopen(req,timeout=180) as r:return json.load(r)
 except urllib.error.HTTPError as e:raise RuntimeError(path+' '+e.read().decode()) from e

def dump(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def save(v):dump(MANIFEST,v)
def submit(m,key,module,parameters,**extra):
 if key not in m['jobs']:
  j=api('/api/study-jobs',{'module':module,'parameters':parameters,**extra});m['jobs'][key]=j['id'];save(m)
 return m['jobs'][key]

def prepare():
 if MANIFEST.exists() and json.loads(MANIFEST.read_text(encoding='utf-8')).get('background_id'):queue();return
 data=api('/api/input-datasets/alashankou-2023/preview?start=0&hours=8760')
 f=pd.read_csv(io.StringIO(data['csv']));net=data['network']
 netload=f.load_kw-f.wind_kw-f.pv_kw
 begin=int(netload.rolling(36).mean().idxmax())-35;event=f.iloc[begin:begin+36].reset_index(drop=True)
 parameters={'grid_channel_kw':30000,'emergency_gen_kw':1347,'storage_power_kw':0,'storage_energy_kwh':0,'soc_initial_ratio':.55,'soc_min_ratio':.1,'soc_max_ratio':.95,'eta_charge':.92,'eta_discharge':.9,'critical_load_ratio':.2,'important_load_ratio':.35}
 notes=data['source_import']['notes']+['10/30/50年重现期和故障组合均为数学演示假设，未经阿拉山口地区标定。','备用柴油机、储能候选及负荷设备分配为显式示例台账；不是现场资产认定。','36h关键窗口配置后作全年滚动复核，不声称51节点全年联合最优。']
 state={'csv':data['csv'],'sourceImport':data['source_import'],'network':net,'networkParameters':data['network_parameters'],'parameters':parameters,'model':'case33','branchLimit':6000,'stages':[],'failedLines':'','operatingCondition':'常规运行','exampleNotes':notes}
 p=api('/api/projects/'+json.loads(MANIFEST.read_text(encoding='utf-8'))['project_id']) if MANIFEST.exists() else api('/api/projects',{'name':'阿拉山口2023全流程示例（重建风光·参数假设）','region':'西部','kind':'县域级','state':state})
 m={'base_url':BASE,'project_id':p['id'],'name':p['name'],'notes':notes,'jobs':{},'event_history_start':str(event.timestamp.iloc[0]),'event_history_end':str(event.timestamp.iloc[-1]),'created':'2026-11-24','original_parameters':parameters}
 save(m)
 peak=sum(n['pd_kw'] for n in net['nodes']);shares={f'L{n["node"]}':n['pd_kw']/peak for n in net['nodes'] if n['pd_kw']>0}
 inv={'sources':[{'id':'W1','name':'重建风电等值接入','node':1,'kind':'风电','rated_kw':3500,'curve_kw':event.wind_kw.tolist(),'provenance':'年度重建序列峰值3465kW；3500kW为曲线容纳上限，非核定装机'}, {'id':'PV1','name':'重建光伏情景接入','node':1,'kind':'光伏','rated_kw':5000,'curve_kw':event.pv_kw.tolist(),'provenance':'原数据包5000kW光伏情景'}, {'id':'D103','name':'阿中线末端候选柴油机（假设）','node':103,'kind':'柴油机','rated_kw':2000,'fuel_kwh':200000,'reactive_limit_kvar':800,'apparent_limit_kva':2500,'existing':False,'grid_forming':True,'black_start':True,'provenance':'示例待建上限2000kW、燃料可发电量200MWh；不是现场设备'}], 'storage':[{'id':'B103','name':'阿中线末端候选储能（假设）','node':103,'power_kw':1200,'energy_kwh':20000,'initial_soc':.55,'minimum_soc':.1,'maximum_soc':.95,'reactive_limit_kvar':600,'grid_forming':True,'black_start':True,'existing':False,'provenance':'示例上限1.2MW/20MWh、初始SOC55%；非现场设备'}], 'loads':[{'id':'L'+str(n['node']),'name':n['name']+'示例分配负荷','node':n['node'],'peak_kw':math.ceil(n['pd_kw']*1e6)/1e6,'reactive_kvar':n['qd_kvar'],'load_class':'基本保障' if n['node']==103 else '居民生活','target_hours':36,'curve_kw':(event.load_kw*shares['L'+str(n['node'])]).tolist(),'provenance':'年度总负荷按骨架原始P权重显式分配；不是分节点计量'} for n in net['nodes'] if n['pd_kw']>0], 'switches':[{'id':'SW'+str(l['line']),'name':l['name']+'示例操作开关','node':l['from_node'],'line_id':l['line'],'normally_closed':bool(l['status']),'provenance':'逻辑线路操作对应，未核实现场开关台账'} for l in net['lines'] if l['status']==1], 'economics':{'fuel_yuan_per_kwh':0,'shortage_yuan_per_kwh':0,'curtailment_yuan_per_kwh':0,'provenance':'本示例不作经济评价；零值为禁用货币统计，不是免费能源'}}
 eng=api('/api/engineering/projects/'+p['id'],{'project_revision':p['revision'],'expected_revision':0,'inventory':inv},'PUT')
 generated=api('/api/annual-scenarios/backgrounds-staged',{'project_id':p['id'],'csv':data['csv'],'source':data['source_import'],'horizons':[{'stage':s,'year':y} for s,y in [('近期',2027),('中期',2031),('远期',2037)]]})
 bg=generated['backgrounds'][0]
 ts=[]
 for T in [10,30,50]:
  ts.append(api('/api/annual-scenarios/templates',{'project_id':p['id'],'name':f'{T}年大风假设·真实高净负荷36h·线路3故障','hazard_type':'大风','hazard_key':'阿拉山口示例年最大风速假设','return_period_years':T,'probability_source':'仅软件演示的重现期数学假设；源荷取2023高净负荷历史窗口，不等于该窗口实测遭遇该灾害','event_csv':event.to_csv(index=False),'source':{**data['source_import'],'window_start':str(event.timestamp.iloc[0]),'selection':'最大36小时平均净负荷；不认定为真实重现期灾害'},'network':net,'sampling_eligible':True,'fault_mode':'deterministic','faults':[{'line_id':3,'trigger_hour':6,'recovery_hour':60}]}))
 coll=api('/api/annual-scenarios/generate',{'project_id':p['id'],'name':'阿拉山口年度概率示例·含事件及无事件年度','background_id':bg['id'],'templates':[{'id':t['id'],'version':1} for t in ts],'samples':2,'seed':3})
 assert sorted(s['event_count'] for s in coll['samples'])==[0,1],coll['samples']
 state['annualSelection']={'set_id':coll['id'],'name':coll['name'],'sample_count':2,'mode':'set','sample_id':None}
 p=api('/api/projects/'+p['id'],{'name':p['name'],'region':p['region'],'kind':p['kind'],'expected_revision':p['revision'],'state':state},'PUT')
 m.update(project_revision=p['revision'],engineering_revision=eng['revision'],background_id=bg['id'],regular_background_ids=[b['id'] for b in generated['backgrounds']],templates=[t['id'] for t in ts],set_id=coll['id'],samples=coll['samples'],load_shares=shares,original_inventory=inv,source_sha256=data['source_import']['sha256'])
 dump(OUT/'原始工程快照.json',p);dump(OUT/'原始示例台账.json',eng);dump(OUT/'数据来源及假设.json',{'source':data['source_import'],'notes':notes});save(m)
 f.to_csv(OUT/'阿拉山口2023_8760小时标准输入.csv',index=False,encoding='utf-8-sig')
 event.to_csv(OUT/'关键净负荷36小时.csv',index=False,encoding='utf-8-sig')
 queue()

def queue():
 m=json.loads(MANIFEST.read_text(encoding='utf-8'));p=api('/api/projects/'+m['project_id']);eng={'revision':m['engineering_revision']};coll={'id':m['set_id']};event=pd.read_csv(OUT/'关键净负荷36小时.csv');data={'network_parameters':p['state']['networkParameters']};parameters=m['original_parameters']
 base={'project_id':p['id'],'project_revision':p['revision'],'engineering_revision':eng['revision'],'steps':36,'start':str(event.timestamp.iloc[0]),'grid_available_kw':[30000],'grid_reactive_limit_kvar':20000,'branch_limit_kva':6000,'time_limit_seconds':60,'initial_state_provenance':'示例原始台账；候选未建设；无已有储能，未假设全满SOC'}
 line_status={'3':[int(not(6<=h<60)) for h in range(36)]}
 submit(m,'annual_baseline','annual_balance',{'project_id':p['id'],'project_revision':p['revision'],'name':'阿拉山口51节点·2年度8760h基准网络平衡','set_id':coll['id'],'model':'case33','parameters':parameters,'network_parameters':data['network_parameters'],'branch_limit_kw':6000,'wall_time_seconds':3600})
 submit(m,'event_baseline','device_dispatch',{**base,'name':'阿拉山口36h故障基准·未建设候选','line_status':line_status})
 candidates=[{'asset_id':i,'capex_yuan':0,'power_capex_yuan':0,'energy_capex_yuan':0,'sizing_mode':'continuous','minimum_power_fraction':.05,'provenance':'非经济资源规模示例，容量有界，候选位置固定103'} for i in ['D103','B103']]
 submit(m,'event_design','investment',{'name':'阿拉山口36h故障窗口非经济配置（非全年最优）','non_economic':True,'base':base,'candidates':candidates,'stages':[{'name':'示例建设阶段','year':2026,'duration_years':1,'annual_occurrences':1}],'scenarios':[{'id':'alash-event','weight':1,'grid_available_kw':[30000],'name':'高净负荷窗口与线路3故障','line_status':line_status,'provenance':'独立历史36小时压力假设，未标定灾害概率'}],'required_probability':1,'wall_time_seconds':300,'protected_classes':['基本保障','居民生活']})
 print(json.dumps({'project_id':p['id'],'jobs':m['jobs'],'event_start':m['event_history_start']},ensure_ascii=False))

def status():
 m=json.loads(MANIFEST.read_text(encoding='utf-8'))
 for key,jid in m['jobs'].items():
  j=api('/api/study-jobs/'+jid);print(key,jid,j['status'],j.get('progress'),j.get('error',''))

def apply_plan():
 m=json.loads(MANIFEST.read_text(encoding='utf-8'));p=api('/api/projects/'+m['project_id'])
 jid=m['jobs'].get('event_design_grid_confirmed',m['jobs']['event_design'])
 job=api('/api/study-jobs/'+jid+'?include_result=true');result=job['result']
 if job['status']!='succeeded' or result['status']!='complete':raise ValueError('须先完成真实配置优化，不能应用失败方案')
 selected={a['asset_id']:a for a in result['selected_assets']}
 if 'applied_engineering_revision' not in m:
  current=api('/api/engineering/projects/'+p['id']);inv=copy.deepcopy(m['original_inventory'])
  for group in ('sources','storage'):
   for asset in inv[group]:
    if asset['id'] not in selected:continue
    choice=selected[asset['id']];asset['existing']=True
    if group=='sources':asset['rated_kw']=choice['power_kw']
    else:asset.update(power_kw=choice['power_kw'],energy_kwh=choice['energy_kwh'])
    for key in ('reactive_limit_kvar','apparent_limit_kva'):
     if asset.get(key) is not None:asset[key]*=choice['power_fraction']
    if group=='sources' and asset.get('fuel_kwh') is not None:asset['fuel_kwh']*=choice['fuel_fraction']
    asset['provenance']+='；由示例配置任务'+jid+'显式应用；原台账版本1保留'
  eng=api('/api/engineering/projects/'+p['id'],{'project_revision':p['revision'],'expected_revision':current['revision'],'inventory':inv},'PUT')
  p['state']['exampleAppliedPlan']={'job_id':jid,'engineering_revision':eng['revision'],'method':'36小时高净负荷故障窗口配置；随后全年复核','annual_global_optimal':False}
  p=api('/api/projects/'+p['id'],{'name':p['name'],'region':p['region'],'kind':p['kind'],'state':p['state'],'expected_revision':p['revision']},'PUT')
  m.update(applied_engineering_revision=eng['revision'],applied_project_revision=p['revision'],applied_plan_job=jid);save(m)
  dump(OUT/'显式应用的配置方案.json',{'selected_assets':result['selected_assets'],'project':p,'engineering':eng,'original_revision':1})
 base=api('/api/study-jobs/'+m['jobs']['event_baseline']+'?include_input=true')['input']['parameters']
 base.update(project_revision=p['revision'],engineering_revision=m['applied_engineering_revision'],include_candidates=False,name='阿拉山口36h·显式应用方案复算')
 submit(m,'event_after','device_dispatch',base)
 ref={'template_id':m['templates'][1],'template_version':1,'load_shares':m['load_shares'],'wind_shares':{'W1':1},'pv_shares':{'PV1':1},'initial_state_provenance':'示例应用台账，柴油燃料200MWh，储能未选中；独立36小时初态，不代表年度连续初态'}
 common={k:v for k,v in base.items() if k not in ('line_status','name')}
 submit(m,'disaster','disaster_scan',{'name':'阿拉山口单模板承灾扫描·假设脆弱性','base':common,'intensities':[0,1,2],'durations_hours':[6],'event_start_step':6,'samples':2,'seed':42,'fragilities':[{'kind':'line','target_id':'3','reference_intensity':1,'reference_duration_hours':6,'failure_probability':.3,'repair_hours':12,'provenance':'仅示例脆弱性参数，未地区标定'}],'criterion':'energy_budget','maximum_unsupplied_kwh':1,'judgement':'empirical','required_success_probability':.5,'wall_time_seconds':300},extreme_reference=ref)
 # One real electrically separated branch is analyzed in cold start; the other
 # feeders remain unserved, and the goal/coverage result must retain that fact.
 restore={**common,'steps':12,'step_hours':5/60,'grid_available_kw':[0],'grid_reactive_limit_kvar':0,'enforce_load_targets':False}
 rest_ref={**ref,'start_hour':6}
 submit(m,'restoration','restoration',{'name':'阿拉山口故障后末端孤岛黑启动操作示例','base':restore,'initial_closed_lines':[],'manual_resource_ids':['D103'],'manual_load_ids':['L103'],'manual_switch_ids':[],'manual_crews':1,'beam_width':2,'maximum_operations':3,'maximum_evaluations':8,'wall_time_seconds':180,'control_provenance':'示例只授权末端柴油机与L103人工启动/投入，故障线路3在本1小时内不可合闸；其他馈线未授权','mode':'serial'},extreme_reference=rest_ref)
 if 'stability_exchange' not in m:
  ex=api('/api/integration/requests',{'module':'island_stability','project_id':p['id'],'project_revision':p['revision'],'operating_reference':{'kind':'templates','id':m['templates'][1],'version':1,'hour':6},'parameters':{'scope':'末端孤岛运行点交接；动态算法未交付，不输出稳定结论'}})
  m['stability_exchange']=ex['id'];save(m);dump(OUT/'动态稳定运行点交接_待算法.json',ex)
 print(json.dumps({'applied_assets':result['selected_assets'],'jobs':m['jobs']},ensure_ascii=False))

def annual_check():
 m=json.loads(MANIFEST.read_text(encoding='utf-8'));p=api('/api/projects/'+m['project_id']);eng=api('/api/engineering/projects/'+p['id'])
 if 'annual_engineering_revision' not in m:
  inv=copy.deepcopy(eng['inventory'])
  for asset in inv['loads']:asset['target_hours']=8760
  eng=api('/api/engineering/projects/'+p['id'],{'project_revision':p['revision'],'expected_revision':eng['revision'],'inventory':inv},'PUT')
  m['annual_engineering_revision']=eng['revision'];save(m)
 for ref in m['samples']:
  sample=api('/api/annual-scenarios/samples/'+ref['id']);frame=pd.read_csv(io.StringIO(sample['csv']))
  base={'project_id':p['id'],'project_revision':p['revision'],'engineering_revision':m['annual_engineering_revision'],'start':str(frame.timestamp.iloc[0]),'steps':168,'step_hours':1,'grid_available_kw':[30000],'grid_reactive_limit_kvar':20000,'branch_limit_kva':6000,'time_limit_seconds':60,'grid_energy_yuan_per_kwh':0,'enforce_load_targets':False,'initial_state_provenance':'显式应用36h配置，逐年独立柴油库存200MWh；连续传递燃料/SOC/启停及中断历史'}
  submit(m,'annual_after_'+str(sample['sample_index']+1),'annual_dispatch',{'name':'阿拉山口方案全年逐设备复核·样本'+str(sample['sample_index']+1),'base':base,'total_steps':8760,'commit_steps':168,'coverage_mode':'calendar_year','wall_time_seconds':3600,'grid_available_kw':[30000],'source_curve_kw':{'W1':frame.wind_kw.tolist(),'PV1':frame.pv_kw.tolist()},'load_curve_kw':{id:(frame.load_kw*share).tolist() for id,share in m['load_shares'].items()},'line_status':sample['line_status'],'provenance':'年度联合样本'+sample['id']+'；使用完整8760源荷和线路故障，示例方案全年滚动复核，非全年联合最优'})
 print(m['jobs'])

if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('action',choices=['prepare','status','apply','annual']);args=a.parse_args()
 {'prepare':prepare,'status':status,'apply':apply_plan,'annual':annual_check}[args.action]()
