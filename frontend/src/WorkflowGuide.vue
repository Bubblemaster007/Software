<script setup lang="ts">
import {computed,ref,watch} from 'vue';
import NextStepNotice from './NextStepNotice.vue';
import {useEngineeringContext} from './useEngineeringProject';
import {workspaceGuide,canComplete,type GuideAction} from './workspaceGuide';
import {inspectTimeSeries} from './timeSeries';
import {workspaces} from './workspaceRegistry';
const {project,csv,customNetwork,workspaceId,subsection,annualSelection,model,balanceMode,result,inputIssue,commandRegistry,navigateSection,busy}=useEngineeringContext();
const expanded=ref(false);
watch([workspaceId,subsection],()=>expanded.value=false);
const steps=computed(()=>{const check=inspectTimeSeries(csv.value);return workspaceGuide({workspace:workspaceId.value,section:subsection.value,hasProject:!!project.value,sourceCount:check.count,sourceIssues:check.totalIssues,hasNetwork:!!customNetwork.value,dataSaved:csv.value===project.value?.state?.csv&&JSON.stringify(customNetwork.value)===JSON.stringify(project.value?.state?.network||null),hasAnnual:!!annualSelection.value?.set_id,balanceIssue:balanceMode.value==='汇总／网络平衡'?inputIssue.value||'':'',hasBaseline:!!result.value,model:model.value})});
const primary=computed(()=>steps.value.find(s=>s.blocked)||steps.value[0]);
async function complete(action?:GuideAction){if(!action)return;if(action.command){await commandRegistry.execute(action.command);return}const w=workspaces.find(w=>w.id===action.workspace);if(w)await navigateSection(w.menu,action.section||w.defaultView)}
</script>
<template><section v-if="primary" class="workflow-guide" aria-label="当前功能操作指引"><NextStepNotice :state="primary.state" :title="primary.title" :description="primary.description" :action="canComplete(primary)?primary.action?.label:undefined" :disabled="busy" @complete="complete(primary.action)"/><button v-if="steps.length>1" class="guide-toggle" :aria-expanded="expanded" @click="expanded=!expanded">{{expanded?'收起操作步骤':'查看完整操作步骤（'+steps.length+'）'}}</button><ol v-if="expanded"><li v-for="step in steps" :key="step.title"><NextStepNotice :state="step.state" :title="step.title" :description="step.description" :action="canComplete(step)?step.action?.label:undefined" :disabled="busy" @complete="complete(step.action)"/></li></ol></section></template>
<style scoped>.workflow-guide{margin-bottom:8px}.guide-toggle{font-size:12px;color:#245fd6;background:transparent;border:0;padding:0 4px;cursor:pointer}.workflow-guide ol{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px 28px;margin:12px 0;padding-left:28px;font-size:12px}.workflow-guide li{padding:6px}.workflow-guide li p{line-height:1.7;margin:5px 0;color:#53647c}.workflow-guide li button{color:#245fd6;border:1px solid #dbe5f5;background:white;border-radius:5px;padding:4px 8px}</style>
