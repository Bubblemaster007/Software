"""Recommend strategies and re-evaluate the same frozen annual inputs."""
import copy
import json
from contextlib import closing
from fastapi import APIRouter,HTTPException
from pydantic import Field
from backend.annual_scenarios import Strict
router=APIRouter(prefix='/api/annual-strategies')

class AnnualStrategyInput(Strict):
 project_id:str
 source_job_id:str
 name:str='年度保供策略生成与复算'
 additional_emergency_kw:float|None=Field(None,ge=0,le=100000)
 wall_time_seconds:float=Field(600,ge=1,le=7200)

def completed_balances(project_id):
 from backend.study_jobs import connection
 from backend.workspace import project_record
 project_record(project_id)
 with closing(connection()) as c:
  rows=c.execute("SELECT id,meta,json_extract(input,'$.parameters.set_id'),json_extract(input,'$.annual_inputs.collection.name') FROM study_jobs WHERE project_id=? AND status='succeeded' AND json_extract(meta,'$.module')='annual_balance' AND json_extract(input,'$.parameters.sample_id') IS NULL AND json_extract(result,'$.status')='complete' ORDER BY created DESC",(project_id,)).fetchall()
 return [{'id':id,'name':json.loads(meta)['name'],'set_id':set_id,'scenario_name':name} for id,meta,set_id,name in rows]

@router.get('/completed')
def completed(project_id:str):return completed_balances(project_id)

def freeze_strategy(req):
 from backend.study_jobs import get
 from backend.app import Parameters,RUNTIME_ID
 from topic2_remaining_code.strategy_trigger import trigger_strategies
 source=get(req.source_job_id,True,True)
 if source['project_id']!=req.project_id:raise ValueError('基准平衡不属于当前工程')
 if source['module']!='annual_balance' or source['status']!='succeeded' or (source.get('result') or {}).get('status')!='complete' or source['input']['parameters'].get('sample_id'):raise ValueError('请选择完整集合且已完成的年度平衡任务')
 baseline=source['result']['summary'];recommendations=trigger_strategies(baseline).to_dict('records')
 params=copy.deepcopy(source['input']['parameters']);params['name']=source['input']['annual_inputs']['collection']['name']+('_策略6' if (req.additional_emergency_kw if req.additional_emergency_kw is not None else max(0,float(baseline['max_power_deficit_kw'])))>0 else '');params['wall_time_seconds']=req.wall_time_seconds
 original=Parameters.model_validate(params['parameters']).model_dump()
 additional=req.additional_emergency_kw if req.additional_emergency_kw is not None else max(0,float(baseline['max_power_deficit_kw']))
 params['parameters']=dict(original,emergency_gen_kw=original['emergency_gen_kw']+additional)
 Parameters.model_validate(params['parameters'])
 return {'module':'annual_strategy','parameters':params,'project':source['input']['project'],'engineering':source['input']['engineering'],'network':source['input']['network'],'annual_inputs':source['input']['annual_inputs'],'runtime':RUNTIME_ID,'strategy_source':{'job_id':source['id'],'set_id':params['set_id'],'baseline':baseline,'recommendations':recommendations,'applied_adjustments':{'additional_emergency_kw':additional,'connection':'沿用基准应急电源接入位置','basis':'按基准样本最大缺额补足汇总应急功率；不改变线路、燃料台账或资源选址'},'source_input_sha256':source['input_sha256']}}

def run_strategy(snapshot,progress,cancelled,sink):
 from backend.annual_balance import AnnualBalanceInput,run_collection
 def strategy_sink(case_id,value,run):
  run['baseline_strategy_job_id']=snapshot['strategy_source']['job_id'];run['annual_strategy']=True
  run['applied_strategy_ids']=[6] if snapshot['strategy_source']['applied_adjustments']['additional_emergency_kw']>0 else []
  from backend.annual_results import result_name
  run['name']=result_name(snapshot['annual_inputs']['collection']['name'],run['applied_strategy_ids']);value['name']=run['name']
  if sink:sink(case_id,value,run)
 result=run_collection(AnnualBalanceInput.model_validate(snapshot['parameters']),snapshot['annual_inputs'],snapshot['project'],progress,cancelled,strategy_sink if sink else None)
 source=snapshot['strategy_source']
 return {**result,'method':'annual-strategy-recalculation.v1','baseline':source['baseline'],'verified':result['summary'],'recommendations':source['recommendations'],'applied_adjustments':source['applied_adjustments'],'source_job_id':source['job_id'],'set_id':source['set_id'],'interpretation':'保持原年度样本、故障、网架和初态，对增加应急功率的调整作真实逐小时复算。触发建议不等于全部执行；位置受限时仍可能缺供，不代替逐设备燃料及动态校核。'}
