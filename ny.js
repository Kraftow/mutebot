/* 🎄 Новогодний слой мини-приложения: снег, кнопка ❄️, баннер, конфетти. Самоотключается после 15 января. */
(()=>{
const d=new Date(),mo=d.getMonth(),da=d.getDate();
if(!(mo===11||(mo===0&&da<=15))&&!/[?&]ny=1/.test(location.search))return;
const root=document.documentElement,reduce=matchMedia('(prefers-reduced-motion: reduce)').matches;
root.classList.add('ny');
const lk=document.createElement('link');lk.rel='stylesheet';lk.href='/ny/ny.css';document.head.appendChild(lk);
let snowOn=!reduce;try{if(localStorage.getItem('ny_off')==='1')snowOn=false}catch(e){}

/* --- снег --- */
let cv=null,cx=null,fl=[],raf=0;
function snowStart(){
  if(cv)return;cv=document.createElement('canvas');cv.id='nysnow';document.body.appendChild(cv);cx=cv.getContext('2d');
  const fit=()=>{cv.width=innerWidth;cv.height=innerHeight};fit();addEventListener('resize',fit);
  const n=Math.min(70,Math.round(innerWidth/9));
  fl=Array.from({length:n},()=>({x:Math.random()*cv.width,y:Math.random()*cv.height,r:1+Math.random()*2.6,v:.4+Math.random()*1.1,s:Math.random()*6}));
  const tick=()=>{cx.clearRect(0,0,cv.width,cv.height);cx.fillStyle='rgba(255,255,255,.85)';
    for(const f of fl){f.y+=f.v;f.s+=.02;f.x+=Math.sin(f.s)*.5;if(f.y>cv.height+5){f.y=-5;f.x=Math.random()*cv.width}
      cx.beginPath();cx.arc(f.x,f.y,f.r,0,6.283);cx.fill()}
    raf=document.hidden?0:requestAnimationFrame(tick);if(!raf)document.addEventListener('visibilitychange',wake,{once:true})};
  const wake=()=>{if(cv&&!raf)tick()};tick();
}
function snowStop(){cancelAnimationFrame(raf);raf=0;if(cv){cv.remove();cv=null}}
const sync=()=>{snowOn?snowStart():snowStop();const b=document.getElementById('nytg');if(b)b.classList.toggle('off',!snowOn)};

/* --- кнопка ❄️ в шапке --- */
function addBtn(){
  if(document.getElementById('nytg'))return;const h=document.querySelector('header .ib');if(!h)return;
  const b=document.createElement('button');b.className='ib';b.id='nytg';b.title='Снег';b.textContent='❄️';
  b.onclick=()=>{snowOn=!snowOn;try{localStorage.setItem('ny_off',snowOn?'0':'1')}catch(e){}sync()};
  h.parentNode.insertBefore(b,h);
}

/* --- баннер с отсчётом на главном экране --- */
function banner(){
  const e=document.querySelector('.empty');if(!e||e.querySelector('.ny-b'))return;
  const t=new Date(d.getFullYear()+(mo===11?1:0),0,1),days=Math.ceil((t-new Date())/864e5);
  const b=document.createElement('div');b.className='ny-b';
  b.innerHTML=mo===0?'🎆 <b>С Новым годом!</b> Пусть код собирается с первого раза.':'🎄 <b>С наступающим!</b> До Нового года: '+days+' дн. Загляни в шаблоны 📋 — там есть новогодние идеи.';
  e.insertBefore(b,e.firstChild);
}

/* --- конфетти --- */
function confetti(){
  if(reduce)return;const c=document.createElement('canvas');c.id='nyconf';c.width=innerWidth;c.height=innerHeight;document.body.appendChild(c);
  const g=c.getContext('2d'),col=['#ff4d5e','#ffd24a','#4fc38a','#6fa8ff','#c58bff'];
  const p=Array.from({length:70},()=>({x:c.width/2,y:c.height*.75,vx:(Math.random()-.5)*11,vy:-6-Math.random()*9,w:4+Math.random()*5,h:6+Math.random()*7,c:col[Math.random()*5|0],a:Math.random()*6}));
  let n=0;(function f(){g.clearRect(0,0,c.width,c.height);for(const q of p){q.vy+=.28;q.x+=q.vx;q.y+=q.vy;q.a+=.2;g.save();g.translate(q.x,q.y);g.rotate(q.a);g.fillStyle=q.c;g.fillRect(-q.w/2,-q.h/2,q.w,q.h);g.restore()}
    if(++n<95)requestAnimationFrame(f);else c.remove()})();
}
window.nyConfetti=confetti;

let last=0;
function watchFeed(){
  const feed=document.getElementById('feed');if(!feed)return;
  new MutationObserver(ms=>{for(const m of ms)for(const n of m.removedNodes){
    if(n.nodeType===1&&n.classList.contains('work')&&Date.now()-last>4000){const l=feed.lastElementChild;if(l&&l.classList.contains('err'))return;last=Date.now();confetti()}}
  }).observe(feed,{childList:true});
}

const boot=()=>{addBtn();sync();banner();watchFeed();
  new MutationObserver(()=>{addBtn();banner()}).observe(document.body,{childList:true,subtree:true})};
document.readyState==='loading'?document.addEventListener('DOMContentLoaded',boot):boot();
})();
