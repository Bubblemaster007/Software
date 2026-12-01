"""Annual portfolio optimization using only a selected set and saved engineering data."""
from datetime import datetime
from fastapi import APIRouter, HTTPException
from backend.annual_scenarios import Strict, read
from backend.engineering import Inventory, inventory_snapshot
from backend.workspace import project_record
from backend.scenario_specialties import AnnualDesignReference

router = APIRouter(prefix='/api/annual-portfolios')


class PortfolioSelection(Strict):
    project_id: str
    set_id: str


def freeze_selection(req):
    from backend.app import Parameters, NetworkParameters
    from backend.study_jobs import Submission, freeze
    project = project_record(req.project_id)
    collection = read('sets', req.set_id)
    if collection['project_id'] != req.project_id:
        raise ValueError('年度联合场景不属于当前工程')
    state = project.get('state', {})
    if not state.get('network'):
        raise ValueError('请先在数据准备中导入并保存电网模型')
    engineering = inventory_snapshot(req.project_id)
    inventory = Inventory.model_validate(engineering['inventory'])
    resources = [a for a in inventory.sources + inventory.storage if not a.existing and a.available]
    if not resources:
        raise ValueError('数据准备中尚无可用的待建电源或储能，请先保存待建资源及容量上限，再返回选择年度联合场景')
    if len(resources) > 40:
        raise ValueError('当前年度配置最多支持40个待建资源，请在数据准备中核对台账')
    candidates = []
    for asset in resources:
        power = getattr(asset, 'rated_kw', getattr(asset, 'power_kw', 0))
        if power <= 0 or hasattr(asset, 'energy_kwh') and asset.energy_kwh <= 0:
            raise ValueError(f'请在数据准备中补齐待建资源{asset.name}的正功率/储能容量上限')
        candidates.append(dict(asset_id=asset.id, sizing_mode='continuous', capex_yuan=0,
                               power_capex_yuan=0, energy_capex_yuan=0,
                               minimum_power_fraction=.0001, maximum_power_fraction=1,
                               minimum_energy_fraction=.0001, maximum_energy_fraction=1,
                               minimum_duration_hours=0,
                               provenance='读取已保存待建资源，以台账容量为上限自动连续定容；功率与储能能量独立决策'))
    loads = [a for a in inventory.loads if a.existing and a.available and a.peak_kw > 0]
    if not loads:
        raise ValueError('请先在数据准备中保存参与计算的实际负荷')
    protected = sorted({a.load_class for a in loads if a.minimum_supply_ratio > 0 and a.target_hours > 0})
    if not protected:
        raise ValueError('请在数据准备中保存负荷的最低保供比例和保供时长')
    if 'grid_channel_kw' not in state.get('parameters', {}):
        raise ValueError('请先在数据准备的资源参数中保存外部供电容量，离网工程请明确保存为0')
    resource_params = Parameters.model_validate(state['parameters'])
    placement = NetworkParameters.model_validate(state.get('networkParameters', {}))

    def shares(assets, field):
        weights = {a.id: getattr(a, field) for a in assets if a.available and getattr(a, field) > 0 and (a.existing or a.id in {r.id for r in resources})}
        total = sum(weights.values())
        return {key: value / total for key, value in weights.items()} if total else {}

    # Each aggregate curve is allocated once, with the rule frozen for review.
    ref = AnnualDesignReference(set_id=req.set_id, load_shares=shares(loads, 'peak_kw'),
                               wind_shares=shares([a for a in inventory.sources if a.kind == '风电'], 'rated_kw'),
                               pv_shares=shares([a for a in inventory.sources if a.kind == '光伏'], 'rated_kw'),
                               initial_state_provenance='读取已保存储能SOC、资源燃料和设备可用状态；每个独立年度从台账初态开始')
    year = collection.get('planning_year')
    if year is None:
        if not collection.get('samples'):
            raise ValueError('年度联合场景没有年度样本，请先重新生成')
        first = read('samples', collection['samples'][0]['id'], collection['samples'][0]['version'])
        year = max(2020, datetime.fromisoformat(first['start_time']).year)
    params = dict(name=('年度源储配置 · ' + collection['name'])[:100], non_economic=True,
                  base=dict(project_id=req.project_id, project_revision=project['revision'],
                            engineering_revision=engineering['revision'], steps=24, step_hours=1,
                            grid_available_kw=[resource_params.grid_channel_kw],
                            voltage_min_pu=placement.voltage_min_pu, voltage_max_pu=placement.voltage_max_pu,
                            branch_limit_kva=state.get('branchLimit', 5000), time_limit_seconds=60),
                  candidates=candidates, stages=[dict(name=collection.get('stage') or '场景对应阶段', year=year, duration_years=1)],
                  scenarios=[dict(id='annual_adapter', weight=1)], protected_classes=protected,
                  required_probability=1, target_policy='every_step', risk_scope='all_periods',
                  wall_time_seconds=600, relative_gap=.001)
    try:
        frozen = freeze(Submission(module='investment', parameters=params, annual_design_reference=ref))
    except ValueError as error:
        raise ValueError('无法完成该年度场景配置：' + str(error)) from error
    frozen['specialty_scenario']['automatic_portfolio'] = {
        'method': 'annual-portfolio.saved-engineering.v1', 'set_id': req.set_id,
        'candidate_ids': [a.id for a in resources], 'required_probability': 1,
        'allocation_rule': '负荷按已存峰值、风光按参与设备额定功率占比分配；全部待建可用源储自动纳入，原台账不修改',
        'objective': '满足选定集合全部年度样本的保供目标，最小化投运设备数与功率/能量归一化比例之和',
        'capacity_rule': '台账为容量上限，连续比例0.0001—1；储能功率与能量分别求解',
    }
    return frozen


@router.post('/submit')
def submit(req: PortfolioSelection):
    from backend.study_jobs import enqueue
    try:
        frozen = freeze_selection(req)
        if project_record(req.project_id)['revision'] != frozen['project']['revision']:
            raise ValueError('工程在生成期间变化，请重新选择计算')
        if inventory_snapshot(req.project_id)['revision'] != frozen['engineering']['revision']:
            raise ValueError('台账在生成期间变化，请重新选择计算')
        return enqueue(frozen)
    except (ValueError, KeyError, TypeError) as error:
        raise HTTPException(422, str(error))
