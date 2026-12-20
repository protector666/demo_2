import test from 'node:test'
import assert from 'node:assert/strict'
import { themeChartOption, chartPalette } from '../src/chart-theme.js'

const dark={primary:'#80cbed',secondary:'#79b6dc',third:'#edbc70',fourth:'#e0a0ba',text:'#edf3f8',muted:'#adbfce',border:'#304357',surface:'#18283a',subtle:'#203247',area:'rgba(128,203,237,.12)',secondaryArea:'rgba(121,182,220,.1)'}
test('dark charts adapt explicit series, grids and surface colors without changing data or formatters',()=>{
  const formatter=value=>`${value}%`
  const option={color:['#6860ef','#21a995'],yAxis:{axisLabel:{formatter,fontSize:10},splitLine:{lineStyle:{color:'#edf0f6'}}},
    series:[{name:'有效观看率',type:'line',data:[null,0,73.9495],areaStyle:{color:'rgba(104,96,239,.08)'}},
      {type:'pie',itemStyle:{borderColor:'#fff'},data:[{name:'#6860ef',value:25}]}]}
  const before=JSON.stringify(option),adapted=themeChartOption(option,dark)
  assert.deepEqual(adapted.color,['#80cbed','#79b6dc'])
  assert.equal(adapted.yAxis.splitLine.lineStyle.color,'#304357')
  assert.equal(adapted.series[1].itemStyle.borderColor,'#18283a')
  assert.equal(adapted.series[0].areaStyle.color,dark.area)
  assert.equal(adapted.yAxis.axisLabel.fontSize,12)
  assert.equal(adapted.yAxis.axisLabel.formatter,formatter)
  assert.deepEqual(adapted.series.map(s=>s.data),option.series.map(s=>s.data))
  assert.equal(JSON.stringify(option),before)
})
test('meaningful custom colors and readable sizes remain intact in light and dark themes',()=>{
  const source={series:[{itemStyle:{color:'#d90000'},label:{fontSize:16}}],xAxis:{axisLabel:{color:'rgb(1,2,3)'}}}
  for(const palette of [dark,{...dark,primary:'#16776b',surface:'#ffffff'}]){
    const adapted=themeChartOption(source,palette)
    assert.equal(adapted.series[0].itemStyle.color,'#d90000')
    assert.equal(adapted.series[0].label.fontSize,16)
    assert.equal(adapted.xAxis.axisLabel.color,'rgb(1,2,3)')
  }
})
test('chart colors come from inherited workspace tokens',()=>{
  const values={'--chart-1':' #16776b ','--chart-2':' #4383b6 ','--chart-3':'#aa7428','--chart-4':'#b26483','--chart-volume':' #dbe5ff ','--text':'#203640','--muted':'#5d707b','--border':'#dce5e9','--surface':'#fff','--subtle':'#edf3f5','--chart-area':'rgba(22,119,107,.09)','--chart-secondary-area':'rgba(67,131,182,.1)'}
  const palette=chartPalette({getPropertyValue:name=>values[name]})
  assert.equal(palette.primary,'#16776b');assert.equal(palette.secondary,'#4383b6')
  assert.equal(palette.volume,'#dbe5ff')
  assert.equal(palette.text,'#203640');assert.equal(palette.surface,'#fff')
})
test('raw chart observations are preserved even when their fields resemble appearance options',()=>{
  const observations=[{name:'raw',color:'#6860ef',fontSize:3,value:null}]
  const dataset={source:[['color','fontSize'],['#21a995',3]]}
  const option={dataset,series:[{type:'bar',data:observations,itemStyle:{color:'#6860ef'}}]}
  const adapted=themeChartOption(option,dark)
  assert.equal(adapted.dataset,dataset)
  assert.equal(adapted.series[0].data,observations)
  assert.equal(adapted.series[0].data[0].fontSize,3)
  assert.equal(adapted.series[0].data[0].color,'#6860ef')
  assert.equal(adapted.series[0].itemStyle.color,dark.primary)
})

test('both axes have readable defaults including secondary scales',()=>{
  const raw={xAxis:{},yAxis:[{name:'秒'},{axisLabel:{color:'#abc'}}]}
  const result=themeChartOption(raw,dark)
  assert.equal(result.xAxis.axisLabel.color,dark.muted)
  assert.equal(result.yAxis[0].nameTextStyle.color,dark.muted)
  assert.equal(result.yAxis[1].axisLabel.color,'#abc')
  assert.deepEqual(raw.xAxis,{})
})

test('partial chart configuration keeps the workspace tooltip, axis and legend contrast',()=>{
  const formatter = value => String(value)
  const option = {legend:[{}, {textStyle:{fontSize:15}}],tooltip:{trigger:'item',formatter},
    series:[{itemStyle:{color:'var(--chart-volume)'}}],
    yAxis:[{splitLine:{show:false}},{axisLine:{lineStyle:{width:2}}}]}
  const themed = themeChartOption(option,{...dark,volume:'#31456a'})
  assert.equal(themed.series[0].itemStyle.color,'#31456a')
  assert.equal(themed.tooltip.backgroundColor,dark.surface)
  assert.equal(themed.tooltip.textStyle.color,dark.text)
  assert.equal(themed.tooltip.trigger,'item')
  assert.equal(themed.tooltip.formatter,formatter)
  assert.equal(themed.legend[1].textStyle.color,dark.text)
  assert.equal(themed.legend[1].textStyle.fontSize,15)
  assert.equal(themed.yAxis[0].splitLine.show,false)
  assert.equal(themed.yAxis[1].axisLine.lineStyle.color,dark.border)
  assert.equal(themed.yAxis[1].axisLine.lineStyle.width,2)
  assert.equal(option.legend[0].textStyle,undefined)
})
