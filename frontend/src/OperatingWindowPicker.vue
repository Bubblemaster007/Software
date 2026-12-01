<script setup lang="ts">
import {ref,watch} from 'vue';
import SeriesPreview from './SeriesPreview.vue';
const props=defineProps<{csv:string}>();const emit=defineEmits<{select:[value:any]}>();
const start=ref(''),resample=ref(false),preview=ref<any>(null),error=ref(''),busy=ref(false);let generation=0;
watch(()=>props.csv,()=>{generation++;preview.value=null;start.value=props.csv.trim().split(/\r?\n/)[1]?.split(',')[0]?.replace(' ','T')||''},{immediate:true});
watch([start,resample],()=>{generation++;preview.value=null});
async function inspect(){const token=++generation;busy.value=true;error.value='';preview.value=null;try{const r=await fetch('/api/operating-scenarios/preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({csv:props.csv,start_time:start.value,resample_hourly:resample.value})});const v=await r.json();if(token!==generation)return;if(!r.ok)throw Error(typeof v.detail==='string'?v.detail:JSON.stringify(v.detail));preview.value=v}catch(e){if(token===generation)error.value=String(e)}finally{busy.value=false}}
</script>
<template><article><h3>选择连续36小时窗口</h3><p>原始历史数据保留；预览后选入场景草稿，最终确认时才应用。</p><div class="actions"><label>起始时间 <input type="datetime-local" v-model="start" step="60"></label><label><input type="checkbox" v-model="resample">明确将15分钟区间功率聚合为小时平均功率</label><button :disabled="busy||!csv" @click="inspect">{{busy?'校验中…':'预览36小时'}}</button></div><p v-if="error" class="error" role="alert">{{error}}</p><template v-if="preview"><p>{{preview.start_time}} 至 {{preview.end_boundary}}（结束边界不含）· 36个1小时样本</p><p v-if="preview.conversion" class="notice">已按相同起点聚合144个15分钟区间，功率取每小时四个区间的平均值；原始数据未覆盖。</p><SeriesPreview :csv="preview.csv"/><button class="primary" @click="emit('select',preview)">选入36小时场景草稿</button></template></article></template>
