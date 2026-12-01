"""Export real saved example evidence, refusing to label partial coverage as annual."""
import json,sys,urllib.request,html,zipfile,hashlib
from pathlib import Path
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parent))
import alashankou_example as a

def download(url,path):
 with urllib.request.urlopen(a.BASE+url,timeout=180) as response,path.open('wb') as stream:
  while block:=response.read(1024*1024):stream.write(block)

def main():
 m=json.loads(a.MANIFEST.read_text(encoding='utf-8'));p=a.api('/api/projects/'+m['project_id'])
 results={}
 keys=['annual_baseline','event_baseline','event_design_grid_confirmed','event_after','disaster','restoration','annual_after_1','annual_after_2']
 for key in keys:
  j=a.api('/api/study-jobs/'+m['jobs'][key]+'?include_result=true')
  if j['status'] in ('queued','running','cancel_requested'):raise RuntimeError(key+'仍在运行，不能声明流程完成')
  if not j.get('result'):raise RuntimeError(key+'无真实结果')
  if key.startswith('annual_after_'):
   assert j['result']['coverage']['completed_steps']==8760
   assert j['result']['coverage']['calendar_year_complete']
   assert len(j['result']['windows'])==53
  results[key]=j
  a.dump(a.OUT/(key+'.json'),j)
  download('/api/study-jobs/'+j['id']+'/download',a.OUT/(key+'_冻结输入及结果.json'))
  download('/api/study-jobs/'+j['id']+'/csv',a.OUT/(key+'_结果.csv'))
  if key.startswith('annual_after_') or key=='event_design_grid_confirmed':
   download('/api/study-jobs/'+j['id']+'/report',a.OUT/(key+'_报告.html'))
 a.dump(a.OUT/'当前工程.json',p)
 a.dump(a.OUT/'当前台账.json',a.api('/api/engineering/projects/'+p['id']))
 a.dump(a.OUT/'年度样本集合.json',a.api('/api/annual-scenarios/sets/'+m['set_id']))
 a.dump(a.OUT/'抽样频率校验.json',a.api('/api/annual-scenarios/sets/'+m['set_id']+'/statistics'))
 for index,ref in enumerate(m['samples'],1):
  download('/api/annual-scenarios/samples/'+ref['id']+'/csv',a.OUT/f'年度输入_样本{index}.csv')
  sample=a.api('/api/annual-scenarios/samples/'+ref['id'])
  a.dump(a.OUT/f'年度样本{index}_事件及线路状态.json',{k:v for k,v in sample.items() if k!='csv'})
 for index,entry in enumerate(results['annual_baseline']['result']['samples'],1):
  download('/api/runs/'+entry['run_id']+'/csv',a.OUT/f'年度基准_样本{index}_8760h.csv')
  download('/api/runs/'+entry['run_id']+'/report',a.OUT/f'年度基准_样本{index}_报告.html')
  r=a.api('/api/runs/'+entry['run_id']);assert len(r['rows'])==8760
 download('/api/effect-evaluations/'+m['evaluation_id']+'/report',a.OUT/'非经济质效评价报告.html')
 download('/api/effect-evaluations/'+m['evaluation_id']+'/csv',a.OUT/'非经济质效评价.csv')
 baseline=results['annual_baseline']['result']['summary'];before=results['event_baseline']['result']['metrics'];after=results['event_after']['result']['metrics'];plan=results['event_design_grid_confirmed']['result']
 annual=[]
 for i in [1,2]:
  j=results['annual_after_'+str(i)];r=j['result'];annual.append({'sample':i,'job_id':j['id'],'task_status':j['status'],'hours':r['coverage']['completed_steps'],'windows':len(r['windows']),'limited_windows':r['limited_windows'],'unsupplied_kwh':r['metrics']['total_unsupplied_energy_kwh'],'maximum_deficit_kw':r['metrics']['maximum_shortage_kw'],'balance_residual_kw':r['metrics']['maximum_balance_residual_kw'],'fuel_kwh_final':r['terminal_state']['initial_source_fuel_kwh']})
 proof={'project_id':p['id'],'source_sha256':m['source_sha256'],'network_nodes':len(p['state']['network']['nodes']),'stored_lines':len(p['state']['network']['lines']),'active_lines':sum(l['status'] for l in p['state']['network']['lines']),'annual_baseline':baseline,'event_before':before,'event_after':after,'selected_assets':plan['selected_assets'],'annual_after':annual,'restoration_goal':results['restoration']['result']['goal_status'],'restoration_clearance':results['restoration']['result']['operational_clearance'],'scope':'年度基准与年度方案复核为不同已声明模型；年度方案采用全年逐设备滚动MILP，36h配置不声称全年全局最优；动态算法未交付，故障概率与设备参数含显式假设。'}
 a.dump(a.OUT/'全流程实际计算核验.json',proof)
 # Verify the exported time series rather than relying only on task labels.
 for i in [1,2]:
  table=pd.read_csv(a.OUT/f'annual_after_{i}_结果.csv')
  assert len(table)==8760 and table.timestamp.nunique()==8760
  assert pd.to_datetime(table.timestamp).diff().iloc[1:].eq(pd.Timedelta(hours=1)).all()
  assert abs(table.total_unsupplied_kw.sum()-annual[i-1]['unsupplied_kwh'])<1e-4
 m['base_url']=a.BASE;m['final_project_revision']=p['revision'];m['verification']='全流程实际计算核验.json';m['entry_url']=a.BASE+'/?project='+p['id'];a.save(m)
 rows='\n'.join(f'| 样本{x["sample"]} | {x["hours"]} | {x["windows"]} | {x["unsupplied_kwh"]:.6f} | {x["task_status"]} / {x["limited_windows"]}个窗口最优性待证 |' for x in annual)
 text=f'''# 阿拉山口2023示例工程使用与验收说明

软件入口：{m['entry_url']}

工程名称：{p['name']}
工程ID：{p['id']}
保留51节点原骨架、50条投运线路和1条常开联络线；原工程及历史结果均未删除。

## 打开与查看

1. 打开上述入口；顶部工程选择应为“{p['name']}”。
2. 数据准备：查看8760小时源荷、阿拉山口51节点骨架及真实保存的示例台账。
3. 场景生成：常规8760背景、10/30/50年假设模板、年度联合集合已保存。种子3有2个年度：一个抽中50年强度组，一个未抽中事件。两样本事件频率不是地区灾害真实发生概率。
4. 平衡分析：年度集合任务中查看“阿拉山口51节点·2年度8760h基准网络平衡”，进入每个真实年度结果/CSV。逐设备年度滚动模式可查看应用方案后的两个年度任务与53个窗口证据。
5. 源储协同配置：打开“阿拉山口36h故障窗口非经济配置·明确30MW外网（非全年最优）”。选中方案已由脚本显式应用为台账版本2，版本1完整保留；版本3将负荷复核目标扩至8760小时。不是查看方案就自动应用。
6. 专项研究：承灾分析打开示例6个扫描结果；黑启动打开末端103节点部分恢复方案。离网稳定只保存运行点交接，不产生假稳定结论。
7. 成果管理/任务管理：下载任务完整快照、CSV及报告；本目录同时提供已导出的文件与操作截图。

## 真实计算结果

- 36小时源荷来自2023-11-28 14:00至2023-11-30 01:00的最大36小时平均净负荷历史窗口，原数值未缩放；“大风/重现期”是叠加压力假设，不认定为该时段实测灾害。
- 故障：线路3在模板第6小时触发，第60小时恢复。年度实际映射为[1589,1643)小时；源荷36小时结束后仍保持故障。
- 36小时基准缺供：{before['total_unsupplied_energy_kwh']/1000:.6f} MWh；显式应用后：{after['total_unsupplied_energy_kwh']/1000:.6f} MWh。最大缺额由{before['maximum_total_unsupplied_kw']/1000:.6f} MW降至{after['maximum_total_unsupplied_kw']/1000:.6f} MW。
- 真正优化得到：节点103柴油机{plan['selected_assets'][0]['power_kw']/1000:.6f} MW；储能未选中，不绘制虚假SOC。候选柴油机上限2 MW、库存可发电量200 MWh；储能上限1.2 MW/20 MWh、SOC55%，均为明确示例条件。
- 年度基准：两年度等权不足时段占比{baseline['loss_of_load_probability']*100:.6f}%，缺供电量样本期望{baseline['expected_energy_deficit_kwh']/1000:.6f} MWh，观测最大缺额{baseline['max_power_deficit_kw']/1000:.6f} MW。仅两年度，不能验证稀有事件风险精度。

| 方案全年复核 | 完整小时 | 提交窗口 | 累计缺供/kWh | 状态与边界 |
| --- | --- | --- | --- | --- |
{rows}

年度复核逐节点P/Q、线性电压、支路容量、构网、燃料和启停约束真实求解；滚动窗口传递状态，未截短8760小时。完整覆盖不代表每个窗口均证明最优；feasible_limit保留真实状态。年度基准另有交流复核，两类模型口径不能混为同一模型差值证明。

黑启动仅授权末端柴油机及L103人工操作：0–5分钟启动，5–10分钟投入L103。结果partially_restored，其他馈线未授权/未恢复；operational_clearance=not_cleared。未获频率/暂态安全许可。

非经济质效评价只采用实际缺供电量、最大缺额和电量供给比例；不把运行模块的研究费用字段解释为工程成本或经济性结论。

## 必须保留的假设与缺口

{chr(10).join('- '+s for s in m['notes'])}

- 全51节点全年联合容量MILP仍受25万变量上限。本工程采用36小时关键窗口配置＋完整年度滚动验证；没有冒称全年联合最优解，也没有绕过上限删网架/截短年度。
- 先前未声明场景网供、从而按默认0MW求解的配置尝试确实不可行；原档案保留。最终有效方案在任务名称和快照中明确30MW外部供电，不隐藏失败结果。
- RiskFirst-TCN在线推理、地区灾害校准、真实动态稳定和完整一二次联合规划继续待交付。

## 文件与复算

`示例工程索引.json`包含全部项目/背景/模板/集合/任务ID及原始假设。`全流程实际计算核验.json`给出真实覆盖和指标。各任务的`冻结输入及结果.json`、8760行CSV、HTML报告可离线查看；后台SQLite保存逐窗口完整轨迹与状态。

`原始工程快照.json`和`原始示例台账.json`保留应用前版本；`显式应用的配置方案.json`保留应用后证据。数据来源与SHA256记录在`数据来源及假设.json`。交付包是数据/证据导出，不声称已有一键导入该包的功能。

复算脚本：`C:/Users/13411/Desktop/software/_work/alashankou_example.py`；导出脚本：`C:/Users/13411/Desktop/software/_work/export_alashankou_example.py`。现有示例用索引续接，避免重复建工程。
'''
 (a.OUT/'示例工程使用与验收说明.md').write_text(text,encoding='utf-8')
 # A simple local index; only actual generated artifacts are linked.
 links=''.join('<li><a href="'+html.escape(f.name,quote=True)+'">'+html.escape(f.name)+'</a></li>' for f in sorted(a.OUT.iterdir()) if f.is_file() and f.suffix!='.zip' and f.name!='交付文件导航.html')
 (a.OUT/'交付文件导航.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>阿拉山口示例工程</title><style>body{font:16px/1.7 sans-serif;max-width:1100px;margin:32px auto;color:#172943}a{color:#245fd6}li{margin:6px 0}pre{white-space:pre-wrap}</style><h1>阿拉山口示例工程</h1><p><a href="'+html.escape(m['entry_url'],quote=True)+'">打开软件中的示例工程</a></p><h2>使用与验收说明</h2><pre>'+html.escape(text)+'</pre><h2>真实文件</h2><ul>'+links+'</ul></html>',encoding='utf-8')
 hashes={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in a.OUT.iterdir() if f.is_file() and f.suffix!='.zip' and f.name!='SHA256.json'};a.dump(a.OUT/'SHA256.json',hashes)
 with zipfile.ZipFile(a.OUT/'阿拉山口示例工程_数据与结果.zip','w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
  for f in sorted(a.OUT.iterdir()):
   if f.is_file() and f.suffix!='.zip':z.write(f,f.name)
 print(json.dumps(proof,ensure_ascii=False));print(a.OUT/'交付文件导航.html')

if __name__=='__main__':main()
