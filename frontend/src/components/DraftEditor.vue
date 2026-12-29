<script setup lang="ts">
import { ref } from 'vue'
import type { Api } from '../api/client'
import { labels } from '../ui'

const props = defineProps<{ draft:Api['Draft']; saving:boolean; stale:boolean }>()
const emit = defineEmits<{ save: [patch:Api['Fields']]; back:[]; reload:[] }>()
const trip = props.draft.kind === 'trip_application'
const f = ref<Api['Fields']>(JSON.parse(JSON.stringify(props.draft.fields)))
f.value.receipt_status ??= 'unknown'
const min = ref(f.value.budget?.min_cny ?? '')
const max = ref(f.value.budget?.max_cny ?? '')
const prices = ref(f.value.hotel_rates_cny?.join('，') ?? '')
const pricing = ref(f.value.hotel_rates_cny ? 'list' : f.value.hotel_total_cny != null ? 'total' : 'rate')
const railA = ref(f.value.rail_dates?.[0] ?? '')
const railB = ref(f.value.rail_dates?.[1] ?? '')
const error = ref('')
const exception = ref(f.value.declared_materials?.filter(k => ['explanation','manager_approval'].includes(k)) ?? [])

function sameStay() {
  f.value.check_in = f.value.start_date
  f.value.check_out = f.value.end_date
}
function sameRail() {
  railA.value = f.value.start_date ?? ''
  railB.value = f.value.end_date ?? ''
}
function money(raw?: string | null) {
  const value = raw?.trim()
  if (!value) return null
  if (!/^(0|[1-9]\d{0,7})(\.\d{1,2})?$/.test(value)) throw new Error('金额请输入非负数，最多保留两位小数。')
  const [a, b = ''] = value.split('.')
  return a + '.' + b.padEnd(2, '0')
}
function submit() {
  error.value = ''
  try {
    const value = f.value
    const patch: Api['Fields'] = {
      city:value.city?.trim() || null, purpose:value.purpose?.trim() || null,
      start_date: value.start_date || null, end_date: value.end_date || null,
      travel_days:typeof value.travel_days === 'number' ? value.travel_days : null,
    }
    if (trip) {
      patch.origin = value.origin?.trim() || null
      const lower = money(min.value), upper = money(max.value)
      patch.budget = lower || upper ? { min_cny: lower || upper!, max_cny:upper || lower! } : null
    } else {
      const hotel = value.expense_scope !== 'rail'
      const train = value.expense_scope !== 'hotel'
      patch.expense_scope = value.expense_scope || null
      patch.check_in = hotel && value.check_in || null
      patch.check_out = hotel && value.check_out || null
      patch.hotel_nights = hotel && typeof value.hotel_nights === 'number' ? value.hotel_nights : null
      patch.hotel_rate_cny = hotel && pricing.value==='rate' ? money(value.hotel_rate_cny) : null
      patch.hotel_rates_cny = hotel && pricing.value==='list' && prices.value.trim() ?
        prices.value.trim().split(/[，,、\s]+/).map(x => money(x)!) : null
      patch.hotel_total_cny = hotel && pricing.value==='total' ? money(value.hotel_total_cny) : null
      patch.average_confirmed = pricing.value==='total' && !!value.average_confirmed
      patch.allocation_confirmed = !!value.allocation_confirmed
      const days = [railA.value,railB.value].filter(Boolean)
      patch.rail_dates = train && days.length ? days : null
      patch.train_round_trip_total_cny = train ? money(value.train_round_trip_total_cny) : null
      patch.train_seat = train && value.train_seat || null
      patch.receipt_status = value.receipt_status || 'unknown'
      patch.declared_materials = exception.value
      if (!train && props.draft.fields.train_round_trip_total_cny === '0.00') {
        patch.train_round_trip_total_cny = '0.00'
      }
    }
    // 只发本次修改。把预填的“票据齐全”原样发回会被误认为对新增项目的声明。
    const original: Api['Fields'] = {
      receipt_status: 'unknown', declared_materials: [], average_confirmed: false,
      allocation_confirmed: false, ...props.draft.fields,
    }
    for (const key of Object.keys(patch) as (keyof Api['Fields'])[]) {
      if (JSON.stringify(patch[key] ?? null) === JSON.stringify(original[key] ?? null)) delete patch[key]
    }
    if (!Object.keys(patch).length) throw new Error('还没有修改字段，可以直接返回预览。')
    emit('save',patch)
  } catch (err) { error.value = (err as Error).message }
}
</script>

<template>
  <form class="editor" @submit.prevent="submit">
    <p class="muted">修改后会生成新版本，旧预览随即失效。信息暂缺时可以先保存。</p>
    <div class="form-grid">
      <label v-if="trip">出发地<input v-model="f.origin" maxlength="80" placeholder="出发城市" /></label>
      <label>目的地<input v-model="f.city" maxlength="80" placeholder="目的城市" /></label>
      <label v-if="!trip">申报范围<select v-model="f.expense_scope"><option :value="null">请选择</option><option value="hotel">仅住宿</option><option value="rail">仅高铁</option><option value="hotel_and_rail">住宿和高铁</option></select></label>
      <label>出发日期<input v-model="f.start_date" type="date" /></label>
      <label>返回日期<input v-model="f.end_date" type="date" /></label>
      <label>出差天数<input v-model.number="f.travel_days" type="number" min="1" placeholder="按实际行程填写" /></label>
      <label>出差事由<input v-model="f.purpose" maxlength="500" placeholder="例如项目验收" /></label>
      <template v-if="trip">
        <label>预算下限（元）<input v-model="min" inputmode="decimal" placeholder="0.00" /></label>
        <label>预算上限（元）<input v-model="max" inputmode="decimal" placeholder="确定金额可只填一项" /></label>
      </template>
      <template v-else>
        <template v-if="f.expense_scope !== 'rail'">
          <h4>住宿明细 <button type="button" class="plain accent" @click="sameStay">入住和退房同起止日</button></h4>
          <label>入住日期<input v-model="f.check_in" type="date" /></label>
          <label>退房日期<input v-model="f.check_out" type="date" /></label>
          <label>住宿晚数<input v-model.number="f.hotel_nights" type="number" min="0" max="366" placeholder="可由入住日期计算" /></label>
          <label>计价方式<select v-model="pricing"><option value="rate">每晚同价</option><option value="list">逐晚明细</option><option value="total">仅有合计</option></select></label>
          <label v-if="pricing==='rate'" class="full">每晚含税房价（元）<input v-model="f.hotel_rate_cny" inputmode="decimal" /></label>
          <label v-else-if="pricing==='list'" class="full">逐晚金额（元）<input v-model="prices" placeholder="多晚用逗号分隔" /></label>
          <template v-else>
            <label class="full">住宿合计（元）<input v-model="f.hotel_total_cny" inputmode="decimal" /></label>
            <label class="check full"><input v-model="f.average_confirmed" type="checkbox" />明确按均价结算，余分按时间顺序分配</label>
            <label v-if="draft.missing.includes('allocation_confirmed')" class="check full"><input v-model="f.allocation_confirmed" type="checkbox" />我已核对跨制度期间逐晚分配</label>
          </template>
        </template>
        <template v-if="f.expense_scope !== 'hotel'">
          <h4>高铁明细 <button type="button" class="plain accent" @click="sameRail">乘车日期同行程</button></h4>
          <label>去程日期<input v-model="railA" type="date" /></label>
          <label>返程日期<input v-model="railB" type="date" /></label>
          <label>高铁往返总额（元）<input v-model="f.train_round_trip_total_cny" inputmode="decimal" /></label>
          <label>高铁席别<select v-model="f.train_seat"><option :value="null">待补充</option><option value="second">二等座</option><option value="other">其他席别</option></select></label>
        </template>
        <h4>票据与附件</h4>
        <label class="full">普通票据声明<select v-model="f.receipt_status"><option value="unknown">未声明</option><option value="incomplete">普通票据不齐全</option><option value="declared_complete">本人声明普通票据齐全（未验真）</option></select></label>
        <small class="full">新增费用类型后，原有声明不覆盖新项目。保存后请重新核对普通票据。</small>
        <template v-if="draft.summary?.excess_cny && draft.summary.excess_cny !== '0.00'">
          <label v-for="key in ['explanation','manager_approval']" :key="key" class="check"><input v-model="exception" type="checkbox" :value="key" />已附{{ labels[key] }}</label>
        </template>
      </template>
    </div>
    <p v-if="error" role="alert" class="error-text">{{ error }}</p>
    <div v-if="stale" class="panel-actions">
      <button type="button" class="primary" :disabled="saving" @click="emit('reload')">放弃本次修改，重新预览</button>
    </div>
    <div v-else class="panel-actions">
      <button type="button" class="secondary" :disabled="saving" @click="emit('back')">返回预览</button>
      <button type="submit" class="primary" :disabled="saving">保存并重新计算</button>
    </div>
  </form>
</template>
