"""Generate three explicit planning-horizon backgrounds from historical input."""
import calendar
import hashlib
import uuid
from contextlib import closing
from datetime import datetime
from typing import Literal
from fastapi import APIRouter,HTTPException
from pydantic import Field,model_validator
from backend import annual_scenarios as a
from backend.workspace import project_record

router=APIRouter(prefix='/api/annual-scenarios')
class Horizon(a.Strict):
 stage:Literal['近期','中期','远期']
 year:int=Field(ge=2000,le=2200)
 growth:float=Field(0,ge=-.9,le=5)
 wind_scale:float=Field(1,ge=0,le=10)
 pv_scale:float=Field(1,ge=0,le=10)
 noise:float=Field(0,ge=0,le=0) # Legacy field: paper method has no independent hourly noise.
class StagedInput(a.Strict):
 project_id:str
 csv:str=Field(min_length=10,max_length=12000000)
 horizons:list[Horizon]=Field(min_length=3,max_length=3)
 seed:int=Field(42,ge=0,le=2147483647)
 source:dict=Field(default_factory=dict)
 resample_hourly:bool=False
 drop_feb29:bool=False
 solar_start_hour:int=Field(6,ge=0,le=23)
 solar_end_hour:int=Field(20,ge=1,le=24)
 @model_validator(mode='after')
 def stages(self):
  if self.solar_end_hour<=self.solar_start_hour:raise ValueError('光伏日间终止小时必须晚于起始小时')
  if [h.stage for h in self.horizons]!=['近期','中期','远期']:raise ValueError('须按近期、中期、远期顺序设置三个阶段')
  if not self.horizons[0].year<self.horizons[1].year<self.horizons[2].year:raise ValueError('阶段年份必须依次递增')
  if any(calendar.isleap(h.year) for h in self.horizons):raise ValueError('8760小时背景请选择非闰水平年，避免静默截断闰日')
  return self

@router.post('/backgrounds-staged')
def generate_staged(req:StagedInput):
 try:
  from backend.regular_background import generate_regular,VERSION
  import json
  from pathlib import Path
  algorithm_source=json.loads(Path(__file__).with_name("paper_background_source.json").read_text(encoding="utf-8"))
  project=project_record(req.project_id);frame,minutes=a.parse_series(req.csv)
  if minutes==15:
   if not req.resample_hourly:raise ValueError('请确认将15分钟历史功率聚合为小时平均功率')
   if frame.timestamp.iloc[0].minute!=0:raise ValueError('15分钟历史须从整点开始')
   if len(frame)%4:raise ValueError('15分钟历史数据须覆盖完整小时')
   frame=frame.set_index('timestamp').resample('1h',origin=frame.timestamp.iloc[0]).mean().reset_index()
  history_sha=hashlib.sha256(req.csv.encode()).hexdigest()
  results=[]
  for h in req.horizons:
   generated,evidence=generate_regular(frame,h.year,req.seed,req.drop_feb29,req.solar_start_hour,req.solar_end_hour)
   generated['load_kw']*=1+h.growth
   generated['wind_kw']*=h.wind_scale
   generated['pv_kw']*=h.pv_scale
   csv=generated.to_csv(index=False);checked,step=a.parse_series(csv)
   if len(checked)!=8760 or step!=60:raise ValueError('阶段生成未形成连续8760小时')
   results.append(dict(project_id=req.project_id,name=f'常规场景_{h.year}_{h.stage}',stage=h.stage,planning_year=h.year,csv=csv,raw_source_csv=req.csv,source=req.source,source_sha256=history_sha,output_sha256=hashlib.sha256(csv.encode()).hexdigest(),input_role='historical_sequence',output_role='generated_regular',parameters=h.model_dump()|{'seed':req.seed},method='existing_model_output',algorithm_version=VERSION,algorithm_source=algorithm_source,generation_evidence=evidence,scope='历史风光荷联合日型聚类、月度马尔可夫状态转移、连续性选日、月度能量及净负荷重平衡、分位映射与日边界平滑；阶段增长/装机系数为显式工程假设，未经地区预测精度认证',**a.time_summary(checked)))
  with closing(a.db()) as c,c:
   c.execute('BEGIN IMMEDIATE')
   if project_record(req.project_id)['revision']!=project['revision']:raise ValueError('工程已变化，请重新生成')
   for result in results:
    result.update(id=uuid.uuid4().hex,version=1,created=datetime.now().isoformat(timespec='seconds'),object_type='backgrounds')
    c.execute('INSERT INTO probability_artifacts VALUES(?,?,?,?,?,0,?)',(result['id'],1,'backgrounds',req.project_id,result['created'],a.encode(result)))
  return {'backgrounds':[{k:v for k,v in r.items() if k not in ('csv','raw_source_csv','generation_evidence')} for r in results]}
 except (ValueError,TypeError,KeyError) as e:raise HTTPException(422,str(e))
