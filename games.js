/* 3D-игры мини-приложения: морской бой и гонки */
(()=>{
const N=10,FLEET=[4,3,3,2,2,2,1,1,1,1];
let root,R,scene,cam,raf=0,timer=0,onTap=null,tick=null,dx0=0;
const $=s=>root.querySelector(s);
const buzz=()=>{try{Telegram.WebApp.HapticFeedback.impactOccurred('light')}catch(e){}};

const css=document.createElement('style');
css.textContent=`#gm{position:fixed;inset:0;z-index:999;background:#0b2a3c;color:#eef8ff;display:none;flex-direction:column;touch-action:none;user-select:none;padding:var(--tg-content-safe-area-inset-top,env(safe-area-inset-top,0px)) 0 env(safe-area-inset-bottom,0px)}
#gm.on{display:flex}#gm .h{display:flex;gap:8px;align-items:center;padding:10px 14px}#gm .h b{flex:1;font-size:16px}
#gm button{font:inherit;font-weight:600;color:inherit;background:#17506e;border:0;border-radius:12px;padding:10px 14px}
#gm .v{flex:1;position:relative;min-height:0}#gm canvas{position:absolute;inset:0;width:100%;height:100%}
#gm .m{position:absolute;inset:0;display:flex;flex-direction:column;justify-content:center;gap:14px;padding:24px}#gm .m button{font-size:20px;padding:26px}
#gm .s{text-align:center;padding:12px;min-height:66px}`;
document.head.appendChild(css);

function loadThree(){
  if(window.THREE)return Promise.resolve();
  return new Promise((ok,no)=>{const s=document.createElement('script');s.src='https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js';s.onload=ok;s.onerror=()=>{s.remove();no()};document.head.appendChild(s)});
}
function stop(){cancelAnimationFrame(raf);clearTimeout(timer);onTap=tick=null;
  if(scene)scene.traverse(o=>{if(o.geometry)o.geometry.dispose();if(o.material)o.material.dispose()});scene=null}
function menu(){stop();$('.v canvas').style.display='none';$('.m').style.display='flex';$('#gt').textContent='Игры';$('.s').textContent='';$('#gx').style.display='none'}
function world(title,bg){
  stop();$('.m').style.display='none';$('.v canvas').style.display='block';$('#gt').textContent=title;
  scene=new THREE.Scene();scene.background=new THREE.Color(bg);
  cam=new THREE.PerspectiveCamera(50,1,.1,200);
  scene.add(new THREE.HemisphereLight(0xffffff,0x224466,.9));
  const sun=new THREE.DirectionalLight(0xffffff,.6);sun.position.set(4,10,6);scene.add(sun);
  let last=performance.now();
  const loop=t=>{const v=$('.v'),w=v.clientWidth,h=v.clientHeight,dt=Math.min((t-last)/1000,.05);last=t;
    R.setSize(w,h,false);cam.aspect=w/h||1;cam.updateProjectionMatrix();
    if(tick)tick(Math.max(dt,0),t/1000);R.render(scene,cam);raf=requestAnimationFrame(loop)};
  raf=requestAnimationFrame(loop);
}
function box(w,h,d,color,x,y,z,parent){
  const m=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),new THREE.MeshLambertMaterial({color}));
  m.position.set(x,y,z);(parent||scene).add(m);return m;
}

/* ---------- морской бой ---------- */
const inside=(x,y)=>x>=0&&y>=0&&x<N&&y<N;
function around(cells){const r=[];for(const [x,y] of cells)for(let i=-1;i<2;i++)for(let j=-1;j<2;j++)if(inside(x+i,y+j))r.push((y+j)*N+x+i);return r}
function fleet(){
  for(;;){const ships=[],busy=new Set();
    for(const len of FLEET){let t=0;while(t++<200){const h=Math.random()<.5,x=Math.random()*(h?N-len+1:N)|0,y=Math.random()*(h?N:N-len+1)|0;
      const c=[...Array(len)].map((_,i)=>[x+(h?i:0),y+(h?0:i)]);
      if(c.some(([a,b])=>busy.has(b*N+a)))continue;
      around(c).forEach(k=>busy.add(k));ships.push({cells:c,left:len});break}}
    if(ships.length===FLEET.length)return{ships,shot:new Set()}}
}
function shoot(b,k){
  b.shot.add(k);const s=b.ships.find(s=>s.cells.some(([x,y])=>y*N+x===k));
  if(!s)return'miss';
  if(--s.left)return'hit';
  around(s.cells).forEach(i=>b.shot.add(i));return'sunk';
}
function sea(){
  world('Морской бой',0x0b2a3c);
  let me=fleet(),foe=fleet(),view=foe,turn=true,started=false,over=false,target=[];
  const g=new THREE.Group();scene.add(g);
  const say=t=>$('.s').textContent=t,btn=$('#gx');
  const pos=i=>i-(N-1)/2;
  function draw(){
    while(g.children.length){const c=g.children.pop();c.geometry.dispose();c.material.dispose()}
    const own=view===me,hitShip=new Set();
    for(const s of view.ships){for(const [x,y] of s.cells){const k=y*N+x,hit=view.shot.has(k);
      if(hit)hitShip.add(k);
      if(own||over||!s.left){box(.86,.4,.86,!s.left?0x5a2a2a:0x9fb3c2,pos(x),.25,pos(y),g);}}}
    for(let k=0;k<N*N;k++){const x=k%N,y=k/N|0;
      box(.94,.1,.94,own?0x1d6f8f:0x17607f,pos(x),0,pos(y),g).userData.k=k;
      if(hitShip.has(k))box(.4,.6,.4,0xff6b35,pos(x),.55,pos(y),g).userData.k=k;
      else if(view.shot.has(k))box(.2,.2,.2,0xffffff,pos(x),.15,pos(y),g)}
  }
  const lost=b=>b.ships.every(s=>!s.left);
  function end(t){over=true;draw();say(t);btn.textContent='Заново';btn.style.display='';btn.onclick=sea}
  function bot(){
    let list=target.filter(k=>!me.shot.has(k));
    if(!list.length)list=[...Array(N*N).keys()].filter(k=>!me.shot.has(k));
    const k=list[Math.random()*list.length|0],r=shoot(me,k),x=k%N,y=k/N|0;
    if(r==='hit')for(const [a,b] of [[x+1,y],[x-1,y],[x,y+1],[x,y-1]])if(inside(a,b))target.push(b*N+a);
    if(r==='sunk')target=[];
    draw();buzz();
    if(lost(me))return end('Бот потопил ваш флот');
    say({miss:'Бот промахнулся',hit:'Бот попал',sunk:'Бот потопил корабль'}[r]);
    timer=setTimeout(r==='miss'?()=>{view=foe;turn=true;draw();say('Ваш ход')}:bot,1100);
  }
  onTap=ray=>{
    if(!turn||over)return;
    const h=ray.intersectObjects(g.children).find(o=>o.object.userData.k!==undefined);
    if(!h||foe.shot.has(h.object.userData.k))return;
    started=true;btn.style.display='none';
    const r=shoot(foe,h.object.userData.k);draw();buzz();
    if(lost(foe))return end('Победа! Флот противника потоплен');
    if(r!=='miss')return say(r==='hit'?'Попал! Стреляйте ещё':'Потопил! Стреляйте ещё');
    turn=false;say('Мимо. Ходит бот');
    timer=setTimeout(()=>{view=me;draw();timer=setTimeout(bot,700)},800);
  };
  btn.textContent='Переставить мои';btn.style.display='';
  btn.onclick=()=>{if(started)return;me=fleet();view=me;turn=false;draw();say('Ваш флот');clearTimeout(timer);timer=setTimeout(()=>{view=foe;turn=true;draw();say('Ваш ход: нажмите клетку')},1500)};
  tick=()=>{const d=6.2/Math.tan(25*Math.PI/180)/Math.min(cam.aspect,1);cam.position.set(0,d*.93,d*.37);cam.lookAt(0,0,0)};
  draw();say('Ваш ход: нажмите клетку');
}

/* ---------- гонки ---------- */
function car(color){
  const c=new THREE.Group();scene.add(c);
  box(1.2,.45,2.2,color,0,.5,0,c);box(1,.4,1,0x10202c,0,.9,.1,c);
  for(const x of[-.65,.65])for(const z of[-.7,.7])box(.25,.5,.5,0x111111,x,.3,z,c);
  return c;
}
function race(){
  world('Гонки',0x14213d);
  box(7,.1,120,0x333a45,0,-.05,-45);
  const marks=[];for(let z=0;z<20;z++)for(const x of[-1.1,1.1])marks.push(box(.12,.02,2,0xffffff,x,.02,-z*5));
  const me=car(0xffc300),cars=[0xe63946,0x4cc9f0,0x80ed99,0xc77dff].map((c,i)=>{const m=car(c);m.position.set((i%3-1)*2.2,0,-30-i*14);return m});
  let lane=1,speed=14,score=0,over=false,best=0;
  try{best=+localStorage.getItem('gm_race')||0}catch(e){}
  const btn=$('#gx');btn.style.display='none';
  cam.position.set(0,5.2,8);cam.lookAt(0,0,-6);
  onTap=(_,x,sw)=>{if(over)return;const d=Math.abs(sw)>30?Math.sign(sw):x<0?-1:1;lane=Math.max(0,Math.min(2,lane+d));buzz()};
  tick=dt=>{
    cam.fov=cam.aspect<.6?65:50;cam.updateProjectionMatrix();
    if(over)return;
    speed+=dt*.6;score+=speed*dt;
    me.position.x+=((lane-1)*2.2-me.position.x)*Math.min(1,dt*14);
    for(const m of marks){m.position.z+=speed*dt;if(m.position.z>8)m.position.z-=100}
    for(const c of cars){c.position.z+=speed*.8*dt;
      if(c.position.z>10){c.position.z=Math.min(...cars.map(o=>o.position.z))-(11+Math.random()*8);c.position.x=((Math.random()*3|0)-1)*2.2}
      if(Math.abs(c.position.z)<2.1&&Math.abs(c.position.x-me.position.x)<1.25){
        over=true;buzz();best=Math.max(best,score|0);try{localStorage.setItem('gm_race',best)}catch(e){}
        $('.s').textContent=`Авария! Счёт ${score|0}, рекорд ${best}`;btn.textContent='Заново';btn.style.display='';btn.onclick=race;return}}
    $('.s').textContent=`Счёт ${score|0} · рекорд ${best}`;
  };
}

/* ---------- оболочка ---------- */
function build(){
  root=document.createElement('div');root.id='gm';
  root.innerHTML='<div class=h><button id=gb>‹</button><b id=gt></b><button id=gx></button></div><div class=v><canvas></canvas><div class=m><button id=g1>🚢 Морской бой</button><button id=g2>🏎 Гонки</button></div></div><div class=s></div>';
  document.body.appendChild(root);
  const cv=$('canvas');
  const go=async f=>{try{await loadThree();if(!R){R=new THREE.WebGLRenderer({canvas:cv,antialias:true});R.setPixelRatio(Math.min(devicePixelRatio,2))}f()}catch(e){$('.s').textContent='Не удалось запустить 3D. Проверьте интернет и попробуйте ещё раз'}};
  $('#g1').onclick=()=>go(sea);$('#g2').onclick=()=>go(race);
  $('#gb').onclick=()=>{if(scene)menu();else{root.classList.remove('on');try{Telegram.WebApp.enableVerticalSwipes()}catch(e){}}};
  cv.onpointerdown=e=>dx0=e.clientX;
  cv.onpointerup=e=>{if(!onTap)return;const b=cv.getBoundingClientRect(),p=new THREE.Vector2((e.clientX-b.left)/b.width*2-1,1-(e.clientY-b.top)/b.height*2),ray=new THREE.Raycaster();ray.setFromCamera(p,cam);onTap(ray,p.x,e.clientX-dx0)};
  addEventListener('keydown',e=>{if(onTap&&$('#gt').textContent==='Гонки'&&/Arrow(Left|Right)/.test(e.key))onTap(null,e.key==='ArrowLeft'?-1:1,0)});
}
const head=document.querySelector('header'),b=document.createElement('button');
b.className='ib';b.title='Игры';b.textContent='🎮';
b.onclick=()=>{if(!root)build();root.classList.add('on');try{Telegram.WebApp.disableVerticalSwipes()}catch(e){}menu()};
if(head)head.insertBefore(b,head.querySelector('#bh'));
})();
