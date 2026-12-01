"""Immutable 36-hour operating inputs, independent of annual research sequences."""
from contextlib import closing
from datetime import datetime
import hashlib, io, json, uuid
import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Literal
from backend.workspace import connection, project_record, scenario_record

router = APIRouter(prefix='/api/operating-scenarios')
DURATION_HOURS = 36

def window(csv, start=None, resample=False):
    frame = pd.read_csv(io.StringIO(csv))
    if list(frame) != ['timestamp', 'load_kw', 'wind_kw', 'pv_kw']:
        raise ValueError('请先通过数据导入标准化四列风光荷数据')
    times = pd.to_datetime(frame.timestamp, errors='raise')
    if len(times) < 2 or times.isna().any() or times.dt.tz is not None:
        raise ValueError('时间轴须至少包含两个有效本地时间')
    delta = times.diff().iloc[1:]
    minutes = delta.iloc[0].total_seconds()/60
    if minutes not in (15, 60) or not delta.eq(pd.Timedelta(minutes=minutes)).all():
        raise ValueError('数据须连续、升序、无重复，支持15分钟或1小时采样')
    values = frame.iloc[:, 1:].apply(pd.to_numeric, errors='raise')
    if not np.isfinite(values.to_numpy()).all() or (values < 0).any().any():
        raise ValueError('风光荷功率须为有限非负数')
    begin = pd.Timestamp(start) if start else times.iloc[0]
    if begin.tzinfo is not None or not times.eq(begin).any():
        raise ValueError('起点必须是原始数据中的有效时间戳')
    end = begin + pd.Timedelta(hours=DURATION_HOURS)
    selected = frame.loc[(times >= begin) & (times < end)].copy()
    count = int(DURATION_HOURS*60/minutes)
    if len(selected) != count:
        raise ValueError(f'所选窗口不足36小时：需要{count}个{int(minutes)}分钟样本')
    selected.iloc[:, 1:] = values.loc[selected.index].to_numpy()
    selected.index = pd.DatetimeIndex(times.loc[selected.index])
    conversion = None
    if minutes == 15:
        if not resample:
            raise ValueError('当前平衡求解器只支持小时步长；请明确同意将144个15分钟区间功率聚合为36个小时平均功率')
        selected = selected.iloc[:, 1:].resample('1h', origin=begin).mean()
        conversion = {'method': 'interval_power_mean', 'input_step_minutes': 15, 'output_step_minutes': 60, 'input_samples': 144}
        minutes = 60
    else:
        selected = selected.iloc[:, 1:]
    selected.insert(0, 'timestamp', selected.index.strftime('%Y-%m-%d %H:%M:%S'))
    output = selected.to_csv(index=False)
    return {'csv': output, 'start_time': str(begin), 'end_boundary': str(end), 'duration_hours': 36,
            'time_step_minutes': 60, 'sample_count': len(selected), 'conversion': conversion,
            'source_sha256': hashlib.sha256(csv.encode()).hexdigest()}

class WindowInput(BaseModel):
    csv: str = Field(min_length=10, max_length=12000000)
    start_time: str | None = None
    resample_hourly: bool = False

class ScenarioInput(WindowInput):
    project_id: str
    name: str = Field(min_length=1, max_length=80)
    scenario_type: Literal['normal', 'extreme']
    source: dict = Field(default_factory=dict)
    source_csv: str | None = Field(None, max_length=12000000)
    network: dict | None = None
    fault_mode: Literal['none', 'manual', 'random'] = 'none'
    failed_lines: list[int] = Field(default_factory=list)
    stages: list[dict] = Field(default_factory=list)
    random_scenario_id: str | None = None
    generation: dict = Field(default_factory=dict)

def db():
    c = connection()
    c.execute('CREATE TABLE IF NOT EXISTS operating_scenarios(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, created TEXT NOT NULL, payload TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS historical_inputs(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, payload TEXT NOT NULL)')
    return c

def record(identifier):
    with closing(db()) as c, c:
        row = c.execute('SELECT payload FROM operating_scenarios WHERE id=?', (identifier,)).fetchone()
    if not row: raise HTTPException(404, '36小时运行场景不存在')
    return json.loads(row[0])

@router.post('/preview')
def preview(req: WindowInput):
    try: return window(req.csv, req.start_time, req.resample_hourly)
    except (ValueError, TypeError, KeyError) as e: raise HTTPException(422, str(e))

@router.post('')
def create(req: ScenarioInput):
    try:
        project = project_record(req.project_id)
        if req.network is not None:
            from backend.network_data import Network
            req.network = Network.model_validate(req.network).model_dump()
        value = window(req.csv, req.start_time, req.resample_hourly)
        input_count = len(pd.read_csv(io.StringIO(req.csv)))
        if input_count != (144 if value['conversion'] else 36):
            raise ValueError('创建场景前须显式预览并选取完整36小时窗口，不能隐式截取历史数据')
        if not req.name.strip(): raise ValueError('场景名称不能为空')
        if req.scenario_type == 'normal' and (req.fault_mode != 'none' or req.failed_lines or req.stages or req.random_scenario_id):
            raise ValueError('常规运行场景不附加灾害故障')
        active = {line['line'] for line in (req.network or {}).get('lines', []) if line.get('status') == 1}
        if req.fault_mode == 'manual' and not active: raise ValueError('线路故障需要真实网架')
        ends = [s.get('end_hour') for s in req.stages]
        if ends and (any(type(e) is not int or e <= 0 or e > 36 for e in ends) or ends != sorted(set(ends)) or ends[-1] != 36):
            raise ValueError('阶段必须按小时严格递增且覆盖[0,36)')
        names = [s.get('name', '').strip() for s in req.stages]
        if any(not n for n in names) or len(names) != len(set(names)): raise ValueError('阶段名称须非空且唯一')
        req.stages = [dict(name=s['name'].strip(), end_hour=s['end_hour'], grid_ratio=s.get('grid_ratio', 1), emergency_ratio=s.get('emergency_ratio', 1), failed_lines=s.get('failed_lines', [])) for s in req.stages]
        schedule = []
        start = 0
        for stage in req.stages or [{'end_hour': 36, 'failed_lines': req.failed_lines}]:
            for key in ('grid_ratio', 'emergency_ratio'):
                ratio = stage.get(key, 1)
                if not isinstance(ratio, (int, float)) or not np.isfinite(ratio) or not 0 <= ratio <= 1: raise ValueError('阶段资源比例须为0至1')
            ids = stage.get('failed_lines', [])
            if len(ids) != len(set(ids)) or not set(ids) <= active: raise ValueError('故障线路重复或不属于当前投运网架')
            schedule.extend({'line': line, 'start_hour': start, 'end_hour': stage['end_hour']} for line in ids)
            start = stage['end_hour']
        if req.fault_mode != 'manual' and (req.failed_lines or any(s.get('failed_lines') for s in req.stages)):
            raise ValueError('仅手动故障方式可携带线路故障')
        if req.fault_mode != 'random' and req.random_scenario_id: raise ValueError('故障方式与随机场景不一致')
        random = None
        if req.fault_mode == 'random':
            if not req.random_scenario_id: raise ValueError('请选择随机故障场景')
            random = scenario_record(req.random_scenario_id)
            if random['project_id'] != req.project_id: raise ValueError('随机故障必须属于当前工程')
            axis = pd.to_datetime([r['timestamp'] for r in random['capacity']])
            target = pd.to_datetime(pd.read_csv(io.StringIO(value['csv'])).timestamp)
            if len(axis) != 36 or not np.array_equal(axis.to_numpy(), target.to_numpy()): raise ValueError('随机故障须与36小时源荷时间轴完全对齐')
        value.update(id=uuid.uuid4().hex, project_id=req.project_id, name=req.name.strip(), scenario_type=req.scenario_type,
                     source=req.source, source_dataset_id=req.source.get('dataset_id'), network=req.network,
                     fault_mode=req.fault_mode, failed_lines=req.failed_lines, stages=req.stages, fault_schedule=schedule,
                     random_scenario_id=req.random_scenario_id, random_snapshot=random, version=1, generation=req.generation,
                     created=datetime.now().isoformat(timespec='seconds'), project_revision=project['revision'], algorithm='operating-window.v1')
        with closing(db()) as c, c:
            if req.source_csv:
                source_id = hashlib.sha256((req.project_id + req.source_csv).encode()).hexdigest()
                c.execute('INSERT OR IGNORE INTO historical_inputs VALUES(?,?,?)', (source_id, req.project_id, json.dumps({'csv': req.source_csv, 'source': req.source}, ensure_ascii=False)))
                value['historical_input_id'] = source_id
            c.execute('INSERT INTO operating_scenarios VALUES(?,?,?,?)', (value['id'], req.project_id, value['created'], json.dumps(value, ensure_ascii=False, allow_nan=False)))
        return value
    except (ValueError, TypeError, KeyError) as e: raise HTTPException(422, str(e))

@router.get('')
def listing(project_id: str):
    project_record(project_id)
    with closing(db()) as c, c:
        return [json.loads(r[0]) for r in c.execute('SELECT payload FROM operating_scenarios WHERE project_id=? ORDER BY created DESC', (project_id,))]

@router.get('/{identifier}')
def get(identifier: str): return record(identifier)

@router.get('/{identifier}/source')
def original_input(identifier: str):
    item = record(identifier)
    with closing(db()) as c:
        row = c.execute('SELECT payload FROM historical_inputs WHERE id=? AND project_id=?', (item.get('historical_input_id'), item['project_id'])).fetchone()
    if not row: raise HTTPException(404, '该场景未保存独立原始历史输入')
    return json.loads(row[0])

class LineFaultInput(WindowInput):
    network: dict
    line_ids: list[int] = Field(min_length=1, max_length=200)
    rate_per_hour: float = Field(ge=0, le=10)
    repair_hours: int = Field(ge=1, le=36)
    seed: int = Field(ge=0, le=2147483647)

@router.post('/line-faults')
def line_faults(req: LineFaultInput):
    try:
        value = window(req.csv)
        if len(pd.read_csv(io.StringIO(req.csv))) != 36: raise ValueError('请先选择36小时场景输入')
        active = {line['line'] for line in req.network.get('lines', []) if line.get('status') == 1}
        if len(req.line_ids) != len(set(req.line_ids)) or not set(req.line_ids) <= active: raise ValueError('只能抽样当前投运的真实线路')
        rng = np.random.default_rng(req.seed)
        probability = float(-np.expm1(-req.rate_per_hour))
        recovery = {line: 0 for line in req.line_ids}
        states = []
        for hour in range(36):
            failed = []
            for line in req.line_ids:
                if hour >= recovery[line] and rng.random() < probability: recovery[line] = hour + req.repair_hours
                if hour < recovery[line]: failed.append(line)
            states.append(failed)
        stages = []
        for hour, ids in enumerate(states):
            if stages and stages[-1]['failed_lines'] == ids: stages[-1]['end_hour'] = hour + 1
            else: stages.append({'name': f'状态阶段{len(stages)+1}', 'end_hour': hour+1, 'grid_ratio': 1, 'emergency_ratio': 1, 'failed_lines': ids})
        return {'stages': stages, 'states': states, 'parameters': req.model_dump(exclude={'csv','network'}), 'probability_per_hour': probability, 'algorithm': 'continuous-line-fault-repair.v1', 'scope': '用户给定恒定失效率下的连续故障修复抽样；沿用1-exp(-λ)转移概率，不代表已校准的地区灾害概率', 'time_axis': {k: value[k] for k in ('start_time','end_boundary','duration_hours','time_step_minutes')}}
    except (ValueError, TypeError, KeyError) as e: raise HTTPException(422, str(e))
