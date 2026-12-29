<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { X, ArrowLeft } from '@lucide/vue'
defineProps<{ title:string; back?:boolean; busy?:boolean }>()
defineEmits<{ close:[]; previous:[] }>()
const dialog = ref<HTMLDialogElement>()
onMounted(() => dialog.value?.showModal())
onBeforeUnmount(() => dialog.value?.close())
</script>

<template>
  <dialog class="sheet" ref="dialog" :aria-label="title" @cancel.prevent="$emit('close')" @click.self="$emit('close')">
    <div class="sheet-inner">
      <header><button v-if="back" class="icon" aria-label="返回详情" @click="$emit('previous')"><ArrowLeft :size="20"/></button>
        <h2>{{ title }}</h2><button class="icon" aria-label="关闭详情" :disabled="busy" @click="$emit('close')"><X :size="20"/></button>
      </header>
      <div class="sheet-body"><slot/></div>
    </div>
  </dialog>
</template>
