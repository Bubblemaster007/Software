import io
from unittest.mock import patch
import pandas as pd
from backend.test_automatic_annual import AutomaticAnnualTests
from backend import annual_scenarios as a

class StagedWorkflowTests(AutomaticAnnualTests):
 def test_three_horizons_to_balance_and_strategy_recalculation(self):
  horizons=[{'stage':name,'year':year,'growth':growth,'wind_scale':1,'pv_scale':1,'noise':0} for name,year,growth in [('近期',2027,0),('中期',2031,.1),('远期',2037,.2)]]
  response=self.client.post('/api/annual-scenarios/backgrounds-staged',json={'project_id':self.project['id'],'csv':self.csv,'horizons':horizons})
  self.assertEqual(response.status_code,200,response.text);backgrounds=response.json()['backgrounds'];self.assertEqual([r['stage'] for r in backgrounds],['近期','中期','远期'])
  for b in backgrounds:self.assertEqual(len(pd.read_csv(io.StringIO(a.read('backgrounds',b['id'])['csv']))),8760)
  annual=self.client.post('/api/annual-scenarios/generate-automatic',json={**self.body([]),'background_id':backgrounds[1]['id'],'samples':1})
  self.assertEqual(annual.status_code,200,annual.text);collection=annual.json();self.assertTrue(collection['name'].endswith('_中期'));self.assertEqual(collection['stage'],'中期')
  from backend import study_jobs as jobs,engineering
  with patch.object(jobs,'ROOT',self.root),patch.object(engineering,'ROOT',self.root),patch.object(jobs,'schedule'):
   params={'project_id':self.project['id'],'project_revision':1,'name':'中期年度平衡','set_id':collection['id'],'parameters':{'grid_channel_kw':20,'storage_power_kw':0,'storage_energy_kwh':0,'emergency_gen_kw':0}}
   baseline=self.client.post('/api/study-jobs',json={'module':'annual_balance','parameters':params});self.assertEqual(baseline.status_code,200,baseline.text);id=baseline.json()['id'];self.assertEqual(baseline.json()['set_id'],collection['id']);self.assertIsNone(baseline.json()['sample_id'])
   rejected=self.client.post('/api/study-jobs',json={'module':'annual_strategy','parameters':{'project_id':self.project['id'],'source_job_id':id}});self.assertEqual(rejected.status_code,422)
   jobs.update(id,{'queued'},launch_token='staged-baseline');jobs.execute(id,'staged-baseline');self.assertEqual(jobs.get(id)['status'],'succeeded');self.assertEqual(jobs.get(id)['name'],collection['name'])
   sources=self.client.get('/api/annual-strategies/completed',params={'project_id':self.project['id']}).json();self.assertEqual(sources[0]['set_id'],collection['id'])
   strategy=self.client.post('/api/study-jobs',json={'module':'annual_strategy','parameters':{'project_id':self.project['id'],'source_job_id':id}});self.assertEqual(strategy.status_code,200,strategy.text);sid=strategy.json()['id']
   before=jobs.get(id,True,True);frozen=jobs.get(sid,True)['input'];self.assertEqual(frozen['annual_inputs'],before['input']['annual_inputs'])
   jobs.update(sid,{'queued'},launch_token='staged-strategy');jobs.execute(sid,'staged-strategy');result=jobs.get(sid,True,True)
   self.assertEqual(result['status'],'succeeded',result.get('error'));self.assertEqual(result['name'],collection['name']+'_策略6');self.assertTrue(result['result']['recommendations'])
   self.assertGreater(result['result']['baseline']['expected_energy_deficit_kwh'],result['result']['verified']['expected_energy_deficit_kwh'])
   self.assertEqual(jobs.get(id,True,True),before)
   self.assertEqual(len(self.client.get('/api/study-jobs/'+sid+'/annual-samples').json()),1)
   first=self.client.get('/api/study-jobs',params={'project_id':self.project['id'],'limit':1}).json();second=self.client.get('/api/study-jobs',params={'project_id':self.project['id'],'limit':1,'offset':1}).json();self.assertEqual(first[0]['id'],sid);self.assertEqual(second[0]['id'],id)
 def test_stages_reject_leap_output_year(self):
  hs=[{'stage':s,'year':y} for s,y in [('近期',2028),('中期',2031),('远期',2037)]]
  r=self.client.post('/api/annual-scenarios/backgrounds-staged',json={'project_id':self.project['id'],'csv':self.csv,'horizons':hs});self.assertEqual(r.status_code,422)

 def test_raw_history_cannot_skip_regular_generation(self):
  history=self.client.post('/api/annual-scenarios/backgrounds',json={'project_id':self.project['id'],'name':'历史输入','csv':self.csv})
  self.assertEqual(history.status_code,200)
  response=self.client.post('/api/annual-scenarios/generate-automatic',json={**self.body([]),'background_id':history.json()['id']})
  self.assertEqual(response.status_code,422);self.assertIn('不是按当前方法生成',response.text)
  self.assertEqual(a.read('backgrounds',history.json()['id'])['csv'],history.json()['csv'])

 def test_paper_reproducibility_lineage_and_calendar_validation(self):
  import numpy as np
  from backend.regular_background import generate_regular
  frame,_=a.parse_series(self.csv);before=frame.copy(deep=True)
  first,e=generate_regular(frame,2027);second,_=generate_regular(frame,2027)
  pd.testing.assert_frame_equal(first,second);pd.testing.assert_frame_equal(frame,before)
  self.assertFalse(np.array_equal(first.iloc[:,1:].to_numpy(),frame.iloc[:,1:].to_numpy()))
  self.assertEqual(len(e['selected_historical_days']),365)
  np.testing.assert_allclose(np.asarray(e['month_state_frequency']).sum(axis=1),1)
  np.testing.assert_allclose(np.asarray(e['month_state_transition']).sum(axis=2),1)
  with self.assertRaisesRegex(ValueError,'不完整'):generate_regular(frame.iloc[:720],2027)
  leap=pd.DataFrame({'timestamp':pd.date_range('2024-01-01',periods=8784,freq='h'),'load_kw':100.,'wind_kw':20.,'pv_kw':0.})
  with self.assertRaisesRegex(ValueError,'闰年'):generate_regular(leap,2027)
  result,meta=generate_regular(leap,2027,drop_feb29=True)
  self.assertEqual(len(result),8760);self.assertEqual(meta['removed_leap_hours'],24);self.assertEqual(len(leap),8784)
