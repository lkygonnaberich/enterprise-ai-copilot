<script setup lang="ts">
defineProps<{ name: 'book' | 'receipt' | 'case' }>()
</script>

<template>
  <svg class="example-art" width="45" height="42" viewBox="0 0 48 44" fill="none" aria-hidden="true">
    <g v-if="name === 'book'">
      <path d="M5 11q10-2 19 3 8-5 19-3v27q-11-2-19 2-9-4-19-2Z" fill="#6258db"/>
      <path d="M8 6q9-1 16 4v27q-7-5-16-3Z" fill="#cfcdff"/>
      <path d="M40 6q-9-1-16 4v27q7-5 16-3Z" fill="#a9a4fc"/>
      <path d="M24 10v27" stroke="#7973f3" stroke-width="1.6"/>
      <path d="M12 14q4 0 8 2m-8 4q4 0 8 2m8-6q4-2 8-2m-8 8q4-2 8-2" stroke="white" stroke-width="2" stroke-linecap="round"/>
      <path d="M32 5v12l3-2 3 1V5Z" fill="#5e53d9"/>
    </g>
    <g v-else-if="name === 'receipt'">
      <path d="M7 9 11 5l4 3 4-3 4 3 4-3 4 3 4-3v31l-4 3-4-3-4 3-4-3-4 3-4-3-4 3Z" fill="#a5e1d8"/>
      <path d="M13 14h15m-15 6h10m-10 6h6" stroke="#218f82" stroke-width="2.6" stroke-linecap="round"/>
      <circle cx="33" cy="29" r="11" fill="#27a48e"/>
      <path d="m28 29 3 3 6.5-7" stroke="white" stroke-width="2.7" stroke-linecap="round" stroke-linejoin="round"/>
    </g>
    <g v-else>
      <path d="M9 16h30v21H9Z" fill="#945418"/>
      <path d="M17 13V8q0-2 2-2h10q2 0 2 2v5M14 35v4m20-4v4" stroke="#aa6325" stroke-width="3.2" stroke-linecap="round"/>
      <rect x="5" y="11" width="38" height="26" rx="6" fill="#f5a554"/>
      <rect x="5" y="11" width="32" height="26" rx="6" fill="#ffc982"/>
      <path d="M14 11v26m14-26v26" stroke="#eb9045" stroke-width="3.4"/>
      <path d="M10 21h8v5h-8zm14 0h8v5h-8z" fill="#fff1db"/>
      <path d="m37 13 5 5-4 4-5-5Z" fill="#e67833"/>
    </g>
  </svg>
</template>
