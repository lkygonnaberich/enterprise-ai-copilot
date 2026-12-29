<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowDown, ArrowUp, CalendarRange, ChevronRight, CircleAlert, CircleCheck, FileChartColumn, FileText, GitFork,
  GripVertical, ListChecks, LoaderCircle, Pencil, RotateCcw, Scale, SquareStack } from '@lucide/vue'
import type { Api } from '../api/client'
import { elapsed, flagged, layouts, moveNode, roles, type Role, type Report } from '../review'
import { showTime } from '../ui'

const props = defineProps<{versions:Api['Revision'][];busy:boolean;team?:Report}>()
const emit = defineEmits<{save:[flow:Api['SaveFlow']]}>()
const locked = defineModel<boolean>('locked',{required:true})
const selected = ref(props.versions[0].version)
const current = computed(() => props.versions[0])
const revision = computed(() => props.versions.find(v=>v.version === selected.value) ?? current.value)
const edit = ref(false)
const drag = ref(-1)
const icons = {policy:Scale, materials:ListChecks, itinerary:CalendarRange}
const layout = ref(revision.value.layout)
const nodes = ref([...revision.value.nodes])
const historical = computed(() => selected.value !== current.value.version)
const parallel = computed(() => layout.value === 'parallel')
const traces = computed(() => !locked.value && props.team?.workflow_version===current.value.version ? props.team.traces : [])
const trace = (role:Role) => traces.value.find(t => t.node===role)
const connector = computed(() => nodes.value.length===3
  ? 'M0 50 H100 M0 50 H40 Q48 50 48 44 V23 Q48 16.667 56 16.667 H100 M0 50 H40 Q48 50 48 56 V77 Q48 83.333 56 83.333 H100'
  : 'M0 50 H40 Q48 50 48 44 V31 Q48 25 56 25 H100 M0 50 H40 Q48 50 48 56 V69 Q48 75 56 75 H100')
function reset() {
  edit.value = false
  layout.value = revision.value.layout
  nodes.value = [...revision.value.nodes]
}
watch(current, value => { selected.value = value.version; reset() })
watch(selected, reset)
watch([historical,edit], () => { locked.value = edit.value || historical.value })
function toggleJourney() {
  nodes.value = nodes.value.includes('itinerary') ? nodes.value.filter(n=>n!=='itinerary') : [...nodes.value,'itinerary']
}
function save() {
  emit('save',{layout:layout.value,nodes:[...nodes.value],expected_version:current.value.version})
}
function move(from:number, to:number) {
  if (edit.value && !props.busy) nodes.value = moveNode(nodes.value, from, to)
  drag.value = -1
}
</script>

<template>
  <div class="flow-toolbar">
    <h2>复核流程</h2>
    <select aria-label="流程版本" v-model.number="selected" :disabled="edit || busy">
      <option v-for="v in versions" :key="v.version" :value="v.version">v{{v.version}} · {{v.version===current.version?'当前':!v.saved_at?'初始':showTime(v.saved_at)}}</option>
    </select>
    <div class="spacer"></div>
    <div class="review-actions">
      <template v-if="edit || historical">
        <button class="plain" :disabled="busy" @click="selected=current.version;reset()">{{edit?'取消':'返回当前'}}</button>
        <button class="secondary" :disabled="busy" @click="save">
          <LoaderCircle v-if="busy" class="spin" :size="15"/><RotateCcw v-else-if="historical" :size="15"/>
          {{historical?'恢复为新版本':'保存新版本'}}
        </button>
      </template>
      <button v-else class="plain accent" :disabled="busy" @click="edit=true"><Pencil :size="15"/>编辑流程</button>
    </div>
  </div>
  <div v-if="edit" class="edit-options">
    <div class="segmented" aria-label="执行方式">
      <button v-for="(name,key) in layouts" :key="key" :aria-pressed="layout===key" :disabled="busy" @click="layout=key">{{name}}</button>
    </div>
    <label><input type="checkbox" :checked="nodes.includes('itinerary')" :disabled="busy" @change="toggleJourney"/>包含行程日期</label>
    <small>拖动节点或用箭头调整{{parallel?'展示':'执行'}}顺序。制度与材料必选。</small>
  </div>
  <div v-if="historical" class="history-note">正在查看旧版。恢复后会新增版本，原有记录不变。</div>
  <div class="flow-canvas" :class="{parallel, serial:!parallel, editing:edit}">
    <div class="graph-legend"><GitFork v-if="parallel" :size="14"/><SquareStack v-else :size="14"/>{{layouts[layout]}} · {{nodes.length}} 个角色</div>
    <div class="graph-path">
      <div class="endpoint"><span><FileText :size="21"/></span>工单快照</div>
      <svg v-if="parallel" class="flow-lines" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        <path :d="connector"/>
      </svg>
      <ChevronRight v-else class="join-step" :size="18"/>
      <div class="role-path">
        <template v-for="(role,i) in nodes" :key="role">
          <ChevronRight v-if="i && !parallel" class="join-step" :size="18"/>
          <div class="role-node" :class="[role,{'drag-active':drag===i}]" :draggable="edit && !busy"
            @dragstart="drag=i" @dragend="drag=-1" @dragover.prevent @drop.prevent="move(drag,i)">
            <GripVertical v-if="edit && parallel" class="handle" :size="16"/>
            <span class="role-symbol"><component :is="icons[role]" :size="19"/></span>
            <div class="node-caption"><b>{{roles[role].name}}</b><small>{{roles[role].detail}}</small></div>
            <div v-if="edit" class="node-controls">
              <button class="icon" :aria-label="'前移'+roles[role].name" :disabled="busy || i===0" @click="move(i,i-1)"><ArrowUp :size="16"/></button>
              <button class="icon" :aria-label="'后移'+roles[role].name" :disabled="busy || i===nodes.length-1" @click="move(i,i+1)"><ArrowDown :size="16"/></button>
            </div>
            <span v-else-if="trace(role)" class="node-time" :class="{warning:flagged(trace(role)!)}">
              <CircleAlert v-if="flagged(trace(role)!)" :size="14"/><CircleCheck v-else :size="14"/>{{trace(role)?.error?'失败':elapsed(trace(role)!.elapsed_ms)}}
            </span>
          </div>
        </template>
      </div>
      <svg v-if="parallel" class="flow-lines reverse-lines" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        <path :d="connector"/>
      </svg>
      <ChevronRight v-else class="join-step" :size="18"/>
      <div class="endpoint"><span><FileChartColumn :size="21"/></span>复核报告</div>
    </div>
  </div>
</template>
