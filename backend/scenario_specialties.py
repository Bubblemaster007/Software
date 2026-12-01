"""Explicit source/load allocations for single-template specialty studies."""
import copy,io,math
import numpy as np
import pandas as pd
from pydantic import Field
from backend.annual_scenarios import Strict,read
from backend.engineering import Inventory,canonical_sha

class SpecialtyReference(Strict):
 template_id:str
 template_version:int=Field(ge=1)
 start_hour:int=Field(0,ge=0,lt=36)
 load_shares:dict[str,float]
 wind_shares:dict[str,float]=Field(default_factory=dict)
 pv_shares:dict[str,float]=Field(default_factory=dict)
 initial_state_provenance:str=Field(min_length=1,max_length=2000)


def mapped_inventory(reference,template,inventory,steps,dt,operating_point=False,frame_override=None,include_candidates=False):
 frame=frame_override if frame_override is not None else pd.read_csv(io.StringIO(template['event_csv']))
 indices=[reference.start_hour if operating_point else reference.start_hour+int(math.floor(h*dt+1e-8)) for h in range(steps)]
 if max(indices)>=len(frame):raise ValueError('模板仅提供36小时源荷；时序专项不能重复末行延长；黑启动可明确采用所选运行点恒功率假设')
 inv=copy.deepcopy(inventory)
 groups=[('loads',None,'load_kw','peak_kw',reference.load_shares),('sources','风电','wind_kw','rated_kw',reference.wind_shares),('sources','光伏','pv_kw','rated_kw',reference.pv_shares)]
 for group,kind,column,bound,shares in groups:
  participating=[v for v in inv[group] if (v.get('existing',True) or include_candidates and group=='sources') and (kind is None or v['kind']==kind)]
  ids={v['id'] for v in participating}
  if set(shares)-ids or any(not np.isfinite(v) or v<0 or v>1 for v in shares.values()):raise ValueError(column+'分配引用无效设备或比例')
  if frame[column].max()>0 and abs(sum(shares.values())-1)>1e-8:raise ValueError(column+'真实设备分配比例之和须为1，不自动按容量推测')
  for asset in participating:
   curve=[float(frame[column].iloc[i])*shares.get(asset['id'],0) for i in indices]
   if max(curve)>asset[bound]+1e-7:raise ValueError(asset['id']+'映射功率超过台账上限，请核对分配和设备容量')
   asset['curve_kw']=curve
 return Inventory.model_validate(inv).model_dump()


def adapt(reference,submission,project,engineering,network):
 t=read('templates',reference.template_id,reference.template_version)
 if t['project_id']!=project['id']:raise ValueError('专项模板不属于工程')
 if t['fault_mode']=='conditional':raise ValueError('条件概率模板尚未确定具体故障实现，专项计算请复制为确定性故障模板，不能忽略其故障模型')
 if t['network']!=network.model_dump():raise ValueError('模板网架已失效，请重新校验模板')
 params=copy.deepcopy(submission.parameters);base=params['base'];steps=base.get('steps',24);dt=base.get('step_hours',1)
 inv=mapped_inventory(reference,t,engineering['inventory'],steps,dt,submission.module=='restoration')
 start=pd.Timestamp(pd.read_csv(io.StringIO(t['event_csv'])).timestamp.iloc[0])+pd.Timedelta(hours=reference.start_hour)
 base['start']=start.isoformat();base['initial_state_provenance']=reference.initial_state_provenance
 if submission.module=='disaster_scan':
  if base.get('line_status'):raise ValueError('模板线路故障与额外线路状态不可重复配置')
  base['line_status']={}
  for f in t['faults']:
   base['line_status'][str(f['line_id'])]=[int(not(f['trigger_hour']<=reference.start_hour+h*dt<(f['recovery_hour'] if f['recovery_hour'] is not None else math.inf))) for h in range(steps)]
 elif submission.module=='restoration':
  ready={int(k):v for k,v in params.get('line_ready_step',{}).items()};closed=set(params.get('initial_closed_lines',[]))
  for f in t['faults']:
   if reference.start_hour<f['trigger_hour']<reference.start_hour+steps*dt:raise ValueError('当前黑启动操作模型不支持恢复过程中再次触发新故障，请选择故障已发生的运行点或缩短时域')
   if f['trigger_hour']<=reference.start_hour and (f['recovery_hour'] is None or f['recovery_hour']>reference.start_hour):
    ready[f['line_id']]=max(ready.get(f['line_id'],0),steps if f['recovery_hour'] is None else min(steps,math.ceil((f['recovery_hour']-reference.start_hour)/dt)))
    closed.discard(f['line_id'])
  params['line_ready_step']=ready;params['initial_closed_lines']=list(closed)
 else:raise ValueError('专项模板引用仅支持承灾及黑启动；动态稳定仍待实际算法适配')
 frozen={**engineering,'inventory':inv,'sha256':canonical_sha(inv),'scenario_mapping':'独立模板源荷按用户明确分配；原始台账未改写'}
 evidence={'template':t,'reference':reference.model_dump(),'operating_point_constant':submission.module=='restoration','initial_state_source':'台账储能SOC/资源参数或显式初态；不是全满储能假设'}
 return params,frozen,evidence

class AnnualDesignReference(Strict):
 set_id:str
 load_shares:dict[str,float]
 wind_shares:dict[str,float]=Field(default_factory=dict)
 pv_shares:dict[str,float]=Field(default_factory=dict)
 initial_state_provenance:str=Field(min_length=1,max_length=2000)

def adapt_annual_design(ref,submission,project,engineering,network):
 from types import SimpleNamespace
 collection=read('sets',ref.set_id)
 if collection['project_id']!=project['id']:raise ValueError('年度集合不属于工程')
 if len(collection['samples'])>30:raise ValueError('联合配置当前最多30个完整年度样本；不自动抽取少量年度冒充完整集合')
 p=copy.deepcopy(submission.parameters);p['non_economic']=True
 p['base'].update(annual_design=True,steps=8760,step_hours=1,initial_state_provenance=ref.initial_state_provenance)
 cases=[];frozen=[]
 for r in collection['samples']:
  sample=read('samples',r['id'],r['version'])
  if sample['network']!=network.model_dump():raise ValueError('年度集合网架与当前工程不一致')
  frame=pd.read_csv(io.StringIO(sample['csv']))
  shares=SimpleNamespace(start_hour=0,**ref.model_dump(exclude={'set_id','initial_state_provenance'}))
  inv=mapped_inventory(shares,{},engineering['inventory'],8760,1,frame_override=frame,include_candidates=True)
  cases.append(dict(id=sample['id'],name=sample['name'],weight=r['weight'],grid_available_kw=p['base'].get('grid_available_kw',[0]),source_curve_kw={a['id']:a['curve_kw'] for a in inv['sources'] if a['kind'] in ('风电','光伏')},load_curve_kw={a['id']:a['curve_kw'] for a in inv['loads']},line_status=sample['line_status'],provenance=sample['scope']))
  frozen.append({'id':sample['id'],'version':sample['version'],'source_sha256':canonical_sha(sample)})
 p['base']['start']=str(frame.timestamp.iloc[0]);p['scenarios']=cases
 p['validation_scenarios']=[]
 for candidate in p['candidates']:
  for key in ('capex_yuan','annual_maintenance_yuan','power_capex_yuan','energy_capex_yuan','power_maintenance_yuan','energy_maintenance_yuan','fixed_capex_yuan','fixed_annual_maintenance_yuan'):candidate[key]=0
 p.update(total_investment_budget_yuan=None,discount_rate=0,salvage_policy='none',existing_annual_maintenance_yuan={},shortage_yuan_per_kwh={})
 for stage in p['stages']:stage.update(budget_yuan=None,annual_occurrences=1)
 return p,{'annual_set':collection,'sample_refs':frozen,'allocation':ref.model_dump(),'scope':'完整8760小时年度样本共享建设容量/节点/年份，按归一化必要资源规模优化，不是经济最优；未声明独立样本外验证'}
