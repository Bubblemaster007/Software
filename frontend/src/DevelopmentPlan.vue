<script setup lang="ts">
import {ref,computed,onMounted} from 'vue';
import {requirementGuide,requirementState,type GuideAction} from './workspaceGuide';
import {workspaces} from './workspaceRegistry';
import {useEngineeringContext} from './useEngineeringProject';
const {navigateSection,busy}=useEngineeringContext();
async function complete(action?:GuideAction){const w=workspaces.find(w=>w.id===action?.workspace);if(w)await navigateSection(w.menu,action?.section||w.defaultView)}
import {guidance} from './guidance';
const statusLabel=(s:string)=> ({'已实现':'可使用','部分实现':'部分可用','简化实现':'简化试算','仅草稿':'可保存参数','待开发':'暂不可使用','待补模型':'缺少模型资料'} as Record<string,string>)[s]||'请查看业务页面';
function downloadGuide(){const text=rows.value.map((r:any)=>[r.menu+' / '+guidance(r.name),statusLabel(r.status),'输入：'+guidance(r.inputs),'输出：'+guidance(r.outputs),'所需步骤：'+requirementGuide(r).description].join('\n')).join('\n\n');const url=URL.createObjectURL(new Blob([text],{type:'text/plain;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='功能使用指南.txt';a.click();URL.revokeObjectURL(url)}
const plan=ref<any>(null);const error=ref('');const menu=ref('');const status=ref('');
const rows=computed(()=>plan.value?.requirements.filter((r:any)=>(!menu.value||r.menu===menu.value)&&(!status.value||r.status===status.value))||[]);
const menus=computed<string[]>(()=>[...new Set<string>((plan.value?.requirements||[]).map((r:any)=>r.menu))]);
onMounted(async()=>{try{const r=await fetch('/api/development-plan');if(!r.ok)throw Error('规划读取失败');plan.value=await r.json()}catch(e){error.value=String(e)}});
</script>
<template><article><h3>功能使用指南</h3><p v-if="error" class="error">{{error}}</p><template v-if="plan"><p>按业务菜单查找功能，查看所需输入与输出。计算前请准备对应数据，并以各业务页面的校核状态为准。</p><div class="actions"><label>业务菜单 <select v-model="menu"><option value="">全部菜单</option><option v-for="m in menus">{{m}}</option></select></label><label>功能状态 <select v-model="status"><option value="">全部状态</option><option v-for="(_,key) in plan.counts" :value="key">{{statusLabel(String(key))}}</option></select></label><button @click="downloadGuide">导出当前功能指南</button></div><p>共{{rows.length}}项功能。</p><div class="scroll"><table><tr><th>业务菜单</th><th>功能</th><th>状态</th><th>所需输入</th><th>输出</th><th>所需步骤</th></tr><tr v-for="r in rows" :key="r.id"><td>{{r.menu}}</td><td>{{guidance(r.name)}}</td><td><span :class="['requirement-state',requirementState(r)]">{{requirementState(r)==='pending'?'未完成 · ':requirementState(r)==='external'?'未完成 · 待补资料 · ':''}}{{statusLabel(r.status)}}</span></td><td>{{guidance(r.inputs)}}</td><td>{{guidance(r.outputs)}}</td><td>{{requirementGuide(r).description}}<br><button v-if="['pending','external'].includes(requirementState(r)||'')" :disabled="busy" @click="complete(requirementGuide(r).action)">去完成</button></td></tr></table></div></template></article></template>
<style scoped>.actions{display:flex;gap:18px;flex-wrap:wrap;margin:18px 0}select{padding:8px;border:1px solid #c8dcdf}.scroll{overflow:auto;max-height:680px}table{min-width:1100px}th{position:sticky;top:0}td{min-width:110px;vertical-align:top}td:nth-child(n+4){min-width:190px}</style>

<style scoped>.requirement-state{font-size:12px}.requirement-state.pending,.requirement-state.external{color:#a96709;background:#fff2d9;padding:3px 6px;border-radius:4px}.requirement-state.done{color:#287144}</style>
