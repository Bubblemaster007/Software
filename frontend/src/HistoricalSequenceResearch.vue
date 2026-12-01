<script setup lang="ts">
import {ref,watch} from 'vue';import {useEngineeringContext} from './useEngineeringProject';
import SourceStudy from './SourceStudy.vue';import SequenceWorkspace from './SequenceWorkspace.vue';
const {project,csv,params}=useEngineeringContext();const tab=ref('年度背景研究'),background=ref(csv.value),event=ref(''),message=ref('');
watch(()=>project.value?.id,()=>{background.value=csv.value;event.value='';message.value=''});
function selected(value:string){background.value=value;message.value='研究序列已选入独立研究工作区，未写入主流程36小时场景'}
</script>
<template><article><h3>历史年度时序研究</h3><p>保留原年度背景及事件嵌入研究能力；独立36小时主流程不依赖这些产物。此处操作不覆盖工程中的运行场景。</p><div class="actions"><button @click="tab='年度背景研究'">年度背景研究</button><button @click="tab='历史嵌入研究'">历史嵌入研究</button></div><p v-if="message" role="status">{{message}}</p><details><summary>编辑独立研究输入</summary><label>背景源荷CSV<textarea v-model="background" rows="6"></textarea></label><label>事件源荷CSV<textarea v-model="event" rows="6"></textarea></label></details></article><SourceStudy v-if="tab==='年度背景研究'" draft-mode :project-id="project?.id||''" :csv="background" :parameters="params" @apply="selected"/><SequenceWorkspace v-else draft-mode v-model="event" :project-id="project?.id||''" :csv="background" :parameters="params" @apply="selected"/></template>
