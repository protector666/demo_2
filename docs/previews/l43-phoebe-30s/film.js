const $=s=>document.getElementById(s), clamp=(n,a=0,b=1)=>Math.min(b,Math.max(a,n)), mix=(a,b,k)=>a+(b-a)*k;
const smooth=k=>k*k*(3-2*k), step=(a,b,t)=>smooth(clamp((t-a)/(b-a)));
const iconPaths={lock:'M6 11h12v10H6z M9 11V8a3 3 0 016 0v3',pulse:'M2 13h5l3-9 5 16 3-10 2 3h2',grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',database:'M3 5c0-4 18-4 18 0s-18 4-18 0 M3 5v14c0 4 18 4 18 0V5 M3 12c0 4 18 4 18 0',arrow:'M3 3l18 8-8 2-3 8z',users:'M14 20v-3a5 5 0 00-10 0v3 M9 10a4 4 0 100-8 4 4 0 000 8 M17 3a4 4 0 010 7 M17 13q5 0 5 6',flask:'M8 2h8 M10 3v7L4 20q0 2 3 2h10q3 0 3-2l-6-10V3 M7 16h11',chart:'M3 20V9 M8 20v-7 M13 20v-9 M18 20V6 M2 13L9 6l4 2 8-7',copy:'M8 6h12v15H8z M5 17H3V2h13v2',down:'M5 9l7 7 7-7',moon:'M20 16A8.5 8.5 0 019 4a8.5 8.5 0 1011 12',expand:'M4 9V4h5 M15 20h5v-5 M4 4l6 6 M20 20l-6-6',calendar:'M3 5h18v16H3z M3 10h18 M8 2v5 M16 2v5',refresh:'M20 8a8 8 0 10.2 7 M20 3v5h-5',download:'M12 2v13 M7 10l5 5 5-5 M3 17v4h18v-4',file:'M5 2h10l4 4v16H5z M14 2v5h5 M8 14h8 M12 10l4 4-4 4',eye:'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z M15 12a3 3 0 11-6 0 3 3 0 016 0',play:'M6 3l14 9-14 9z',check:'M2 13l5 5L18 6 M12 16l2 2 9-11',timer:'M12 5a8 8 0 100 16 8 8 0 000-16 M9 2h6 M12 13l3-4',heart:'M12 21L3 12C-1 3 8 1 12 7c4-6 13-4 9 4z',book:'M2 4q5-2 10 2 5-4 10-2v15q-5-2-10 2-5-4-10-2z M12 6v15',x:'M5 5l14 14 M19 5L5 19'};
const icon=k=>'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+iconPaths[k]+'"/></svg>';
$('nav').innerHTML=['分析概览','数据管理','行为探索','用户画像','推荐实验室','时长偏差研究','报表中心'].map((n,i)=>'<li class="'+(i===0?'active':'')+'">'+icon(['grid','database','arrow','users','flask','chart','copy'][i])+n+'</li>').join('');
const labels=['独立曝光事件','活跃用户','有效观看率','近似完播率','平均观看时长','点赞率'];
$('kpis').innerHTML=labels.map((s,i)=>'<div class="kpi" id="kpi'+i+'"><label><i>'+icon(['eye','users','play','check','timer','heart'][i])+'</i>'+s+'</label><b></b><small></small></div>').join('');
document.querySelectorAll('[data-icon]').forEach(n=>n.innerHTML=icon(n.dataset.icon));
$('menu').innerHTML=['全部内容分类',...EVIDENCE[0].options].map((n,i)=>'<div id="opt'+i+'" class="'+(i===0?'selected':'')+'">'+n+'</div>').join('');
for(let i=0;i<7;i++)$('dust').append(document.createElement('i'));
const copy=['让菲比带路，查查有效观看率。','打开内容分类，选中「三农」。','筛选后的有效观看率是 73.7%。','点开指标。观看严格超过 3 秒，才算有效观看。','2,860 条记录中，有 2,108 条达标。','2,108 ÷ 2,860 ≈ 73.7%'];
const cueStart=[0,4.4,8.6,13.85,19.75,26.0], clicks=[4.52,7.38,13.35];
let activeData=-1,scale=1;const syncData=key=>{if(activeData===key)return;activeData=key;const e=EVIDENCE[key],v=e.values;const foot=['当前版本的已导入事件','当前筛选下的匿名用户','分母 '+v[0]+' 条有效观测','分母 '+v[0]+' 条有效观测','保留重播产生的观看时长','正例 '+e.likes.toLocaleString('en-US')+' / '+v[0]+' 条已知标签'];for(let i=0;i<6;i++){const n=$('kpi'+i);n.querySelector('b').textContent=v[i];n.querySelector('small').textContent=foot[i]}
 $('catName').textContent=key?'三农':'全部内容分类';$('clear').style.visibility=key?'visible':'hidden';
 $('num').lastElementChild.textContent=e.numerator.toLocaleString('en-US');$('den').lastElementChild.textContent=v[0];
 const Y=v=>127-110*v, X=i=>40+i*113;
 const lines=[1,2].map((j)=>'<polyline stroke="'+(j===1?'#1e8477':'#72a0ba')+'" stroke-width="3" fill="none" stroke-linejoin="round" points="'+e.trend.map((r,i)=>X(i)+','+Y(r[j])).join(' ')+'"/>').join('');
 $('trend').innerHTML=[1,.75,.5,.25,0].map(y=>'<path d="M38 '+Y(y)+'h690" stroke="#d9e4e7" stroke-dasharray="4 5"/><text x="0" y="'+(Y(y)+4)+'" font-size="12" fill="#687e85">'+Math.round(y*100)+'%</text>').join('')+lines;
 $('bars').innerHTML=[['独立曝光',e.denominator],['有效观看',e.numerator]].map(([n,v])=>'<div>'+n+'<b>'+v.toLocaleString('en-US')+'</b><em style="width:'+100*v/e.denominator+'%"></em></div>').join('')};
function resize(){scale=Math.min(innerWidth/1920,innerHeight/1080);$('set').style.transform='translate('+((innerWidth-1920*scale)/2)+'px,'+((innerHeight-1080*scale)/2)+'px) scale('+scale+')'}
// Offsets are measured in the unzoomed composition. Both actors and camera read these anchors.
function anchor(id,f=.5,vertical=0){
 const node=$(id);let x=0,y=0;for(let e=node;e&&e!==$('camera');e=e.offsetParent){x+=e.offsetLeft;y+=e.offsetTop}
 if(node.closest('#drawer'))x+=drawerShift;
 return {x:x+f*node.offsetWidth,y:y+vertical*node.offsetHeight};
}
function interp(points,t){
 let i=0;while(i+1<points.length&&points[i+1][0]<=t)i++;let a=points[i],b=points[i+1]||a;let w=a===b?0:step(a[0],b[0],t);
 return a.slice(1).map((x,j)=>mix(x,b[j+1],w))
}
let drawerShift=620;
function draw(t){
 syncData(t>=7.38?1:0);const open=step(13.35,14.06,t);
 drawerShift=(1-open)*622;$('drawer').style.transform='translateX('+drawerShift+'px)';$('drawer').style.visibility=open>0?'visible':'hidden';$('dimmer').style.opacity=open;$('dimmer').style.visibility=open>0?'visible':'hidden';$('dimmer').style.backdropFilter=open>.98?'blur(1.5px)':'none';
 const ctrl=$('catControl'),menu=$('menu');menu.style.left=ctrl.offsetLeft+'px';menu.style.top=(ctrl.offsetTop+ctrl.offsetHeight+2)+'px';menu.style.width=ctrl.offsetWidth+'px';menu.style.visibility=t>=4.52&&t<7.38?'visible':'hidden';menu.style.transform='scaleY('+(.9+.1*step(4.52,4.68,t))+')';$('opt1').className=t>=6.45?'hover':'';
 const spots={home:anchor('filters',.29),across:anchor('catControl',.18),select:anchor('catControl',.84),option:anchor('opt1',.85),kpi:anchor('kpi2',.72),edge:anchor('formula',.63),logic:anchor('formula',.83),num:anchor('num',.56),den:anchor('den',.51)};
 // The character lands in blank space at the real top edge of each control.
 let pos=spots.home,pose='idle',a=0,sx=1,sy=1,tilt=0;let lastLand=-2;
 spots.kpi.y=anchor('kpis').y;
 $('kpi2').style.background=t>10.45&&t<13.36?'#f0f7f4':'';
 const journeys=[[1.75,3.72,'home','across',59,2],[5.25,6.43,'across','option',47,1],[7.04,7.6,'option','select',29,1],[8.02,9.34,'select','kpi',67,1],[13.31,14.60,'kpi','edge',98,1],[17.08,18.24,'edge','logic',21,2],[19.68,20.84,'logic','num',47,1],[23.17,23.93,'num','den',28,1]];
 for(const [start,end,from,to,h,hops] of journeys){if(t<start){if(t>start-.23){a=step(start-.23,start,t);sx=1+.09*a;sy=1-.14*a;pose='crouch'}break}const src=spots[from],dst=spots[to];if(t<end){let w=clamp((t-start)/(end-start)),s=step(start,end,t),amp=Math.abs(Math.sin(w*Math.PI*hops));pos={x:mix(src.x,dst.x,s),y:mix(src.y,dst.y,s)-h*amp};pose=hops>1?'run':'air';sy=1+.055*amp;sx=1-.035*amp;tilt=(dst.x>=src.x?1:-1)*4*Math.sin(2*Math.PI*w);break}pos=dst;lastLand=end}
 if(t-lastLand>=0&&t-lastLand<.24&&pose==='idle'){a=Math.sin(Math.PI*(t-lastLand)/.24);sx=1+.095*a;sy=1-.12*a;pose='crouch'}
 if(pose==='idle'){pose=t<1.52||t>28.85?'wave':t>25&&t<27.65?'cheer':t>=14.6&&t<17.1||t>20.9&&t<23.0?'read':'idle';sy+=.009*Math.sin(t*5.25)}
 const c=interp([[0,1.00,773,431],[1.65,1.18,807,421],[3.8,1.38,1010,430],[6.9,1.49,1035,437],[8.1,1.39,1050,456],[9.6,1.55,1004,560],[12.95,1.59,988,544],[14.65,1.54,1465,434],[17.5,1.70,1454,445],[19.55,1.67,1475,472],[21.3,1.80,1515,572],[24.7,1.83,1528,605],[27.0,1.70,1512,557],[30,1.66,1524,560]],t);
 const z=c[0],cx=clamp(960-z*c[1],1920*(1-z),0),cy=clamp(500-z*c[2],1080*(1-z),0);$('camera').style.transform='translate('+cx+'px,'+cy+'px) scale('+z+')';
 const sprite=$('sprite');const px=Math.round(pos.x*2)/2, py=Math.round(pos.y*2)/2;
 sprite.style.transform='translate('+(px-76)+'px,'+(py-159.6)+'px) rotate('+tilt+'deg) scale('+sx+','+sy+')';
 drawPhoebe(sprite,t,pose,0,{x:t<3?.75:t<7?.35:t<13?-.6:t<24?.55:0,y:t>4&&t<7||t>14&&t<25?.8:0});
 // Cursor travels independently of the software character. Contacts move before their UI changes.
 const m0=anchor('dataset',.18,.72),m1=anchor('catControl',.80,.58),mo=anchor('opt1',.27,.56),m2=anchor('kpi2',.38,.52),m3=anchor('formula',.26,.62),m4=anchor('num',.86,.55),m5=anchor('den',.85,.56);
 const [mx,my]=interp([[0,m0.x-72,m0.y+80],[1.7,m0.x+10,m0.y+12],[3.99,m1.x,m1.y],[4.77,m1.x,m1.y],[6.71,mo.x,mo.y],[7.60,mo.x,mo.y],[9.7,m2.x+27,m2.y+58],[12.91,m2.x,m2.y],[13.56,m2.x,m2.y],[15.02,m3.x,m3.y+10],[17.9,m3.x+124,m3.y],[20.90,m4.x,m4.y],[22.62,m4.x,m4.y],[24.09,m5.x,m5.y],[26.10,m5.x,m5.y],[28.4,m5.x-70,m5.y+44],[30,m5.x-70,m5.y+44]],t);
 const clickAt=Math.max(-9,...clicks.filter(k=>k<=t));let age=t-clickAt;const ring=$('click');ring.style.opacity=age<.48?1-age/.48:0;ring.style.transform='translate('+(mx-18)+'px,'+(my-18)+'px) scale('+(.35+Math.min(age,.48)*2.9)+')';$('cursor').style.transform='translate('+mx+'px,'+my+'px) scale('+(1-.12*(age<.19?Math.sin(Math.PI*age/.19):0))+')';
 const dustAge=t-lastLand;[...$('dust').children].forEach((e,i)=>{let u=dustAge/.39;e.style.opacity=u>=0&&u<1?(1-u)*.9:0;e.style.left=(px+(i-3)*5+(i-3)*7*u)+'px';e.style.top=(py-3-Math.sin(u*Math.PI)*(6+2*(i%3)))+'px'});
 const cue=cueStart.filter(v=>t>=v).length-1,cap=$('caption');cap.textContent=copy[cue];cap.className=cue===5?'result':'';cap.style.opacity=cue===0?mix(.78,1,step(0,.25,t)):.84+.16*step(cueStart[cue],cueStart[cue]+.17,t);
 const chapter=t<8.55?0:t<19.72?1:2;$('index').textContent=['01 / 03','02 / 03','03 / 03'][chapter];$('chName').textContent=['选择样本','打开指标','核对分母'][chapter];
 return {pose,foot:[px*z+cx,py*z+cy],camera:[z,cx,cy],cue,chapter};
}
let time=0;const playhead={get sec(){return time},set sec(v){time=v;draw(v)}};
const timeline=gsap.timeline({paused:true}).fromTo(playhead,{sec:0},{sec:30,ease:'none',duration:30},0);
window.__timelines=window.__timelines||{};window.__timelines.phoebe=timeline;
window.renderAt=async t=>{time=clamp(Number(t)||0,0,30);timeline.pause().time(time);return draw(time)};
const audio=$('soundtrack'),params=new URLSearchParams(location.search);resize();draw(Number(params.get('t')||0));
addEventListener('resize',()=>{resize();draw(time)});
if(!params.has('export')&&!params.has('t')&&self===top&&location.protocol==='file:'){
 const toggle=async()=>{if(!audio.paused){audio.pause();return}if(audio.ended)audio.currentTime=0;await audio.play()};
 document.addEventListener('click',()=>toggle().catch(()=>{}));document.addEventListener('keydown',e=>{if(e.code==='Space'){e.preventDefault();toggle().catch(()=>{})}});
 audio.addEventListener('play',()=>timeline.time(audio.currentTime).play());
 audio.addEventListener('pause',()=>timeline.pause().time(audio.currentTime));
 audio.addEventListener('seeked',()=>timeline.time(audio.currentTime));
 audio.addEventListener('timeupdate',()=>{if(Math.abs(timeline.time()-audio.currentTime)>.10)timeline.time(audio.currentTime)});
 audio.addEventListener('ended',()=>timeline.pause().time(30));
}
