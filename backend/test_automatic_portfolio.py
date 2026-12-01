import io,json,unittest,importlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pandas as pd
from fastapi.testclient import TestClient
from backend import study_jobs as jobs,engineering,annual_scenarios as a
from backend.network_data import Network
from backend.investment_planning import InvestmentInput,investment_plan

class AutomaticPortfolioTests(unittest.TestCase):
 def setUp(self):
  self.temp=TemporaryDirectory();self.root=Path(self.temp.name);(self.root/'data').mkdir()
  app=importlib.import_module('backend.app');workspace=importlib.import_module('backend.workspace')
  self.patches=[patch.object(workspace,'ROOT',self.root),patch.object(app,'DATA',self.root/'data'),patch.object(engineering,'ROOT',self.root),patch.object(jobs,'ROOT',self.root),patch.object(jobs,'schedule')]
  for p in self.patches:p.start()
  self.client=TestClient(app.app)
  self.net=Network(name='两节点全年',base_voltage_kv=10,nodes=[{'node':1},{'node':2,'pd_kw':20}],lines=[{'line':7,'from_node':1,'to_node':2,'r_ohm':0,'x_ohm':0}])
  self.project=self.client.post('/api/projects',json={'name':'自动年度配置隔离','state':{'network':self.net.model_dump(),'parameters':{'grid_channel_kw':0}}}).json()
  self.csv=pd.DataFrame({'timestamp':pd.date_range('2023-01-01',periods=8760,freq='h'),'load_kw':10,'wind_kw':0,'pv_kw':0}).to_csv(index=False)
  bg=self.client.post('/api/annual-scenarios/backgrounds',json={'project_id':self.project['id'],'name':'测试历史','csv':self.csv}).json()
  self.collection=self.client.post('/api/annual-scenarios/generate',json={'project_id':self.project['id'],'name':'测试年度','background_id':bg['id'],'samples':1,'templates':[]}).json()
  self.inv={'sources':[{'id':'D','name':'待建电源','node':1,'kind':'柴油机','rated_kw':20,'fuel_kwh':200000,'existing':False,'grid_forming':True,'black_start':True}], 'loads':[{'id':'L','name':'保护负荷','node':2,'peak_kw':20,'target_hours':8760,'load_class':'基本保障'}]}
  self.write_inventory(self.inv,0)
 def write_inventory(self,inv,expected):
  r=self.client.put('/api/engineering/projects/'+self.project['id'],json={'project_revision':1,'expected_revision':expected,'inventory':inv});self.assertEqual(r.status_code,200,r.text)
 def tearDown(self):
  for p in reversed(self.patches):p.stop()
  self.temp.cleanup()
 def submit(self,**extra):return self.client.post('/api/annual-portfolios/submit',json={'project_id':self.project['id'],'set_id':self.collection['id'],**extra})
 def test_selection_only_freezes_full_year_and_solves_real_optimal_capacity(self):
  before=self.client.get('/api/engineering/projects/'+self.project['id']).json();r=self.submit();self.assertEqual(r.status_code,200,r.text)
  job=jobs.get(r.json()['id'],True);self.assertEqual(job['set_id'],self.collection['id']);frozen=job['input'];req=InvestmentInput.model_validate(frozen['parameters'])
  self.assertEqual(req.base.steps,8760);self.assertTrue(req.base.annual_design);self.assertEqual(req.required_probability,1);self.assertEqual(req.base.grid_available_kw,[0])
  self.assertEqual(req.candidates[0].sizing_mode,'continuous');self.assertEqual(len(req.scenarios[0].load_curve_kw['L']),8760)
  result=investment_plan(req,engineering.Inventory.model_validate(frozen['engineering']['inventory']),self.net)
  self.assertEqual(result['status'],'complete');self.assertEqual(result['solver']['status'],0);self.assertAlmostEqual(result['selected_assets'][0]['power_kw'],10,places=3)
  self.assertEqual(self.client.get('/api/engineering/projects/'+self.project['id']).json(),before)
  self.assertEqual(self.client.get('/api/projects/'+self.project['id']).json(),self.project)
 def test_missing_candidates_does_not_invent_assets_and_settings_are_not_accepted(self):
  self.inv['sources'][0]['existing']=True;self.write_inventory(self.inv,1)
  r=self.submit();self.assertEqual(r.status_code,422);self.assertIn('待建',r.text)
  self.assertEqual(self.submit(required_probability=.5).status_code,422)
 def test_foreign_collection_is_rejected(self):
  p=self.client.post('/api/projects',json={'name':'另一个工程'}).json()
  r=self.client.post('/api/annual-portfolios/submit',json={'project_id':p['id'],'set_id':self.collection['id']});self.assertEqual(r.status_code,422);self.assertIn('不属于',r.text)
 def test_full_annual_scale_limit_is_explicit_and_no_task_created(self):
  # Duplicate complete-year samples intentionally, only for the scale boundary test.
  collection=a.read('sets',self.collection['id']);sample=a.read('samples',collection['samples'][0]['id']);saved=a.save('samples',{k:v for k,v in sample.items() if k not in ('id','version','created')})
  collection['samples'].append({**collection['samples'][0],'id':saved['id'],'weight':.5});collection['samples'][0]['weight']=.5;collection['samples'].append({**collection['samples'][0],'id':a.save('samples',{k:v for k,v in sample.items() if k not in ('id','version','created')})['id'],'weight':1/3});collection['sample_count']=3
  for ref in collection['samples']:ref['weight']=1/3
  a.save('sets',collection,id=collection['id'],expected=1)
  r=self.submit();self.assertEqual(r.status_code,422,r.text);self.assertIn('25万',r.text);self.assertEqual(jobs.history(self.project['id']),[])
