<script setup lang="ts">
import {ref,watch,onBeforeUnmount,computed} from 'vue';
import {allStudyJobs} from './supplyScenarioSource';
import {balanceJobState} from './annualBalanceStatus';
import {useEngineeringContext} from './useEngineeringProject';
const {project,taskFocus,openResults,busy}=useEngineeringContext();
const jobs=ref<any[]>([]),error=ref(''),loading=ref(false);let request=0,timer:ReturnType<typeof setTimeout>|undefined;
const rows=computed(()=>jobs.value.filter(j=>['annual_balance','annual_strategy'].includes(j.module)));
async function refresh(){clearTimeout(timer);const n=++request,id=project.value?.id;if(!id){jobs.value=[];return}loading.value=true;try{const j=await allStudyJobs(id);if(n!==request)return;jobs.value=j;error.value=''}catch(e){if(n===request)error.value=String(e)}finally{if(n===request){loading.value=false;timer=setTimeout(refresh,rows.value.some(j=>['queued','running','cancel_requested'].includes(j.status))?2500:15000)}}}
function select(row:any){taskFocus.value=row.id;openResults({jobId:row.id})}
watch(()=>project.value?.id,()=>{request++;jobs.value=[];error.value='';refresh()},{immediate:true});watch(taskFocus,refresh);onBeforeUnmount(()=>{request++;clearTimeout(timer)});
</script>
<template><div><div class="actions"><h3>平衡分析计算列表</h3><button :disabled="loading" @click="refresh">{{loading?'正在读取…':'刷新计算状态'}}</button></div><table aria-label="底部平衡分析计算列表"><thead><tr><th>平衡分析任务</th><th>计算状态</th><th>进度</th><th>创建时间</th><th>操作</th></tr></thead><tbody><tr v-for="row in rows" :key="row.id"><td>{{row.name}}<small v-if="row.sample_id">（历史单样本）</small></td><td><span :class="['calculation-state',balanceJobState(row).tone]">{{balanceJobState(row).label}}</span></td><td>{{((row.progress?.fraction||0)*100).toFixed(1)}}%</td><td>{{new Date(row.created*1000).toLocaleString()}}</td><td><button :disabled="busy||!row.set_id" @click="select(row)">在成果管理查看结果</button></td></tr></tbody></table><p v-if="!loading&&!rows.length&&!error">暂无平衡计算任务，请从年度联合场景列表选择后提交计算。</p><p v-if="error" class="error" role="alert">{{error}}</p></div></template>
<style scoped>.actions{display:flex;justify-content:space-between;align-items:center}.calculation-state{font-size:12px;border-radius:4px;padding:3px 6px}.done{color:#167047;background:#e7f6ed}.running{color:#245fd6;background:#e8efff}.pending{color:#66758b;background:#edf0f5}.warning{color:#936000;background:#fff4dc}.error{color:#b42330;background:#ffedf0}td{font-size:12px}</style>
