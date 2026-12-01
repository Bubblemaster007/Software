"""Annual balance jobs over frozen samples; sequential storage state per year."""
from contextlib import closing
from datetime import datetime
import io,json,time,uuid
import numpy as np
import pandas as pd
from pydantic import Field
from backend.annual_scenarios import Strict,read
from backend.study_control import StudyCancelled

class AnnualBalanceInput(Strict):
 project_id:str
 project_revision:int=Field(ge=1)
 name:str='年度联合场景平衡'
 set_id:str
 sample_id:str|None=None
 model:str='aggregate'
 parameters:dict
 network_parameters:dict=Field(default_factory=dict)
 branch_limit_kw:float=Field(5000,gt=0,le=100000)
 wall_time_seconds:float=Field(600,ge=1,le=7200)

def freeze_inputs(req,project):
 from backend.app import Parameters,NetworkParameters
 Parameters.model_validate(req.parameters);NetworkParameters.model_validate(req.network_parameters)
 if req.model not in ('aggregate','case33'):raise ValueError('年度平衡只支持汇总或节点网络模型')
 collection=read('sets',req.set_id)
 if collection['project_id']!=req.project_id:raise ValueError('年度集合不属于工程')
 refs=[r for r in collection['samples'] if req.sample_id is None or r['id']==req.sample_id]
 if not refs:raise ValueError('指定年度样本不在集合中')
 samples=[read('samples',r['id'],r['version']) for r in refs]
 from backend.network_data import Network
 network=Network.model_validate(project['state']['network']).model_dump() if project.get('state',{}).get('network') else None
 if any(s['network']!=network for s in samples):raise ValueError('网架与年度场景冻结版本不一致，请重新生成年度集合')
 if any(s['fault_schedule'] for s in samples) and req.model=='aggregate':raise ValueError('年度样本包含线路故障，必须使用节点网络模型，汇总模型不能忽略故障')
 if req.model=='case33' and not network:raise ValueError('节点模型需要已保存网架')
 return dict(collection=collection,samples=samples)

def compute_sample(req,sample,progress=None,cancelled=None,deadline=None):
 from backend.app import Parameters,NetworkParameters
 from src.chapter4.power_energy_balance import analyze_power_energy_balance
 params=Parameters.model_validate(req.parameters).model_dump();placement=NetworkParameters.model_validate(req.network_parameters).model_dump()
 frame=pd.read_csv(io.StringIO(sample['csv']));n=len(frame)
 if n!=8760:raise ValueError('年度计算需要8760小时')
 if cancelled and cancelled():raise StudyCancelled('年度样本开始前取消')
 flags=np.zeros(n,dtype=int)
 for e in sample['events']:flags[e['start_hour']:e['end_hour']]=1
 network=sample['network'];details=[]
 if req.model=='case33':
  from src.chapter4.case33_network_balance import Case33NetworkBalance,NetworkBalanceConfig,summarize_network_balance
  if not {placement['wind_node'],placement['pv_node']} <= {r['node'] for r in network['nodes']}:raise ValueError('风光接入节点不在冻结网络')
  cfg=NetworkBalanceConfig.from_project({'chapter4':params,'case33_network':{'branch_limit_kw':req.branch_limit_kw,'base_voltage_kv':network['base_voltage_kv'],**placement}})
  model=Case33NetworkBalance(pd.DataFrame(network['nodes']),pd.DataFrame(network['lines']),cfg)
  energy=cfg.storage_energy_kwh*cfg.soc_initial_ratio;rows=[]
  for h,item in enumerate(frame.itertuples()):
   if cancelled and cancelled():raise StudyCancelled('年度网络计算已取消')
   if deadline and time.monotonic()>deadline:raise ValueError('年度计算达到总时限；已完成样本仍保留归档')
   failed={int(k) for k,v in sample['line_status'].items() if not v[h]}
   # The radial model already removes permanently open lines in construction.
   failed &= {int(l['line']) for l in network['lines'] if l['status']==1}
   row,energy,state,ac=model.dispatch_hour_ac_balanced(item.timestamp,item.load_kw,item.wind_kw,item.pv_kw,failed,energy)
   row.update(ac_max_voltage_pu=ac['ac_max_voltage_pu'],ac_voltage_within_bounds=ac['ac_voltage_within_bounds']);rows.append(row)
   details.append({'timestamp':item.timestamp,'lines':[{'line':int(l),'failed':int(l) in failed,'flow_kw':float(state['branch_flow_kw'][i])} for i,l in enumerate(model.line_ids)]})
   if progress and h%24==0:progress({'hour':h,'hours':8760})
  hourly=pd.DataFrame(rows);metrics=summarize_network_balance(hourly)
 else:
  if sample['fault_schedule']:raise ValueError('汇总模型不能处理线路故障')
  def checkpoint(hour,hours):
   if cancelled and cancelled():raise StudyCancelled('年度汇总计算已取消')
   if deadline and time.monotonic()>deadline:raise ValueError('年度计算达到总时限；已完成样本仍保留归档')
   if progress:progress({'hour':hour,'hours':hours})
  metrics,hourly=analyze_power_energy_balance(frame,params,checkpoint=checkpoint)
 hourly['is_extreme_condition']=flags
 hourly['external_grid_available_kw']=params['grid_channel_kw']
 disconnected=hourly.reachable_load_kw.to_numpy()<hourly.load_kw.to_numpy()-1e-6
 hourly['island_support_required']=((params['grid_channel_kw']<=1e-6)|disconnected)&(hourly.load_kw.to_numpy()>1e-6)
 metrics.update(extreme_event_hours=int(flags.sum()),island_required_hours=float(hourly.island_support_required.sum()))
 stages=[]
 begin=0
 for h in range(1,n+1):
  if h==n or flags[h]!=flags[begin]:
   stages.append({'start_hour':begin,'end_hour':h,'kind':'extreme' if flags[begin] else 'normal','energy_deficit_kwh':float(hourly.power_deficit_kw.iloc[begin:h].sum()),'curtailment_kwh':float(hourly.curtailment_kw.iloc[begin:h].sum())});begin=h
 result={'id':uuid.uuid4().hex,'project_id':req.project_id,'project_revision':req.project_revision,'created':datetime.now().isoformat(timespec='seconds'),'parameters':params,'network_parameters':placement,'metrics':metrics,'rows':json.loads(hourly.to_json(orient='records',date_format='iso')),'input_csv':sample['csv'],'model':req.model,'network':network,'branch_limit_kw':req.branch_limit_kw,'annual_sample_id':sample['id'],'annual_sample_snapshot':sample,'set_id':req.set_id,'operating_condition':'extreme' if sample['events'] else 'normal','algorithm':'annual-joint.'+req.model+'.v1','scope':sample['scope'],'metric_definitions':{'probabilities':'本档案为单年度轨迹时段占比；不等于多年度灾害发生概率'},'stage_metrics':stages,'strategies':[]}
 if details:result['network_details']=details
 return result

def run_collection(req,frozen,project,progress=None,cancelled=None,sink=None):
 from backend.app import db
 start=time.monotonic();deadline=start+req.wall_time_seconds;items=[]
 for index,sample in enumerate(frozen['samples']):
  if cancelled and cancelled():raise StudyCancelled('年度样本集合已取消，已归档样本保留')
  if time.monotonic()>deadline:raise ValueError('年度集合达到总时限，已归档样本保留')
  def update(v):
   if progress:progress({'phase':'annual_sample','sample':index+1,'samples':len(frozen['samples']),'fraction':(index+v.get('hour',0)/8760)/len(frozen['samples']),**v})
  result=compute_sample(req,sample,update,cancelled,deadline);result['project_snapshot']=project
  result['name']=frozen['collection']['name']
  result['applied_strategy_ids']=[]
  if cancelled and cancelled():raise StudyCancelled('年度样本归档前已取消')
  if time.monotonic()>deadline:raise ValueError('年度集合达到总时限，已归档样本保留')
  result['runtime_seconds']=time.monotonic()-start
  item={'sample_id':sample['id'],'run_id':result['id'],'name':result['name'],'weight':1/len(frozen['samples']),'metrics':result['metrics'],'has_events':bool(sample['events'])}
  if sink:
   sink('annual-sample-'+str(index+1),item,result)
  else:
   with closing(db()) as c,c:c.execute('INSERT INTO runs VALUES(?,?,?)',(result['id'],result['created'],json.dumps(result,ensure_ascii=False,allow_nan=False)))
  items.append(item)
  update({'hour':8760})
 w=1/len(items)
 def metric(k):return sum(r['metrics'][k]*w for r in items)
 summary=dict(loss_of_load_probability=metric('loss_of_load_probability'),curtailment_probability=metric('curtailment_probability'),expected_energy_deficit_kwh=metric('expected_energy_deficit_kwh'),expected_curtailment_energy_kwh=metric('expected_curtailment_energy_kwh'),max_power_deficit_kw=max(r['metrics']['max_power_deficit_kw'] for r in items),max_curtailment_kw=max(r['metrics']['max_curtailment_kw'] for r in items))
 summary['annual_any_shortage_probability']=sum(r['metrics']['expected_energy_deficit_kwh']>1e-6 for r in items)*w
 return {'status':'complete','method':'annual-joint.balance.v1','samples':items,'summary':summary,'sample_count':len(items),'runtime_seconds':time.monotonic()-start,'probability_model':frozen['collection']['probability_model'],'scope':'等权独立年度蒙特卡洛统计，条件于所声明概率及人工故障实现；不足/弃电概率为先按小时再按年度样本平均，极大值为已计算样本观测极大值；一个年度不能验证稀有事件概率；非地区实证无条件风险'}
