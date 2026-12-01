<script setup lang="ts">
import {computed,ref,watch,onBeforeUnmount} from 'vue';
import {scenarioJson} from './supplyScenarioSource';
import {useEngineeringContext} from './useEngineeringProject';
const {resultsTarget}=useEngineeringContext();
import ResultOverview from './ResultOverview.vue';
const props=defineProps<{projectId:string;section?:string}>();
const task=ref<any>(null),taskArchives=ref<any[]>([]),targetBusy=ref(false);let targetRequest=0;
const records=ref<any[]>([]),selected=ref<string[]>([]),left=ref(''),right=ref(''),first=ref<any>(null),second=ref<any>(null),preview=ref<any>(null),error=ref(''),busy=ref(false);let request=0,compareRequest=0,previewRequest=0;
const comparison=computed(()=>props.section==='方案对比');
const allSelected=computed(()=>!!records.value.length&&records.value.every(r=>selected.value.includes(r.id)));
const taskRunIds=computed(()=>new Set(taskArchives.value.map(a=>a.run_id)));
const taskMetrics=[['expected_energy_deficit_kwh','缺供电量 / MWh',.001],['max_power_deficit_kw','最大缺额 / MW',.001],['loss_of_load_probability','缺供时段比例 / %',100],['expected_curtailment_energy_kwh','弃电电量 / MWh',.001]] as const;
const formatMetric=(data:any,key:string,factor:number)=>typeof data?.[key]==='number'?(data[key]*factor).toFixed(4):'未计算';
function toggleAll(checked:boolean){selected.value=checked?records.value.map(r=>r.id):[]}
async function refresh(){const n=++request,id=props.projectId;error.value='';try{const rows=id?await scenarioJson('/api/annual-results?project_id='+encodeURIComponent(id)):[];if(n===request){records.value=rows;selected.value=selected.value.filter(id=>rows.some((r:any)=>r.id===id))}}catch(e){if(n===request)error.value=String(e)}}
async function inspect(id:string){const n=++previewRequest;try{const v=await scenarioJson('/api/runs/'+id);if(n===previewRequest&&v.project_id===props.projectId)preview.value=v}catch(e){if(n===previewRequest)error.value=String(e)}}
async function exportCsv(){busy.value=true;error.value='';try{const r=await fetch('/api/annual-results/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({project_id:props.projectId,ids:selected.value})});if(!r.ok)throw Error(JSON.stringify((await r.json()).detail));const blob=await r.blob(),url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download='年度联合场景计算结果_CSV.zip';link.click();URL.revokeObjectURL(url)}catch(e){error.value=String(e)}finally{busy.value=false}}
async function compare(){const n=++compareRequest;busy.value=true;error.value='';first.value=null;second.value=null;try{if(left.value===right.value)throw Error('请选择两条不同的计算结果');const [a,b]=await Promise.all([scenarioJson('/api/runs/'+left.value),scenarioJson('/api/runs/'+right.value)]);if(n===compareRequest&&a.project_id===props.projectId&&b.project_id===props.projectId){first.value=a;second.value=b}}catch(e){if(n===compareRequest)error.value=String(e)}finally{if(n===compareRequest)busy.value=false}}
async function openTarget(){
 const target=resultsTarget.value,n=++targetRequest;task.value=null;taskArchives.value=[];preview.value=null;previewRequest++;
 if(!target||target.projectId!==props.projectId)return;
 targetBusy.value=true;error.value='';
 try{
  if(target.jobId){
   const [job,archives]=await Promise.all([scenarioJson('/api/study-jobs/'+target.jobId+'?include_result=true'),scenarioJson('/api/study-jobs/'+target.jobId+'/annual-samples')]);
   if(n!==targetRequest)return;
   if(job.project_id!==props.projectId||!['annual_balance','annual_strategy'].includes(job.module))throw Error('所选任务不属于当前工程的年度计算');
   task.value=job;taskArchives.value=archives;
   await refresh();
   if(n!==targetRequest)return;
   if(archives.length)await inspect(archives[0].run_id);
  }else if(target.runId){await refresh();if(n===targetRequest)await inspect(target.runId)}
 }catch(e){if(n===targetRequest)error.value=String(e)}finally{if(n===targetRequest)targetBusy.value=false}
}
watch(()=>resultsTarget.value?.request,openTarget,{immediate:true});
watch(()=>props.projectId,()=>{request++;compareRequest++;previewRequest++;targetRequest++;task.value=null;taskArchives.value=[];records.value=[];selected.value=[];left.value='';right.value='';first.value=null;second.value=null;preview.value=null;busy.value=false;refresh();openTarget()},{immediate:true});
watch([left,right],()=>{compareRequest++;first.value=null;second.value=null;busy.value=false});onBeforeUnmount(()=>{request++;compareRequest++;previewRequest++;targetRequest++});
const metrics=[['loss_of_load_probability','缺供时段比例 / %',100],['curtailment_probability','弃电时段比例 / %',100],['max_power_deficit_kw','最大缺供功率 / MW',.001],['max_curtailment_kw','最大弃电功率 / MW',.001],['expected_energy_deficit_kwh','缺供电量 / MWh',.001],['expected_curtailment_energy_kwh','弃电电量 / MWh',.001]] as const;
const value=(r:any,k:string,f:number)=>typeof r?.metrics?.[k]==='number'?(r.metrics[k]*f).toFixed(4):'未计算';
const delta=(k:string,f:number)=>typeof first.value?.metrics?.[k]==='number'&&typeof second.value?.metrics?.[k]==='number'?((second.value.metrics[k]-first.value.metrics[k])*f).toFixed(4):'未计算';
const sameInput=computed(()=>first.value?.input_csv===second.value?.input_csv&&JSON.stringify(first.value?.network)===JSON.stringify(second.value?.network)&&first.value?.model===second.value?.model);
</script>
<template><article><div class="actions"><h3>{{comparison?'方案对比':'年度联合场景计算结果'}}</h3><button @click="refresh">刷新计算结果</button></div><p v-if="error" class="error" role="alert">{{error}}</p>
<template v-if="!comparison"><div class="actions"><span>共{{records.length}}条年度计算结果，已勾选{{selected.length}}条</span><button :disabled="busy||!selected.length" @click="exportCsv">导出勾选结果CSV</button></div><div class="scroll"><table aria-label="年度联合场景计算结果"><thead><tr><th><input type="checkbox" aria-label="全选计算结果" :checked="allSelected" @change="toggleAll(($event.target as HTMLInputElement).checked)"></th><th>计算结果名称</th><th>计算时间</th><th>模型</th><th>操作</th></tr></thead><tbody><tr v-for="r in records" :key="r.id" :class="{target:taskRunIds.has(r.id)||preview?.id===r.id}"><td><input type="checkbox" :aria-label="'导出 '+r.name+' '+r.id.slice(0,8)" :value="r.id" v-model="selected"></td><td>{{r.name}}<small> · {{r.id.slice(0,8)}}</small></td><td>{{r.created}}</td><td>{{r.model==='case33'?'节点网络':'汇总'}}</td><td><button @click="inspect(r.id)">查看计算结果</button></td></tr></tbody></table></div><p v-if="!records.length">尚无年度联合场景计算结果，请先完成年度平衡分析。</p></template>
<template v-else><p>选择两条计算结果，比较同一口径的指标。</p><div class="actions"><label>计算结果一<select aria-label="计算结果一" v-model="left"><option value="">请选择</option><option v-for="r in records" :key="r.id" :value="r.id">{{r.name}} · {{r.created}} · {{r.id.slice(0,8)}}</option></select></label><label>计算结果二<select aria-label="计算结果二" v-model="right"><option value="">请选择</option><option v-for="r in records" :key="r.id" :value="r.id" :disabled="r.id===left">{{r.name}} · {{r.created}} · {{r.id.slice(0,8)}}</option></select></label><button :disabled="busy||!left||!right||left===right" @click="compare">对比计算结果</button></div><template v-if="first&&second"><p>{{sameInput?'两条结果采用相同源荷、网架及模型，请结合资源与策略差异解读。':'两条结果的源荷、网架或模型不同，以下数值为并列比较。'}}</p><table><thead><tr><th>指标</th><th>{{records.find(r=>r.id===left)?.name}}</th><th>{{records.find(r=>r.id===right)?.name}}</th><th>差值（二−一）</th></tr></thead><tbody><tr v-for="[key,label,factor] in metrics" :key="key"><td>{{label}}</td><td>{{value(first,key,factor)}}</td><td>{{value(second,key,factor)}}</td><td>{{delta(key,factor)}}</td></tr></tbody></table></template></template></article>
<article v-if="!comparison&&targetBusy"><p role="status">正在定位计算任务及结果…</p></article>
<article v-if="!comparison&&task"><div class="actions"><h3>{{task.name}}</h3><button @click="targetRequest++;task=null;taskArchives=[]">关闭任务结果</button></div><p>任务状态：{{({succeeded:'计算完成',incomplete:'结果未完整',running:'计算中',queued:'排队中',failed:'计算失败',cancelled:'已取消'} as any)[task.status]||task.status}}</p><p v-if="task.error" class="error">{{task.error}}</p><p v-if="!task.result">尚无完整任务结果。{{taskArchives.length?'以下展示已归档年度，不代表集合全部完成。':'计算完成后刷新计算结果，或从任务入口重新查看。'}}</p>
<template v-if="task.result"><h4>年度集合统计</h4><table><tbody><tr v-for="[key,label,factor] in taskMetrics" :key="key"><td>{{label}}</td><td>{{formatMetric(task.result.summary,key,factor)}}</td></tr></tbody></table>
<template v-if="task.module==='annual_strategy'"><h4>策略触发建议</h4><div v-for="s in task.result.recommendations" :key="s.strategy"><strong>{{s.triggered?'已触发':'未触发'}} · {{s.strategy}}</strong><p>{{s.reason}} {{s.config_hint}}</p></div><h4>策略实施前后对比</h4><p>新增应急功率 {{task.result.applied_adjustments?.additional_emergency_kw}} kW。{{task.result.interpretation}}</p><table><thead><tr><th>指标</th><th>基准</th><th>策略复算</th></tr></thead><tbody><tr v-for="[key,label,factor] in taskMetrics" :key="key"><td>{{label}}</td><td>{{formatMetric(task.result.baseline,key,factor)}}</td><td>{{formatMetric(task.result.verified,key,factor)}}</td></tr></tbody></table></template></template>
<table v-if="taskArchives.length"><thead><tr><th>已归档年度结果</th><th>操作</th></tr></thead><tbody><tr v-for="r in taskArchives" :key="r.run_id"><td>{{records.find(v=>v.id===r.run_id)?.name||task.name}} · {{r.run_id.slice(0,8)}}</td><td><button @click="inspect(r.run_id)">查看年度曲线</button></td></tr></tbody></table></article>
<template v-if="preview&&!comparison"><article class="actions"><h3>{{records.find(r=>r.id===preview.id)?.name}}</h3><button @click="previewRequest++;preview=null">关闭计算结果</button></article><ResultOverview :result="preview"/></template></template>
<style scoped>.target{background:#edf3ff}.actions{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}.scroll{max-height:540px;overflow:auto}select{max-width:420px}label{display:flex;gap:8px;align-items:center}td{font-size:12px}input{accent-color:#245fd6}.error{color:#b42330}</style>
