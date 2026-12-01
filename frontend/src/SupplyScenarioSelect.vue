<script setup lang="ts">
import {computed,ref,watch} from 'vue';
import NextStepNotice from './NextStepNotice.vue';
import {useEngineeringContext} from './useEngineeringProject';
import {loadSupplyScenarioSource,specialtyConfigurationReady} from './supplyScenarioSource';
const props=defineProps<{projectId:string;definitionOnly?:boolean}>();
const value=defineModel<any>({required:true});
const {navigateSection}=useEngineeringContext();
const rows=ref<any[]>([]),selected=ref(''),configurationId=ref(''),loading=ref(false),error=ref('');let generation=0;
const row=computed(()=>rows.value.find(r=>r.id===selected.value));
const configuration=computed(()=>row.value?.configurations.find((c:any)=>c.id===configurationId.value));
const ready=computed(()=>!!row.value&&specialtyConfigurationReady(row.value,configuration.value));
function publish(){value.value=row.value?{...row.value,configuration:ready.value?configuration.value:null}:null}
function choose(){configurationId.value=row.value?.configurations.find((c:any)=>specialtyConfigurationReady(row.value,c))?.id||row.value?.configurations[0]?.id||'';publish()}
async function refresh(){
 const token=++generation;loading.value=true;error.value='';value.value=null;
 try{const items=props.projectId?await loadSupplyScenarioSource(props.projectId):[];if(token!==generation)return;rows.value=items;choose()}
 catch(e){if(token===generation){rows.value=[];error.value=String(e)}}finally{if(token===generation)loading.value=false}
}
watch(()=>props.projectId,()=>{selected.value='';configurationId.value='';rows.value=[];refresh()},{immediate:true});
</script>
<template><section aria-label="从保供场景库选择"><div class="actions"><label>保供场景<select v-model="selected" :disabled="loading" @change="choose"><option value="">从保供场景库选择</option><option v-for="r in rows" :key="r.id" :value="r.id">{{r.name}} · {{r.return_period_years}}年一遇</option></select></label><button :disabled="loading" @click="refresh">刷新场景库</button></div><p v-if="loading" role="status">正在读取保供场景库…</p><p v-if="error" class="error" role="alert">{{error}}</p><template v-if="row&&!loading"><p>{{row.kind||'影响范围未设置'}} · {{row.region||'地域未设置'}} · {{row.return_period_years}}年一遇</p><label v-if="!definitionOnly&&row.configurations.length>1">已有输入版本<select v-model="configurationId" @change="publish"><option v-for="c in row.configurations" :key="c.id" :value="c.id">{{c.name}} · v{{c.version}}{{specialtyConfigurationReady(row,c)?'':' · 待更新'}}</option></select></label><p v-if="!definitionOnly">已选择场景定义。源荷、故障、初态及计算参数请在当前功能模块中设置。</p></template><NextStepNotice v-if="!loading&&!error&&!rows.length" state="pending" title="保供场景库暂无条目" description="请先到保供场景库保存场景，然后返回刷新。" action="去完成" @complete="navigateSection('保供场景生成','保供场景库')"/></section></template>
<style scoped>.actions{display:flex;gap:10px;align-items:center;flex-wrap:wrap}select{max-width:100%;padding:6px}label{display:flex;align-items:center;gap:8px;max-width:100%}p{font-size:12px;line-height:1.7}.ready{color:#287144}</style>
