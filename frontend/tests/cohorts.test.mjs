import test from 'node:test'
import assert from 'node:assert/strict'
import { readWorkspaceRoute, routeState, workspaceHref } from '../src/workspace-route.js'
import { segmentStyle, definition, describeRule, parseRule, readShelf, step, trail } from '../src/cohorts.js'
import { describeScope, restoreFilters, settingsIssue } from '../src/reports.js'

const form = {name:'深度观看',min:10,max:'',segment:'deep'}
const scope = routeState('#users?week=0&dataset=vk_lsvd&threshold=0.85')
const raw = JSON.stringify(definition(scope,'v1',form))

test('route round trip preserves week zero, opaque user IDs, group and search', () => {
  const user = {...scope, profile:'../007 + ?#%/中文', query:'A&B', pageNumber:3, cohort:raw}
  const href = workspaceHref('users',scope.dataset,user)
  assert.deepEqual(routeState(href),user)
  const rows = routeState(workspaceHref('behaviors',scope.dataset,{...user,orderBy:'watch_ratio',direction:'asc'}))
  assert.equal(rows.profile,'')
  assert.equal(rows.query,'A&B')
  assert.equal(rows.pageNumber,3)
  assert.equal(rows.orderBy,'watch_ratio')
  assert.equal(rows.direction,'asc')
})

test('source-specific filters and invalid values are not forwarded', () => {
  assert.deepEqual(readWorkspaceRoute('#overview?dataset=vk_lsvd&week=0&start=2026-01-01&exposure=random'),
    {page:'overview',dataset:'vk_lsvd',week:0})
  assert.deepEqual(readWorkspaceRoute('#users?week=0&exposure=random&threshold=4&start=2023-02-29&p=-1'),
    {page:'users',dataset:'shortvideo'})
  assert.deepEqual(readWorkspaceRoute('#users?dataset=wrong&q=foreign&user=12'),
    {page:'users',dataset:'shortvideo'})
  const source = 'kuairand_pure'
  const view = {page:'reports',dataset:source,exposurePolicy:'random',category:'a + b',start:'2023-01-01',
    reportKind:'behaviors',reportTab:'export'}
  assert.deepEqual(readWorkspaceRoute(workspaceHref('reports',source,view)),view)
  assert.equal(routeState('#overview?cohort=').cohort,'invalid')
})

test('analysis steps retain time and source while excluding raw IDs and list searches', () => {
  const user = {...scope, profile:'secret', query:'private', pageNumber:6, cohort:raw}
  const steps = trail(['#overview','#overview?dataset=vk_lsvd'],user)
  assert.deepEqual(steps,['#overview?dataset=vk_lsvd','#users?dataset=vk_lsvd&week=0&threshold=0.85'])
  assert.equal(step(user),steps[1])
  assert.deepEqual(trail(steps,user),steps)
  const items = [{raw,steps}]
  const storage = {getItem:()=>JSON.stringify(items)}
  assert.deepEqual(readShelf(storage,scope.dataset),items)
  assert.throws(()=>readShelf(storage,'shortvideo'))
  assert.throws(()=>readShelf({getItem:()=>'{bad'},scope.dataset))
  assert.equal(parseRule('bad'),null)
})

test('reports recover membership and a different observation window independently', () => {
  const settings = {dataset_id:scope.dataset,dataset_version:'v1',cohort:raw,kind:'overview',week:2,
    fields:['value'],format:'xlsx',completion_threshold:.9}
  const dataset = {id:scope.dataset,version:'v1'}
  assert.equal(settingsIssue(settings,dataset),'')
  assert.equal(restoreFilters(settings).week,2)
  assert.equal(restoreFilters(settings).cohort,raw)
  assert.match(describeRule(parseRule(raw)),/第 0 周.*至少 10.*深度观看/)
  assert.match(describeScope(settings),/深度观看.*第 0 周.*第 2 周/)
  assert.ok(settingsIssue({...settings,kind:'experiments'},dataset))
  assert.ok(settingsIssue({...settings,cohort:raw.replace('v1','v2')},dataset))
})

test('a detail report keeps keyword and ordering across reload and covers all matching pages',()=>{
  const scope = {...routeState('#behaviors?sort=watch_time&dir=asc&q=%2307&p=2'),reportKind:'behaviors'}
  const report = routeState(workspaceHref('reports',scope.dataset,scope))
  assert.equal(report.query,'#07')
  assert.equal(report.orderBy,'watch_time')
  assert.equal(report.direction,'asc')
  assert.equal(report.pageNumber,1)
  assert.equal(routeState(step(report)).query,'')
})

test('segment colors and display order are stable for filtered user lists',()=>{
  const ordered = ['轻度浏览','深度观看','高频探索'].map(segmentStyle).sort((a,b)=>a.order-b.order)
  assert.deepEqual(ordered.map(group=>group.color),['var(--chart-1)','var(--chart-2)','var(--chart-3)'])
  assert.deepEqual(['轻度浏览'].map(segmentStyle),[ordered[2]])
  assert.equal(segmentStyle('未提供').color,'var(--muted)')
})
