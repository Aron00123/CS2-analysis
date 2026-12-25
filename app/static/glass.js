// 液态玻璃：边缘折射、跟随鼠标的高光、会滑动的选中块。只管外观，出错或浏览器不支持时退回普通磨砂玻璃
const Glass=(()=>{
 const root=document.documentElement,calm=matchMedia('(prefers-reduced-motion:reduce)'),plain=matchMedia('(prefers-reduced-transparency:reduce)');
 // 只有 Chromium 支持在 backdrop-filter 里用 SVG 滤镜，Safari 和 Firefox 用磨砂
 const bend=!!window.chrome&&CSS.supports('backdrop-filter','url(#a)');
 const NS='http://www.w3.org/2000/svg',made=new Map,last={};let defs;
 /* 位移图：红色管左右、绿色管上下，中间是 128（不动），越靠边推得越多 */
 function map(w,h,r,edge){const c=document.createElement('canvas');c.width=w;c.height=h;const x=c.getContext('2d'),im=x.createImageData(w,h),d=im.data,hw=w/2,hh=h/2;
  for(let j=0,i=0;j<h;j++)for(let k=0;k<w;k++,i+=4){const px=k+.5-hw,py=j+.5-hh,qx=Math.abs(px)-hw+r,qy=Math.abs(py)-hh+r,ox=Math.max(qx,0),oy=Math.max(qy,0),len=Math.hypot(ox,oy),dist=r-len-Math.min(Math.max(qx,qy),0);let nx=0,ny=0;
   if(len>0){nx=ox/len*Math.sign(px);ny=oy/len*Math.sign(py)}else if(qx>qy)nx=Math.sign(px);else ny=Math.sign(py);
   const t=Math.max(0,1-dist/edge),f=t*t;d[i]=128-127*nx*f;d[i+1]=128-127*ny*f;d[i+2]=128;d[i+3]=255}
  x.putImageData(im,0,0);return c.toDataURL()}
 function filter(w,h,r){const id=`lg-${w}-${h}-${r}`;if(made.has(id))return id;if(!defs){const s=document.createElementNS(NS,'svg');s.setAttribute('width',0);s.setAttribute('height',0);s.setAttribute('aria-hidden','true');s.style.position='absolute';defs=s;document.body.append(s)}
  if(made.size>12){const k=made.keys().next().value;made.get(k).remove();made.delete(k)}
  const f=document.createElementNS(NS,'filter');f.id=id;for(const[k,v]of Object.entries({x:0,y:0,width:w,height:h,filterUnits:'userSpaceOnUse',primitiveUnits:'userSpaceOnUse','color-interpolation-filters':'sRGB'}))f.setAttribute(k,v);
  f.innerHTML=`<feGaussianBlur in="SourceGraphic" stdDeviation="5" result="b"/><feImage href="${map(w,h,r,18)}" x="0" y="0" width="${w}" height="${h}" preserveAspectRatio="none" result="m"/><feDisplacementMap in="b" in2="m" scale="46" xChannelSelector="R" yChannelSelector="G"/>`;
  defs.append(f);made.set(id,f);return id}
 const ro=new ResizeObserver(es=>es.forEach(e=>fit(e.target)));
 function fit(el){if(!el.isConnected){ro.unobserve(el);return}const w=Math.round(el.offsetWidth),h=Math.round(el.offsetHeight);if(!w||!h)return;const r=Math.round(Math.min(h/2,parseFloat(getComputedStyle(el).borderTopLeftRadius)||0));try{el.style.backdropFilter=`url(#${filter(w,h,r)}) saturate(1.7)`}catch{el.style.backdropFilter=''}}
 function lens(el){if(el&&bend&&!plain.matches)ro.observe(el)}
 /* 选中块从上次的位置滑到新位置 */
 function slide(box,key){if(!box)return;const on=box.querySelector('.on');let s=box.querySelector(':scope>.slab');if(!on){s?.remove();delete last[key];return}
  if(!s){s=document.createElement('i');s.className='slab';s.setAttribute('aria-hidden','true');box.prepend(s)}
  const to={x:on.offsetLeft,w:on.offsetWidth},from=last[key],put=p=>{s.style.width=p.w+'px';s.style.transform=`translateX(${p.x}px)`};last[key]=to;put(to);
  if(from&&!calm.matches&&(from.x!==to.x||from.w!==to.w)){const a=Math.min(from.x,to.x),b=Math.max(from.x+from.w,to.x+to.w);s.animate([{width:from.w+'px',transform:`translateX(${from.x}px)`},{width:(to.w+(b-a-to.w)*.35)+'px',transform:`translateX(${to.x>from.x?to.x-(b-a-to.w)*.35:to.x}px)`,offset:.45},{width:to.w+'px',transform:`translateX(${to.x}px)`}],{duration:420,easing:'cubic-bezier(.3,.9,.3,1)'})}
  if(box.scrollWidth>box.clientWidth)box.scrollLeft=to.x-(box.clientWidth-to.w)/2}
 /* 高光跟着鼠标走，每帧最多更新一次 */
 let hot,ev,busy;document.addEventListener('pointermove',e=>{if(calm.matches||e.pointerType==='touch')return;ev=e;if(busy)return;busy=1;requestAnimationFrame(()=>{busy=0;const el=ev.target.closest?.('.sec,.drop,#bar,.tabs,.btn,dialog');if(hot&&hot!==el)hot.style.removeProperty('--lit');hot=el;if(!el)return;const b=el.getBoundingClientRect();el.style.setProperty('--mx',ev.clientX-b.left+el.scrollLeft+'px');el.style.setProperty('--my',ev.clientY-b.top+'px');el.style.setProperty('--lit',1)})},{passive:true});
 /* 外观：跟随系统、浅色、深色，记在这个浏览器里 */
 const get=()=>{try{return localStorage.getItem('theme')||'auto'}catch{return'auto'}},set=v=>{try{localStorage.setItem('theme',v)}catch{}v==='auto'?delete root.dataset.theme:root.dataset.theme=v};
 return{lens,slide,get,set}})();
