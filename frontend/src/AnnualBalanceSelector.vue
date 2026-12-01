<script setup lang="ts">
import {ref,watch,onBeforeUnmount} from 'vue';
import {allScenarioArtifacts} from './supplyScenarioSource';
import {useEngineeringContext} from './useEngineeringProject';
const {project,annualSelection,saveProject,busy,taskFocus,submitAnnualBalance}=useEngineeringContext();
const items=ref<any[]>([]),loading=ref(false),error=ref('');let request=0;
async function refresh(){const n=++request,id=project.value?.id;error.value='';if(!id){items.value=[];return}loading.value=true;try{const rows=await allScenarioArtifacts('sets',id);if(n===request)items.value=rows}catch(e){if(n===request)error.value=String(e)}finally{if(n===request)loading.value=false}}
async function select(row:any){annualSelection.value={set_id:row.id,name:row.name,sample_count:row.sample_count,mode:'set',sample_id:null};try{await saveProject()}catch(e){error.value=String(e)}}
async function submit(row:any){await select(row);await submitAnnualBalance()}
watch(()=>project.value?.id,()=>{items.value=[];refresh()},{immediate:true});onBeforeUnmount(()=>request++);
</script>
<template><article><div class="actions"><h3>年度联合场景列表</h3><button :disabled="loading" @click="refresh">{{loading?'正在读取…':'刷新年度场景'}}</button></div><p>从已生成的年度联合场景中选择一项，点击该场景行中的“提交年度计算”。系统计算该场景的全部年度样本。</p><div class="scroll"><table aria-label="平衡分析年度联合场景列表"><thead><tr><th>选择</th><th>年度联合场景</th><th>阶段</th><th>年度样本数</th><th>生成时间</th><th>操作</th></tr></thead><tbody><tr v-for="s in items" :key="s.id" :class="{selected:annualSelection?.set_id===s.id}"><td><input type="radio" name="balance-annual-input" :aria-label="'选择年度联合场景 '+s.name" :checked="annualSelection?.set_id===s.id" :disabled="busy" @change="select(s)"></td><td :title="s.scenario_names?.join('、')||s.name">{{s.name}}</td><td>{{s.stage||'未记录'}}</td><td>{{s.sample_count}}</td><td>{{s.created}}</td><td><button :disabled="busy" @click="submit(s)">提交年度计算</button></td></tr></tbody></table></div><p v-if="!loading&&!items.length&&!error">暂无年度联合场景，请到“场景生成 → 年度联合场景”生成后返回刷新。</p><p v-if="error" class="error" role="alert">{{error}}</p></article></template>
<style scoped>.actions{display:flex;align-items:center;justify-content:space-between;gap:12px}.scroll{max-height:260px;overflow:auto}.selected{background:#edf3ff}td input{accent-color:#245fd6}td{font-size:12px}</style>
