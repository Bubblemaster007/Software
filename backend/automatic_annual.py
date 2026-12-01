"""Automatic historical-pressure scene generation and version-frozen embedding."""
import copy
import uuid
from collections import defaultdict
from datetime import datetime
import numpy as np
from fastapi import HTTPException,APIRouter
from contextlib import closing
from pydantic import Field
from backend import annual_scenarios as a
from backend.workspace import project_record
router=APIRouter(prefix='/api/annual-scenarios')


class AutomaticAnnualInput(a.Strict):
 project_id:str
 background_id:str
 scenario_ids:list[str]=Field(default_factory=list,max_length=100)
 name:str=Field(min_length=1,max_length=100)
 samples:int=Field(5,ge=1,le=100)
 seed:int=Field(42,ge=0,le=2147483647)


def annual_name(name,stage,evidence):
 """Summarize selected definitions, regardless of which events are sampled."""
 names=list(dict.fromkeys(e['name'] for e in evidence))
 short=lambda value:value if len(value)<=12 else value[:11]+'…'
 summary='、'.join(short(value) for value in names[:2])
 if len(names)>2:summary+=f'等{len(names)}项'
 if not names:summary='纯常规'
 suffix='_'+stage if stage else ''
 base=name.removesuffix(suffix) if suffix else name
 tag='【'+summary+'】'
 # Pydantic GenerateInput caps names at 100; keep the scenario and stage suffix.
 return base[:100-len(tag)-len(suffix)]+tag+suffix,names


def definitions(project):
 from backend.engineering import scenario_templates
 rows={r['id']:copy.deepcopy(r) for r in scenario_templates()}
 for row in project.get('state',{}).get('supplyScenarios',[]):rows[row['id']]=copy.deepcopy(row)
 return rows


def build_inputs(req):
 from data_schema import Chapter2Config
 from source_load_coupling import compute_source_load_features,score_extreme_windows
 from src.chapter3.extreme_generator_adapter import build_extreme_scene
 project=project_record(req.project_id);bg=a.read('backgrounds',req.background_id)
 if bg['project_id']!=req.project_id:raise ValueError('常规场景不属于当前工程')
 from backend.regular_background import VERSION
 if bg.get('algorithm_version')!=VERSION or bg.get('output_role')!='generated_regular':raise ValueError('所选数据不是按当前方法生成的常规场景；请先从历史输入生成近期、中期、远期常规场景。历史输入及旧档案保留。')
 if len(set(req.scenario_ids))!=len(req.scenario_ids):raise ValueError('保供场景不能重复选择')
 rows=definitions(project);chosen=[]
 for id in req.scenario_ids:
  if id in rows:row=copy.deepcopy(rows[id])
  elif id.startswith('saved:'):
   old=a.read('templates',id[6:])
   if old['project_id']!=req.project_id:raise ValueError('场景不属于当前工程')
   row=dict(id=id,name=old['name'],kind=old.get('impact_scope_tag'),region=old.get('region_tag'),return_period_years=old['return_period_years'],hazard_examples=[old['hazard_type']] if old.get('hazard_type') else [],faults=old.get('faults',[]),faults_configured=True)
  else:raise ValueError('保供场景不存在：'+id)
  if id.startswith('saved:') and not row.get('faults_configured'):
   old=a.read('templates',id[6:])
   if old['project_id']!=req.project_id:raise ValueError('场景不属于当前工程')
   row.update(faults=old.get('faults',[]),faults_configured=True)
  chosen.append(row)
 frame,_=a.parse_series(bg['csv'])
 if len(frame)!=8760:raise ValueError('请先保存连续8760小时常规场景')
 templates=[];evidence=[]
 if chosen:
  cfg=Chapter2Config();features=compute_source_load_features(frame,cfg);candidates=score_extreme_windows(features,cfg,window_hours=36)
  # Existing empirical score ranks historical stress, not calibrated return levels.
  candidates=candidates.sort_values(['extreme_window_score','window_start'],ascending=[False,True]).reset_index(drop=True)
  pool=max(1,int(np.ceil(len(candidates)*.05)))
  rng=np.random.default_rng(req.seed)
  groups=defaultdict(list)
  for row in sorted(chosen,key=lambda r:r['id']):
   rank=int(rng.integers(0,pool));candidate=candidates.iloc[[rank]]
   scene,_,meta=build_extreme_scene(features,candidate,{'window_hours':36,'random_seed':req.seed})
   hazards=row.get('hazard_examples') or [];hazard=hazards[0] if len(hazards)==1 else None
   # Only same declared class and disaster variable share nested recurrence bands.
   key='auto:'+a.digest([row.get('kind'),row.get('region'),sorted(hazards)])[:24]
   faults=row.get('faults',[]) if row.get('faults_configured') else []
   body=a.ExtremeInput(project_id=req.project_id,name=row['name'],impact_scope_tag=row.get('kind'),region_tag=row.get('region'),hazard_type=hazard,hazard_key=key,return_period_years=row['return_period_years'],probability_source='场景定义重现期假设；不同场景变量采用模型独立假设，未经地区联合统计标定',event_csv=scene[a.COLUMNS].to_csv(index=False),network=project.get('state',{}).get('network'),faults=faults,fault_mode='deterministic' if faults else 'none',sampling_eligible=True,source={'method':'historical_pressure_top5pct.v1','background_ref':{'id':bg['id'],'version':bg['version']},'candidate_rank':rank+1,'candidate_pool':pool,'candidate_score':float(candidate.iloc[0].extreme_window_score),'historical_start':str(scene.timestamp.iloc[0]),'historical_end':str(scene.timestamp.iloc[-1]),'calibration':'empirical_window_not_disaster_conditioned_or_return_level_calibrated'},description='由已保存常规源荷的压力窗口算法自动生成；场景标签不代表该灾害的实测联合极值。')
   value=a.template_value(body)
   value.update(id=uuid.uuid4().hex,version=1,created=datetime.now().isoformat(timespec='seconds'),object_type='templates',automatic_scenario_id=row['id'],scenario_definition_snapshot=row,automatic_generation=body.source)
   templates.append(value);groups[(key,row['return_period_years'])].append(value)
   evidence.append({'scenario_id':row['id'],'name':row['name'],'template_id':value['id'],'generation':body.source,'fault_source':'scene_definition' if faults else 'no_declared_faults'})
  for variants in groups.values():
   for template in variants:template['conditional_weight']=1/len(variants)
 return project,bg,templates,evidence


@router.post('/generate-automatic')
def generate_automatic(req:AutomaticAnnualInput):
 try:
  project,bg,templates,evidence=build_inputs(req)
  stage=bg.get('stage');label,scenario_names=annual_name(req.name,stage,evidence)
  generate=a.GenerateInput(project_id=req.project_id,name=label,background_id=req.background_id,templates=[{'id':t['id'],'version':1} for t in templates],samples=req.samples,seed=req.seed,hazard_dependence='explicit_independence_assumption')
  bands=a.probability_groups(templates,generate.hazard_dependence)
  # Persist complete output atomically: no half-generated collections on failure.
  samples=list(a.generate_samples(generate,bg,templates))
  scope='常规源荷压力窗口自动生成与概率嵌入；重现期和不同场景独立性为模型假设，未作灾害条件或地区风险标定'
  with closing(a.db()) as connection,connection:
   connection.execute('BEGIN IMMEDIATE')
   if project_record(req.project_id)['revision']!=project['revision']:raise ValueError('工程在生成期间已修改，请重新生成')
   def persist(kind,value):
    value=dict(value);value.setdefault('id',uuid.uuid4().hex);value.update(version=1,created=datetime.now().isoformat(timespec='seconds'),object_type=kind)
    connection.execute('INSERT INTO probability_artifacts VALUES(?,?,?,?,?,0,?)',(value['id'],1,kind,req.project_id,value['created'],a.encode(value)))
    return value
   for t in templates:persist('templates',t)
   refs=[]
   for sample in samples:
    sample['automatic_scenarios']=evidence;sample['scope']=scope
    saved=persist('samples',sample);refs.append({'id':saved['id'],'version':1,'weight':sample['weight'],'event_count':len(sample['events']),'fault_count':len(sample['fault_schedule']),'sample_index':sample['sample_index']})
   return persist('sets',dict(project_id=req.project_id,name=label,scenario_names=scenario_names,stage=stage,planning_year=bg.get('planning_year'),background_ref={'id':bg['id'],'version':bg['version']},template_refs=[{'id':t['id'],'version':1} for t in templates],generation=generate.model_dump(),samples=refs,sample_count=len(refs),probability_model={'bands':[{k:v for k,v in b.items() if k!='templates'} for b in bands],'scope':scope,'model_version':a.VERSION},model_version=a.VERSION,seed=req.seed,sampling_method=generate.sampling_method,scope=scope,automatic_generation={'method':'historical_pressure_top5pct.v1','scenario_ids':req.scenario_ids,'scenarios':evidence,'project_revision':project['revision']}))
 except (ValueError,TypeError,KeyError) as e:raise HTTPException(422,str(e))
