import type { Api } from './api/client'

export function recheckMessage(reason: Api['Draft']['recheck_reason']) {
  if (reason === 'application_day_changed') return '申请日期已变化，请重新计算'
  if (reason === 'policy_changed') return '适用制度或计算结果已变化，请重新计算'
  return '上次执行未完成，请重新计算'
}

export const examples = [
  { name: 'book', title: '查住宿标准', text: '深圳出差，住宿标准是多少？' },
  { name: 'receipt', title: '预审报销', text: '深圳出差 3 天 2 晚，每晚 650 元，高铁往返共 860 元，能报多少？' },
  { name: 'case', title: '准备出差申请', text: '下周一从长沙到上海出差 3 天，做项目验收。' },
] as const

export const labels: Record<string, string> = {
  train_seat:'高铁席别', receipt_status:'普通票据声明', purpose:'出差事由', start_date:'出发日期',
  end_date:'返回日期', check_in:'入住日期', check_out:'退房日期', rail_dates:'乘车日期',
  hotel_nights:'住宿晚数', hotel_rate_cny:'每晚房价', hotel_rates_cny:'逐晚房价', hotel_total_cny:'住宿总价',
  expense_scope:'申报范围', city:'目的地', origin:'出发地', travel_days:'行程天数', budget:'预算范围',
  train_round_trip_total_cny:'高铁往返总额', correction:'更正信息', policy:'适用制度', seat_manual:'人工判断席别',
  travel_dates:'行程日期', charges:'实际费用', unsupported_scope:'适用范围', allocation_confirmed:'跨期均价分配',
  invoice:'住宿发票', stay_details:'入住明细', itinerary:'交通行程', fare_proof:'费用凭证',
  explanation:'超标情况说明', manager_approval:'负责人审批记录', declared_materials:'材料声明',
  search_policy:'检索适用制度', extract_expense:'识别本轮字段', calculate_expense:'逐晚核算费用',
  check_compliance:'核对适用范围', check_materials:'检查票据和附件', generate_report:'生成预审草稿',
  create_ticket:'本人确认后建单', policy_qa:'制度问答', ticket_lookup:'查看工单',
  route:'识别意图', extract:'提议字段', business:'核验与执行', express:'核验回答',
  intent:'意图', expression:'表达', answer:'依据问答', tool:'工具选择', ok:'成功', fallback:'已降级',
  workflow:'流程问题', citation:'依据不准确', missing:'信息遗漏', incorrect:'结论或金额有误',
  vector:'中文向量', hybrid:'混合检索', rerank:'融合重排', bm25:'BM25 关键词',
  get_ticket:'查询本人工单', completed:'已完成', cancelled:'已取消', interrupted:'上次执行已中断',
  needs_info:'需补充信息', no_evidence:'缺少制度依据', conflict:'条款冲突', manual_review:'待人工判断',
  out_of_scope:'超出支持范围', failed:'执行失败', running:'执行中', pending_review:'待审核',
  pending_manual_review:'待人工复核', expense_review:'报销预审', trip_application:'出差申请',
  hotel:'仅住宿', rail:'仅高铁', hotel_and_rail:'住宿和高铁', declared_complete:'本人声明齐全 · 未验真',
  incomplete:'材料不全', unknown:'未提供', second:'二等座', other:'其他席别',
  estimated_within:'预计标准内', pending:'待核', manual:'待人工判断', none:'无费用',
}
export const label = (key?: string | null) => key ? labels[key] ?? key : '待补充'
export function amount(value?: string | null) {
  if (value == null) return '待补'
  const [int, cent] = value.split('.')
  return '¥' + int.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + '.' + cent
}
export const showTime = (value:string) => new Intl.DateTimeFormat('zh-CN',{
  timeZone:'Asia/Shanghai', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hour12:false,
}).format(new Date(value))
