<template>
  <div class="cover-console-page">
    <header class="page-head">
      <div>
        <h2>空档补台核验</h2>
        <p class="page-desc">
          舞监授权系统核验合格节目，流程彩排凭彩排补位回执派发唯一开场提示；
          本轮未上台组可继续报名下一处空档。
        </p>
      </div>
    </header>
    <CoverWorkflowPanel page="console" />
  </div>
</template>

<script setup lang="ts">
import CoverWorkflowPanel from '@/components/CoverWorkflowPanel.vue'
</script>
