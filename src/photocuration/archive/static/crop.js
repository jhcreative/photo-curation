// The hand crop and tone editor's page script. Provenance: heather-reilly/galleries/tools/cropper.py (the editor's
// inline script), moved to a file; the site-delete handler is gone (removal belongs to the review page).
// S (the photo's state) is set by the page before this script loads.
let W=S.W,H=S.H,rot=0;const src=document.createElement('canvas'),sx=src.getContext('2d');
const img=new Image();img.src='/crop-img/'+encodeURIComponent(S.slug)+'.jpg?orig=1&v='+Date.now();
const cv=document.getElementById('cv'),cx=cv.getContext('2d'),pv=document.getElementById('pv'),px=pv.getContext('2d');
const ASPECTS=[['free',0],['original',-1],['1:1',1],['4:5',4/5],['5:4',5/4],['3:4',3/4],['4:3',4/3]];
let ratio='free',aspect=0,box=S.box?S.box.slice():[0,0,W,H],scale=1,drag=null;
const tone=Object.assign({br:0,ct:0,curve:[[0,0],[255,255]]},S.tone);
// the story crop: a second box, 9:16 only, saved apart from the gallery crop. It takes the gallery edit's saved turn
// and tone, so in Story mode the turn and tone controls are off, and the switch waits until the gallery edit is saved.
let mode='gallery',gview=null,sdraft=null,storySaved=!!S.story,clean='';
let gbusy=0;  // gallery saves and resets in flight
const snap=()=>JSON.stringify({box:(mode==='story'?gview.box:box).map(Math.round),rot,tone});  // the gallery edit, in either mode
function storyStart(){const [x0,y0,x1,y1]=gview.box,mx=(x0+x1)/2,my=(y0+y1)/2;let h=H,w=h*9/16;if(w>W){w=W;h=w*16/9;}
  const nx=Math.min(Math.max(mx-w/2,0),W-w),ny=Math.min(Math.max(my-h/2,0),H-h);return [nx,ny,nx+w,ny+h];}
function storyNote(){document.getElementById('modenote').textContent=mode==='gallery'?'The gallery crop, aspect free.':
  storySaved?'The saved story crop, 9:16. Reset removes only the story crop.':
  'Not saved yet: the largest 9:16 box on the gallery crop. Save it for it to count.';}
function setMode(m){if(m===mode)return;
  if(m==='story'){if(gbusy){st.textContent='still saving the gallery edit: switch when it is saved';return;}
    if(snap()!==clean){st.textContent='save the gallery edit first: the story takes its turn and tone';return;}
    gview={box:box.slice(),aspect,ratio};box=(sdraft||S.story||storyStart()).slice();aspect=9/16;ratio='9:16';}
  else{sdraft=box.slice();box=gview.box;aspect=gview.aspect;ratio=gview.ratio;}
  mode=m;document.body.classList.toggle('story',m==='story');
  document.getElementById('mg').setAttribute('aria-pressed',m==='gallery');document.getElementById('ms').setAttribute('aria-pressed',m==='story');
  document.querySelectorAll('#aspects button,#rotrow button,.tonebox input').forEach(el=>{el.disabled=m==='story';});
  document.getElementById('reset').textContent=m==='story'?'Reset story crop':'Reset to original';
  history.replaceState(null,'',m==='story'?'#story':location.pathname);storyNote();st.textContent='';draw();}
document.getElementById('mg').onclick=()=>setMode('gallery');document.getElementById('ms').onclick=()=>setMode('story');
// aspect buttons
const ab=document.getElementById('aspects');
ASPECTS.forEach(([n,a])=>{const b=document.createElement('button');b.textContent=n;b.onclick=()=>{aspect=a;ratio=n;
  [...ab.children].forEach(x=>x.setAttribute('aria-pressed',x===b));if(a)fitAspect();draw();};ab.appendChild(b);});
ab.children[0].setAttribute('aria-pressed',true);
function fitAspect(){if(ratio==='original')aspect=W/H;let [x0,y0,x1,y1]=box,w=x1-x0,h=y1-y0,cx_=(x0+x1)/2,cy_=(y0+y1)/2;
  if(w/h>aspect)w=h*aspect;else h=w/aspect;w=Math.min(w,W,H*aspect);h=w/aspect;
  x0=Math.min(Math.max(cx_-w/2,0),W-w);y0=Math.min(Math.max(cy_-h/2,0),H-h);box=[x0,y0,x0+w,y0+h];}
// tone: brightness and contrast, then the curve, as one 256-step table; the server applies this same table
function spline(pts){pts=pts.slice().sort((a,b)=>a[0]-b[0]);const n=pts.length,xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]);
  const d=[],m=[];for(let i=0;i<n-1;i++)d.push((ys[i+1]-ys[i])/((xs[i+1]-xs[i])||1));
  m[0]=d[0];m[n-1]=d[n-2];for(let i=1;i<n-1;i++)m[i]=d[i-1]*d[i]<=0?0:(d[i-1]+d[i])/2;
  for(let i=0;i<n-1;i++){if(d[i]===0){m[i]=m[i+1]=0;continue;}const a=m[i]/d[i],b=m[i+1]/d[i],h=a*a+b*b;
    if(h>9){const t=3/Math.sqrt(h);m[i]=t*a*d[i];m[i+1]=t*b*d[i];}}
  const out=[];for(let x=0;x<256;x++){let i=0;while(i<n-2&&x>xs[i+1])i++;const h=(xs[i+1]-xs[i])||1,t=Math.min(Math.max((x-xs[i])/h,0),1);
    const t2=t*t,t3=t2*t;let y=(2*t3-3*t2+1)*ys[i]+(t3-2*t2+t)*h*m[i]+(-2*t3+3*t2)*ys[i+1]+(t3-t2)*h*m[i+1];
    if(x<=xs[0])y=ys[0];if(x>=xs[n-1])y=ys[n-1];out.push(y);}return out;}
function lut(){const k=Math.tan((tone.ct/100+1)*Math.PI/4),c=spline(tone.curve),t=[];
  for(let v=0;v<256;v++){let u=(v-128)*k+128+tone.br*1.28;u=Math.min(255,Math.max(0,Math.round(u)));t.push(Math.min(255,Math.max(0,Math.round(c[u]))));}return t;}
// main canvas
// the image fits its frame; the curve and the preview fit theirs, so no column ever scrolls
function layout(){const st=document.getElementById('stage');cv.width=cv.height=0;
  scale=Math.min((st.clientWidth-8)/W,(st.clientHeight-8)/H,1);cv.width=Math.round(W*scale);cv.height=Math.round(H*scale);
  const cw=document.getElementById('cwrap'),s=Math.floor(Math.min(cw.clientWidth,cw.clientHeight));cc.style.width=cc.style.height=s+'px';}
function draw(){cx.drawImage(src,0,0,cv.width,cv.height);const [x0,y0,x1,y1]=box.map(v=>v*scale);
  cx.fillStyle='rgba(0,0,0,.55)';cx.fillRect(0,0,cv.width,y0);cx.fillRect(0,y1,cv.width,cv.height-y1);
  cx.fillRect(0,y0,x0,y1-y0);cx.fillRect(x1,y0,cv.width-x1,y1-y0);
  cx.strokeStyle='#f0b429';cx.lineWidth=2;cx.strokeRect(x0,y0,x1-x0,y1-y0);
  cx.strokeStyle='rgba(240,180,41,.35)';cx.lineWidth=1;for(let i=1;i<3;i++){const gx=x0+(x1-x0)*i/3,gy=y0+(y1-y0)*i/3;
    cx.beginPath();cx.moveTo(gx,y0);cx.lineTo(gx,y1);cx.moveTo(x0,gy);cx.lineTo(x1,gy);cx.stroke();}
  cx.fillStyle='#f0b429';[[x0,y0],[x1,y0],[x0,y1],[x1,y1]].forEach(([a,b])=>cx.fillRect(a-5,b-5,10,10));
  document.getElementById('dims').textContent=Math.round(box[2]-box[0])+' × '+Math.round(box[3]-box[1])+' px'+
    ((box[2]-box[0])<900&&(box[3]-box[1])<900?' · small: under 900 px':'');preview();}
function preview(){const P=document.getElementById('prev'),r=window.devicePixelRatio||1,w=box[2]-box[0],h=box[3]-box[1];
  const k=Math.min(P.clientWidth*r/w,P.clientHeight*r/h,r);pv.width=Math.max(1,Math.round(w*k));pv.height=Math.max(1,Math.round(h*k));
  pv.style.width=(pv.width/r)+'px';pv.style.height=(pv.height/r)+'px';
  px.drawImage(src,box[0],box[1],w,h,0,0,pv.width,pv.height);const d=px.getImageData(0,0,pv.width,pv.height),t=lut();
  for(let i=0;i<d.data.length;i+=4){d.data[i]=t[d.data[i]];d.data[i+1]=t[d.data[i+1]];d.data[i+2]=t[d.data[i+2]];}px.putImageData(d,0,0);}
// rotate the canvas a quarter turn; the crop box turns with the image, a chosen ratio stays
function paint(){const q=rot/90;src.width=q%2?S.H:S.W;src.height=q%2?S.W:S.H;W=src.width;H=src.height;
  sx.setTransform(1,0,0,1,0,0);sx.translate(W/2,H/2);sx.rotate(rot*Math.PI/180);sx.drawImage(img,-S.W/2,-S.H/2);
  document.getElementById('rotv').textContent=rot+'°';}
function turn(cw){const [x0,y0,x1,y1]=box;box=cw?[H-y1,x0,H-y0,x1]:[y0,W-x1,y1,W-x0];rot=(rot+(cw?90:270))%360;
  paint();if(aspect){if(ratio==='original')aspect=W/H;fitAspect();}layout();draw();}
document.getElementById('rl').onclick=()=>turn(false);document.getElementById('rr').onclick=()=>turn(true);
// crop interaction
function hit(x,y){const [x0,y0,x1,y1]=box.map(v=>v*scale),r=10,near=(a,b)=>Math.abs(a-b)<r;
  let h='';if(near(y,y0))h+='n';else if(near(y,y1))h+='s';if(near(x,x0))h+='w';else if(near(x,x1))h+='e';
  if(h)return h;if(x>x0&&x<x1&&y>y0&&y<y1)return 'move';return 'new';}
function pt(e){const r=cv.getBoundingClientRect();return [(e.clientX-r.left)*cv.width/r.width,(e.clientY-r.top)*cv.height/r.height];}
cv.addEventListener('pointerdown',e=>{const [x,y]=pt(e);drag={mode:hit(x,y),x,y,box:box.slice()};if(drag.mode==='new')drag.box=[x/scale,y/scale,x/scale,y/scale];cv.setPointerCapture(e.pointerId);});
cv.addEventListener('pointermove',e=>{const [x,y]=pt(e);if(!drag){const h=hit(x,y);cv.style.cursor=h==='move'?'move':h==='new'?'crosshair':(h.length===2?(h==='nw'||h==='se'?'nwse':'nesw'):(h==='n'||h==='s'?'ns':'ew'))+'-resize';return;}
  const dx=(x-drag.x)/scale,dy=(y-drag.y)/scale;let [x0,y0,x1,y1]=drag.box;
  if(drag.mode==='move'){const w=x1-x0,h=y1-y0;x0=Math.min(Math.max(x0+dx,0),W-w);y0=Math.min(Math.max(y0+dy,0),H-h);box=[x0,y0,x0+w,y0+h];}
  else{const m=drag.mode==='new'?'se':drag.mode;if(m.includes('w'))x0+=dx;if(m.includes('e')||drag.mode==='new')x1+=dx;if(m.includes('n'))y0+=dy;if(m.includes('s')||drag.mode==='new')y1+=dy;
    if(aspect){const w=Math.abs(x1-x0),h=w/aspect;if(m.includes('n'))y0=y1-h*Math.sign(y1-y0||1);else y1=y0+h*Math.sign(y1-y0||1);}
    box=[Math.max(0,Math.min(x0,x1)),Math.max(0,Math.min(y0,y1)),Math.min(W,Math.max(x0,x1)),Math.min(H,Math.max(y0,y1))];}
  draw();});
cv.addEventListener('pointerup',()=>{drag=null;});
document.addEventListener('keydown',e=>{const k={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];if(e.target.tagName==='INPUT')return;if((e.key==='s'||e.key==='S')&&!e.metaKey&&!e.ctrlKey&&!e.altKey){setMode(mode==='story'?'gallery':'story');return;}
  if(e.key==='['||e.key===']'){if(mode==='gallery')turn(e.key===']');return;}if(!k)return;
  e.preventDefault();const s=e.shiftKey?10:1,w=box[2]-box[0],h=box[3]-box[1];let x0=Math.min(Math.max(box[0]+k[0]*s,0),W-w),y0=Math.min(Math.max(box[1]+k[1]*s,0),H-h);box=[x0,y0,x0+w,y0+h];draw();});
// sliders
[['br','brv'],['ct','ctv']].forEach(([id,o])=>{const el=document.getElementById(id);el.value=tone[id];document.getElementById(o).textContent=tone[id];
  el.oninput=()=>{tone[id]=+el.value;document.getElementById(o).textContent=el.value;preview();drawCurve();};});
// curves editor
const cc=document.getElementById('curve'),ccx=cc.getContext('2d');let cdrag=-1;
function drawCurve(){ccx.clearRect(0,0,300,300);ccx.strokeStyle='#333';for(let i=1;i<4;i++){ccx.beginPath();ccx.moveTo(i*75,0);ccx.lineTo(i*75,300);ccx.moveTo(0,i*75);ccx.lineTo(300,i*75);ccx.stroke();}
  ccx.strokeStyle='#555';ccx.beginPath();ccx.moveTo(0,300);ccx.lineTo(300,0);ccx.stroke();
  const c=spline(tone.curve);ccx.strokeStyle='#eee';ccx.lineWidth=2;ccx.beginPath();c.forEach((y,x)=>{const X=x*300/255,Y=300-y*300/255;x?ccx.lineTo(X,Y):ccx.moveTo(X,Y);});ccx.stroke();ccx.lineWidth=1;
  ccx.fillStyle='#f0b429';tone.curve.forEach(([x,y])=>{ccx.fillRect(x*300/255-4,300-y*300/255-4,8,8);});}
function cpt(e){const r=cc.getBoundingClientRect();return [Math.round(Math.min(255,Math.max(0,(e.clientX-r.left)/r.width*255))),Math.round(Math.min(255,Math.max(0,255-(e.clientY-r.top)/r.height*255)))];}
cc.addEventListener('pointerdown',e=>{const [x,y]=cpt(e);let i=tone.curve.findIndex(p=>Math.abs(p[0]-x)<8&&Math.abs(p[1]-y)<8);
  if(i<0){tone.curve.push([x,y]);tone.curve.sort((a,b)=>a[0]-b[0]);i=tone.curve.findIndex(p=>p[0]===x&&p[1]===y);}cdrag=i;cc.setPointerCapture(e.pointerId);drawCurve();preview();});
cc.addEventListener('pointermove',e=>{if(cdrag<0)return;const [x,y]=cpt(e),n=tone.curve.length;
  const lo=cdrag?tone.curve[cdrag-1][0]+1:0,hi=cdrag<n-1?tone.curve[cdrag+1][0]-1:255;tone.curve[cdrag]=[cdrag===0?0:cdrag===n-1?255:Math.min(hi,Math.max(lo,x)),y];drawCurve();preview();});
cc.addEventListener('pointerup',()=>{cdrag=-1;});
cc.addEventListener('dblclick',e=>{const [x,y]=cpt(e);const i=tone.curve.findIndex(p=>Math.abs(p[0]-x)<8&&Math.abs(p[1]-y)<8);
  if(i>0&&i<tone.curve.length-1){tone.curve.splice(i,1);drawCurve();preview();}});
// save
const st=document.getElementById('status');
// One request at a time, in the order they were asked for: two saves in flight could land in either order. The body is
// fixed when it is asked for, so an edit made while it waits is not in it.
let last=Promise.resolve();
function post(body){const b=JSON.stringify(body),p=last.then(async()=>{const r=await fetch('/api/crop',{method:'POST',headers:{'Content-Type':'application/json'},body:b});
  const t=await r.text();if(!r.ok)throw new Error(t);return JSON.parse(t);});last=p.catch(()=>{});return p;}
// A person can switch modes or edit while a request is in flight. So the mode and the state that was sent are taken
// before it goes, and the reply only touches what hasn't changed since; a newer edit stays, and stays unsaved.
const storyBox=()=>JSON.stringify(((mode==='story'?box:sdraft)||S.story||[]).map(Math.round));
function storyReply(saved,sent){const same=storyBox()===sent;S.story=saved;storySaved=!!saved;
  if(same){sdraft=null;if(mode==='story'){box=saved?saved.slice():storyStart();draw();}}storyNote();return same;}
// after a gallery reply: the server may have turned or dropped the story box
function galleryReply(r){S.story=r.story_box;storySaved=!!r.story_box;sdraft=null;storyNote();}
async function save(next){const m=mode;let same,note;st.textContent='saving…';try{
  if(m==='story'){const sent=box.map(Math.round),r=await post({slug:S.slug,story:true,box:sent});
    same=storyReply(r.box,JSON.stringify(sent))&&snap()===clean;note='story saved '+r.size.join(' × ');}
  else{const sent=snap();gbusy++;try{const r=await post({slug:S.slug,box:box.map(Math.round),rot,tone,lut:lut()});clean=sent;galleryReply(r);
      same=snap()===sent;note='saved '+r.size.join(' × ')+(r.story?' · story '+r.story:'');}finally{gbusy--;}}
  st.textContent=note+(same?'':' · changed since: save again');
  if(next&&S.next&&same)location.href='/crop/'+encodeURIComponent(S.next)+(m==='story'?'#story':'');}catch(e){st.textContent='not saved: '+e.message;}}
document.getElementById('save').onclick=()=>save(false);document.getElementById('savenext').onclick=()=>save(true);
document.getElementById('reset').onclick=async()=>{const m=mode;try{
  if(m==='story'){const sent=storyBox();await post({slug:S.slug,story:true,reset:true});storyReply(null,sent);st.textContent='story crop removed';}
  else{const sent=snap();gbusy++;try{const r=await post({slug:S.slug,reset:true});if(snap()===sent){location.reload();return;}
      clean='';galleryReply(r);st.textContent='reset · changed since: save to keep the new edit';}finally{gbusy--;}}}
  catch(e){st.textContent='not reset: '+e.message;}};
// remove: the review page's own removal (logged, never deletes the original); undo is on the contact sheet
async function removePhoto(){st.textContent='removing…';try{const r=await fetch('/api/remove',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({gallery:S.gallery,shas:[S.sha]})});if(!r.ok)throw new Error(await r.text());
  location.href='/crop/'+encodeURIComponent(S.next||S.prev||'');}catch(e){st.textContent='not removed: '+e.message;}}
document.getElementById('remove').onclick=removePhoto;
// Delete removes the photo only from the focused stage, in Gallery mode: never Backspace, never from a just-clicked
// button or a field, never while framing a story
const stage=document.getElementById('stage');cv.addEventListener('pointerdown',()=>stage.focus({preventScroll:true}));
document.addEventListener('keydown',e=>{if(e.key==='Delete'&&mode==='gallery'&&document.activeElement===stage){e.preventDefault();removePhoto();}});
img.onload=()=>{rot=[90,180,270].includes(S.rot)?S.rot:0;paint();if(!S.box)box=[0,0,W,H];layout();draw();drawCurve();
  clean=snap();if(location.hash==='#story')setMode('story');};window.addEventListener('resize',()=>{layout();draw();});
