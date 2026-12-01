"""Versioned hazard templates, annual backgrounds and probability sampling.

Probabilities describe annual maximum hazard intensity; deterministic faults remain
conditional stress assumptions, never estimates of a measured joint probability.
"""
from contextlib import closing
from datetime import datetime
import hashlib, io, json, math, sqlite3, uuid
from collections import defaultdict
from typing import Literal
import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from backend.workspace import connection, project_record
from backend.network_data import Network
from backend.disaster_studies import Fragility,step_probability,draws

router=APIRouter(prefix='/api/annual-scenarios',tags=['概率化场景与年度联合输入'])
COLUMNS=['timestamp','load_kw','wind_kw','pv_kw']
VERSION='annual-hazard-maximum.v1'
TABLES={'backgrounds','templates','sets','samples'}

class Strict(BaseModel):
 model_config=ConfigDict(extra='forbid',allow_inf_nan=False,str_strip_whitespace=True)

def db():
 c=connection()
 c.execute('CREATE TABLE IF NOT EXISTS scenario_schema_migrations(version INTEGER PRIMARY KEY, applied TEXT NOT NULL)')
 c.execute('CREATE TABLE IF NOT EXISTS probability_artifacts(id TEXT NOT NULL,version INTEGER NOT NULL,kind TEXT NOT NULL,project_id TEXT NOT NULL,created TEXT NOT NULL,deleted INTEGER NOT NULL DEFAULT 0,payload TEXT NOT NULL,PRIMARY KEY(id,version))')
 c.execute('CREATE INDEX IF NOT EXISTS probability_artifacts_project ON probability_artifacts(project_id,kind)')
 c.execute('INSERT OR IGNORE INTO scenario_schema_migrations VALUES(1,?)',(datetime.now().isoformat(),))
 c.commit();return c

def encode(v):return json.dumps(v,ensure_ascii=False,allow_nan=False,separators=(',',':'))
def digest(v):return hashlib.sha256(encode(v).encode()).hexdigest()
def read(kind,id,version=None):
 if kind not in TABLES:raise HTTPException(404,'未知场景对象类型')
 with closing(db()) as c:
  row=c.execute('SELECT payload,deleted FROM probability_artifacts WHERE kind=? AND id=?'+(' AND version=?' if version else '')+' ORDER BY version DESC LIMIT 1',[kind,id]+([version] if version else [])).fetchone()
 if not row:raise HTTPException(404,'场景对象不存在')
 if row[1] and version is None:raise HTTPException(410,'场景已归档删除，历史版本仍保留')
 return json.loads(row[0])

def save(kind,value,id=None,expected=None):
 value=dict(value);id=id or uuid.uuid4().hex
 with closing(db()) as c,c:
  c.execute('BEGIN IMMEDIATE')
  old=c.execute('SELECT MAX(version) FROM probability_artifacts WHERE id=?',(id,)).fetchone()[0]
  if old is not None and old!=expected:raise HTTPException(409,'场景版本已更新，请重新读取后编辑')
  if old is None and expected is not None:raise HTTPException(409,'待编辑场景不存在')
  value.update(id=id,version=(old or 0)+1,created=datetime.now().isoformat(timespec='seconds'),object_type=kind)
  c.execute('INSERT INTO probability_artifacts VALUES(?,?,?,?,?,0,?)',(id,value['version'],kind,value['project_id'],value['created'],encode(value)))
 return value

def summaries(kind,project_id,offset=0,limit=30):
 project_record(project_id)
 with closing(db()) as c:
  rows=c.execute('SELECT a.payload FROM probability_artifacts a WHERE a.kind=? AND a.project_id=? AND a.deleted=0 AND a.version=(SELECT MAX(b.version) FROM probability_artifacts b WHERE b.id=a.id) ORDER BY a.created DESC,a.id LIMIT ? OFFSET ?',(kind,project_id,limit,offset)).fetchall()
 result=[]
 for raw, in rows:
  v=json.loads(raw);result.append({k:v[k] for k in ('id','version','name','created','object_type','hazard_type','hazard_key','return_period_years','annual_exceedance_probability','fault_mode','fault_probability_status','sampling_eligible','duration_hours','start_time','end_boundary','sample_count','sampling_method','seed','scope','reference_year','typical_scenario_id','typical_scenario_snapshot','impact_scope_tag','region_tag','supply_scenario_id','faults','automatic_scenario_id','automatic_generation','stage','planning_year','method','algorithm_version','input_role','output_role','source_sha256','output_sha256','scenario_names') if k in v}|{'fault_count':len(v.get('faults',[]))})
 return result

def parse_series(csv):
 frame=pd.read_csv(io.StringIO(csv))
 if list(frame)!=COLUMNS:raise ValueError('风光荷CSV须为timestamp,load_kw,wind_kw,pv_kw；请先通过导入标准化')
 frame.timestamp=pd.to_datetime(frame.timestamp,errors='raise')
 if len(frame)<2 or frame.timestamp.isna().any() or frame.timestamp.dt.tz is not None:raise ValueError('时间轴须为有效本地时间')
 delta=frame.timestamp.diff().iloc[1:];minutes=delta.iloc[0].total_seconds()/60
 if minutes not in (15,60) or not delta.eq(pd.Timedelta(minutes=minutes)).all():raise ValueError('采样须连续、升序、无重复，支持15分钟或60分钟')
 for key in COLUMNS[1:]:
  frame[key]=pd.to_numeric(frame[key],errors='raise').astype(float)
  if not np.isfinite(frame[key]).all() or (frame[key]<0).any():raise ValueError('源荷功率必须为有限非负值')
 return frame,int(minutes)

def time_summary(frame):
 return dict(start_time=str(frame.timestamp.iloc[0]),end_boundary=str(frame.timestamp.iloc[-1]+pd.Timedelta(hours=1)),duration_hours=len(frame),time_step_minutes=60)

def risk(frame):
 net=frame.load_kw-frame.wind_kw-frame.pv_kw
 positive=np.maximum(net.to_numpy(),0);run=longest=0
 for value in positive:run=run+1 if value>0 else 0;longest=max(longest,run)
 return dict(positive_netload_energy_kwh=float(positive.sum()),maximum_netload_kw=float(net.max()),maximum_netload_ramp_kw=float(net.diff().abs().max()),positive_netload_duration_hours=int((positive>0).sum()),longest_positive_netload_hours=longest,definition='源荷净负荷压力特征；不是调度缺供或已校准灾害概率')

class BackgroundInput(Strict):
 project_id:str
 name:str=Field(min_length=1,max_length=100)
 csv:str=Field(min_length=10,max_length=12000000)
 source:dict=Field(default_factory=dict)
 resample_hourly:bool=False
 calendar_policy:Literal['exact_8760','drop_feb29_map_reference']='exact_8760'
 reference_year:int|None=Field(None,ge=1901,le=2200)
 method:Literal['historical','existing_model_output']='historical'
 parameters:dict=Field(default_factory=dict)

@router.post('/backgrounds')
def create_background(req:BackgroundInput):
 try:
  project_record(req.project_id);frame,minutes=parse_series(req.csv);conversion=None
  if minutes==15:
   if not req.resample_hourly:raise ValueError('请明确同意将15分钟区间功率聚合为小时平均功率')
   if len(frame)%4:raise ValueError('15分钟数据必须覆盖完整小时区间')
   frame=frame.set_index('timestamp').resample('1h',origin=frame.timestamp.iloc[0]).mean().reset_index();conversion='四个15分钟区间功率等权均值'
  if req.calendar_policy=='drop_feb29_map_reference':
   import calendar
   year=req.reference_year
   if not year or calendar.isleap(year):raise ValueError('闰日映射需明确指定非闰参考年')
   first=frame.timestamp.iloc[0];last=frame.timestamp.iloc[-1]
   if first!=pd.Timestamp(first.year,1,1) or last!=pd.Timestamp(first.year+1,1,1)-pd.Timedelta(hours=1) or not calendar.isleap(first.year):raise ValueError('闰日映射仅接受完整8784小时闰年')
   frame=frame.loc[~((frame.timestamp.dt.month==2)&(frame.timestamp.dt.day==29))].copy()
   frame.timestamp=[t.replace(year=year) for t in frame.timestamp]
   conversion=(conversion+'；' if conversion else '')+'用户明确删除闰日并按月日小时映射到非闰参考年，年度能量改变'
  if len(frame)!=8760:raise ValueError('常规年度场景需要完整8760小时；不重复短序列、不静默截取8784小时')
  first=frame.timestamp.iloc[0];end=frame.timestamp.iloc[-1]+pd.Timedelta(hours=1)
  try:calendar_end=first.replace(year=first.year+1)
  except ValueError:raise ValueError('起点位于闰日，需明确参考年度映射')
  if end!=calendar_end:raise ValueError('8760条并不覆盖完整日历/财政年度；包含闰日的年度需完整8784小时并明确映射，不能直接取前8760行')
  value=req.model_dump(exclude={'csv'});value.update(csv=frame.to_csv(index=False),raw_source_csv=req.csv,source_sha256=hashlib.sha256(req.csv.encode()).hexdigest(),conversion=conversion,algorithm_version='annual-background.v2',**time_summary(frame))
  return save('backgrounds',value)
 except (ValueError,TypeError,KeyError) as e:raise HTTPException(422,str(e))

class Fault(Strict):
 line_id:int
 trigger_hour:int=Field(ge=0,lt=36)
 recovery_hour:int|None=Field(None,gt=0,le=10000)
 state:Literal['failed']='failed'
 source:Literal['manual_condition']='manual_condition'
 @model_validator(mode='after')
 def interval(self):
  if self.recovery_hour is not None and self.recovery_hour<=self.trigger_hour:raise ValueError('恢复时刻必须晚于触发时刻；可超过36小时，留空表示持续故障')
  return self

class ExtremeInput(Strict):
 impact_scope_tag:Literal['县域级','乡镇级','村级']|None=None
 region_tag:Literal['东部','中部','西部']|None=None
 typical_scenario_id:str|None=Field(None,max_length=100)
 supply_scenario_id:str|None=Field(None,max_length=100)
 project_id:str
 name:str=Field(min_length=1,max_length=100)
 hazard_type:Literal['高温','低温','大风','强降水','暴雪','沙尘','台风','洪涝','暴雨','内涝','冰雪','覆冰']|None=None
 hazard_key:str=Field(min_length=1,max_length=100,description='同一地区、变量和统计口径；嵌套阈值必须使用同一键')
 return_period_years:float=Field(gt=1,le=100000)
 intensity_threshold:float|None=None
 intensity_unit:str=''
 probability_source:str=Field(min_length=1,max_length=2000)
 calibration_status:Literal['return_period_assumption','data_calibrated']='return_period_assumption'
 calibration_evidence:str=''
 event_csv:str=Field(min_length=10,max_length=1000000)
 source:dict=Field(default_factory=dict)
 network:dict|None=None
 faults:list[Fault]=Field(default_factory=list,max_length=200)
 conditional_weight:float=Field(1,gt=0,le=1)
 seasonal_months:list[int]=Field(default_factory=list,max_length=12)
 sampling_eligible:bool=False
 fault_mode:Literal['none','deterministic','conditional']='none'
 conditional_line_models:list[Fragility]=Field(default_factory=list,max_length=200)
 conditional_dependence:Literal['explicit_independence','shared_shock_groups']='explicit_independence'
 description:str=''
 source_hazard_mapping:Literal['manual_assumption','calibrated']='manual_assumption'
 mapping_evidence:str=''

class TemplateUpdate(ExtremeInput):
 expected_version:int=Field(ge=1)


def template_value(req):
 project=project_record(req.project_id);frame,minutes=parse_series(req.event_csv)
 if len(frame)!=36 or minutes!=60:raise ValueError('极端模板必须为连续36个小时样本')
 if req.calibration_status=='data_calibrated' and not req.calibration_evidence.strip():raise ValueError('标定状态必须填写真实标定证据')
 if req.source_hazard_mapping=='calibrated' and not req.mapping_evidence.strip():raise ValueError('重现期与源荷生成条件映射需提供标定证据')
 if len(set(req.seasonal_months))!=len(req.seasonal_months) or any(m<1 or m>12 for m in req.seasonal_months):raise ValueError('季节月份必须是1至12且不重复')
 network=Network.model_validate(req.network).model_dump() if req.network else None
 if network!=(Network.model_validate(project['state']['network']).model_dump() if project.get('state',{}).get('network') else None):raise ValueError('模板网架必须与当前已保存工程一致')
 active={l['line'] for l in (network or {}).get('lines',[]) if l.get('status')==1}
 if len({f.line_id for f in req.faults})!=len(req.faults):raise ValueError('同一模板线路不得重复')
 if req.faults and (req.fault_mode!='deterministic' or any(f.line_id not in active for f in req.faults)):raise ValueError('手动故障须选择确定性条件方式及真实投运线路')
 if req.fault_mode=='conditional':
  if req.faults:raise ValueError('条件概率故障与确定性故障不能叠加')
  if req.intensity_threshold is None or req.intensity_threshold<0 or not req.conditional_line_models:raise ValueError('条件线路模型需要真实/假设强度及脆弱性参数，不能仅使用重现期替代强度')
  if any(f.kind!='line' or int(f.target_id) not in active or f.failed_availability!=0 for f in req.conditional_line_models):raise ValueError('条件线路模型须为真实线路且采用二元断开状态')
  if len({f.target_id for f in req.conditional_line_models})!=len(req.conditional_line_models):raise ValueError('同一线路不能重复脆弱性模型')
  if req.conditional_dependence=='explicit_independence' and any(f.common_group for f in req.conditional_line_models):raise ValueError('独立假设不能同时指定共享冲击组')
 elif req.conditional_line_models:raise ValueError('非条件故障方式不能携带概率模型')
 if req.supply_scenario_id:
  from backend.engineering import scenario_templates
  definitions={r['id']:r for r in scenario_templates()}
  definitions.update({r['id']:r for r in project.get('state',{}).get('supplyScenarios',[])})
  definition=definitions.get(req.supply_scenario_id)
  if definition is None:raise ValueError('保供场景不存在，请刷新场景库')
  if definition['return_period_years']!=req.return_period_years:raise ValueError('发生频次已变化，请按场景库重新配置计算条件')
 typical=None
 if req.typical_scenario_id:
  from backend.engineering import scenario_templates
  typical=next((t for t in scenario_templates() if t['id']==req.typical_scenario_id),None)
  if typical is None:raise ValueError('典型场景编号不存在')
  if req.return_period_years!=typical['return_period_years']:raise ValueError('工程模板重现期必须与关联的典型场景一致；更换等级请重新选择典型场景')
 value=req.model_dump(exclude={'expected_version'});value.update(network=network,event_csv=frame.to_csv(index=False),annual_exceedance_probability=1/req.return_period_years,probability_object='同一灾害强度阈值年最大值超越概率，不是具体故障组合发生概率',fault_probability_status='用户脆弱性参数与相关假设下条件抽样；地区联合概率未校准' if req.fault_mode=='conditional' else '人工条件故障，组合概率未校准' if req.faults else '无附加设备故障',joint_probability=None,model_version=VERSION,risk_features=risk(frame),**time_summary(frame))
 if typical:value['typical_scenario_snapshot']=typical
 return value

@router.post('/templates')
def create_template(req:ExtremeInput):
 try:return save('templates',template_value(req))
 except (ValueError,TypeError,KeyError) as e:raise HTTPException(422,str(e))

@router.put('/templates/{id}')
def update_template(id:str,req:TemplateUpdate):
 try:
  old=read('templates',id)
  if old['project_id']!=req.project_id:raise ValueError('模板不属于工程')
  return save('templates',template_value(req),id,req.expected_version)
 except (ValueError,TypeError,KeyError) as e:raise HTTPException(422,str(e))

@router.post('/templates/{id}/copy')
def copy_template(id:str):
 value=read('templates',id);value['name']+=' · 副本';value['copied_from']={'id':id,'version':value['version']}
 return save('templates',value)

@router.delete('/templates/{id}')
def delete_template(id:str,expected_version:int):
 value=read('templates',id)
 if value['version']!=expected_version:raise HTTPException(409,'版本已变化')
 with closing(db()) as c,c:c.execute('UPDATE probability_artifacts SET deleted=1 WHERE id=? AND version=?',(id,expected_version))
 return {'id':id,'deleted':True,'history_preserved':True}

class TemplateRef(Strict):
 id:str
 version:int=Field(ge=1)

class GenerateInput(Strict):
 project_id:str
 name:str=Field(min_length=1,max_length=100)
 background_id:str
 templates:list[TemplateRef]=Field(default_factory=list,max_length=100)
 samples:int=Field(1,ge=1,le=100)
 seed:int=Field(42,ge=0,le=2147483647)
 hazard_dependence:Literal['single_hazard','explicit_independence_assumption']='single_hazard'
 season_assumption:Literal['uniform','template_months']='uniform'
 ramp_hours:int=Field(2,ge=1,le=12)
 sampling_method:Literal['annual_maximum_bernoulli_bands']='annual_maximum_bernoulli_bands'


def probability_groups(templates,dependence='single_hazard'):
 groups=defaultdict(lambda:defaultdict(list))
 for t in templates:
  if not t['sampling_eligible']:raise ValueError(t['name']+'未明确允许参与年度抽样')
  groups[t['hazard_key']][t['return_period_years']].append(t)
 if len(groups)>1 and dependence!='explicit_independence_assumption':raise ValueError('不同灾害变量缺少联合统计，需明确选择多灾害独立假设，或仅使用同一灾害变量')
 bands=[]
 for key,levels in groups.items():
  if len({t['hazard_type'] for ts in levels.values() for t in ts})!=1:raise ValueError('同一灾害键必须对应同一灾害类型')
  periods=sorted(levels)
  for i,T in enumerate(periods):
   variants=levels[T]
   if abs(sum(t['conditional_weight'] for t in variants)-1)>1e-8:raise ValueError('同一强度组的条件实现权重之和须为1，不自动归一化')
   if len({(t['intensity_threshold'],t['intensity_unit']) for t in variants})>1:raise ValueError('同一灾害强度分组必须使用同一强度阈值及单位；故障实现可以不同')
   upper=periods[i+1] if i+1<len(periods) else None
   if upper and all(t['intensity_threshold'] is not None for ts in (variants,levels[upper]) for t in ts):
    low=variants[0]['intensity_threshold'];high=levels[upper][0]['intensity_threshold']
    if (high>=low if variants[0]['hazard_type']=='低温' else high<=low):raise ValueError('强度阈值随重现期的方向不一致')
   bands.append(dict(hazard_key=key,lower_return_period=T,upper_return_period=upper,probability=1/T-(1/upper if upper else 0),templates=variants))
 return bands

@router.post('/probability-check')
def probability_check(req:GenerateInput):
 try:
  values=[read('templates',r.id,r.version) for r in req.templates]
  if any(t['project_id']!=req.project_id for t in values):raise ValueError('模板不属于工程')
  bands=probability_groups(values,req.hazard_dependence)
  return {'bands':[{k:v for k,v in b.items() if k!='templates'} for b in bands],'model_version':VERSION,'assumptions':['平稳年最大灾害强度，每个灾害变量一年最多选择一个互斥强度组','候选实现条件权重为用户假设；人工线路组合真实概率未知',req.hazard_dependence],'scope':'条件于所声明灾害概率、季节分布与故障压力假设的年度模型，不是地区实证风险'}
 except ValueError as e:raise HTTPException(422,str(e))


def generate_samples(req,bg,templates):
 base,_=parse_series(bg['csv']);project=project_record(req.project_id)
 current=Network.model_validate(project['state']['network']).model_dump() if project.get('state',{}).get('network') else None
 for t in templates:
  if t['network']!=current:raise ValueError('工程网架已变化，请编辑并重新校验模板线路')
 bands=probability_groups(templates,req.hazard_dependence);rng=np.random.default_rng(req.seed)
 from topic2_remaining_code.annual_sequence_embedder import embed_extreme_condition
 for sample_index in range(req.samples):
  frame=base.copy();occupied=set();events=[];schedule=[]
  for key in sorted({b['hazard_key'] for b in bands}):
   u=float(rng.random());chosen=None;draw=0.
   for b in [b for b in bands if b['hazard_key']==key]:
    draw+=b['probability']
    if u<draw:chosen=b;break
   if not chosen:continue
   t=chosen['templates'][int(rng.choice(len(chosen['templates']),p=[t['conditional_weight'] for t in chosen['templates']]))]
   margin=req.ramp_hours
   last_recovery=max([f['recovery_hour'] or 36 for f in t['faults']]+[36])
   # Recoveries beyond the annual boundary are retained as carry-out states.
   available=np.arange(margin,8760-36-margin+1)
   if req.season_assumption=='template_months':
    if not t['seasonal_months']:raise ValueError('按季节抽样要求模板填写真实或假设月份')
    available=np.array([v for v in available if int(base.timestamp.iloc[v].month) in t['seasonal_months']])
   candidates=[int(v) for v in available if not occupied.intersection(range(int(v)-margin,int(v)+36+margin))]
   if not candidates:raise ValueError('没有不冲突的事件位置，整次生成失败；没有静默丢弃已抽中的事件')
   start=int(rng.choice(candidates));end=start+36;occupied.update(range(start-margin,end+margin))
   event,_=parse_series(t['event_csv']);before=risk(event)
   frame=embed_extreme_condition(frame,event,str(base.timestamp.iloc[start]),smooth=True,ramp_hours=margin)[COLUMNS]
   core=frame.iloc[start:end].reset_index(drop=True)
   if not np.allclose(core[COLUMNS[1:]],event[COLUMNS[1:]],rtol=0,atol=1e-8):raise ValueError('平滑修改了极端核心片段，拒绝生成')
   faults=[]
   source_faults=list(t['faults']);conditional_evidence=[]
   for raw in t.get('conditional_line_models',[]):
    f=Fragility.model_validate(raw);p=step_probability(f,t['intensity_threshold'],1)
    shock=('shared:'+f.common_group if f.common_group else 'line:'+f.target_id)+':'+key
    uniform=draws(req.seed,sample_index,shock,36);recovery=-1
    for h in range(36):
     if h>=recovery and uniform[h]<p:
      recovery=h+max(1,math.ceil(f.repair_hours));source_faults.append({'line_id':int(f.target_id),'trigger_hour':h,'recovery_hour':recovery,'state':'failed','source':'conditional_fragility'})
    conditional_evidence.append({'line_id':int(f.target_id),'probability_per_hour':p,'common_group':f.common_group,'parameters':raw,'probability_object':'给定强度条件下每小时首次/修复后再故障转移；非完整组合概率'})
   for f in source_faults:
    actual=dict(line_id=f['line_id'],start_hour=start+f['trigger_hour'],end_hour=None if f['recovery_hour'] is None else start+f['recovery_hour'],template_id=t['id'],template_version=t['version'])
    schedule.append(actual);faults.append(actual)
   events.append(dict(id=uuid.uuid5(uuid.NAMESPACE_URL,f'{req.seed}:{sample_index}:{key}:{t["id"]}:{t["version"]}').hex,template_id=t['id'],template_version=t['version'],name=t['name'],hazard_type=t['hazard_type'],hazard_key=key,start_hour=start,end_hour=end,probability_band={k:v for k,v in chosen.items() if k!='templates'},joint_probability=None,faults=faults,conditional_fault_evidence=conditional_evidence,risk_before=before,risk_after=risk(core),smoothing='原年度嵌入器固定线性边界平滑；核心36小时保持原值，含外部缓冲区',boundary_jump_kw={k:{'left':float(frame[k].iloc[start]-frame[k].iloc[start-1]),'right':float(frame[k].iloc[end]-frame[k].iloc[end-1])} for k in COLUMNS[1:]}))
  line_status={str(l['line']):[int(l['status'])]*8760 for l in (current or {}).get('lines',[])}
  for f in schedule:
   for h in range(f['start_hour'],min(8760,f['end_hour'] or 8760)):line_status[str(f['line_id'])][h]=0
  yield dict(project_id=req.project_id,name=f'{req.name} · 样本{sample_index+1}',csv=frame.to_csv(index=False),events=events,fault_schedule=schedule,line_status=line_status,network=current,resource_snapshot=project.get('state',{}).get('parameters',{}),resource_availability_scope='仅冻结工程中明确声明的静态资源参数；未生成其他设备故障状态，不将其标为已校准正常',background_ref={'id':bg['id'],'version':bg['version']},template_refs=[{'id':t['id'],'version':t['version']} for t in templates],seed=req.seed,sample_index=sample_index,weight=1/req.samples,sampling_method=req.sampling_method,scope='用户灾害模型及条件故障实现下的年度蒙特卡洛样本；人工线路组合联合概率未校准',boundary_policy='源荷与缓冲区不跨年；故障恢复跨年时保留carry_out，不循环写回年初',carry_out=[f for f in schedule if f['end_hour'] is None or f['end_hour']>8760],**time_summary(frame))

@router.post('/generate')
def generate(req:GenerateInput):
 try:
  project_record(req.project_id);bg=read('backgrounds',req.background_id)
  if bg['project_id']!=req.project_id:raise ValueError('背景不属于工程')
  if len({t.id for t in req.templates})!=len(req.templates):raise ValueError('模板不能重复选择')
  ts=[read('templates',r.id,r.version) for r in req.templates]
  if any(t['project_id']!=req.project_id for t in ts):raise ValueError('模板不属于工程')
  probability_check(req)
  # Freeze all versions before sampling; each sample is a separate database object.
  samples=[]
  for v in generate_samples(req,bg,ts):
   result=save('samples',v);samples.append({'id':result['id'],'version':result['version'],'weight':v['weight'],'event_count':len(v['events']),'fault_count':len(v['fault_schedule']),'sample_index':v['sample_index']})
  evidence=probability_check(req)
  value=dict(project_id=req.project_id,name=req.name,background_ref={'id':bg['id'],'version':bg['version']},template_refs=[{'id':t['id'],'version':t['version']} for t in ts],generation=req.model_dump(),samples=samples,sample_count=len(samples),probability_model=evidence,model_version=VERSION,seed=req.seed,sampling_method=req.sampling_method,scope=evidence['scope'])
  return save('sets',value)
 except (ValueError,TypeError,KeyError) as e:raise HTTPException(422,str(e))

@router.get('/{kind}')
def listing(kind:Literal['backgrounds','templates','sets','samples'],project_id:str,offset:int=Query(0,ge=0),limit:int=Query(30,ge=1,le=100)):
 return summaries(kind,project_id,offset,limit)

@router.get('/{kind}/{id}')
def detail(kind:Literal['backgrounds','templates','sets','samples'],id:str,version:int|None=None):return read(kind,id,version)

@router.get('/samples/{id}/csv')
def export_sample(id:str):
 sample=read('samples',id)
 return Response(sample['csv'].encode('utf-8-sig'),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename=annual-{id}.csv'})

@router.get('/samples/{id}/states')
def sample_states(id:str,start:int=Query(0,ge=0,le=8759),hours:int=Query(168,ge=1,le=8760)):
 sample=read('samples',id);end=min(start+hours,8760)
 return {'start_hour':start,'end_hour':end,'line_status':{k:v[start:end] for k,v in sample['line_status'].items()},'state_scope':'当前冻结网架二元投运/故障状态；不代表未建模其他设备正常','fault_schedule':sample['fault_schedule']}

@router.get('/sets/{id}/statistics')
def set_statistics(id:str):
 from backend.disaster_studies import wilson
 collection=read('sets',id);n=len(collection['samples']);counts=defaultdict(int)
 for ref in collection['samples']:
  sample=read('samples',ref['id'],ref['version'])
  for e in sample['events']:
   b=e['probability_band'];counts[(b['hazard_key'],b['lower_return_period'])]+=1
 rows=[]
 for b in collection['probability_model']['bands']:
  count=counts[(b['hazard_key'],b['lower_return_period'])]
  rows.append({**b,'observed_count':count,'sample_frequency':count/n,'wilson95':wilson(count,n,.95),'sampling_deviation':count/n-b['probability']})
 return {'samples':n,'bands':rows,'scope':'有限独立年度样本频率与Wilson95区间；区间覆盖不能证明灾害模型已地区校准；稀有事件需要更大样本'}


@router.post('/templates/{id}/validate')
def validate_template(id:str):
 try:
  value=read('templates',id)
  checked=template_value(ExtremeInput.model_validate({k:value[k] for k in ExtremeInput.model_fields if k in value}))
  return {'id':id,'version':value['version'],'valid':True,'annual_exceedance_probability':checked['annual_exceedance_probability'],'joint_probability':None,'scope':'时序、真实线路和声明参数格式校验；不等于概率地区标定'}
 except (ValueError,TypeError,KeyError) as e:raise HTTPException(422,str(e))

@router.delete('/backgrounds/{id}')
def delete_background(id:str,expected_version:int):
 value=read('backgrounds',id)
 if value['version']!=expected_version:raise HTTPException(409,'常规场景版本已变化')
 with closing(db()) as c,c:
  used=c.execute("SELECT 1 FROM probability_artifacts WHERE kind='sets' AND json_extract(payload,'$.background_ref.id')=? LIMIT 1",(id,)).fetchone()
  if used:raise HTTPException(409,'常规场景已被年度集合引用，不能删除；请保留历史可追溯性')
  c.execute('UPDATE probability_artifacts SET deleted=1 WHERE id=? AND version=?',(id,expected_version))
 return {'deleted':True,'history_preserved':True}
