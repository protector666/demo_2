import test from 'node:test'
import assert from 'node:assert/strict'
import { routeState, workspaceHref } from '../src/workspace-route.js'
import { labTabs, kuaiTabs, studyTabs, defaultLab, selectionIssue } from '../src/lab-route.js'
import { studies } from '../src/vkGuide.js'

const roundtrip = state=>routeState(workspaceHref('experiments',state.dataset,state))
test('all research sections, including ShortVideo specialist studies, round trip',()=>{
  for(const [dataset,tabs] of [['shortvideo',labTabs],['vk_lsvd',studies],['kuairand_pure',kuaiTabs]]) {
    for(const [section] of tabs) {
      const lab={...defaultLab(dataset),section}
      assert.deepEqual(roundtrip({dataset,lab}).lab,lab)
    }
  }
  for(const [study] of studyTabs) {
    const lab={...defaultLab('shortvideo'),section:'studies',study}
    assert.deepEqual(roundtrip({dataset:'shortvideo',lab}).lab,lab)
  }
})
test('source-specific allowlists exclude stale links and unrelated pages',()=>{
  assert.equal(routeState('#experiments?lab=recall').lab.section,'strategy')
  assert.equal(routeState('#experiments?dataset=vk_lsvd&lab=rankings').lab.section,'official')
  assert.equal(routeState('#experiments?dataset=kuairand_pure&lab=protection').lab.section,'result')
  assert.equal(routeState('#experiments?lab=studies&study=invalid').lab.study,'ranking')
  assert.equal(routeState('#overview?lab=cases').lab.section,'strategy')
  const state=routeState('#experiments?dataset=vk_lsvd&week=0&lab=budget')
  assert.equal(workspaceHref('users',state.dataset,state),'#users?dataset=vk_lsvd&week=0')
})

const a='a'.repeat(32), b='b'.repeat(32), protocol='c'.repeat(64)
const groups=[{id:protocol,rows:[a,b].map(id=>({id,config:{seed:42}}))}]
test('ambiguous protocols and obsolete sections cannot discard comparison errors',()=>{
  for(const query of [`protocol=${protocol}&protocol=history&pair=${a}`,
    'lab=obsolete&pair=bad',`lab=obsolete&selected=${a}`]) {
    const state=routeState('#experiments?'+query)
    assert.ok(selectionIssue(state.lab,groups))
    assert.ok(selectionIssue(roundtrip(state).lab,groups))
  }
  assert.equal(selectionIssue(routeState('#experiments?lab=obsolete').lab,groups),'')
  for(const dataset of ['vk_lsvd','kuairand_pure']) {
    assert.deepEqual(routeState(`#experiments?dataset=${dataset}&lab=obsolete&pair=bad`).lab,defaultLab(dataset))
  }
})
test('record selections must belong to the linked verified protocol',()=>{
  const other='d'.repeat(64)
  const split=[{id:protocol,rows:[groups[0].rows[0]]},{id:other,rows:[groups[0].rows[1]]}]
  const state=routeState(`#experiments?lab=results&protocol=${protocol}&selected=${a},${b}`)
  assert.ok(selectionIssue(state.lab,split))
  assert.equal(selectionIssue(state.lab,groups),'')
})
test('pair order, result selections and empty versus default objectives are preserved',()=>{
  for(const goals of [[],['coverage','seconds']]) {
    const lab={...defaultLab('shortvideo'),protocol,pair:[b,a],selected:[a,b],goals,accuracy:'precision',front:true}
    assert.deepEqual(roundtrip({dataset:'shortvideo',lab}).lab,lab)
    assert.equal(selectionIssue(lab,groups),'')
  }
})
test('unverified, missing and duplicate models never silently substitute a comparison',()=>{
  for(const pair of [a+','+a,'unknown',a+'&pair='+b,a+','+'e'.repeat(32)]) {
    const state=routeState('#experiments?protocol='+protocol+'&pair='+pair)
    assert.ok(selectionIssue(roundtrip(state).lab,groups))
  }
  const lab={...defaultLab('shortvideo'),protocol,pair:[a,b]}
  assert.ok(selectionIssue(lab,[]))
  assert.ok(selectionIssue(lab,[{id:protocol,rows:[groups[0].rows[0],{id:b,config:{seed:7}}]}]))
})
