<script setup lang="ts">
// Compatibility entry for existing imports; the application uses the unified library.
import SupplyScenarioLibrary from './SupplyScenarioLibrary.vue';
withDefaults(defineProps<{rows?:any[];checkedIds?:string[];selectedConfigurations?:string[];disabled?:boolean}>(),{rows:()=>[],checkedIds:()=>[],selectedConfigurations:()=>[]});
</script>
<template><SupplyScenarioLibrary :rows="rows" :checked-ids="checkedIds" :selected-configurations="selectedConfigurations" :disabled="disabled" v-bind="$attrs"/></template>
