// Run against an isolated loopback workbench. Requires Playwright Core and local Chrome.
const { chromium } = require('playwright-core')
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const [base, output, variant] = process.argv.slice(2)
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(base))
assert(['before','after'].includes(variant))

async function run() {
  fs.mkdirSync(output)
  const browser = await chromium.launch({channel:'chrome', headless:true, chromiumSandbox:true})
  try {
    const page = await browser.newPage({viewport:{width:1440,height:960},reducedMotion:'reduce'})
    const samples = [], errors = []
    page.on('pageerror', e => errors.push(e.message))
    const sources = ['shortvideo','vk_lsvd','kuairand_pure']
    for (let round = 0; round <= 5; round++) {
      for (const source of sources) {
        await page.goto('about:blank')
        const api = page.waitForResponse(r => new URL(r.url()).pathname === '/api/overview')
        await page.goto(base + '/#overview?dataset=' + source, {waitUntil:'commit'})
        const sample = await page.evaluate(async after => {
          const frame = () => new Promise(requestAnimationFrame)
          async function ready(selector) {
            while (!document.querySelector(selector)) {
              if (performance.now() > 20000) throw Error('Timeout waiting for '+selector)
              await frame()
            }
            await frame()
            return Math.round(performance.now())
          }
          const kpi = await ready('.kpi-strip strong')
          const chart = await ready('.trend-panel canvas,.trend-panel svg[width]:not(.lucide)')
          const finding = after ? await ready('.pulse-insight[data-state="ready"]') : null
          const start = performance.now()
          document.querySelector('.switch-trend').click()
          const toggle = Math.round(await ready('.trend-data tbody tr') - start)
          document.querySelector('.switch-trend').click()
          const resource = performance.getEntriesByType('resource').find(t=>t.name.includes('/api/overview?'))
          return {kpi,chart,finding,toggle,overviewMs:Math.round(resource.duration)}
        }, variant==='after')
        const data = await (await api).json()
        assert.equal(data.dataset.id,source)
        const {version} = data.dataset
        const file = path.join(output,source+'.json')
        if (!round) fs.writeFileSync(file,JSON.stringify(data))
        else {
          assert.deepEqual(data, JSON.parse(fs.readFileSync(file)))
          samples.push({source,version,round,...sample})
        }
        if (round === 1) {
          await page.waitForTimeout(500)
          await page.screenshot({path:path.join(output, source+'.png')})
        }
      }
    }
    assert.deepEqual(errors,[])
    fs.writeFileSync(path.join(output,'samples.json'),JSON.stringify(samples,null,2))
    for(const source of sources) {
      const rows = samples.filter(r=>r.source===source)
      console.log(source, Object.fromEntries(['kpi','chart','finding','toggle','overviewMs'].map(k=>
        [k,rows.map(r=>r[k]).sort((a,b)=>a-b)[2]])))
    }
  } finally { await browser.close() }
}
run().catch(error=>{console.error(error);process.exitCode=1})
