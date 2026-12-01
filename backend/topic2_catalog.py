"""Expose actual integration coverage instead of equating copied files with working features."""
from pathlib import Path
from backend.workspace import ROOT

CAPABILITIES=[
 ('源荷分解与多水平年背景','/api/source-studies','integrated','请准备年度历史源荷，设置增长与波动参数后生成水平年序列','load_uncertainty_model.py;renewable_uncertainty_model.py;annual_background_generator.py'),
 ('源荷耦合与压力窗口','/api/source-analysis','integrated','窗口评分映射不是灾害发生概率','source_load_coupling.py;src/chapter3/extreme_generator_adapter.py'),
 ('设备故障与连续修复','/api/scenarios/faults; /api/scenarios/sequential','integrated','参数由用户假设，尚需区域校准','topic2_remaining_code/fault_probability_model.py;src/chapter3/sequential_resource_states.py'),
 ('工况耦合与事件嵌入','/api/production-sequences','integrated','故障场景与事件时间轴须一致','topic2_remaining_code/coupled_condition_builder.py;topic2_remaining_code/annual_sequence_embedder.py'),
 ('平衡与分阶段指标','/api/balance; /api/random-balance','integrated','交互IEEE33限168小时，汇总模型限8760小时；随机统计是条件样本结果','src/chapter4/power_energy_balance.py;src/chapter4/case33_network_balance.py;phase_balance_analysis/src/phase_metrics.py'),
 ('八项提升策略','/api/strategy-evaluation','integrated','请根据触发原因调整资源，并通过时序复算核实效果；移动资源行程需另行核实','topic2_remaining_code/strategy_trigger.py'),
 ('源储配置试算与复核','/api/planning; /api/plans/{id}/verify','simplified','适用于单阶段枚举试算；多阶段与机会约束请使用联合配置工作区','topic2_remaining_code/resilience_reliability_planner.py'),
 ('SC-RCRB场景模型','待补冻结成果后接入','awaiting_artifacts','请先准备模型权重、候选场景库及评估配置，当前暂不可计算','src/chapter3/current_paper_adapter.py;ExtremeScene_extreme_generation_package_clean_20260706_133018/code'),
 ('原生年度网络下游','/api/native-jobs','integrated','独立后台任务支持8760小时及原生天气、事件、容量和故障字段；固定IEEE33和测试故障率，未认证SC-RCRB','src/chapter3/current_paper_adapter.py;scripts/run_paper_reference_case33.py'),
 ('拓扑与敏感性分析','研究脚本','research_only','请先导入工程拓扑；此项暂不可直接提交计算','src/chapter3/lankao_topology_adapter.py;scripts/run_paper_reference_case33.py')
]
def catalog():
 return [{'name':name,'endpoint':endpoint,'status':status,'scope':scope,'sources':sources.split(';'),'source_present':all((ROOT/'vendor/topic2'/p).exists() for p in sources.split(';'))} for name,endpoint,status,scope,sources in CAPABILITIES]
