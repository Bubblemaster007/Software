<script setup lang="ts">
withDefaults(defineProps<{title:string;description:string;action?:string;disabled?:boolean;state?:'pending'|'done'|'info'|'external'}>(),{state:'info'});
defineEmits<{complete:[]}>();
</script>
<template><aside class="next-step" :class="state" role="note"><div><span v-if="state!=='info'" class="step-status">{{state==='done'?'已完成':state==='external'?'未完成 · 待补资料':'未完成'}}</span><strong>{{title}}</strong><p>{{description}}</p></div><button v-if="action&&(state==='pending'||state==='external')" :disabled="disabled" @click="$emit('complete')">{{action}}</button></aside></template>
<style scoped>
.next-step{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:10px 14px;margin:10px 0;border:1px solid #dbe5f5;border-left:3px solid #245fd6;border-radius:6px;background:#f6f9ff;color:#172943}.next-step strong{font-size:13px}.next-step p{margin:4px 0 0;font-size:12px;line-height:1.6}.next-step button{flex-shrink:0;border:1px solid #b9ccee;border-radius:5px;padding:6px 10px;background:white;color:#245fd6;cursor:pointer}.next-step button:disabled{opacity:.5;cursor:default}
</style>
<style scoped>.step-status{display:inline-block;margin-right:8px;font-size:12px;color:#a96709;background:#fff2d9;border-radius:4px;padding:2px 6px}.next-step.pending,.next-step.external{border-color:#ead3aa;border-left-color:#be861b;background:#fffaf0}.next-step.done{border-color:#cee5d7;border-left-color:#398457;background:#f5faf7}.done .step-status{color:#287144;background:#e0f0e6}</style>
