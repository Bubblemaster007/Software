import io
import pandas as pd
from backend.test_scenario_configuration import ScenarioConfigurationTests
from backend.operating_scenarios import window

class OperatingScenarioTests(ScenarioConfigurationTests):
    def setUp(self):
        super().setUp()
        self.csv = pd.DataFrame({'timestamp': pd.date_range('2023-01-01', periods=72, freq='h'), 'load_kw': [100+i%4 for i in range(72)], 'wind_kw': 0, 'pv_kw': 0}).to_csv(index=False)
        self.project = self.client.post('/api/projects', json={'name':'36小时隔离验证','state':{}}).json()

    # Inherited 2-hour fixtures verify legacy APIs separately, not through this subclass.
    def create(self, **extra):
        payload = dict(project_id=self.project['id'], name='独立场景', scenario_type='normal', csv=window(self.csv)['csv'], source_csv=self.csv, network=self.network)
        payload.update(extra)
        return self.client.post('/api/operating-scenarios', json=payload)

    def test_window_end_boundary_and_original(self):
        value = window(self.csv, '2023-01-01 05:00')
        self.assertEqual(value['sample_count'], 36)
        self.assertEqual(value['end_boundary'], '2023-01-02 17:00:00')
        self.assertEqual(pd.read_csv(io.StringIO(value['csv'])).timestamp.iloc[-1], '2023-01-02 16:00:00')
        self.assertEqual(len(pd.read_csv(io.StringIO(self.csv))),72)

    def test_quarter_hour_requires_explicit_aggregation(self):
        raw=pd.DataFrame({'timestamp':pd.date_range('2023-01-01',periods=144,freq='15min'),'load_kw':range(144),'wind_kw':0,'pv_kw':0}).to_csv(index=False)
        with self.assertRaisesRegex(ValueError,'明确同意'): window(raw)
        value=window(raw,resample=True)
        data=pd.read_csv(io.StringIO(value['csv']))
        self.assertEqual(len(data),36)
        self.assertEqual(data.load_kw.iloc[0],1.5)
        self.assertAlmostEqual(data.load_kw.sum(),sum(range(144))*.25)

    def test_reject_short_gaps_and_invalid_stages(self):
        with self.assertRaisesRegex(ValueError,'不足36小时'):window('\n'.join(self.csv.splitlines()[:36]))
        with self.assertRaises(ValueError):window(self.csv.replace('2023-01-01 05:00:00','2023-01-01 06:00:00'))
        response=self.create(scenario_type='extreme',fault_mode='manual',stages=[{'name':'越界','end_hour':37,'failed_lines':[300]}])
        self.assertEqual(response.status_code,422)
        self.assertEqual(self.create(fault_mode='manual',failed_lines=[300]).status_code,422)

    def test_frozen_scene_fault_recovery_and_archive(self):
        response=self.create(scenario_type='extreme',fault_mode='manual',stages=[{'name':'故障','end_hour':5,'failed_lines':[300]},{'name':'恢复','end_hour':36,'failed_lines':[]}])
        self.assertEqual(response.status_code,200,response.text)
        scene=response.json()
        result=self.calculate(csv=scene['csv'],project_id=self.project['id'],project_revision=1,operating_scenario_id=scene['id'],operating_condition='extreme',model='case33',stages=scene['stages'])
        self.assertTrue(result['network_details'][4]['lines'][1]['failed'])
        self.assertFalse(result['network_details'][5]['lines'][1]['failed'])
        self.assertGreater(result['rows'][4]['power_deficit_kw'],0)
        self.assertAlmostEqual(result['rows'][5]['power_deficit_kw'],0,places=3)
        self.assertEqual(result['metrics']['extreme_event_hours'],36)
        self.assertEqual(result['operating_scenario_snapshot']['id'],scene['id'])
        self.assertEqual(result['parameters']['grid_channel_kw'],1000)
        self.assertEqual(self.client.get('/api/operating-scenarios/'+scene['id']+'/source').json()['csv'],self.csv)
        bad=self.client.post('/api/balance',json={'csv':scene['csv'].replace(',100,',',999,'),'parameters':self.parameters,'project_id':self.project['id'],'project_revision':1,'network':self.network,'operating_scenario_id':scene['id'],'operating_condition':'extreme'})
        self.assertEqual(bad.status_code,422)

    def test_random_real_lines_have_36_states(self):
        payload={'csv':window(self.csv)['csv'],'network':self.network,'line_ids':[300],'rate_per_hour':10,'repair_hours':3,'seed':42}
        a=self.client.post('/api/operating-scenarios/line-faults',json=payload)
        self.assertEqual(a.status_code,200,a.text)
        b=self.client.post('/api/operating-scenarios/line-faults',json=payload)
        self.assertEqual(a.json(),b.json())
        self.assertEqual(len(a.json()['states']),36)
        self.assertEqual(a.json()['stages'][-1]['end_hour'],36)
        self.assertTrue(all(ids==[300] for ids in a.json()['states']))
        payload['line_ids']=[999]
        self.assertEqual(self.client.post('/api/operating-scenarios/line-faults',json=payload).status_code,422)

    def test_strategy_derives_a_new_frozen_scene(self):
        scene=self.create(scenario_type='extreme').json()
        baseline=self.calculate(csv=scene['csv'],project_id=self.project['id'],project_revision=1,operating_scenario_id=scene['id'],operating_condition='extreme')
        response=self.client.post('/api/strategy-evaluation',json={'source_run_id':baseline['id'],'parameters':self.parameters,'wind_scale':1.1})
        self.assertEqual(response.status_code,200,response.text)
        derived=self.client.get('/api/runs/'+response.json()['run_id']).json()
        frozen=derived['operating_scenario_snapshot']
        self.assertNotEqual(frozen['id'],scene['id'])
        self.assertEqual(frozen['generation']['parent_operating_scenario_id'],scene['id'])
        self.assertEqual(derived['metrics']['extreme_event_hours'],36)
        self.assertEqual(self.client.get('/api/operating-scenarios/'+scene['id']).json(),scene)

    def test_new_scenes_are_in_database_backup(self):
        import zipfile,json
        scene=self.create().json()
        response=self.client.get('/api/backup')
        self.assertEqual(response.status_code,200,response.text[:100] if response.status_code!=200 else '')
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            counts=json.loads(archive.read('manifest.json'))['table_counts']
        self.assertEqual(counts['operating_scenarios'],1)
        self.assertEqual(counts['historical_inputs'],1)

# Avoid running legacy parent tests with a different input fixture.
for _name in list(ScenarioConfigurationTests.__dict__):
    if _name.startswith('test_') and _name not in OperatingScenarioTests.__dict__:
        setattr(OperatingScenarioTests, _name, None)
