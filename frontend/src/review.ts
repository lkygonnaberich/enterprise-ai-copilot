import type { Api } from './api/client'

export type Role = Api['ReviewerTrace']['node']
export type Report = Api['ReviewRecord']
export const roles = {
  policy: {name:'制度与金额', detail:'条款有效期与金额复算'},
  materials: {name:'凭证材料', detail:'材料缺项与声明范围'},
  itinerary: {name:'行程日期', detail:'出发、住宿与乘车日'},
} satisfies Record<Role, {name:string, detail:string}>
export const verdicts = {clear:'检查通过', manual:'转人工复核', blocked:'未通过', failed:'执行失败'}
export const layouts = {serial:'串行', parallel:'并行'}
export const plans = {direct:'单流程直调', rules:'规则规划', model:'模型规划', simulated:'模拟模型'}
export const tools = {evidence_window:'条款有效期', reconcile_amounts:'金额复算', coverage:'材料覆盖', receipt_scope:'票据声明', travel_dates:'日期一致性'}
export const levels = {ok:'通过', note:'提示', manual:'待人工核对', blocked:'未通过'}
export const elapsed = (ms:number) => ms ? ms + ' ms' : '<1 ms'
export const flagged = (trace:Api['ReviewerTrace']) =>
  Boolean(trace.error || trace.checks.some(c=>c.level==='manual' || c.level==='blocked'))
export const strategy = (item:Report) => item.strategy === 'single' ? '单流程' : layouts[item.layout] + '协作'

export function moveNode(nodes:Role[], from:number, to:number) {
  const next = [...nodes]
  if (from !== to && from >= 0 && from < nodes.length && to >= 0 && to < nodes.length) {
    next.splice(to, 0, next.splice(from, 1)[0])
  }
  return next
}

export function compareReports(items:Report[], report:Report) {
  const other = items.find(r => r.ticket_id === report.ticket_id && r.draft_version === report.draft_version &&
    r.workflow_version === report.workflow_version && r.strategy !== report.strategy)
  if (!other) return
  // 模型可以交换同一角色内的工具顺序，按角色与工具对照结果。
  function signature(item:Report) {
    const checks = item.traces.flatMap(trace =>
      trace.checks.map(c => JSON.stringify([trace.node, c.tool, c.level, c.detail])))
    return JSON.stringify([item.verdict, checks.sort()])
  }
  return {other, match: report.verdict !== 'failed' && signature(other) === signature(report)}
}
