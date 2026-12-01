"""Definition-only selection: generate a scene and freeze automatic engineering inputs."""
import copy
from types import SimpleNamespace
from fastapi import APIRouter, HTTPException
from pydantic import Field
from backend import annual_scenarios as a
from backend.automatic_annual import AutomaticAnnualInput, build_inputs
from backend.engineering import Inventory, inventory_snapshot, validate_nodes, canonical_sha
from backend.network_data import Network
from backend.workspace import project_record
from backend.scenario_specialties import mapped_inventory
from backend.disaster_studies import DisasterInput, validate_targets

router=APIRouter(prefix='/api/disaster-scenes')

class SceneInput(a.Strict):
 project_id:str
 scenario_id:str=Field(min_length=1)

def freeze_scene(req):
 from backend.regular_background import VERSION
 from backend.app import RUNTIME_ID, Parameters, NetworkParameters
 project=project_record(req.project_id)
 if not project.get('state',{}).get('network'):
  raise ValueError('请先在数据准备中导入并保存电网模型')
 backgrounds=[]
 for offset in range(0,100000,100):
  page=a.summaries('backgrounds',req.project_id,offset,100)
  backgrounds.extend(b for b in page if b.get('algorithm_version')==VERSION)
  if len(page)<100:break
 if not backgrounds:raise ValueError('请先用历史风光荷生成常规场景，再返回选择保供场景')
 # Use the latest near-term background; do not silently switch to another stage.
 candidates=[b for b in backgrounds if b.get('stage')=='近期']
 if not candidates:raise ValueError('请先生成近期常规场景')
 background=candidates[0]
 _,_,templates,evidence=build_inputs(AutomaticAnnualInput(project_id=req.project_id,background_id=background['id'],scenario_ids=[req.scenario_id],name='承灾极限场景',samples=1,seed=42))
 template=templates[0];definition=template['scenario_definition_snapshot']
 engineering=inventory_snapshot(req.project_id)
 inventory=Inventory.model_validate(engineering['inventory']);validate_nodes(inventory,project)
 if not any(v.existing and v.peak_kw>0 for v in inventory.loads):
  raise ValueError('请先在数据准备中保存实际负荷台账及保供目标')
 network=Network.model_validate(project['state']['network'])
 def shares(assets,field):
  weights={v.id:getattr(v,field) for v in assets if v.existing and getattr(v,field)>0}
  total=sum(weights.values())
  return {key:value/total for key,value in weights.items()} if total else {}
 mapping=SimpleNamespace(start_hour=0,load_shares=shares(inventory.loads,'peak_kw'),wind_shares=shares([v for v in inventory.sources if v.kind=='风电'],'rated_kw'),pv_shares=shares([v for v in inventory.sources if v.kind=='光伏'],'rated_kw'))
 try:mapped=mapped_inventory(mapping,template,engineering['inventory'],36,1)
 except ValueError as e:raise ValueError('请在数据准备中核对负荷/风光设备容量：'+str(e)) from e
 # Adopt scenario targets in the frozen analysis copy only, never overwrite inventory.
 target_map={t['load_class']:t for t in definition.get('targets',[])}
 for load in mapped['loads']:
  target=target_map.get(load['load_class'],{})
  for key in ('minimum_supply_ratio','target_hours','interruption_allowed','maximum_curtailment_ratio','priority'):
   if key in target:load[key]=target[key]
  if not load['interruption_allowed']:load['maximum_interruption_hours']=0
 state=project['state'];resource=Parameters.model_validate(state.get('parameters',{}));placement=NetworkParameters.model_validate(state.get('networkParameters',{}))
 import pandas as pd,io
 frame=pd.read_csv(io.StringIO(template['event_csv']))
 base=dict(project_id=req.project_id,project_revision=project['revision'],engineering_revision=engineering['revision'],name=('承灾极限 · '+definition['name'])[:100],steps=36,step_hours=1,start=str(frame.timestamp.iloc[0]),grid_available_kw=[resource.grid_channel_kw],branch_limit_kva=state.get('branchLimit',5000),voltage_min_pu=placement.voltage_min_pu,voltage_max_pu=placement.voltage_max_pu,require_complete_target_horizon=False,initial_state_provenance='读取已保存台账SOC、燃料与设备状态；自动生成独立36小时事件，无中断前史',time_limit_seconds=30,line_status={str(f['line_id']):[int(not(f['trigger_hour']<=h<(f['recovery_hour'] if f['recovery_hour'] is not None else float('inf')))) for h in range(36)] for f in template['faults']})
 params=DisasterInput(base=base,name=base['name'],intensities=[1,1.1,1.25,1.5,2],durations_hours=[36],samples=1,seed=42,fragilities=[],source_load_stress=True,judgement='empirical',criterion='load_targets',wall_time_seconds=600)
 actual=Inventory.model_validate(mapped);validate_targets(params,actual,network)
 frozen={**engineering,'inventory':actual.model_dump(mode='json'),'sha256':canonical_sha(actual.model_dump(mode='json'))}
 return dict(module='disaster_scan',parameters=params.model_dump(mode='json'),project=project,engineering=frozen,network=network.model_dump(mode='json'),runtime=RUNTIME_ID,specialty_scenario={'template':template,'definition':copy.deepcopy(definition),'generation':evidence,'background_ref':{'id':background['id'],'version':background['version']},'allocation':{'load_shares':mapping.load_shares,'wind_shares':mapping.wind_shares,'pv_shares':mapping.pv_shares},'allocation_rule':'按已保存参与设备峰值/额定功率占比自动分配，仅用于本次冻结副本','scope':'生成单个36小时场景并扫描负荷压力；未引入未经校准的灾害脆弱性概率'})

@router.post('/submit')
def submit(req:SceneInput):
 from backend.study_jobs import enqueue
 try:
  frozen=freeze_scene(req)
  if project_record(req.project_id)['revision']!=frozen['project']['revision']:raise ValueError('工程在生成期间变化，请重试')
  return enqueue(frozen)
 except (ValueError,KeyError,TypeError) as e:raise HTTPException(422,str(e))
