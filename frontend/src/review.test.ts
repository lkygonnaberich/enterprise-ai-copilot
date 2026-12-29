import { describe, expect, it } from 'vitest'
import { compareReports, elapsed, moveNode, type Report, type Role } from './review'

const single: Report = {
  review_id:'first',ticket_id:'ticket',draft_version:1,workflow_version:2,
  layout:'serial',strategy:'single',created_at:'2026-12-27T14:00:00Z',verdict:'clear',elapsed_ms:0,
  traces:[{node:'policy', planner:'direct', transport:'local', elapsed_ms:0,
    checks:[{tool:'evidence_window',level:'ok',detail:'有效'},{tool:'reconcile_amounts',level:'ok',detail:'一致'}],
    model_requests:0,input_tokens:null,output_tokens:null,error:null}],
}
const team:Report = {...single,review_id:'second',strategy:'team',layout:'parallel',elapsed_ms:30,
  traces:[{...single.traces[0],checks:[...single.traces[0].checks].reverse(),transport:'mcp',planner:'rules'}]}

describe('流程编辑与复核对照',()=>{
  it('只调整展示副本，首尾越界和外部拖入无效',()=>{
    const nodes:Role[] = ['materials','itinerary','policy']
    expect(moveNode(nodes,2,0)).toEqual(['policy','materials','itinerary'])
    expect(moveNode(nodes,0,1)).toEqual(['itinerary','materials','policy'])
    for(const [a,b] of [[-1,1],[1,3],[0,0],[4,2]]) expect(moveNode(nodes,a,b)).toEqual(nodes)
    expect(nodes).toEqual(['materials','itinerary','policy'])
  })
  it('相同角色检查允许不同顺序，亚毫秒不显示成零耗时',()=>{
    expect(compareReports([team,single],team)).toEqual({other:single,match:true})
    expect(elapsed(0)).toBe('<1 ms')
    expect(elapsed(30)).toBe('30 ms')
  })
  it('不同工单、版本、策略相同均不能成为对照',()=>{
    for(const patch of [{ticket_id:'other'},{draft_version:2},{workflow_version:0},{strategy:'team' as const}]) {
      expect(compareReports([{...single,...patch}],team)).toBeUndefined()
    }
  })
  it('结论相同但证据或角色不符，以及双方都失败均不能显示一致',()=>{
    const changed=structuredClone(team)
    changed.traces[0].checks[0].detail = '变更'
    expect(compareReports([single],changed)?.match).toBe(false)
    const roleChanged=structuredClone(team)
    roleChanged.traces[0].node='materials'
    expect(compareReports([single],roleChanged)?.match).toBe(false)
    expect(compareReports([{...single,verdict:'failed'}],{...team,verdict:'failed'})?.match).toBe(false)
  })
})
