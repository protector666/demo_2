/* Poseable low-resolution character drawn for this film from the supplied Phoebe reference.
   Shapes are rasterized onto one integer grid. Eyes, sleeves, boots and hair move separately. */
function drawPhoebe(canvas,time,pose,travel,gaze){
 const ctx=canvas.getContext('2d');ctx.clearRect(0,0,80,88);
 const ink='#282639',navy='#34374e',blue='#3d7196',cream='#fffbed',snow='#fffdfa',shade='#c8c4ce',gold='#f4db9e',sun='#ffeaba',lit='#fff3c9',hshadow='#d4af7a',face='#ffe3cd',skinShadow='#efbaa8',eyeInk='#3b2a46';
 const stepping=pose==='run',beat=Math.floor(time*9)%2,joy=pose==='cheer',reading=pose==='read',wave=pose==='wave',jump=pose==='air',crouch=pose==='crouch';
 let dx=0,dy=0;
 function poly(col,pts){ctx.fillStyle=col;const p=pts.map(([x,y])=>[Math.round(x+dx),Math.round(y+dy)]);let lo=Math.min(...p.map(a=>a[1])),hi=Math.max(...p.map(a=>a[1]));for(let y=lo;y<hi;y++){let xx=[];for(let k=0;k<p.length;k++){let [x1,y1]=p[k],[x2,y2]=p[(k+1)%p.length];let yy=y+.5;if((y1<=yy&&yy<y2)||(y2<=yy&&yy<y1))xx.push(x1+(yy-y1)*(x2-x1)/(y2-y1))}xx.sort((a,b)=>a-b);for(let j=0;j<xx.length;j+=2){let x=Math.ceil(xx[j]-.5);ctx.fillRect(x,y,Math.max(0,Math.ceil(xx[j+1]-.5)-x),1)}}}
 function rect(c,x,y,w,h){ctx.fillStyle=c;ctx.fillRect(Math.round(x+dx),Math.round(y+dy),w,h)}
 function layered(outline,fill,inner){poly(ink,outline);poly(fill,inner)}
 // Long locks spread around a short ivory coat.
 const sway=(jump?2:stepping?(beat?1:-1):0);
 poly(ink,[[16,26],[58,23],[66,34],[67,51],[69+sway,66],[73+sway,74],[70+sway,78],[57,78],[52,73],[28,73],[22,78],[8+sway,78],[6+sway,74],[10+sway,65],[12,51],[11,35]]);
 poly(gold,[[17,28],[59,26],[64,35],[65,54],[68+sway,68],[70+sway,74],[67,76],[58,76],[52,69],[26,70],[20,76],[9+sway,76],[9+sway,71],[13,60],[14,41]]);
 poly(hshadow,[[16,52],[23,52],[27,69],[20,75],[14,76],[19,70]]);poly(hshadow,[[55,48],[59,51],[59,67],[66,76],[59,74],[52,69]]);
 poly(sun,[[13,49],[17,45],[16,60],[12,71],[10,72]]);poly(lit,[[62,39],[64,45],[65,57],[62,54]]);
 // Feet contact the surface at row 84.
 const left=stepping?(beat?-3:3):0,right=stepping?-left:0,footUp=jump?-4:0;
 const shoe=(x,y,mirror)=>{dy=y;dx=x;poly(ink,[[0,0],[8,0],[9,5],[10+mirror,7],[9+mirror,10],[-3+mirror,10],[-4+mirror,8],[-2,4]]);rect('#564a51',0,3,6,4);rect('#917d80',0,7,4,1);dx=dy=0};
 shoe(29+left,74+footUp-(stepping&&beat?3:0),-1);shoe(45+right,74+footUp-(stepping&&!beat?3:0),1);
 dy=crouch?2:jump?-1:0;
 layered([[28,54],[49,53],[54,59],[55,68],[60,75],[56,79],[44,78],[37,80],[23,78],[20,74],[24,66],[23,61]],cream,[[29,56],[48,56],[52,61],[51,68],[57,75],[54,76],[42,75],[36,78],[25,75],[23,73],[27,65]]);
 poly(navy,[[29,55],[49,55],[52,59],[48,63],[43,61],[37,65],[30,61],[25,61]]);poly('#576c83',[[29,56],[48,56],[44,59],[36,60]]);
 poly(ink,[[38,57],[46,57],[44,64],[44,70],[39,73],[35,70],[38,62]]);poly(blue,[[39,59],[43,59],[41,64],[42,69],[39,70],[38,68]]);rect('#8cc0ce',39,61,2,4);
 poly(shade,[[26,69],[30,72],[34,73],[34,76],[24,74]]);poly(shade,[[48,64],[51,66],[50,71],[55,74],[48,74]]);rect('#a99485',32,68,2,2);rect(navy,47,70,2,2);
 // Alternate arm poses preserve the white cuffs and dark gloves from the reference.
 const arm=(side,up)=>{const mirror=p=>p.map(([x,y])=>[side===1?80-x:x,y]);
 if(up){poly(ink,mirror([[29,57],[24,55],[20,50],[18,46],[14,46],[12,50],[15,57],[20,63],[25,65],[29,62]]));poly(cream,mirror([[26,58],[23,58],[18,53],[16,55],[20,60],[25,63],[28,61]]));poly(navy,mirror([[14,50],[16,48],[18,50],[18,53],[16,54]]))}
 else{poly(ink,mirror([[27,57],[23,58],[19,64],[17,71],[19,75],[23,75],[28,67],[30,62]]));poly(cream,mirror([[25,59],[22,62],[19,68],[23,70],[27,65],[28,61]]));poly(shade,mirror([[20,67],[24,68],[23,71],[19,70]]));poly(navy,mirror([[19,71],[23,72],[21,74],[19,74]]))}};
 arm(-1,joy||(stepping&&beat===0)||jump);arm(1,joy||wave&&Math.floor(time*4)%3!==0||reading||jump||(stepping&&beat===1));
 // Face, fringe and beret. A few single pixels carry the lashes and catches of light.
 dy+=(stepping?beat:0);
 layered([[14,31],[22,23],[54,23],[63,30],[64,43],[60,51],[52,57],[43,60],[32,59],[24,56],[17,50],[13,43]],face,[[16,32],[23,26],[54,25],[61,31],[61,43],[58,50],[51,55],[43,57],[33,57],[24,54],[18,49],[15,43]]);
 poly(skinShadow,[[18,47],[22,51],[27,53],[31,56],[26,55],[20,52]]);
 const blink=[1.28,3.81,6.86,10.35,12.61,16.87,19.27,22.16,25.58,28.86].some(t=>time>=t&&time<t+.14);
 const eye=x=>{
 if(blink||joy&&Math.floor(time*2)%3!==0){poly(eyeInk,[[x,44],[x+3,41],[x+7,40],[x+10,43],[x+10,45],[x+7,43],[x+4,43],[x+1,46]]);return}
 poly(eyeInk,[[x-2,39],[x+1,39],[x+3,37],[x+9,37],[x+12,40],[x+12,46],[x+10,49],[x+6,51],[x+2,50],[x,48],[x,42]]);
 poly('#fffbfa',[[x+1,42],[x+4,40],[x+8,39],[x+10,41],[x+10,47],[x+7,49],[x+3,49],[x+1,47]]);
 let gx=Math.round(gaze.x*1.5),gy=Math.round(gaze.y);
 poly('#64507f',[[x+3+gx,40+gy],[x+7+gx,39+gy],[x+9+gx,41+gy],[x+9+gx,46+gy],[x+6+gx,49+gy],[x+3+gx,48+gy],[x+2+gx,45+gy]]);
 rect('#a57bcb',x+3+gx,44+gy,6,3);rect('#dcb4ed',x+4+gx,47+gy,4,2);rect('#48334f',x+4+gx,40+gy,4,4);rect(snow,x+3+gx,40+gy,3,2);rect(snow,x+7+gx,46+gy,1,1);
 };
 eye(21);eye(45);rect('#eeaaae',19,49,5,2);rect('#f6baba',53,49,5,2);rect('#b87673',38,52,3,1);if(joy)rect('#c48286',39,53,2,1);
 poly(ink,[[13,28],[20,22],[54,21],[63,27],[65,36],[60,45],[57,46],[59,33],[54,38],[50,38],[49,35],[43,37],[40,36],[38,33],[36,37],[31,37],[30,34],[24,37],[19,37],[18,45],[15,47],[12,41]]);
 poly(gold,[[15,28],[23,23],[54,23],[61,28],[63,34],[61,39],[59,41],[60,30],[55,34],[52,36],[50,34],[51,30],[47,35],[42,35],[40,32],[40,29],[36,35],[32,35],[32,31],[27,34],[22,35],[19,34],[17,41],[15,43],[14,37]]);
 poly(lit,[[18,29],[25,25],[33,25],[28,27],[24,29],[21,32],[19,32]]);poly(sun,[[34,25],[46,24],[45,27],[40,29],[41,26],[36,29]]);
 // Wide ivory brim, navy crown, pale ribbon and hair ornament.
 poly(ink,[[8,25],[9,21],[17,18],[22,14],[29,9],[40,6],[50,7],[60,11],[66,16],[70,21],[74,22],[76,25],[74,29],[69,31],[62,29],[57,26],[48,25],[37,25],[27,27],[18,29],[13,32],[9,31]]);
 poly(navy,[[17,21],[24,15],[31,11],[40,8],[50,9],[60,13],[65,17],[66,20],[51,17],[36,18],[24,21]]);
 poly('#50556c',[[23,17],[32,12],[40,10],[48,10],[50,11],[35,12],[29,15]]);poly('#b8b5c3',[[26,16],[32,13],[37,13],[33,15],[29,16]]);rect(cream,40,10,6,1);
 poly('#ddd4cb',[[9,25],[13,22],[23,20],[37,18],[52,18],[65,20],[73,23],[74,26],[71,29],[66,29],[59,26],[46,24],[35,25],[23,27],[14,30],[10,30]]);
 poly(cream,[[10,24],[15,22],[28,20],[40,19],[53,19],[67,21],[73,23],[72,26],[68,27],[62,25],[52,23],[40,22],[27,24],[18,26],[13,29],[10,28]]);
 rect(snow,26,20,15,1);rect(snow,53,21,10,1);
 poly(ink,[[54,29],[55,27],[58,27],[59,29],[61,28],[63,30],[62,32],[60,33],[61,35],[58,36],[56,34],[54,35],[52,33],[53,31]]);
 rect('#547483',55,29,2,2);rect('#7b9aa1',59,30,2,2);rect('#ecc88d',57,31,2,2);
 // Bring a raised sleeve in front of the long hair so the wave reads at a distance.
 if(wave||joy){
  const lift=wave?(Math.floor(time*5)%2)*3:1;
  function salute(left){const mir=pts=>pts.map(([x,y])=>[left?80-x:x,y]);dy=0;
   poly(ink,mir([[50,60],[54,58],[58,60],[63,55],[65,50+lift],[66,46+lift],[70,45+lift],[73,47+lift],[73,50+lift],[70,53+lift],[68,59],[60,68],[55,67]]));
   poly(cream,mir([[53,61],[55,60],[59,63],[65,56],[68,57],[66,60],[60,65],[56,65]]));
   poly(shade,mir([[60,62],[65,55],[68,54],[69,56],[65,60],[61,65]]));
   poly(navy,mir([[66,51+lift],[67,47+lift],[70,47+lift],[71,49+lift],[68,52+lift]]));}
  salute(false);if(joy)salute(true);
 }
 if(reading){dy=0;poly(ink,[[49,60],[55,58],[63,60],[62,72],[55,70],[48,71]]);poly('#e9cc83',[[50,61],[55,60],[55,68],[50,69]]);poly('#fff1bd',[[56,60],[61,61],[60,69],[56,68]]);rect('#b18e62',57,63,3,1)}
}

