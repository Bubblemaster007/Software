import importlib,io,json,unittest,zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend import annual_scenarios as a

class AnnualResultTests(unittest.TestCase):
 def setUp(self):
  self.temp=TemporaryDirectory();self.root=Path(self.temp.name);(self.root/'data').mkdir()
  app=importlib.import_module('backend.app');ws=importlib.import_module('backend.workspace')
  self.patches=[patch.object(ws,'ROOT',self.root),patch.object(app,'DATA',self.root/'data')]
  for p in self.patches:p.start()
  self.client=TestClient(app.app);self.project=self.client.post('/api/projects',json={'name':'隔离成果'}).json()
  self.collection=a.save('sets',{'project_id':self.project['id'],'name':'年度【大风】_近期','samples':[]})
  self.db=app.db
  with self.db() as c,c:
   for id,extra in [('base',{}),('strategy',{'annual_strategy':True,'applied_strategy_ids':[1,2,3]}),('old',{'set_id':None})]:
    payload={'id':id,'created':'2026-12-01','project_id':self.project['id'],'set_id':self.collection['id'],'model':'aggregate','metrics':{'max_power_deficit_kw':1},'rows':[{'timestamp':'2027-01-01','load_kw':20}],**extra}
    c.execute('INSERT INTO runs VALUES(?,?,?)',(id,payload['created'],json.dumps(payload)))
 def tearDown(self):
  for p in reversed(self.patches):p.stop()
  self.temp.cleanup()
 def test_all_annual_results_names_and_only_real_strategy_ids(self):
  rows=self.client.get('/api/annual-results',params={'project_id':self.project['id']}).json();self.assertEqual(len(rows),2)
  names={r['id']:r['name'] for r in rows};self.assertEqual(names['base'],'年度【大风】_近期');self.assertEqual(names['strategy'],'年度【大风】_近期_策略1、2、3')
 def test_selected_csv_archive_and_project_isolation(self):
  body={'project_id':self.project['id'],'ids':['base','strategy']};r=self.client.post('/api/annual-results/export',json=body);self.assertEqual(r.status_code,200)
  with zipfile.ZipFile(io.BytesIO(r.content)) as z:
   self.assertEqual(len(z.namelist()),2);self.assertTrue(all(n.endswith('.csv') for n in z.namelist()));self.assertTrue(all('load_kw' in z.read(n).decode('utf-8-sig') for n in z.namelist()))
  for ids in [['base','base'],['old'],['missing']]:self.assertEqual(self.client.post('/api/annual-results/export',json={**body,'ids':ids}).status_code,422)
  other=self.client.post('/api/projects',json={'name':'其他工程'}).json();self.assertEqual(self.client.post('/api/annual-results/export',json={**body,'project_id':other['id']}).status_code,422)
