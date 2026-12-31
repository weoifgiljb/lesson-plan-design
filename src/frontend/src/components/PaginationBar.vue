<script setup lang="ts">
withDefaults(
  defineProps<{
    page: number
    pageSize: number
    total: number
    pageSizes?: number[]
    layout?: string
  }>(),
  {
    pageSizes: () => [10, 20, 50],
    layout: 'prev, pager, next, sizes, total',
  },
)

const emit = defineEmits<{
  (event: 'update:page', page: number): void
  (event: 'update:pageSize', size: number): void
}>()
</script>

<template>
  <div class="pagination-bar">
    <el-pagination
      background
      :layout="layout"
      :current-page="page"
      :page-size="pageSize"
      :page-sizes="pageSizes"
      :total="total"
      @current-change="(next: number) => emit('update:page', next)"
      @size-change="(size: number) => emit('update:pageSize', size)"
    />
  </div>
</template>

<style scoped>
.pagination-bar {
  display: flex;
  justify-content: flex-end;
  min-width: 0;
}

.pagination-bar :deep(.el-pagination) {
  font-size: var(--lpp-font-xs);
  font-family: var(--lpp-font-numeric);
  font-variant-numeric: tabular-nums;
}

.pagination-bar :deep(.el-pagination.is-background .btn-prev),
.pagination-bar :deep(.el-pagination.is-background .btn-next),
.pagination-bar :deep(.el-pagination.is-background .el-pager li) {
  border: 1px solid var(--lpp-border);
  border-radius: var(--lpp-radius-control);
  background: var(--lpp-surface);
  color: var(--lpp-text-muted);
}

.pagination-bar :deep(.el-pagination.is-background .el-pager li:hover) {
  border-color: var(--lpp-border-strong);
  background: var(--lpp-row-hover);
  color: var(--lpp-text);
}

.pagination-bar :deep(.el-pagination.is-background .el-pager li.is-active) {
  border-color: var(--lpp-primary);
  background: var(--lpp-primary);
  color: var(--lpp-surface);
}

@media (max-width: 767px) {
  .pagination-bar {
    justify-content: flex-start;
    overflow-x: auto;
  }
}
</style>
