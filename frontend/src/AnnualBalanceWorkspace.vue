<script setup lang="ts">
import AnnualBalanceSelector from './AnnualBalanceSelector.vue';
import BalanceWorkspace from './BalanceWorkspace.vue';
import {useEngineeringContext} from './useEngineeringProject';
const {balanceMode,layout,openResults}=useEngineeringContext();
</script>
<template><template v-if="balanceMode==='汇总／网络平衡'"><AnnualBalanceSelector/><article><p>提交后可在页面底部查看计算状态。计算结果统一在成果管理中查看、对比和导出。</p><button @click="layout.bottom.value='计算状态列表'">查看计算状态</button><button @click="openResults()">前往成果管理</button></article></template><BalanceWorkspace v-else/></template>
