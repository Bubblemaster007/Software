import importlib,io,json,unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from backend import annual_scenarios as a

class AutomaticAnnualTests(unittest.TestCase):
 def setUp(self):
  self.tmp=TemporaryDirectory();self.root=Path(self.tmp.name);(self.root/'data').mkdir()
  app=importlib.import_module('backend.app');ws=importlib.import_module('backend.workspace')
  self.patches=[patch.object(ws,'ROOT',self.root),patch.object(app,'DATA',self.root/'data')]
  for p in self.patches:p.start()
  self.client=TestClient(app.app)
  self.definition={'id':'custom:auto','name':'自动场景','kind':'乡镇级','region':'西部','return_period_years':1.1,'hazard_examples':['冰雪'],'faults_configured':True,'faults':[]}
  self.project=self.client.post('/api/projects',json={'name':'隔离自动年度','state':{'supplyScenarios':[self.definition]}}).json()
  self.csv=pd.DataFrame({'timestamp':pd.date_range('2023-01-01',periods=8760,freq='h'),'load_kw':100+np.arange(8760)%72,'wind_kw':20+np.arange(8760)%8,'pv_kw':np.maximum(0,np.sin(np.arange(8760)%24/24*np.pi*2))*10}).to_csv(index=False)
  generated=self.client.post('/api/annual-scenarios/backgrounds-staged',json={'project_id':self.project['id'],'csv':self.csv,'horizons':[{'stage':s,'year':y} for s,y in [('近期',2027),('中期',2031),('远期',2037)]]})
  self.assertEqual(generated.status_code,200,generated.text)
  self.bg=a.read('backgrounds',generated.json()['backgrounds'][0]['id'])
 def tearDown(self):
  for p in self.patches:p.stop()
  self.tmp.cleanup()
 def body(self,ids=None):return {'project_id':self.project['id'],'background_id':self.bg['id'],'name':'自动年度','scenario_ids':[self.definition['id']] if ids is None else ids,'samples':2,'seed':3}
 def test_auto_fragment_embedding_reproducibility_and_original_preserved(self):
  first=self.client.post('/api/annual-scenarios/generate-automatic',json=self.body());self.assertEqual(first.status_code,200,first.text)
  second=self.client.post('/api/annual-scenarios/generate-automatic',json=self.body());self.assertEqual(second.status_code,200,second.text)
  f=first.json();z=second.json();self.assertIn('【自动场景】',f['name']);self.assertTrue(f['name'].endswith('_近期'));self.assertEqual(f['scenario_names'],['自动场景']);self.assertEqual(len(f['automatic_generation']['scenarios']),1)
  self.assertTrue(any(s['event_count'] for s in f['samples']))
  for x,y in zip(f['samples'],z['samples']):
   sx=a.read('samples',x['id']);sy=a.read('samples',y['id']);self.assertEqual(sx['csv'],sy['csv']);self.assertEqual(len(pd.read_csv(io.StringIO(sx['csv']))),8760)
   for event in sx['events']:
    t=a.read('templates',event['template_id']);core=pd.read_csv(io.StringIO(t['event_csv']));out=pd.read_csv(io.StringIO(sx['csv']));np.testing.assert_allclose(out.iloc[event['start_hour']:event['end_hour'],1:],core.iloc[:,1:])
  self.assertEqual(a.read('backgrounds',self.bg['id'])['csv'],self.bg['csv'])
  self.assertEqual(self.client.get('/api/projects/'+self.project['id']).json(),self.project)
 def test_regular_only_unknown_scene_and_atomic_failure(self):
  regular=self.client.post('/api/annual-scenarios/generate-automatic',json=self.body([]));self.assertEqual(regular.status_code,200,regular.text);self.assertIn('【纯常规】',regular.json()['name'])
  self.assertTrue(all(s['event_count']==0 for s in regular.json()['samples']))
  self.assertEqual(self.client.post('/api/annual-scenarios/generate-automatic',json=self.body(['missing'])).status_code,422)
  before=len(a.summaries('templates',self.project['id'],0,100))
  with patch('backend.annual_scenarios.generate_samples',side_effect=ValueError('无法嵌入')):
   self.assertEqual(self.client.post('/api/annual-scenarios/generate-automatic',json=self.body()).status_code,422)
  self.assertEqual(len(a.summaries('templates',self.project['id'],0,100)),before)
 def test_scene_defined_fault_auto_embedded_and_frozen(self):
  from backend.network_data import Network
  base=Path(__file__).resolve().parents[1]/'vendor/topic2/data/case33'
  network=Network.model_validate({'nodes':pd.read_csv(base/'nodes.csv').to_dict('records'),'lines':pd.read_csv(base/'lines.csv').to_dict('records')}).model_dump()
  self.definition['faults']=[{'line_id':1,'trigger_hour':2,'recovery_hour':54,'state':'failed','source':'manual_condition'}]
  p=self.client.put('/api/projects/'+self.project['id'],json={'name':self.project['name'],'expected_revision':1,'state':{'network':network,'supplyScenarios':[self.definition]}})
  self.assertEqual(p.status_code,200,p.text)
  result=self.client.post('/api/annual-scenarios/generate-automatic',json=self.body());self.assertEqual(result.status_code,200,result.text)
  out=result.json();template=a.read('templates',out['template_refs'][0]['id'])
  self.assertEqual(template['scenario_definition_snapshot']['faults'][0]['recovery_hour'],54)
  found=False
  for ref in out['samples']:
   sample=a.read('samples',ref['id'])
   for event in sample['events']:
    found=True;fault=event['faults'][0];self.assertEqual(fault['start_hour'],event['start_hour']+2);self.assertEqual(fault['end_hour'],event['start_hour']+54)
    self.assertEqual(sample['line_status']['1'][fault['start_hour']],0)
  self.assertTrue(found)

 def test_annual_names_abbreviate_multiple_scenes_and_preserve_stage(self):
  from backend.automatic_annual import annual_name
  name,names=annual_name('自定义'*40,'中期',[{'name':'极端冰雪低温'},{'name':'持续大风'},{'name':'暴雨洪涝'}])
  self.assertLessEqual(len(name),100);self.assertTrue(name.endswith('【极端冰雪低温、持续大风等3项】_中期'));self.assertEqual(len(names),3)
  name,_=annual_name('年度联合场景_远期','远期',[{'name':'超长名称'*20}]);self.assertEqual(name.count('_远期'),1);self.assertIn('…',name)
