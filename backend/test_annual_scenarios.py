import unittest,importlib,io,json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from backend import annual_scenarios as a

class AnnualScenarioTests(unittest.TestCase):
 def setUp(self):
  self.tmp=TemporaryDirectory();self.root=Path(self.tmp.name);(self.root/'data').mkdir();self.app=importlib.import_module('backend.app');self.ws=importlib.import_module('backend.workspace')
  self.patches=[patch.object(self.ws,'ROOT',self.root),patch.object(self.app,'DATA',self.root/'data')]
  for p in self.patches:p.start()
  self.client=TestClient(self.app.app);self.project=self.client.post('/api/projects',json={'name':'隔离年度验证','state':{}}).json()
  self.csv=pd.DataFrame({'timestamp':pd.date_range('2023-01-01',periods=8760,freq='h'),'load_kw':100+np.arange(8760)%24,'wind_kw':20,'pv_kw':0}).to_csv(index=False)
  self.bg=self.client.post('/api/annual-scenarios/backgrounds',json={'project_id':self.project['id'],'name':'历史输入','csv':self.csv}).json()
  self.event=pd.read_csv(io.StringIO(self.csv)).iloc[:36].copy();self.event.load_kw*=2
 def tearDown(self):
  for p in self.patches:p.stop()
  self.tmp.cleanup()
 def template(self,T=30,**extras):
  p={'project_id':self.project['id'],'name':'大风'+str(T),'hazard_type':'大风','hazard_key':'同地区风速年最大值','return_period_years':T,'probability_source':'测试假设，非标定','event_csv':self.event.to_csv(index=False),'sampling_eligible':True,**extras}
  r=self.client.post('/api/annual-scenarios/templates',json=p);self.assertEqual(r.status_code,200,r.text);return r.json()
 def generation(self,templates,samples=20,**extras):
  return {'project_id':self.project['id'],'name':'年度集合','background_id':self.bg['id'],'templates':[{'id':t['id'],'version':t['version']} for t in templates],'samples':samples,'seed':42,**extras}
 def test_unified_supply_scenario_reference_and_annual_generation(self):
  definition={'id':'custom:test','name':'手动添加场景','kind':'乡镇级','region':'东部','return_period_years':30,'targets':[]}
  response=self.client.put('/api/projects/'+self.project['id'],json={'name':self.project['name'],'expected_revision':1,'state':{'supplyScenarios':[definition]}})
  self.assertEqual(response.status_code,200,response.text)
  t=self.template(30,supply_scenario_id=definition['id'])
  summary=self.client.get('/api/annual-scenarios/templates',params={'project_id':self.project['id']}).json()[0]
  self.assertEqual(summary['supply_scenario_id'],definition['id'])
  result=self.client.post('/api/annual-scenarios/generate',json=self.generation([t],1))
  self.assertEqual(result.status_code,200,result.text)
  bad={k:v for k,v in t.items() if k in a.ExtremeInput.model_fields};bad['return_period_years']=50
  self.assertEqual(self.client.post('/api/annual-scenarios/templates',json=bad).status_code,422)
  bad['supply_scenario_id']='other-project-or-missing'
  self.assertEqual(self.client.post('/api/annual-scenarios/templates',json=bad).status_code,422)
  self.assertEqual(a.read('templates',t['id'],1)['return_period_years'],30)
 def test_typical_scenario_link_validation_and_version_snapshot(self):
  t=self.template(20,typical_scenario_id='县域级-西部-20',sampling_eligible=False)
  self.assertEqual(t['typical_scenario_snapshot']['catalog_number'],'T1-01')
  self.assertEqual(t['typical_scenario_snapshot']['targets'][0]['target_hours'],72)
  self.assertFalse(t['sampling_eligible'])
  summary=self.client.get('/api/annual-scenarios/templates',params={'project_id':self.project['id']}).json()[0]
  self.assertEqual(summary['typical_scenario_id'],t['typical_scenario_id'])
  body={k:v for k,v in t.items() if k in a.ExtremeInput.model_fields}
  body['return_period_years']=50
  self.assertEqual(self.client.post('/api/annual-scenarios/templates',json=body).status_code,422)
  body['typical_scenario_id']='不存在'
  self.assertEqual(self.client.post('/api/annual-scenarios/templates',json=body).status_code,422)
  old=self.template(30)
  self.assertIsNone(old['typical_scenario_id'])

 def test_probability_bands_and_unresolved_joint(self):
  ts=[self.template(T) for T in [10,30,50]]
  p=self.client.post('/api/annual-scenarios/probability-check',json=self.generation(ts)).json()
  self.assertAlmostEqual(p['bands'][0]['probability'],1/10-1/30)
  self.assertAlmostEqual(p['bands'][1]['probability'],1/30-1/50)
  self.assertAlmostEqual(sum(b['probability'] for b in p['bands']),.1)
  self.assertEqual(ts[1]['annual_exceedance_probability'],1/30);self.assertIsNone(ts[1]['joint_probability'])
 def test_optional_scenario_tags_and_selected_generation(self):
  t=self.template(20,hazard_type=None,impact_scope_tag=None,region_tag=None,sampling_eligible=False)
  self.assertIsNone(t['hazard_type']);self.assertIsNone(t['region_tag'])
  body={k:v for k,v in t.items() if k in a.ExtremeInput.model_fields}
  body.update(impact_scope_tag='村级',region_tag='东部',hazard_type='台风',expected_version=1)
  r=self.client.put('/api/annual-scenarios/templates/'+t['id'],json=body)
  self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['region_tag'],'东部')
  summary=self.client.get('/api/annual-scenarios/templates',params={'project_id':self.project['id']}).json()[0]
  self.assertEqual(summary['impact_scope_tag'],'村级');self.assertEqual(summary['hazard_type'],'台风')
  body.pop('expected_version');body.update(hazard_type=None,sampling_eligible=True)
  created=self.client.post('/api/annual-scenarios/templates',json=body)
  self.assertEqual(created.status_code,200);selected=created.json()
  result=self.client.post('/api/annual-scenarios/generate',json=self.generation([selected],1))
  self.assertEqual(result.status_code,200,result.text)
  sample=a.read('samples',result.json()['samples'][0]['id'])
  self.assertEqual(sample['template_refs'],[{'id':selected['id'],'version':selected['version']}])
  self.assertEqual(len(pd.read_csv(io.StringIO(sample['csv']))),8760)
  body.update(region_tag='无效地域')
  self.assertEqual(self.client.post('/api/annual-scenarios/templates',json=body).status_code,422)
  self.assertIsNone(a.read('templates',t['id'],1)['hazard_type'])
 def test_versions_copy_delete_and_no_overwrite(self):
  t=self.template();p={k:v for k,v in t.items() if k in a.ExtremeInput.model_fields};p.update(name='编辑版',expected_version=1)
  r=self.client.put('/api/annual-scenarios/templates/'+t['id'],json=p);self.assertEqual(r.status_code,200,r.text)
  self.assertEqual(r.json()['version'],2);self.assertEqual(a.read('templates',t['id'],1)['name'],t['name'])
  self.assertEqual(self.client.put('/api/annual-scenarios/templates/'+t['id'],json=p).status_code,409)
  cp=self.client.post('/api/annual-scenarios/templates/'+t['id']+'/copy').json();self.assertNotEqual(cp['id'],t['id']);self.assertEqual(cp['version'],1)
  self.assertEqual(self.client.delete('/api/annual-scenarios/templates/'+t['id']+'?expected_version=2').status_code,200)
  self.assertEqual(a.read('templates',t['id'],1)['name'],t['name'])
 def test_seed_bands_no_forcing_core_and_original_preservation(self):
  ts=[self.template(T) for T in [2,3,5]];req=a.GenerateInput(**self.generation(ts,20));values=list(a.generate_samples(req,self.bg,ts));again=list(a.generate_samples(req,self.bg,ts))
  counts=[len(v['events']) for v in values];self.assertIn(0,counts);self.assertIn(1,counts);self.assertLessEqual(max(counts),1)
  for v,z in zip(values,again):
   self.assertEqual(v['csv'],z['csv']);self.assertEqual([e['start_hour'] for e in v['events']],[e['start_hour'] for e in z['events']]);self.assertEqual(len(pd.read_csv(io.StringIO(v['csv']))),8760)
   if v['events']:
    e=v['events'][0];out=pd.read_csv(io.StringIO(v['csv']));np.testing.assert_allclose(out.iloc[e['start_hour']:e['end_hour'],1:],self.event.iloc[:,1:]);self.assertEqual(e['risk_before'],e['risk_after'])
  self.assertEqual(a.read('backgrounds',self.bg['id'])['csv'],self.bg['csv'])
 def test_reject_invalid_times_probability_and_network(self):
  self.assertEqual(self.client.post('/api/annual-scenarios/backgrounds',json={'project_id':self.project['id'],'name':'短序列','csv':self.event.to_csv(index=False)}).status_code,422)
  t=self.template(10,conditional_weight=.5)
  self.assertEqual(self.client.post('/api/annual-scenarios/probability-check',json=self.generation([t])).status_code,422)
 def test_quarter_hour_and_leap_year_explicit(self):
  quarter=pd.DataFrame({'timestamp':pd.date_range('2023-01-01',periods=35040,freq='15min'),'load_kw':np.arange(35040)%4,'wind_kw':0,'pv_kw':0}).to_csv(index=False)
  p={'project_id':self.project['id'],'name':'季度功率','csv':quarter}
  self.assertEqual(self.client.post('/api/annual-scenarios/backgrounds',json=p).status_code,422)
  p['resample_hourly']=True;r=self.client.post('/api/annual-scenarios/backgrounds',json=p);self.assertEqual(r.status_code,200,r.text);self.assertEqual(pd.read_csv(io.StringIO(r.json()['csv'])).load_kw.sum(),8760*1.5)
  leap=pd.DataFrame({'timestamp':pd.date_range('2024-01-01',periods=8784,freq='h'),'load_kw':1,'wind_kw':0,'pv_kw':0}).to_csv(index=False);p.update(csv=leap,resample_hourly=False)
  self.assertEqual(self.client.post('/api/annual-scenarios/backgrounds',json=p).status_code,422)
  truncated='\n'.join(leap.splitlines()[:8761])+'\n';self.assertEqual(self.client.post('/api/annual-scenarios/backgrounds',json={**p,'csv':truncated}).status_code,422)
  p.update(calendar_policy='drop_feb29_map_reference',reference_year=2023);r=self.client.post('/api/annual-scenarios/backgrounds',json=p);self.assertEqual(r.status_code,200,r.text)
 def test_line_fault_beyond36_and_recovery(self):
  from backend.test_scenario_configuration import ScenarioConfigurationTests
  # Real topology IDs in the isolated test project.
  network={'name':'两节点','base_voltage_kv':10,'nodes':[{'node':1},{'node':2,'pd_kw':100}],'lines':[{'line':700,'from_node':1,'to_node':2,'r_ohm':.1,'x_ohm':.1,'status':1}]}
  self.project=self.client.put('/api/projects/'+self.project['id'],json={'name':'隔离年度验证','expected_revision':1,'state':{'network':network}}).json()
  t=self.template(1.00001,network=network,fault_mode='deterministic',faults=[{'line_id':700,'trigger_hour':10,'recovery_hour':60}])
  sample=next(a.generate_samples(a.GenerateInput(**self.generation([t],1)),self.bg,[t]));start=sample['events'][0]['start_hour'];state=sample['line_status']['700']
  self.assertEqual(state[start+9],1);self.assertEqual(state[start+10],0);self.assertEqual(state[start+36],0);self.assertEqual(state[start+59],0);self.assertEqual(state[start+60],1)
 def test_conditional_fragility_actual_draws(self):
  network={'name':'两节点','base_voltage_kv':10,'nodes':[{'node':1},{'node':2,'pd_kw':100}],'lines':[{'line':700,'from_node':1,'to_node':2,'r_ohm':.1,'x_ohm':.1,'status':1}]}
  self.project=self.client.put('/api/projects/'+self.project['id'],json={'name':'隔离年度验证','expected_revision':1,'state':{'network':network}}).json()
  t=self.template(1.00001,network=network,fault_mode='conditional',intensity_threshold=30,conditional_line_models=[{'kind':'line','target_id':'700','reference_intensity':30,'reference_duration_hours':1,'failure_probability':1,'repair_hours':60,'failed_availability':0,'provenance':'隔离全故障数学验证'}])
  v=next(a.generate_samples(a.GenerateInput(**self.generation([t],1)),self.bg,[t]));start=v['events'][0]['start_hour'];self.assertEqual(v['line_status']['700'][start+36],0);self.assertEqual(v['line_status']['700'][start+60],1);self.assertEqual(v['events'][0]['conditional_fault_evidence'][0]['probability_per_hour'],1)

 def test_specialty_template_maps_fault_to_real_restoration(self):
  from backend.scenario_specialties import SpecialtyReference,adapt
  from backend.engineering import Inventory
  from backend.network_data import Network
  from backend.restoration import RestorationInput,plan_restoration
  from types import SimpleNamespace
  net=Network(name='专项两节点',base_voltage_kv=10,nodes=[{'node':1},{'node':2,'pd_kw':300}],lines=[{'line':700,'from_node':1,'to_node':2,'r_ohm':0,'x_ohm':0}])
  self.project=self.client.put('/api/projects/'+self.project['id'],json={'name':'专项场景','expected_revision':1,'state':{'network':net.model_dump()}}).json()
  self.event.wind_kw=0;t=self.template(network=net.model_dump(),fault_mode='deterministic',faults=[{'line_id':700,'trigger_hour':0,'recovery_hour':60}])
  inv=Inventory(sources=[{'id':'D','name':'启动机组','node':1,'kind':'柴油机','rated_kw':500,'fuel_kwh':10000,'grid_forming':True,'black_start':True}],loads=[{'id':'L','name':'重要负荷','node':2,'peak_kw':300,'target_hours':1}],switches=[{'id':'S','name':'开关','node':1,'line_id':700}])
  engineering={'inventory':inv.model_dump(),'revision':1}
  ref=SpecialtyReference(template_id=t['id'],template_version=1,load_shares={'L':1},start_hour=0,initial_state_provenance='隔离台账SOC/启动资源验证')
  params={'name':'专项恢复','base':{'project_id':self.project['id'],'project_revision':2,'engineering_revision':1,'steps':12,'step_hours':5/60,'grid_available_kw':[0]},'manual_resource_ids':['D'],'manual_switch_ids':['S'],'manual_load_ids':['L'],'maximum_evaluations':10,'wall_time_seconds':15}
  actual,eng,evidence=adapt(ref,SimpleNamespace(module='restoration',parameters=params),self.project,engineering,net)
  self.assertEqual(actual['line_ready_step'][700],12)
  result=plan_restoration(RestorationInput.model_validate(actual),Inventory.model_validate(eng['inventory']),net)
  self.assertFalse(any(v['kind']=='pickup' for v in result['actions']))
  self.assertEqual(evidence['template']['id'],t['id']);self.assertEqual(eng['inventory']['loads'][0]['curve_kw'][0],200)
  self.assertEqual(inv.loads[0].curve_kw,[])
 def test_annual_queue_freezes_and_preserves_input(self):
  from backend import study_jobs as jobs,engineering
  value=self.client.post('/api/annual-scenarios/generate',json=self.generation([],1)).json()
  with patch.object(engineering,'ROOT',self.root),patch.object(jobs,'ROOT',self.root),patch.object(jobs,'schedule'):
   p={'project_id':self.project['id'],'project_revision':1,'set_id':value['id'],'parameters':{'grid_channel_kw':500,'storage_power_kw':0,'storage_energy_kwh':0,'emergency_gen_kw':0}}
   response=self.client.post('/api/study-jobs',json={'module':'annual_balance','parameters':p});self.assertEqual(response.status_code,200,response.text)
   frozen=jobs.get(response.json()['id'],True)['input'];self.assertEqual(frozen['annual_inputs']['samples'][0]['duration_hours'],8760)
   self.assertEqual(frozen['annual_inputs']['collection']['id'],value['id'])

 def test_full_annual_design_freeze_and_shared_capacity_solver(self):
  from backend import study_jobs as jobs,engineering
  from backend.engineering import Inventory
  from backend.network_data import Network
  from backend.investment_planning import InvestmentInput,investment_plan
  net=Network(name='两节点配置',base_voltage_kv=10,nodes=[{'node':1},{'node':2,'pd_kw':200}],lines=[{'line':7,'from_node':1,'to_node':2,'r_ohm':0,'x_ohm':0}])
  self.project=self.client.put('/api/projects/'+self.project['id'],json={'name':'年度规划隔离验证','expected_revision':1,'state':{'network':net.model_dump()}}).json()
  frame=pd.read_csv(io.StringIO(self.csv));frame.wind_kw=0;frame.load_kw=10
  bg=self.client.post('/api/annual-scenarios/backgrounds',json={'project_id':self.project['id'],'name':'人工恒功率仅测试','csv':frame.to_csv(index=False)}).json()
  body=self.generation([],1);body['background_id']=bg['id'];v=self.client.post('/api/annual-scenarios/generate',json=body).json()
  inv=Inventory(sources=[{'id':'D','name':'候选机组','node':1,'kind':'柴油机','rated_kw':20,'fuel_kwh':200000,'existing':False,'grid_forming':True,'black_start':True}],loads=[{'id':'L','name':'保护负荷','node':2,'peak_kw':20,'target_hours':8760,'load_class':'基本保障'}])
  with patch.object(engineering,'ROOT',self.root),patch.object(jobs,'ROOT',self.root),patch.object(jobs,'schedule'):
   self.client.put('/api/engineering/projects/'+self.project['id'],json={'project_revision':2,'expected_revision':0,'inventory':inv.model_dump()}).raise_for_status()
   p={'non_economic':True,'name':'完整8760规划','base':{'project_id':self.project['id'],'project_revision':2,'engineering_revision':1,'steps':24},'candidates':[{'asset_id':'D','sizing_mode':'continuous','capex_yuan':0,'power_capex_yuan':0,'energy_capex_yuan':0}],'stages':[{'name':'当前','year':2026,'duration_years':1}],'scenarios':[{'id':'adapter_pending','weight':1}],'required_probability':1,'wall_time_seconds':30}
   response=self.client.post('/api/study-jobs',json={'module':'investment','parameters':p,'annual_design_reference':{'set_id':v['id'],'load_shares':{'L':1},'initial_state_provenance':'人工隔离台账验证'}})
   self.assertEqual(response.status_code,200,response.text)
   frozen=jobs.get(response.json()['id'],True)['input'];req=InvestmentInput.model_validate(frozen['parameters'])
   self.assertTrue(req.base.annual_design);self.assertEqual(req.base.steps,8760);self.assertEqual(len(req.scenarios[0].load_curve_kw['L']),8760)
   result=investment_plan(req,inv,net)
   self.assertEqual(result['status'],'complete');self.assertIsNone(result['objective_yuan']);self.assertAlmostEqual(result['selected_assets'][0]['power_kw'],10,places=4)

 def test_multiple_hazards_require_explicit_dependence_and_do_not_overlap(self):
  ts=[self.template(1.00001,hazard_key='变量'+str(i)) for i in range(3)]
  req=self.generation(ts,1)
  self.assertEqual(self.client.post('/api/annual-scenarios/probability-check',json=req).status_code,422)
  req['hazard_dependence']='explicit_independence_assumption'
  sample=next(a.generate_samples(a.GenerateInput(**req),self.bg,ts));self.assertEqual(len(sample['events']),3)
  occupied=set()
  for e in sample['events']:
   interval=set(range(e['start_hour']-2,e['end_hour']+2));self.assertFalse(occupied&interval);occupied|=interval
   self.assertGreaterEqual(e['start_hour'],2);self.assertLessEqual(e['end_hour'],8758)
 def test_template_validation_and_background_reference_protection(self):
  t=self.template();r=self.client.post('/api/annual-scenarios/templates/'+t['id']+'/validate',json={});self.assertEqual(r.status_code,200,r.text)
  v=self.client.post('/api/annual-scenarios/generate',json=self.generation([],1));self.assertEqual(v.status_code,200,v.text)
  self.assertEqual(self.client.delete('/api/annual-scenarios/backgrounds/'+self.bg['id']+'?expected_version=1').status_code,409)

 def test_aggregate_cancel_and_deadline_inside_year(self):
  from backend.annual_balance import AnnualBalanceInput,compute_sample
  from backend.study_control import StudyCancelled
  sample=next(a.generate_samples(a.GenerateInput(**self.generation([],1)),self.bg,[]))
  req=AnnualBalanceInput(project_id=self.project['id'],project_revision=1,set_id='isolated',parameters={})
  checkpoints=[]
  def progress(value):checkpoints.append(value['hour'])
  with self.assertRaises(StudyCancelled):
   compute_sample(req,sample,progress=progress,cancelled=lambda:len(checkpoints)>=2)
  self.assertEqual(checkpoints,[0,24])
  with self.assertRaisesRegex(ValueError,'总时限'):
   compute_sample(req,sample,deadline=1)

 def test_cancelled_collection_keeps_committed_year_and_retry_frozen(self):
  from backend import study_jobs as jobs,engineering,annual_balance
  collection=self.client.post('/api/annual-scenarios/generate',json=self.generation([],2)).json()
  params={'project_id':self.project['id'],'project_revision':1,'set_id':collection['id'],'parameters':{'grid_channel_kw':500,'storage_power_kw':0,'storage_energy_kwh':0,'emergency_gen_kw':0}}
  with patch.object(engineering,'ROOT',self.root),patch.object(jobs,'ROOT',self.root),patch.object(jobs,'schedule'):
   job=self.client.post('/api/study-jobs',json={'module':'annual_balance','parameters':params}).json()
   original=annual_balance.compute_sample;calls=0
   def cancel_second(*args,**kwargs):
    nonlocal calls
    calls+=1
    if calls==2:jobs.cancel(job['id'])
    return original(*args,**kwargs)
   jobs.update(job['id'],{'queued'},launch_token='annual-test')
   with patch.object(annual_balance,'compute_sample',side_effect=cancel_second):jobs.execute(job['id'],'annual-test')
   ended=jobs.get(job['id'],True,True)
   self.assertEqual(ended['status'],'cancelled');self.assertIsNone(ended['result'])
   archived=self.client.get('/api/study-jobs/'+job['id']+'/annual-samples').json()
   self.assertEqual(len(archived),1);self.assertEqual(archived[0]['weight'],.5)
   with closing(self.app.db()) as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM runs').fetchone()[0],1)
   self.assertEqual(len(self.client.get('/api/runs/'+archived[0]['run_id']+'/csv').text.strip().splitlines()),8761)
   retry=self.client.post('/api/study-jobs/'+job['id']+'/retry').json()
   self.assertNotEqual(retry['id'],job['id']);self.assertEqual(retry['retry_from'],job['id'])
   frozen=jobs.get(retry['id'],True)['input']
   self.assertEqual(frozen['annual_inputs'],ended['input']['annual_inputs'])
   jobs.update(retry['id'],{'queued'},launch_token='annual-retry');jobs.execute(retry['id'],'annual-retry')
   self.assertEqual(jobs.get(retry['id'])['status'],'succeeded')
   self.assertEqual(len(self.client.get('/api/study-jobs/'+retry['id']+'/annual-samples').json()),2)
   self.assertEqual(len(self.client.get('/api/study-jobs/'+job['id']+'/annual-samples').json()),1)

 def test_cancel_between_calculation_and_commit_leaves_no_orphan_run(self):
  from backend import study_jobs as jobs,engineering,annual_balance
  collection=self.client.post('/api/annual-scenarios/generate',json=self.generation([],1)).json()
  params={'project_id':self.project['id'],'project_revision':1,'set_id':collection['id'],'parameters':{}}
  with patch.object(engineering,'ROOT',self.root),patch.object(jobs,'ROOT',self.root),patch.object(jobs,'schedule'):
   job=self.client.post('/api/study-jobs',json={'module':'annual_balance','parameters':params}).json()
   original=annual_balance.compute_sample
   def cancel_after(*args,**kwargs):
    result=original(*args,**kwargs);jobs.cancel(job['id']);return result
   jobs.update(job['id'],{'queued'},launch_token='annual-test')
   with patch.object(annual_balance,'compute_sample',side_effect=cancel_after):jobs.execute(job['id'],'annual-test')
   self.assertEqual(jobs.get(job['id'])['status'],'cancelled')
   self.assertEqual(self.client.get('/api/study-jobs/'+job['id']+'/annual-samples').json(),[])
   with closing(self.app.db()) as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM runs').fetchone()[0],0)

 def test_collection_paging_and_actual_annual_balance(self):
  req=self.generation([],2);r=self.client.post('/api/annual-scenarios/generate',json=req);self.assertEqual(r.status_code,200,r.text);v=r.json()
  listings=self.client.get('/api/annual-scenarios/samples',params={'project_id':self.project['id'],'limit':1}).json();self.assertEqual(len(listings),1);self.assertNotIn('csv',listings[0])
  from backend.annual_balance import AnnualBalanceInput,freeze_inputs,run_collection
  p=AnnualBalanceInput(project_id=self.project['id'],project_revision=1,set_id=v['id'],parameters={'grid_channel_kw':500,'storage_power_kw':0,'storage_energy_kwh':0,'emergency_gen_kw':0})
  result=run_collection(p,freeze_inputs(p,self.project),self.project)
  self.assertEqual(result['status'],'complete');self.assertEqual(result['sample_count'],2);self.assertAlmostEqual(result['summary']['expected_energy_deficit_kwh'],0)

if __name__=='__main__':unittest.main()
