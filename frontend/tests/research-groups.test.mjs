import test from 'node:test'
import assert from 'node:assert/strict'
import {groupExperiments} from '../src/research-groups.js'

const row = (id, fingerprint) => ({
  id, config:{dataset_version:'v1', snapshot_sha256:'a', protocol_fingerprint:fingerprint}
})
const evidence = {
  version:'v1', snapshot:'a',
  experiments:[{id:'1',fingerprint:'p1'},{id:'2',fingerprint:'p2'}],
}
test('Only checked rows within one protocol can be compared',()=>{
  const input = [row('1','p1'),row('2','p2'),row('3','p1'),row('4',null)]
  const result = groupExperiments(input,evidence)
  assert.deepEqual(result.map(g=>g.rows.map(r=>r.id)),[['1'],['2'],['3','4']])
})
test('A changed source, missing file or altered protocol cannot enter a comparison',()=>{
  const rows=[row('1','p1')]
  for (const index of [null,{...evidence,snapshot:'b'},{...evidence,version:'v2'},{...evidence,experiments:[]}]) {
    assert.equal(groupExperiments(rows,index)[0].id,'history')
  }
  assert.equal(groupExperiments([row('1','p2')],evidence)[0].id,'history')
})
