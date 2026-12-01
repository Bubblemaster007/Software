import copy,io
from unittest.mock import patch
from backend.test_automatic_annual import AutomaticAnnualTests
from backend import annual_scenarios as a,engineering,study_jobs as jobs
import pandas as pd

class AutomaticDisasterTests(AutomaticAnnualTests):
 def prepare_engineering(self):
  self.network={'name':'两节点测试','base_voltage_kv':10,'nodes':[{'node':1,'pd_kw':0,'qd_kvar':0},{'node':2,'pd_kw':200,'qd_kvar':0}],'lines':[{'line':7,'from_node':1,'to_node':2,'r_ohm':0,'x_ohm':0,'status':1}]}
  self.definition['faults']=[{'line_id':7,'trigger_hour':6,'recovery_hour':12,'state':'failed','source':'manual_condition'}]
  self.definition['targets']=[{'load_class':'居民生活','minimum_supply_ratio':1,'target_hours':36,'interruption_allowed':False}]
  self.project=self.client.put('/api/projects/'+self.project['id'],json={'name':self.project['name'],'expected_revision':1,'state':{'network':self.network,'parameters':{'grid_channel_kw':250},'supplyScenarios':[self.definition]}}).json()
  # Generate with this network snapshot (the earlier regular background remains valid input).
  inv={'sources':[{'id':'W','name':'风电','kind':'风电','node':1,'rated_kw':50},{'id':'PV','name':'光伏','kind':'光伏','node':1,'rated_kw':20}], 'loads':[{'id':'L','name':'居民','node':2,'peak_kw':250,'target_hours':36,'reactive_kvar':0}]}
  response=self.client.put('/api/engineering/projects/'+self.project['id'],json={'project_revision':self.project['revision'],'expected_revision':0,'inventory':inv});self.assertEqual(response.status_code,200,response.text)
 def test_generated_sequence_frozen_and_real_load_pressure_scan(self):
  with patch.object(engineering,'ROOT',self.root),patch.object(jobs,'ROOT',self.root),patch.object(jobs,'schedule'):
   self.prepare_engineering();before=self.client.get('/api/engineering/projects/'+self.project['id']).json()
   response=self.client.post('/api/disaster-scenes/submit',json={'project_id':self.project['id'],'scenario_id':self.definition['id']});self.assertEqual(response.status_code,200,response.text)
   jid=response.json()['id'];frozen=jobs.get(jid,True)['input'];self.assertTrue(frozen['parameters']['source_load_stress']);self.assertEqual(frozen['parameters']['fragilities'],[])
   self.assertEqual(len(pd.read_csv(io.StringIO(frozen['specialty_scenario']['template']['event_csv']))),36)
   self.assertEqual(frozen['parameters']['base']['line_status']['7'][6:12],[0]*6)
   self.assertEqual(frozen['engineering']['inventory']['loads'][0]['target_hours'],36)
   jobs.update(jid,{'queued'},launch_token='auto-test');jobs.execute(jid,'auto-test');result=jobs.get(jid,True,True)
   self.assertEqual(result['status'],'succeeded',result.get('error'));self.assertEqual(result['result']['completed_solves'],5);self.assertEqual(result['result']['method'],'scene.source-load-stress.v1')
   self.assertTrue(all(c['mean_unsupplied_kwh']>0 for c in result['result']['cases']))
   self.assertEqual(self.client.get('/api/engineering/projects/'+self.project['id']).json(),before)
   self.assertEqual(self.client.get('/api/projects/'+self.project['id']).json(),self.project)
 def test_missing_network_and_unknown_definition_are_explicit(self):
  with patch.object(engineering,'ROOT',self.root),patch.object(jobs,'ROOT',self.root),patch.object(jobs,'schedule'):
   r=self.client.post('/api/disaster-scenes/submit',json={'project_id':self.project['id'],'scenario_id':self.definition['id']});self.assertEqual(r.status_code,422);self.assertIn('电网模型',r.text)
   self.prepare_engineering()
   r=self.client.post('/api/disaster-scenes/submit',json={'project_id':self.project['id'],'scenario_id':'missing'});self.assertEqual(r.status_code,422)
