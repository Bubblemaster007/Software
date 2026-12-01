<script setup lang="ts">
import AnnualPortfolioWorkspace from './AnnualPortfolioWorkspace.vue';
defineProps<{projectId:string;section:string}>();
</script>
<template><AnnualPortfolioWorkspace :project-id="projectId"/></template>
