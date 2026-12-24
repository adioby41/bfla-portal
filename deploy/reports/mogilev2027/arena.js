// Манеж СК «Олимпиец». Оси: x вдоль прямой (запад −, восток +), z к трибуне (+) и окнам (−), метры.
{
const $=i=>document.getElementById(i), T=window.THREE, still=matchMedia('(prefers-reduced-motion:reduce)').matches;
const OR='#ff6b2c', INK='#16212a';
const L=45, R0=17.2, LW=1, R1=R0+4*LW, TAN=Math.tan(10*Math.PI/180);
const HX0=-56, HX1=60, HZ0=-23, HZ1=30;
const FX=24.4, SX=FX-60, FX2=20;               // финиш и старт 60 м, финиш круга
const sm=x=>{x=Math.min(1,Math.max(0,x));return x*x*(3-2*x)};
const roofY=z=>{const u=(z-HZ0)/(HZ1-HZ0);return 5+4*u+34*u*(1-u)};

/* ---------- партнёры ---------- */
const DEF=[{n:'ВАШ ЛОГО',c:'#ff6b2c'},{n:'ПАРТНЁР 2',c:'#1f5fbf'},{n:'ПАРТНЁР 3',c:'#0f8a8a'},{n:'ПАРТНЁР 4',c:'#b3202e'}];
let brands=DEF.map(b=>({...b}));
try{const s=JSON.parse(localStorage.getItem('arena-brands')||'null');if(Array.isArray(s))s.slice(0,4).forEach((b,i)=>{if(b&&typeof b.n==='string'&&/^#[0-9a-f]{6}$/i.test(b.c))brands[i]={n:b.n,c:b.c,l:typeof b.l==='string'&&b.l.startsWith('data:image/')?b.l:undefined}})}catch(e){}
const save=()=>{try{localStorage.setItem('arena-brands',JSON.stringify(brands.map(({n,c,l})=>({n,c,l}))))}catch(e){}};
const loadLogo=(b,cb)=>{b.img=null;if(!b.l)return cb&&cb();const im=new Image();im.onload=()=>{b.img=im;cb&&cb()};im.onerror=()=>{delete b.l;cb&&cb()};im.src=b.l};
const lum=c=>{const n=parseInt(c.slice(1),16);return((n>>16)*.3+(n>>8&255)*.59+(n&255)*.11)};
const inkOn=c=>lum(c)>165?INK:'#ffffff';
const F=(w,s)=>`${w} ${s}px "Sofia Sans Condensed","Arial Narrow",sans-serif`;
function fit(g,t,x,y,w,h,col,al='center'){let s=h;g.font=F(900,s);const m=g.measureText(t).width;if(m>w){s*=w/m;g.font=F(900,s)}g.fillStyle=col;g.textAlign=al;g.textBaseline='middle';g.fillText(t,x,y+s*.05)}
function drawBrand(g,i,x,y,w,h,bg){const b=brands[i];g.fillStyle=bg||b.c;g.fillRect(x,y,w,h);
  if(b.img){const k=Math.min(w*.8/b.img.width,h*.74/b.img.height),W=b.img.width*k,H=b.img.height*k;if(lum(b.c)<170){g.fillStyle='#fff';g.fillRect(x+(w-W)/2-h*.08,y+(h-H)/2-h*.06,W+h*.16,H+h*.12)}g.drawImage(b.img,x+(w-W)/2,y+(h-H)/2,W,H)}
  else fit(g,b.n||'ВАШ ЛОГО',x+w/2,y+h/2,w*.86,h*.62,bg?b.c:inkOn(b.c))}

const LP=window.BFLA?new Path2D(window.BFLA.d):null;
function logo(g,x,y,w,h,col){if(!LP){fit(g,'БФЛА',x,y,w,h,col||'#d9a374');return}const k=Math.min(w/230,h/66);g.save();g.translate(x-115*k,y-33*k);g.scale(k,k);if(col)g.fillStyle=col;else{const q=g.createLinearGradient(0,0,0,66);window.BFLA.s.forEach(([o,c])=>q.addColorStop(o,c));g.fillStyle=q}g.fill(LP,'evenodd');g.restore()}
const NV='#1d3a8a',CY='#6cc0f5';
function crystal(g,w,h,light){const a=light?['#ffffff','#e3f0fa','#cfe5f6','#f3f9fd']:['#1b2f7d','#23479c','#2c5fb4','#1d3a8a'];g.fillStyle=a[0];g.fillRect(0,0,w,h);let q=7;const rnd=()=>(q=(q*16807)%2147483647)/2147483647,k=h*.55;for(let x=-k;x<w+k;x+=k*.5)for(let y=-k;y<h+k;y+=k*.5){const edge=Math.min(1,Math.min(x,w-x)/(w*.12)<0?0:Math.abs(x-w/2)/(w/2));if(rnd()>.25+edge*.7)continue;g.globalAlpha=.55;g.fillStyle=a[1+(rnd()*3|0)];g.beginPath();g.moveTo(x,y);g.lineTo(x+k*(.4+rnd()),y+k*(rnd()-.3));g.lineTo(x+k*rnd()*.7,y+k*(.5+rnd()*.6));g.fill()}g.globalAlpha=1}
function crystalEnd(g,x,h,w){const c=document.createElement('canvas');c.width=w;c.height=h;crystal(c.getContext('2d'),w,h);g.save();g.globalAlpha=.8;g.drawImage(c,x,0);g.restore()}
function boot(){
if(!T||!T.OrbitControls){$('load').textContent='Не загрузилась 3D-библиотека. Проверьте интернет и обновите страницу.';return}
let ren;try{ren=new T.WebGLRenderer({antialias:true})}catch(e){$('load').textContent='Этот браузер не показывает 3D. Откройте страницу в Chrome, Edge или Safari с включённым аппаратным ускорением.';return}
T.ColorManagement.legacyMode=false;ren.toneMappingExposure=.8;const stage=$('stage');stage.prepend(ren.domElement);
ren.outputEncoding=T.sRGBEncoding;ren.toneMapping=T.ACESFilmicToneMapping;ren.shadowMap.enabled=true;ren.shadowMap.type=T.PCFSoftShadowMap;
const sc=new T.Scene();sc.background=new T.Color('#16212a');
const cam=new T.PerspectiveCamera(50,1,.1,400),ctl=new T.OrbitControls(cam,ren.domElement);
ctl.enableDamping=true;ctl.maxPolarAngle=1.53;ctl.minDistance=3;ctl.maxDistance=110;
const phone=Math.min(innerWidth,innerHeight)<560||(navigator.maxTouchPoints>1&&innerWidth<1100),MATS=[];
const Std=function(o){const m=new T.MeshStandardMaterial({roughness:.78,metalness:0,...o});MATS.push(m);return m};
const mat=(c,o={})=>new Std({color:c,...o});
const add=(g,m,x=0,y=0,z=0,p=sc)=>{const o=new T.Mesh(g,m);o.position.set(x,y,z);p.add(o);return o};
const box=(w,h,d,m,x,y,z,p,sh)=>{const o=add(new T.BoxGeometry(w,h,d),m,x,y,z,p);if(sh!==0){o.castShadow=true;o.receiveShadow=true}return o};
const painted=[];                             // текстуры, зависящие от партнёров
const aniso=ren.capabilities.getMaxAnisotropy();
function tex(w,h,draw,brand){const c=document.createElement('canvas');c.width=w;c.height=h;const g=c.getContext('2d');draw(g,w,h);const t=new T.CanvasTexture(c);t.encoding=T.sRGBEncoding;t.anisotropy=aniso;t.redraw=()=>{g.clearRect(0,0,w,h);draw(g,w,h);t.needsUpdate=true};if(brand)painted.push(t);return t}

/* ---------- свет ---------- */
const hemi=new T.HemisphereLight('#f3f7ff','#b0805c',.42);sc.add(hemi);
{// отражённый свет зала: окна, оранжевая кровля, пол
 const e=new T.Scene(),b=(w,h,d,x,y,z,c,k)=>{const m=new T.Mesh(new T.BoxGeometry(w,h,d),new T.MeshBasicMaterial({color:new T.Color(c).multiplyScalar(k),side:T.DoubleSide}));m.position.set(x,y,z);e.add(m)};
 b(60,.1,40,0,0,0,'#a5603f',.55);b(60,.1,40,0,15,0,'#a86a3c',.45);b(60,15,.1,0,7,20,'#cbb193',.5);b(60,15,.1,0,7,-20,'#d9d0c0',.7);b(.1,15,40,-30,7,0,'#cdb596',.6);b(.1,15,40,30,7,0,'#d5d7d6',.65);
 b(58,3,.2,0,5,-19.5,'#eaf4ff',7);b(58,.2,5,0,13,-15,'#f6faff',8);for(let i=-4;i<5;i++)for(const z of[-6,6])b(2,.1,.6,i*6,11.5,z,'#fff6e0',16);
 const pm=new T.PMREMGenerator(ren);sc.environment=pm.fromScene(e,.03).texture;pm.dispose()}
const sun=new T.DirectionalLight('#fff0d8',1.5),SUN=new T.Vector3(-24,46,-34);sun.position.copy(SUN);sun.castShadow=true;const SM=phone?2048:4096;sun.shadow.mapSize.set(SM,SM);Object.assign(sun.shadow.camera,{near:5,far:150});sun.shadow.bias=-.0004;sun.shadow.normalBias=.03;sc.add(sun,sun.target);
// карта теней следует за камерой: вблизи тени чёткие, издалека накрывают весь зал
let shE=0;const shC=new T.Vector3();function shadowFit(){const d=cam.position.distanceTo(ctl.target),E=[13,22,38,66].find(e=>e>d*.95)||66;shC.copy(ctl.target);if(E>=66)shC.set(2,0,2);else{shC.x+=(cam.position.x-shC.x)*.18;shC.z+=(cam.position.z-shC.z)*.18}shC.y=0;const q=E/16;shC.x=Math.round(shC.x/q)*q;shC.z=Math.round(shC.z/q)*q;sun.target.position.copy(shC);sun.position.copy(SUN).add(shC);if(E!==shE){shE=E;Object.assign(sun.shadow.camera,{left:-E,right:E,top:E,bottom:-E});sun.shadow.camera.updateProjectionMatrix()}}
const fill=new T.DirectionalLight('#dfeaff',.3);fill.position.set(30,30,40);sc.add(fill);
// мягкие контактные тени под предметами
const aoT=(()=>{const c=document.createElement('canvas');c.width=c.height=128;const g=c.getContext('2d');const d=g.createImageData(128,128);for(let y=0;y<128;y++)for(let x=0;x<128;x++){const f=v=>{const q=Math.min(v,127-v)/34;const k=Math.min(1,q);return k*k*(3-2*k)};d.data[(y*128+x)*4+3]=255*f(x)*f(y)}g.putImageData(d,0,0);return new T.CanvasTexture(c)})();
const aoM=new T.MeshBasicMaterial({color:'#1a0f0c',map:aoT,transparent:true,opacity:.5,depthWrite:false,polygonOffset:true,polygonOffsetFactor:-2,polygonOffsetUnits:-2});
const ao=(x,z,w,d,p=sc,y=.035)=>{const m=add(new T.PlaneGeometry(w+.9,d+.9),aoM,x,y,z,p);m.rotation.x=-Math.PI/2;m.renderOrder=1;return m};

const noiseT=(w,h,f,rx=1,ry=1)=>{const c=document.createElement('canvas');c.width=w;c.height=h;f(c.getContext('2d'),w,h);const t=new T.CanvasTexture(c);t.wrapS=t.wrapT=T.RepeatWrapping;t.repeat.set(rx,ry);t.anisotropy=aniso;return t};
const cm0=c=>mat(c);
// покрытие вблизи: гранулы, пятна, лёгкая неровность
const grain=(m,o={})=>{const {sc:S=95,amt=.16,bump=.55,wear=.1}=o;m.onBeforeCompile=q=>{q.vertexShader='varying vec3 vWp;\n'+q.vertexShader.replace('#include <project_vertex>','#include <project_vertex>\nvWp=(modelMatrix*vec4(transformed,1.)).xyz;');
 q.fragmentShader=`varying vec3 vWp;float gh(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}float gn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(gh(i),gh(i+vec2(1,0)),f.x),mix(gh(i+vec2(0,1)),gh(i+vec2(1,1)),f.x),f.y);}
`+q.fragmentShader.replace('#include <color_fragment>',`#include <color_fragment>
 float gd=length(vViewPosition),gk=smoothstep(14.,2.5,gd);vec2 gp=vWp.xz*${S.toFixed(1)};float g1=.5,g2=.5;if(gk>0.){g1=gn(gp);g2=gn(gp*.43+9.);}diffuseColor.rgb*=1.+(g1*.7+g2*.3-.5)*${(amt*2).toFixed(3)}*gk;
 {float w=gn(vWp.xz*.7)*.6+gn(vWp.xz*2.9)*.4;diffuseColor.rgb*=1.+(w-.5)*${(wear*2).toFixed(3)};float sc=gk>0.?smoothstep(.985,1.,gn(vec2(vWp.x*3.1,vWp.z*41.)))*gk:0.;diffuseColor.rgb*=1.-.25*sc;}`).replace('#include <normal_fragment_maps>',`#include <normal_fragment_maps>
 if(gk>0.){float e=.35;vec2 dg=vec2(gn(gp+vec2(e,0.))-gn(gp-vec2(e,0.)),gn(gp+vec2(0.,e))-gn(gp-vec2(0.,e)));normal=normalize(normal-(viewMatrix*vec4(dg.x,0.,dg.y,0.)).xyz*${bump.toFixed(2)}*gk);}`)};m.customProgramCacheKey=()=>'grain'+[S,amt,bump,wear].join();return m};
/* ---------- овал ---------- */
const pt=(t,r)=>{t=((t%4)+4)%4;let x,z,k;if(t<1){x=-L/2+L*t;z=r}else if(t<2){const a=Math.PI*(t-1);x=L/2+r*Math.sin(a);z=r*Math.cos(a)}else if(t<3){x=L/2-L*(t-2);z=-r}else{const a=Math.PI*(t-3);x=-L/2-r*Math.sin(a);z=-r*Math.cos(a)}
  k=sm((Math.abs(x)-(L/2-9))/9);return[x,Math.max(0,r-R0)*k*TAN+.02,z]};
const gy=(x,z)=>{const e=Math.abs(x)-L/2,q=e>0?Math.hypot(e,z):Math.abs(z);return q>R0&&q<R1+.3?(q-R0)*sm((Math.abs(x)-(L/2-9))/9)*TAN+.025:.03};const ts=[];for(let s=0;s<4;s++){const n=s%2?56:24;for(let i=0;i<n;i++)ts.push(s+i/n)}ts.push(4);
function ribbon(a,b,list=ts){const p=[],u=[],ix=[];list.forEach((t,i)=>{p.push(...a(t),...b(t));const q=1-i/(list.length-1);u.push(q,0,q,1);if(i){const n=i*2;ix.push(n-2,n-1,n,n-1,n+1,n)}});const g=new T.BufferGeometry();g.setAttribute('position',new T.Float32BufferAttribute(p,3));g.setAttribute('uv',new T.Float32BufferAttribute(u,2));g.setIndex(ix);g.computeVertexNormals();return g}
const up=(r,d)=>t=>{const q=pt(t,r);q[1]+=d;return q};
const DS={side:T.DoubleSide};
const laneA=mat('#4f86a0',{...DS,roughness:.6}),laneB=mat('#28496b',{...DS,roughness:.6}),white=mat('#ffffff',DS);grain(laneA);grain(laneB);
// нормали лент должны смотреть вверх, иначе DoubleSide даст тёмную сторону
const flat=g=>{const n=g.attributes.normal;for(let i=0;i<n.count;i++)if(n.getY(i)<0)n.setXYZ(i,-n.getX(i),-n.getY(i),-n.getZ(i));return g};
const upM=c=>mat(c,{side:T.DoubleSide,onBeforeCompile:s=>{s.fragmentShader=s.fragmentShader.replace('#include <lights_lambert_fragment>','#include <lights_lambert_fragment>')}});
function rib(a,b,m,list){const g=ribbon(a,b,list),pos=g.attributes.position,ix=g.index.array;// развернуть обход, если нормаль вниз
  if(g.attributes.normal.getY(2)<0){for(let i=0;i<ix.length;i+=3){const q=ix[i];ix[i]=ix[i+1];ix[i+1]=q}g.computeVertexNormals()}const o=add(g,m);o.receiveShadow=true;return o}
for(let i=0;i<4;i++)rib(up(R0+i*LW,0),up(R0+(i+1)*LW,0),i%2?laneB:laneA);
for(let i=0;i<=4;i++)rib(up(R0+i*LW-.025+(i?0:.03),.015),up(R0+i*LW+.025+(i?0:.03),.015),white);
const cross=(t,r0,r1,c,w=.05)=>{const d=w/L;rib(q=>{const p=pt(q,r0);p[1]+=.022;return p},q=>{const p=pt(q,r1);p[1]+=.022;return p},mat(c,DS),[t,t+d])};
const tF=(FX2+L/2)/L;cross(tF,R0,R1,'#ffffff',.08);
// бортик внутренней бровки и внешний парапет на виражах
const bend=s=>{const a=[];for(let i=0;i<=60;i++)a.push(s-.12+1.24*i/60);return a};
const conc=mat('#d9d8d2',DS),steel=mat('#c3ccd1',{metalness:.75,roughness:.32});
for(const s of[1,3]){const l=bend(s);add(ribbon(t=>{const q=pt(t,R1+.35);q[1]=0;return q},up(R1+.35,.28),l),conc);add(ribbon(up(R1+.02,-.02),up(R1+.35,.28),l),conc);
 for(const h of[1.35,1.0]){const c=new T.CatmullRomCurve3(l.map(t=>new T.Vector3(...up(R1+.42,h)(t))));add(new T.TubeGeometry(c,90,.03,5),steel)}}

/* ---------- поле (рисуется на холсте) ---------- */
const FW=80,FH=35,PX=4096/FW;
const LJ=12.9,L2=10.1,PIT={x0:-24,x1:-15,z0:8.9,z1:14.3},PVZ=8,PVX=22,HJ={x:-28.6,z:-10};
const field=tex(4096,Math.round(FH*PX),(g,w,h)=>{const X=x=>(x+FW/2)*PX,Z=z=>(z+FH/2)*PX;
  const r=(x0,z0,x1,z1,c)=>{g.fillStyle=c;g.fillRect(X(x0),Z(z0),(x1-x0)*PX,(z1-z0)*PX)};
  r(-40,-17.5,40,17.5,'#a94e33');
  g.globalAlpha=.05;for(let i=0;i<5000;i++){g.fillStyle=i%2?'#000':'#fff';g.fillRect(Math.random()*w,Math.random()*h,3,3)}g.globalAlpha=1;
  const W=1.22;for(let i=0;i<8;i++)r(-40,-4*W+i*W,40,-4*W+(i+1)*W,i%2?'#28496b':'#4f86a0');
  for(let i=0;i<=8;i++)r(SX-1.6,-4*W+i*W-.025,40,-4*W+i*W+.025,'#fff');
  r(SX-.05,-4*W,SX,4*W,'#fff');r(FX,-4*W,FX+.07,4*W,'#fff');
  for(let i=0;i<8;i++)for(const x of[FX+1.3]){g.save();g.translate(X(x),Z(-4*W+(i+.5)*W));g.rotate(Math.PI/2);fit(g,String(i+1),0,0,60,46,'#fff');g.restore()}
  r(FX+2.35,-4*W,40,4*W,'#28506f');g.fillStyle='#ffffff';g.fillRect(X(FX+2.33),Z(-4*W),3,8*W*PX);
  // длина и тройной
  r(-26.2,PIT.z0+.2,PIT.x0,PIT.z1-.6,'#2f6b46');for(const [z,e] of[[LJ,30],[L2,19.9]]){r(PIT.x1,z-.61,e,z+.61,'#28496b');for(const q of[-.66,.61])r(PIT.x1,z+q,e,z+q+.05,'#fff')}
  for(const z of[LJ,L2])for(const d of[2,11,13])r(PIT.x1+d,z-.61,PIT.x1+d+.2,z+.61,'#fff');
  // шест
  r(PVX-36.4,PVZ-.61,PVX,PVZ+.61,'#28496b');for(const q of[-.66,.61])r(PVX-36.4,PVZ+q,PVX,PVZ+q+.05,'#fff');r(PVX-.02,PVZ-2.7,PVX+.05,PVZ+2.7,'#fff');
  // высота: полукруг разбега
  g.strokeStyle='#ffffffaa';g.lineWidth=3;g.setLineDash([24,16]);g.beginPath();g.arc(X(HJ.x+.4),Z(HJ.z),12*PX,-.52,.47);g.stroke();g.setLineDash([]);
  // напольные логотипы
  g.save();g.translate(X(30),Z(10.8));g.rotate(0);g.globalAlpha=.0;g.restore();
  g.save();g.translate(X(3),Z(-14.4));g.scale(-1,-1);g.rotate(Math.PI*0);g.restore();
  g.save();g.translate(X(31),Z(10.6));;g.restore();
},true);
const st=new T.Shape();st.moveTo(-L/2,-R0);st.lineTo(L/2,-R0);st.absarc(L/2,0,R0,-Math.PI/2,Math.PI/2,false);st.lineTo(-L/2,R0);st.absarc(-L/2,0,R0,Math.PI/2,Math.PI*1.5,false);
const fg=new T.ShapeGeometry(st,48);{const p=fg.attributes.position,u=fg.attributes.uv;for(let i=0;i<p.count;i++)u.setXY(i,(p.getX(i)+FW/2)/FW,(p.getY(i)+FH/2)/FH);fg.rotateX(-Math.PI/2)}
add(fg,grain(new Std({map:field,roughness:.6})),0,.02,0).receiveShadow=true;

/* ---------- пол за виражами и ядро ---------- */
const SP={x:-49.8,z:13};
const floor=add(new T.PlaneGeometry(HX1-HX0,HZ1-HZ0),grain(mat('#4f98a2',{roughness:.5}),{amt:.08,bump:.25}),(HX0+HX1)/2,-.02,(HZ0+HZ1)/2);floor.rotation.x=-Math.PI/2;floor.receiveShadow=true;
{const w=10.6,h=27,k=38;const t=tex(w*k,h*k,(g,W,H)=>{g.fillStyle='#2f3336';g.fillRect(0,0,W,H);g.strokeStyle='#3d4246';g.lineWidth=1;for(let y=0;y<H;y+=k)g.strokeRect(-1,y,W+2,k);const cx=W/2,cy=H-3*k,a=17.46*Math.PI/180;g.strokeStyle='#fff';g.lineWidth=2.4;for(const s of[-1,1]){g.beginPath();g.moveTo(cx+s*Math.sin(a)*1.07*k,cy-Math.cos(a)*1.07*k);g.lineTo(cx+s*Math.sin(a)*26*k,cy-Math.cos(a)*26*k);g.stroke()}
 for(let d=12;d<=22;d+=2){g.beginPath();g.arc(cx,cy,(d+1.07)*k,-Math.PI/2-a,-Math.PI/2+a);g.lineWidth=1.6;g.stroke();fit(g,d+'',cx,cy-(d+.6)*k,60,24,'#fff')}
 g.fillStyle='#c9c9c4';g.beginPath();g.arc(cx,cy,1.0675*k,0,7);g.fill();g.lineWidth=3;g.stroke();g.fillStyle='#fff';g.fillRect(cx-2.2*k,cy-1,1.1*k,2.4);g.fillRect(cx+1.1*k,cy-1,1.1*k,2.4)});
 const m=add(new T.PlaneGeometry(w,h),new Std({map:t}),SP.x,.01,SP.z+3-h/2);m.rotation.x=-Math.PI/2;m.receiveShadow=true;box(1.2,.1,.12,white,SP.x,.06,SP.z-1.12);
 box(10.6,1,.15,mat('#2b2f33'),SP.x,.5,SP.z+3-h);}

/* ---------- борта ---------- */
const boardTex=brands.map((_,i)=>tex(1280,256,(g,w,h)=>{crystal(g,w,h,true);const k=h*1.05;crystalEnd(g,0,h,k);crystalEnd(g,w-k,h,k);const b=brands[i];if(b.img)drawBrand(g,i,w*.24,h*.08,w*.52,h*.84,'#ffffff');else fit(g,b.n||'ВАШ ЛОГО',w/2,h/2,w*.56,150,lum(b.c)>190?NV:b.c)},true));
const champTex=tex(1024,256,(g,w,h)=>{g.fillStyle='#fff';g.fillRect(0,0,w,h);crystal(g,w,h);fit(g,'МОГИЛЁВ 2027',w/2,h/2,w*.84,150,'#fff')});
const bM=[...boardTex,champTex].map(t=>new Std({map:t,side:T.DoubleSide}));
const seq=[0,1,4,0,2,3];let nB=0;const backM=mat('#eceff0',DS);
const board=(a,b,back)=>{const n=8,l=[];for(let i=0;i<=n;i++)l.push(a+(b-a)*i/n);add(ribbon(up(R1+.3,.3),up(R1+.3,1.3),l),bM[seq[nB%6]]);if(back)add(ribbon(up(R1+.36,.3),up(R1+.36,1.3),l),backM);nB++};
const bendLen=Math.PI*(R1+.3);for(const s of[1,3]){const n=Math.floor(bendLen/5.4);for(let i=0;i<n;i++){if(s===3&&(i+1)/n>.36&&i/n<.68||s===1&&(i+1)/n>.32&&i/n<.65)continue;board(s+(i+.03)/n,s+(i+.97)/n,true)}}
const wide=(a,b,w,draw)=>{const l=[];for(let i=0;i<=20;i++)l.push(a+(b-a)*i/20);const t=tex(w,256,draw);add(ribbon(up(R1+.27,.25),up(R1+.27,1.95),l),new Std({map:t,side:T.DoubleSide}));add(ribbon(up(R1+.38,.25),up(R1+.38,1.95),l),backM)};
const blueB=(g,w,h)=>{crystal(g,w,h);fit(g,'ОТКРЫТЫЙ ЧЕМПИОНАТ РЕСПУБЛИКИ БЕЛАРУСЬ В ПОМЕЩЕНИИ',w/2,h/2,w*.9,130,'#fff')},runB=(g,w,h)=>{crystal(g,w,h,true);fit(g,'runin.by   БЕГОВАЯ ЛИГА',w/2,h/2,w*.76,120,NV)};
wide(3.5,3.68,1840,blueB);wide(3.36,3.497,1400,runB);   // запад, старт 60 м
wide(1.33,1.5,1840,blueB);wide(1.503,1.64,1400,runB);   // восток, финиш и шест
for(let i=0;i<5;i++)board(2+(i+.02)/9,2+(i+.98)/9);
// щитки-домики вдоль внутренней бровки и разбега
const smTex=brands.map((_,i)=>tex(512,256,(g,w,h)=>drawBrand(g,i,0,0,w,h,'#ffffff'),true)),smM=smTex.map(t=>new Std({map:t}));let nA=0;
{const p=new T.PlaneGeometry(1.15,.62),side=mat('#e6e9ea',DS);const aF=(x,z,i)=>{for(const k of[1,-1]){const m=add(p,smM[i%4],x,.31,z+k*.13);m.rotation.set(k>0?-.38:.38,k>0?0:Math.PI,0,'YXZ');if(k<0)m.rotation.x=-.38;m.castShadow=true}nA++};
 for(let i=0;i<22;i++)aF(-13+i*1.75,R0-.55,i);}


/* ---------- трибуна и зрители ---------- */
const ROW=6,z0=R1+1.9,sx=56.6,cX=2,VP=[cX-8,cX+8],inV=(i,x)=>i>3&&x>VP[0]-.5&&x<VP[1]+.5;const cs=mat('#c9cbc8');
box(2*sx,.18,2.1,cs,cX,.09,z0+.35);for(let i=0;i<ROW;i++){const h=1.15+i*.45;box(2*sx,h,.78,cs,cX,h/2,z0+.39+i*.78)}box(2*sx,3.4,HZ1-z0-ROW*.78,cs,cX,1.7,(HZ1+z0+ROW*.78)/2);
{const seat=new T.BoxGeometry(.42,.06,.4),bk=new T.BoxGeometry(.42,.36,.05),N=ROW*222,a=new T.InstancedMesh(seat,mat('#fff'),N),b=new T.InstancedMesh(bk,mat('#fff'),N);
 const U={t:{value:0},c:{value:0}},m4=new T.Matrix4(),col=new T.Color();let n=0;
 const HL=makeHumans(T);window.__H=HL;const SIT={B:0,sp:14,nk:6,lh:88,rh:84,la:7,ra:7,lk:92,rk:88,Lf:38,Rf:40,Le:62,Re:58,La:5,Ra:5,Lr:22,Rr:22,y:.52};
 const VAR=[['m',SIT],['f',{...SIT,sp:8,Lf:52,Le:88,st:8}],['m',{...SIT,sp:22,Lf:58,Le:48,Rf:60,Re:44,Lr:30,Rr:30}],['f',{...SIT,sp:0,Lf:158,Rf:165,Le:18,Re:14,La:22,Ra:20,Lr:0,Rr:0}],['m',{...SIT,sp:-2,Rf:160,Re:20,Ra:18,st:-8}]].map(([x,p])=>[HL.bake(x,p,2),[],x]);
 const cl=['#e9ecee','#26323c','#ff6b2c','#c22e35','#2f6fb5','#4d5f6f','#2e8b83','#e2b33c','#7b8791','#f4f7f8'];
 for(let i=0;i<ROW;i++)for(let j=0;j<222;j++){const x=cX-sx+.6+j*(2*sx-1.2)/221;if(j%32<2||inV(i,x))continue;const y=1.15+i*.45,z=z0+.45+i*.78;{const q=Math.sin((j/9|0)*12.9+(i>3?7:0))*43758.5,f=q-Math.floor(q);col.set(f<.4?'#eef1f2':f<.68?'#27458f':f<.92?'#1f7a68':'#e08a2c');a.setMatrixAt(n,m4.makeTranslation(x,y+.36,z));a.setColorAt(n,col);b.setMatrixAt(n,m4.makeTranslation(x,y+.58,z+.22));b.setColorAt(n++,col)}
  if(Math.random()<(phone?.4:.66)){const v=Math.random();VAR[v<.34?0:v<.62?1:v<.82?2:v<.92?3:4][1].push([x,y-.11,z+.1,Math.PI/2+(Math.random()-.5)*.5,cl[Math.random()*cl.length|0]])}}
 for(const i of[0,1])for(let j=0;j<16;j++){if(j===7||j===8)continue;const v=Math.random();if(v<.8)VAR[v<.4?0:v<.55?1:2][1].push([VP[0]+.75+j*.967,3.0+i*.42,z0+.42+(4.05+i*1.3)*.78,Math.PI/2+(Math.random()-.5)*.4,['#1a222b','#26323c','#e9ecee','#1d2f55'][j%4]])}
 a.count=b.count=n;[a,b].forEach(o=>{o.frustumCulled=false;o.receiveShadow=true;sc.add(o)});sc.userData.U=U;const Q=new T.Quaternion(),Sc=new T.Vector3(),Ps=new T.Vector3(),up1=new T.Vector3(0,1,0);
 sc.userData.crowd=VAR.map(([g,l,x])=>{const N=l.length,top=new Float32Array(N*3),rn=new Float32Array(N*3),m=HL.material(x,{type:2,low:1,face:0});const o=new T.InstancedMesh(g,m,N);l.forEach((p,i)=>{const k=.93+Math.random()*.12,kw=k*(.94+Math.random()*.2);o.setMatrixAt(i,m4.compose(Ps.set(p[0],p[1],p[2]),Q.setFromAxisAngle(up1,p[3]),Sc.set(kw,k,kw)));col.set(p[4]);top.set([col.r,col.g,col.b],i*3);rn.set([Math.random(),Math.random(),Math.random()],i*3)});g.setAttribute('iTop',new T.InstancedBufferAttribute(top,3));g.setAttribute('iRn',new T.InstancedBufferAttribute(rn,3));
  const old=m.onBeforeCompile;m.onBeforeCompile=q=>{old(q);q.uniforms.uT=U.t;q.uniforms.uC=U.c;
   const cr='\nfloat cr(float a){return fract(sin(dot(vN2,vec3(12.98,78.2,37.7))+a)*43758.5);}\n';
   q.vertexShader='attribute vec3 iTop,iRn;flat varying vec3 vT,vN2;uniform float uT,uC;'+cr+q.vertexShader.replace('vX=aux;','vX=aux;vT=iTop;vN2=iRn;').replaceAll('uKit.w','(iRn.x*31.+iRn.y*17.)').replace('#include <project_vertex>','{float hat=step(cr(4.),.2);transformed+=objectNormal*hairF(vR)*hat*.012;}transformed.y+=uC*abs(sin(uT*(5.+iRn.x*2.)+iRn.y*6.))*.16*step(.35,iRn.z);\n#include <project_vertex>');
   q.fragmentShader='flat varying vec3 vT,vN2;'+cr+q.fragmentShader.replaceAll('uKit.w','(vN2.x*31.+vN2.y*17.)').replace(/paint\(vR,vX\.x,vX\.y,cSkin,cHair,cTop,cTop2,cBot,/,'vec3 cs=mix(vec3(.72,.40,.25),vec3(.50,.25,.145),vN2.x*vN2.x);float hat=step(cr(4.),.2);vec3 hr=mix(vec3(.02,.012,.01),vec3(.34,.18,.07),vN2.y*vN2.y);if(cr(9.)>.9)hr=vec3(.42,.40,.38);vec3 hc2=cr(5.)<.35?vec3(.5,.02,.03):cr(5.)<.6?vec3(.03,.05,.12):cr(5.)<.8?vec3(.7):vec3(.03,.22,.1);if(hat>.5)hr=hc2;vec3 tp=vT;{float d=cr(1.);if(d<.18&&fract(vR.y*11.)<.42)tp=mix(vT,vec3(.85),.85);else if(d<.34&&vR.y>1.27)tp=vT*.35;else if(d<.44&&abs(vR.y-1.24)<.035&&vX.x<.5)tp=vec3(.8);else if(d<.54)tp*=.55+.45*step(.5,fract(vR.y*14.))*step(.5,fract(vR.z*14.))+.2;}vec3 bt=cr(2.)<.5?mix(vec3(.02,.045,.11),vec3(.07,.13,.24),vN2.z):cr(2.)<.8?vec3(.012,.014,.018):vec3(.26,.20,.13);float fid=floor(cr(3.)*6.)+uFI;cs=faceTex(fid,vec2(.03,.02));if(hat<.5)hr=faceTex(fid,vec2(.97,.02));paint(vR,vX.x,vX.y,cs,hr,tp,cTop2,bt,').replace('faceTex(uFI,faceUV(vR))','faceTex(floor(cr(3.)*6.)+uFI,faceUV(vR))').replace('diffuseColor.rgb=c;','{float sf=cr(6.);if(sf<.16&&vX.x<.5&&vR.y>1.40&&vR.y<1.505)c=fract(vR.z*22.+vR.y*9.)<.5?vec3(.62,.02,.04):(sf<.08?vec3(.04,.30,.12):vec3(.85));float fy=vR.y-uEye.x,ez=abs(abs(vR.z)-uEye.y);if(cr(7.)<.16&&vR.x>.09&&vX.x<.5){float g=abs(length(vec2(fy*1.15,ez))-.018);if(g<.0028||(abs(fy-.004)<.002&&abs(vR.z)<.016))c=vec3(.03);}if(hat>.5&&hairF(vR)>.5&&fy<.085&&fy>.0)c*=.7;}diffuseColor.rgb=c;')};m.customProgramCacheKey=()=>'crowd';o.frustumCulled=false;o.receiveShadow=true;sc.add(o);return o});
 if(window.CROWD){const g=new T.PlaneGeometry(.88,1.36,8,17),p=g.attributes.position,nn=g.attributes.normal;for(let i=0;i<p.count;i++){const x=p.getX(i),y=p.getY(i)+.68,k=Math.min(1,Math.max(0,(.60-y)/.18)),b=Math.max(0,1-(x/.27)**2);p.setXYZ(i,x,y,.36*k*k*(3-2*k)+.10*Math.sqrt(b)*(y>.5?1:.4));const a=x*2.6;nn.setXYZ(i,Math.sin(a),.25,Math.cos(a))}
  const L=VAR.flatMap(v=>v[1]),N=L.length,t=new T.Texture();t.encoding=T.sRGBEncoding;t.anisotropy=aniso;const im=new Image(),mt=new Std({map:t,alphaTest:.45,roughness:.9,side:T.DoubleSide}),o=new T.InstancedMesh(g,mt,N),cl2=new Float32Array(N*4);
  let pv=-1;L.forEach((q,i)=>{const k=.96+Math.random()*.1;o.setMatrixAt(i,m4.compose(Ps.set(q[0],q[1]+.1,q[2]+.12),Q.identity(),Sc.set(k,k*(.97+Math.random()*.06),k)));let c;do c=Math.random()*12|0;while(c===pv);pv=c;cl2.set([c,Math.random()*3|0,Math.random(),Math.random()],i*4)});g.setAttribute('iC',new T.InstancedBufferAttribute(cl2,4));
  mt.onBeforeCompile=q=>{q.uniforms.uT=U.t;q.uniforms.uC=U.c;q.vertexShader='attribute vec4 iC;flat varying vec4 vC;uniform float uT,uC;\n'+q.vertexShader.replace('#include <uv_vertex>','vC=iC;{float u=iC.z>.5?1.-uv.x:uv.x;vUv=vec2((iC.x+.004+u*.992)/12.,(2.-iC.y+.003+uv.y*.994)/3.);}').replace('#include <beginnormal_vertex>',`vec3 ip=vec3(instanceMatrix[3]);vec2 cd=cameraPosition.xz-ip.xz;float yw=clamp(atan(cd.x,cd.y),-9.,9.);float fw=atan(cd.x,-cd.y);fw=clamp(fw,-1.08,1.08)*.92+(iC.w-.5)*.22;float ang=3.14159265-fw;mat2 ry=mat2(cos(ang),-sin(ang),sin(ang),cos(ang));
   vec3 objectNormal=normal;objectNormal.xz=ry*objectNormal.xz;`).replace('#include <begin_vertex>','vec3 transformed=position;transformed.xz=ry*transformed.xz;transformed.x+=sin(uT*(1.1+iC.z)+iC.w*6.3)*.012*position.y;transformed.y+=uC*abs(sin(uT*(5.+iC.z*2.)+iC.w*6.))*.13*step(.3,iC.w);');
   q.fragmentShader='flat varying vec4 vC;\n'+q.fragmentShader.replace('#include <map_fragment>','#include <map_fragment>\ndiffuseColor.rgb*=.80+.34*fract(vC.w*7.3);')};mt.customProgramCacheKey=()=>'pcrowd';
  im.onload=()=>{t.image=im;t.needsUpdate=true;sc.userData.pc=o};im.src=window.CROWD+(window.CROWD.length<99?window.VQ||'':'');o.visible=false;o.frustumCulled=false;o.receiveShadow=true;sc.add(o);sc.userData.crowd3=sc.userData.crowd;sc.userData.crowd=[...sc.userData.crowd,o]}
 for(const i of[0,3,ROW]){const y=1.15+Math.min(i,ROW-1)*.45,z=z0+.02+i*.78;for(const [xa,xb] of i===ROW?[[cX-sx,VP[0]-.3],[VP[1]+.3,cX+sx]]:[[cX-sx,cX+sx]])for(const q of[.45,.9])add(new T.CylinderGeometry(.03,.03,xb-xa,5),steel,(xa+xb)/2,y+q,z).rotation.z=Math.PI/2;const P=new T.InstancedMesh(new T.CylinderGeometry(.025,.025,.95,5),steel,56);for(let k=0;k<56;k++){const x=cX-sx+.8+k*2.02;P.setMatrixAt(k,m4.makeTranslation(i===ROW&&x>VP[0]-.3&&x<VP[1]+.3?VP[0]-.3:x,y+.47,z))}P.frustumCulled=false;sc.add(P)}
 const st=new T.InstancedMesh(new T.CylinderGeometry(.035,.035,1,8),mat('#d5dadd'),25),bs=new T.InstancedMesh(new T.CylinderGeometry(.17,.19,.04,14),mat('#c3c9cc'),25);for(let k=0;k<25;k++){const x=-30+k*2.5;st.setMatrixAt(k,m4.makeTranslation(x,.68,R1+.75));bs.setMatrixAt(k,m4.makeTranslation(x,.2,R1+.75))}st.frustumCulled=bs.frustumCulled=false;sc.add(st,bs);box(60,.07,.015,mat('#d4152c'),0,1.12,R1+.75);
 const fl=['#c8202f','#2f6fc0','#e08a2c','#c8202f','#1f8a4c','#d8b32a','#c8202f'];fl.forEach((c,i)=>add(new T.PlaneGeometry(2.7,1.5),mat(c,DS),-28.5+i*2.95,5.75,HZ1-.3));for(let i=0;i<6;i++)add(new T.PlaneGeometry(.9,.7),mat('#c8202f',DS),-46+i*18,2.75,z0-.02+3*.78)}

/* ---------- здание: по фотографиям манежа ---------- */
const B=new T.Group();sc.add(B);
const NZ=-13.5,roofR=z=>z<NZ?roofY(NZ)-(NZ-z)*.23:roofY(z),RX=i=>HX0+1+i*6.35,RN=19;
const cmB=mat('#8b8f8c'),cmO=mat('#dd8126',{roughness:.5}),wins=[];
const ribs=new T.Group();sc.add(ribs);
const inst=(g,m,l,p=ribs,sh)=>{const o=new T.InstancedMesh(g,m,l.length),q=new T.Object3D();l.forEach((a,i)=>{q.position.set(a[0],a[1],a[2]);q.rotation.set(a[3]||0,a[4]||0,a[5]||0,'YXZ');q.scale.set(a[6]??1,a[7]??1,a[8]??1);q.updateMatrix();o.setMatrixAt(i,q.matrix)});o.frustumCulled=false;if(sh)o.castShadow=o.receiveShadow=true;p.add(o);return o};
const uBox=new T.BoxGeometry(1,1,1),bar=(a,b,w,h)=>{const dx=b[0]-a[0],dy=b[1]-a[1],dz=b[2]-a[2],l=Math.hypot(dx,dy,dz);return[(a[0]+b[0])/2,(a[1]+b[1])/2,(a[2]+b[2])/2,-Math.asin(dy/l),Math.atan2(dx,dz),0,w,h,l]};
{const w=HX1-HX0;
 // стена с окнами: один пролёт, повторяется по шагу арок
 const bay=(em)=>(g,W,H)=>{const kx=W/6.35,ky=H/5,Y=y=>H-y*ky;g.fillStyle=em?'#000':'#dccbb0';g.fillRect(0,0,W,H);if(!em){const q=g.createLinearGradient(0,0,0,H);q.addColorStop(0,'rgba(120,80,40,.16)');q.addColorStop(.4,'rgba(255,255,255,.05)');q.addColorStop(1,'rgba(70,50,40,.22)');g.fillStyle=q;g.fillRect(0,0,W,H);
   g.fillStyle='rgba(110,85,60,.28)';for(const y of[.55,1.1,1.65,2.2,4.55])g.fillRect(0,Y(y),W,2);for(let i=1;i<4;i++)g.fillRect(i*W/4,Y(2.2),2,Y(0)-Y(2.2));
   g.fillStyle='rgba(120,95,70,.55)';for(const x0 of[.95,3.35])for(const y0 of[1.28,1.48,1.83,2.02])for(let i=0;i<9;i++)g.fillRect((x0+i*.24)*kx,Y(y0),.15*kx,.045*ky);
   g.fillStyle='#8d7f6c';g.fillRect(0,Y(.12),W,.12*ky)}
  const wx=.75,ww=4.85,y0=2.55,wh=1.72;if(!em){g.fillStyle='rgba(60,40,25,.5)';g.fillRect((wx-.08)*kx,Y(y0+wh+.08),(ww+.16)*kx,(wh+.16)*ky)}
  const s=g.createLinearGradient(0,Y(y0+wh),0,Y(y0));s.addColorStop(0,'#f2f8fb');s.addColorStop(.5,'#ffffff');s.addColorStop(.62,'#e4efdf');s.addColorStop(1,'#c6d8b4');g.fillStyle=s;g.fillRect(wx*kx,Y(y0+wh),ww*kx,wh*ky);
  g.fillStyle='rgba(120,160,190,.45)';for(const x of[wx,wx+2.45]){g.beginPath();g.moveTo(x*kx,Y(y0+wh));g.lineTo((x+.8)*kx,Y(y0+wh));g.lineTo((x+.25)*kx,Y(y0));g.lineTo(x*kx,Y(y0));g.fill()}
  g.fillStyle=em?'#000':'#d9922f';for(const x of[0,.5,1])g.fillRect((wx+x*ww-.05)*kx,Y(y0+wh),.1*kx,wh*ky);g.fillRect((wx+.75*ww-.03)*kx,Y(y0+wh),.06*kx,wh*ky);for(const y of[0,1])g.fillRect(wx*kx,Y(y0+y*wh)-.04*ky,ww*kx,.08*ky)};
 const t=tex(768,600,bay(0)),e=tex(768,600,bay(1));for(const q of[t,e]){q.wrapS=T.RepeatWrapping;q.repeat.x=w/6.35;q.offset.x=-1/6.35}
 const m=new Std({map:t,emissive:'#ffffff',emissiveMap:e,emissiveIntensity:.45});wins.push(m);const wl=add(new T.PlaneGeometry(w,5),m,(HX0+HX1)/2,2.5,HZ0,B);wl.receiveShadow=true;
 // пилястры, каменные консоли, полка
 const P=[],K=[],K2=[];for(let i=0;i<RN;i++){P.push([RX(i)-.17,2.2,HZ0+.2,0,0,0,.95,4.4,.4]);K.push([RX(i)-.17,4.25,HZ0+.42,0,0,0,1.25,.5,.85]);K2.push([RX(i)-.17,3.85,HZ0+.32,0,0,0,1.05,.35,.6])}
 inst(uBox,mat('#d8c6a8'),P,B,1);inst(uBox,mat('#c9bfae'),[...K,...K2],B,1);box(w,.14,.5,mat('#cdb793'),2,4.62,HZ0+.25,B);
 // вертикальное остекление за арками
 const gz=tex(512,256,(g,W,H)=>{const s=g.createLinearGradient(0,0,0,H);s.addColorStop(0,'#ffffff');s.addColorStop(.7,'#f3f8fa');s.addColorStop(1,'#dfe9e2');g.fillStyle=s;g.fillRect(0,0,W,H);g.fillStyle='rgba(120,140,125,.16)';for(let i=0;i<26;i++){g.beginPath();g.arc(Math.random()*W,H-Math.random()*26,14+Math.random()*24,0,7);g.fill()}});gz.wrapS=T.RepeatWrapping;gz.repeat.x=6;
 const hN=roofR(HZ0),gl=new T.MeshBasicMaterial({map:gz});wins.push(gl);add(new T.PlaneGeometry(w,hN-4.7),gl,2,(hN+4.7)/2,HZ0+.02,B);
 const M=[];for(let x=HX0;x<=HX1;x+=2.117)M.push([x,(hN+4.7)/2,HZ0+.12,0,0,0,.09,hN-4.7,.14]);for(let y=5.6;y<hN;y+=.95)M.push([2,y,HZ0+.1,0,0,0,w,.06,.09]);inst(uBox,mat('#d8a468'),M,B);
 // кровля: серый профлист
 const rt=noiseT(256,64,(g,W,H)=>{for(let x=0;x<W;x++){const u=(x%32)/32,v=u<.42?168:u<.5?168-90*(u-.42)/.08:u<.92?96:96+72*(u-.92)/.08;g.fillStyle=`rgb(${v},${v},${v})`;g.fillRect(x,0,1,H)}},150,1);
 const rf=(a,b,mm)=>{const p=[],u=[],ix=[],n=30;for(let i=0;i<=n;i++){const z=a+(b-a)*i/n,y=roofR(z);p.push(HX0,y,z,HX1,y,z);u.push(0,i/n,1,i/n);if(i){const q=i*2;ix.push(q-2,q-1,q,q-1,q+1,q)}}const g=new T.BufferGeometry();g.setAttribute('position',new T.Float32BufferAttribute(p,3));g.setAttribute('uv',new T.Float32BufferAttribute(u,2));g.setIndex(ix);g.computeVertexNormals();return add(g,mm,0,0,0,B)};
 {const rm=new T.MeshBasicMaterial({color:'#a39a90',map:rt});wins.push(rm);sc.userData.roof=rf(HZ0,HZ1,rm)}
 // торцы: остекление с сеткой, коричневая арочная стена, стойки
 const shp=(f,x,mm)=>{const q=new T.Shape();q.moveTo(HZ0,0);q.lineTo(HZ1,0);for(let i=0;i<=40;i++){const z=HZ1+(HZ0-HZ1)*i/40;q.lineTo(z,f(z))}const g=new T.ShapeGeometry(q);g.rotateY(-Math.PI/2);mm.side=x<0?T.BackSide:T.FrontSide;return add(g,mm,x,0,0,B)};
 const low=z=>{const u=(z-HZ0)/(HZ1-HZ0);return 4.6+4.2*Math.sin(Math.PI*Math.min(1,u*1.02))};
 for(const x of[HX0,HX1]){const k=x<0?1:-1,g1=new T.MeshBasicMaterial({color:'#f2f7fa'});wins.push(g1);shp(roofR,x,g1);const wm=mat(x<0?'#dfc8a6':'#dcd6ca');shp(low,x+k*.12,wm).receiveShadow=true;
  const V1=[];for(let z=HZ0+1.3;z<HZ1;z+=1.65){const a=low(z),b=roofR(z);if(b-a>.3)V1.push([x+k*.1,(a+b)/2,z,0,0,0,.08,b-a,.07])}
  for(let y=5.5;y<16;y+=1.25){let a=null;for(let z=HZ0;z<=HZ1+.01;z+=.25){const ins=y>low(z)&&y<roofR(z);if(ins&&a===null)a=z;if((!ins||z>=HZ1)&&a!==null){if(z-a>.5)V1.push([x+k*.1,y,(a+z)/2,0,0,0,.07,.06,z-a]);a=null}}}
  inst(uBox,cmB,V1,B);
  // кромка стены, стойки, пояс
  const ed=[];for(let i=0;i<40;i++){const a=HZ0+(HZ1-HZ0)*i/40,b=HZ0+(HZ1-HZ0)*(i+1)/40;ed.push(bar([x+k*.2,low(a),a],[x+k*.2,low(b),b],.3,.14))}inst(uBox,mat('#a98a63'),ed,B);
  for(const z of[-12,-1,10,20])box(.2,roofR(z),.24,cmO,x+k*.24,roofR(z)/2,z,B);box(.12,.2,HZ1-HZ0,mat('#b89a72'),x+k*.2,3.2,3.5,B);
  // двери, решётки вентиляции, выход
  const D=[];for(const z of[-8.5,6.2,17.6]){box(.1,2.25,1.9,mat('#6b4a33',{roughness:.5}),x+k*.18,1.12,z,B);box(.12,2.05,.03,cm0('#2b1d14'),x+k*.2,1.05,z,B);box(.13,.05,.3,steel,x+k*.24,1.05,z-.22,B);box(.13,.05,.3,steel,x+k*.24,1.05,z+.22,B);const s=tex(256,96,(g,W,H)=>{g.fillStyle='#0f8f4a';g.fillRect(0,0,W,H);fit(g,'ВЫХОД',W/2,H/2,W*.8,66,'#fff')}),q=add(new T.PlaneGeometry(.75,.28),new T.MeshBasicMaterial({map:s}),x+k*.24,2.52,z,B);q.rotation.y=k*Math.PI/2}
  for(const z of[2.4,13.2])for(let i=0;i<9;i++)D.push([x+k*.2,2.0+i*.11,z,0,0,.5*k,.09,.02,2.4]);inst(uBox,mat('#8c8378'),D,B)}
 // круглые окна в откосах
 for(const [z,y,q] of[[7.2,5,.75],[11.4,5.2,.75],[15.6,5,.75],[-14.5,2.9,.4],[-16.1,2.9,.4],[-17.7,2.9,.4]]){const c=add(new T.CircleGeometry(q,36),new T.MeshBasicMaterial({color:'#f8fbfc'}),HX0+.17,y,z,B);c.rotation.y=Math.PI/2;wins.push(c.material);const r=add(new T.TorusGeometry(q,.06,8,40),mat('#b39a78'),HX0+.2,y,z,B);r.rotation.y=Math.PI/2}
 // стена за трибуной
 const gt=tex(4096,320,(g,W,H)=>{g.fillStyle='#cfb48e';g.fillRect(0,0,W,H);const y=H*.02,h=H*.46;g.fillStyle='#eaf1f4';g.fillRect(0,y,W,h);g.fillStyle='rgba(150,170,160,.18)';for(let i=0;i<90;i++){g.beginPath();g.arc(Math.random()*W,y+h-Math.random()*14,18+Math.random()*26,0,7);g.fill()}g.fillStyle='#cfb48e';g.fillRect(0,y+h,W,60);g.fillStyle='#d98a3c';for(let i=0;i<=58;i++)g.fillRect(i*W/58-4,y,i%4?6:14,h);g.fillRect(0,y,W,8);g.fillRect(0,y+h*.42,W,6);g.fillRect(0,y+h,W,10);g.fillStyle='rgba(90,60,30,.25)';for(let i=0;i<=29;i++)g.fillRect(i*W/29,y+h,2,H)});const sw=add(new T.PlaneGeometry(w,9),new Std({map:gt}),2,4.5,HZ1,B);sw.rotation.y=Math.PI;
 // арки-двутавры: стенка, полки, рёбра жёсткости
 const n=44,Zi=i=>HZ0+.35+(HZ1-HZ0-.5)*i/n,yt=z=>roofY(z)-.14,yb=z=>roofY(z)-1.0-.42*Math.sin(Math.PI*(z-HZ0)/(HZ1-HZ0));
 const web=new T.Shape();for(let i=0;i<=n;i++)web[i?'lineTo':'moveTo'](Zi(i),yt(Zi(i)));for(let i=n;i>=0;i--)web.lineTo(Zi(i),yb(Zi(i)));
 const wg=new T.ExtrudeGeometry(web,{depth:.13,bevelEnabled:false});wg.rotateY(-Math.PI/2);const om=mat('#d0691f',{roughness:.42}),om2=mat('#db7a2c',{roughness:.46});
 const st=(f)=>{const p=[],ix=[];for(let i=0;i<=n;i++){const z=Zi(i),y=f(z);p.push(-.25,y,z,.25,y,z,-.25,y-.07,z,.25,y-.07,z);if(i){const a=i*4-4,b=i*4;ix.push(a,b,a+1,a+1,b,b+1,a+2,a+3,b+2,a+3,b+3,b+2,a,a+2,b,b,a+2,b+2,a+1,b+1,a+3,a+3,b+1,b+3)}}const g=new T.BufferGeometry();g.setAttribute('position',new T.Float32BufferAttribute(p,3));g.setIndex(ix);const q=g.toNonIndexed();q.computeVertexNormals();return q};
 const rl=[];for(let i=0;i<RN;i++)rl.push([RX(i),0,0]);inst(wg,om,rl);const dl=rl.map(a=>[a[0]-.065,0,0]);inst(st(yt),om2,dl);inst(st(z=>yb(z)+.03),om2,dl);
 const sf=[];for(let i=0;i<RN;i++)for(let j=2;j<n;j+=2){const z=Zi(j);sf.push([RX(i)-.065,(yt(z)+yb(z))/2,z,0,0,0,.42,yt(z)-yb(z),.03])}inst(uBox,om,sf);
 // прогоны, раскосы, стойки между аркой и кровлей
 const pr=[],dg=[],ps=[];for(let z=HZ0+.6;z<HZ1;z+=1.75){pr.push([2,roofR(z)-.12,z,0,0,0,w,.17,.12])}
 for(let i=0;i<RN-1;i++)for(let k=0;k<4;k++){if((i+k)%2)continue;const z0=HZ0+9+k*10.5,z1=z0+10.5;for(let s=0;s<4;s++){const u=s/4,v=(s+1)/4,q=a=>[RX(i)+6.35*a,roofY(z0+(z1-z0)*a)-.42,Math.min(HZ1-.3,z0+(z1-z0)*a)];dg.push(bar(q(u),q(v),.1,.12))}}
 for(let i=0;i<RN;i++)for(const z of[-20.5,-18,-15.6]){const a=yt(z),b=roofR(z)-.1;ps.push([RX(i)-.06,(a+b)/2,z,0,0,0,.14,b-a,.14]);if(i<RN-1&&z>-19)ps.push([RX(i)+3.1,a-.1,z,0,0,0,6.1,.12,.12])}
 inst(uBox,mat('#c0641f'),pr);inst(uBox,mat('#bb6220'),[...dg,...ps]);
 // воздуховоды с кольцами и соплами
 const dm=mat('#c7ccd0',{metalness:.85,roughness:.3}),du=(z,r,y)=>{const d=add(new T.CylinderGeometry(r,r,w-3,28,1,true),dm,2,y,z,ribs);d.rotation.z=Math.PI/2;const R=[],N=[],H=[];for(let x=HX0+2;x<HX1-1;x+=2.1)R.push([x,y,z,0,Math.PI/2,0]);for(let i=0;i<RN;i++){N.push([RX(i)+2.4,y-r-.22,z]);H.push([RX(i),(y+roofY(z)-.9)/2,z-r,0,0,0,.03,roofY(z)-.9-y,.03],[RX(i),(y+roofY(z)-.9)/2,z+r,0,0,0,.03,roofY(z)-.9-y,.03])}
  inst(new T.TorusGeometry(r+.01,.035,6,28),mat('#6f777c',{metalness:.7,roughness:.4}),R);inst(new T.CylinderGeometry(.2,.2,.45,16),dm,N);inst(new T.CylinderGeometry(.22,.36,.16,16,1,true),new Std({color:'#b9bfc3',metalness:.8,roughness:.35,side:T.DoubleSide}),N.map(a=>[a[0],a[1]-.28,a[2]]));inst(uBox,cm0('#22272b'),H)};
 du(-8.6,.42,roofY(-8.6)-2.1);du(17.5,.62,roofY(17.5)-2.35);
 {const d=add(new T.CylinderGeometry(.5,.5,10.5,20),dm,HX0+1,7.6,-3.6,B);inst(new T.TorusGeometry(.51,.035,6,24),cm0('#6f777c'),[3,5,7,9,11,12.5].map(y=>[HX0+1,y,-3.6,Math.PI/2]),B)}
 // чёрные мостики со светом: продольный по центру и поперечные
 const bk=mat('#1d2126',{roughness:.5,metalness:.35}),CZ=3.4,CY1=11.75,Bx=[],Lp=[],walk=(a,b)=>{// a,b: точки оси
  const ax=a[0]!==b[0],l=ax?b[0]-a[0]:b[1]-a[1],W=1.1,mx=(a[0]+b[0])/2,mz=(a[1]+b[1])/2,S=(x,y,z,w,h,d)=>Bx.push([x,y,z,0,0,0,w,h,d]);
  S(mx,CY1,mz,ax?l:W,.05,ax?W:l);for(const s of[-1,1]){const ox=ax?0:s*W/2,oz=ax?s*W/2:0;S(mx+ox,CY1-.02,mz+oz,ax?l:.1,.3,ax?.1:l);for(const h of[.55,1.05])S(mx+ox,CY1+h,mz+oz,ax?l:.04,.04,ax?.04:l)}
  const n=Math.round(l/1.25);for(let i=0;i<=n;i++)for(const s of[-1,1]){const u=l*i/n;S(ax?a[0]+u:a[0]+s*W/2,CY1+.52,ax?a[1]+s*W/2:a[1]+u,.035,1.05,.035)}
  const nh=Math.max(1,Math.round(l/6.35));for(let i=0;i<=nh;i++)for(const s of[-1,1]){const u=.3+(l-.6)*i/nh,x=ax?a[0]+u:a[0]+s*W/2,z=ax?a[1]+s*W/2:a[1]+u,y=roofY(z)-1.2;S(x,(y+CY1)/2,z,.06,y-CY1,.06)}};
 walk([HX0+4,CZ],[HX1-4,CZ]);for(let i=1;i<RN;i+=2){const x=RX(i)+3.1;if(x>HX1-5)break;walk([x,CZ-11],[x,CZ-.55]);walk([x,CZ+.55],[x,CZ+11]);for(const s of[-1,1]){for(const dx of[-.75,-.25,.25,.75])Lp.push([x+dx*1.3,CY1-.42,CZ+s*(10.7+Math.abs(dx)*.4),s*.35]);for(const q of[4,7.4])Lp.push([x-.72,CY1-.38,CZ+s*q,s*.2]);Bx.push([x+.5,CY1+.3,CZ+s*11.2,.3*s,0,0,.62,.4,.5])}}
 for(let x=HX0+6;x<HX1-5;x+=3.2)for(const s of[-1,1])Lp.push([x,CY1-.38,CZ+s*.85,s*.25]);
 inst(uBox,bk,Bx);const lm=new T.MeshBasicMaterial({color:'#fffdf4'});sc.userData.lamps=lm;
 inst(new T.CylinderGeometry(.13,.27,.26,14,1,true),new Std({color:'#30363b',side:T.DoubleSide,metalness:.5,roughness:.4}),Lp.map(a=>[a[0],a[1],a[2],a[3]]));inst(new T.CircleGeometry(.23,18).rotateX(Math.PI/2),lm,Lp.map(a=>[a[0],a[1]-.137,a[2],a[3]]));
 const gt2=(()=>{const c=document.createElement('canvas');c.width=c.height=128;const g=c.getContext('2d'),q=g.createRadialGradient(64,64,0,64,64,64);q.addColorStop(0,'rgba(255,252,240,.95)');q.addColorStop(.12,'rgba(255,248,225,.5)');q.addColorStop(.4,'rgba(255,240,205,.1)');q.addColorStop(1,'rgba(255,240,205,0)');g.fillStyle=q;g.fillRect(0,0,128,128);g.globalCompositeOperation='lighter';for(let k=0;k<3;k++){g.save();g.translate(64,64);g.rotate(k*Math.PI/3+.3);const l=g.createLinearGradient(-60,0,60,0);l.addColorStop(0,'rgba(255,245,220,0)');l.addColorStop(.5,'rgba(255,245,220,.5)');l.addColorStop(1,'rgba(255,245,220,0)');g.fillStyle=l;g.fillRect(-60,-.8,120,1.6);g.restore()}return new T.CanvasTexture(c)})();
 const pg=new T.BufferGeometry();pg.setAttribute('position',new T.Float32BufferAttribute(Lp.flatMap(a=>[a[0],a[1]-.3,a[2]]),3));const gm=new T.PointsMaterial({map:gt2,size:3.1,transparent:true,blending:T.AdditiveBlending,depthWrite:false,opacity:.9});sc.userData.glow=gm;const pts=new T.Points(pg,gm);pts.frustumCulled=false;ribs.add(pts);
 // подвесное чёрное табло у шеста
 const sb=new T.Group();sb.position.set(19,7.9,-1.2);ribs.add(sb);box(.35,2.4,4.2,mat('#0d1013',{roughness:.35}),0,0,0,sb);for(const s of[-1,1])box(.05,2.6,.05,bk,0,2.4,s*1.7,sb);sc.userData.sb=sb;
 // флаг Беларуси не рисуем поверх баннеров чемпионата; солнечные пятна от окон на полу
 const pm=new T.MeshBasicMaterial({color:'#ffd9a0',transparent:true,opacity:.34,blending:T.AdditiveBlending,depthWrite:false,polygonOffset:true,polygonOffsetFactor:-3,polygonOffsetUnits:-3});sc.userData.sunP=pm;const pp=[],pi=[];for(let i=0;i<RN-1;i++)for(let k=0;k<2;k++){const x=RX(i)+.7+k*2.55,o=pp.length/3,z0=-16.6,z1=-14.7;if(x<-23||x>21)continue;for(const [a,b] of[[x,z0],[x+2.15,z0],[x+3.35,z1],[x+1.2,z1]])pp.push(a,.034,b);pi.push(o,o+2,o+1,o,o+3,o+2)}const sg=new T.BufferGeometry();sg.setAttribute('position',new T.Float32BufferAttribute(pp,3));sg.setIndex(pi);const sm1=add(sg,pm);sm1.renderOrder=2}

/* ---------- флаги и подвесные баннеры ---------- */
const ft=[tex(128,320,(g,w,h)=>{crystal(g,w,h);g.save();g.translate(w/2,h/2);g.rotate(-Math.PI/2);fit(g,'МОГИЛЁВ',0,0,h*.8,88,'#fff');g.restore()}),tex(128,320,(g,w,h)=>{g.fillStyle='#f4f7f8';g.fillRect(0,0,w,h);g.save();g.translate(w/2,h/2);g.rotate(-Math.PI/2);fit(g,'2027',0,0,h*.8,110,NV);g.restore()}),tex(128,320,(g,w,h)=>{g.fillStyle='#5a93b8';g.fillRect(0,0,w,h);g.strokeStyle='#ffffff';g.lineWidth=9;for(let i=0;i<4;i++){g.beginPath();g.arc(w*.5,h*1.02,60+i*42,Math.PI,0);g.stroke()}})];
for(let i=0;i<4;i++){const c=add(new T.PlaneGeometry(4.4,3.1),mat('#2348a8',DS),41.5+i*4.7,3.9,HZ0+.25,B)}
const flagsA=new T.Group(),flagsB=new T.Group();sc.add(flagsA,flagsB);flagsB.visible=false;let nF=0;
{const g=new T.PlaneGeometry(1.15,2.9,12,10);{const p=g.attributes.position;for(let i=0;i<p.count;i++){const v=(1.45-p.getY(i))/2.9;p.setZ(i,Math.sin(p.getX(i)*9+v*2)*.05*(.3+v)+Math.sin(p.getX(i)*4+1)*.04*v)}g.computeVertexNormals()}const fm=ft.map(t=>new Std({map:t,side:T.DoubleSide})),c=['#2f6fb5','#f4f7f8','#e2a32c','#c22e35','#3c9b86','#e9893a'].map(x=>mat(x,DS));for(let x=-46;x<=46;x+=2.6){if(Math.abs(x+13)<3.9)continue;add(g,fm[nF%3],x,6.9,-18.4,flagsA);add(g,c[nF%6],x,6.9,-18.4,flagsB);nF++}}
const hang=(draw,x,z,ry,w=6.4,h=2.4)=>{const t=tex(1024,384,draw,true),m=new Std({map:t});const g=new T.PlaneGeometry(w,h);const a=add(g,m,x,10.2,z,ribs),b=add(g,m,x,10.2,z,ribs);a.rotation.y=ry;b.rotation.y=ry+Math.PI;for(const s of[-1,1]){const y=(roofY(z)+11.4)/2;add(new T.CylinderGeometry(.02,.02,Math.max(.4,roofY(z)-11.4),4),steel,x+Math.cos(ry)*s*w*.45,y,z-Math.sin(ry)*s*w*.45,ribs)}};
hang((g,w,h)=>{crystal(g,w,h);fit(g,'ЧЕМПИОНАТ БЕЛАРУСИ',w/2,h*.36,w*.88,140,'#fff');fit(g,'19–21 ФЕВРАЛЯ 2027',w/2,h*.72,w*.7,100,CY)},-12,3,Math.PI/2);
hang((g,w,h)=>drawBrand(g,0,0,0,w,h),12,3,Math.PI/2);
hang((g,w,h)=>{crystal(g,w,h);logo(g,w/2,h/2,w*.9,h*.8)},-32,3,Math.PI/2);

/* ---------- экраны ---------- */
let mode='day',race=null;const clock=()=>race?Math.max(0,race.done||race.t):0;
const fmt=s=>s.toFixed(2).replace('.',',');
const strip=(g,w,h)=>{crystal(g,w,h);g.fillStyle='#fff';g.fillRect(0,h*.05,w,h*.2);for(let i=0;i<4;i++)drawBrand(g,i,w*(.03+i*.24),h*.065,w*.22,h*.17,'#ffffff')};
const drawScreen=(g,w,h)=>{strip(g,w,h);
 if(race){fit(g,race.k===60?'60 МЕТРОВ':'200 МЕТРОВ',w/2,h*.38,w*.7,84,'#fff');fit(g,race.t<0?'НА СТАРТ':fmt(clock()),w/2,h*.69,w*.86,230,'#fff')}
 else if(mode==='award'){fit(g,'ЦЕРЕМОНИЯ',w/2,h*.44,w*.72,140,'#fff');fit(g,'НАГРАЖДЕНИЯ',w/2,h*.68,w*.8,140,'#fff')}
 else if(mode==='final'){fit(g,'ФИНАЛ',w/2,h*.48,w*.8,220,'#fff');fit(g,'60 МЕТРОВ',w/2,h*.8,w*.6,100,CY)}
 else{logo(g,w/2,h*.375,w*.5,h*.19);fit(g,'ОТКРЫТЫЙ ЧЕМПИОНАТ',w/2,h*.55,w*.8,80,'#fff');fit(g,'РЕСПУБЛИКИ БЕЛАРУСЬ',w/2,h*.68,w*.8,80,'#fff');fit(g,'ПО ЛЁГКОЙ АТЛЕТИКЕ В ПОМЕЩЕНИИ',w/2,h*.795,w*.76,52,'#fff');fit(g,'МОГИЛЁВ, 19–21 ФЕВРАЛЯ 2027',w/2,h*.91,w*.74,50,CY)}};
const scr=tex(1024,576,drawScreen,true),scrM=new T.MeshBasicMaterial({map:scr,toneMapped:false});
const led=(x,y,z,ry,w)=>{const q=new T.Group();q.position.set(x,y,z);q.rotation.y=ry;sc.add(q);box(w+.3,w*.5625+.3,.3,mat('#15191c'),0,0,-.17,q);add(new T.PlaneGeometry(w,w*.5625),scrM,0,0,.01,q);return q};
led(-13,6.6,-19,0,5.6).rotation.x=.1;for(const s of[-1,1]){const o=add(new T.PlaneGeometry(4,2.25),scrM,s*.18,0,0,sc.userData.sb);o.rotation.y=s*Math.PI/2}
{const t=tex(2048,192,(g,w,h)=>{crystal(g,w,h);fit(g,'ОТКРЫТЫЙ ЧЕМПИОНАТ РЕСПУБЛИКИ БЕЛАРУСЬ ПО ЛЁГКОЙ АТЛЕТИКЕ В ПОМЕЩЕНИИ',w/2,h/2,w*.94,120,'#fff')});for(const [x,r] of[]){const o=add(new T.PlaneGeometry(24,2.25),new Std({map:t}),x,3.9-(x>0?-.5:1.6),2);o.position.y=x>0?4.4:1.6;o.rotation.y=r}}

/* ---------- люди ---------- */
const HM=window.__H,MV=makeMoves(T,HM),{lerp}=HM,LOD=phone?1:0,mats={};const cm=c=>mats[c]||(mats[c]=mat(c));
const KIT=[['#e6b02a','#f7f3e6'],['#d6303a','#ffffff'],['#2d9d55','#ffffff'],['#1d4a80','#dfeaf4'],['#69aee0','#ffffff'],['#59626d','#f2f4f5'],['#e6b02a','#ffffff'],['#1d4a80','#ffffff']];
const rnd=a=>a[Math.random()*a.length|0],SHOE=['#ff5a36','#d8ff3e','#ff3d7f','#36c8ff','#ffd23e'];
const pull=p=>({poz:p});
// неподвижные люди: поза запекается в сетку
const OFFI=[],BK={},PM={},POSE={
 stand:[{La:7,Ra:7,Le:14,Re:16,lh:3,rh:-3,la:3,ra:3,Lf:2,Rf:0},{La:16,Ra:16,Lf:-22,Rf:-22,Le:18,Re:18,Lr:60,Rr:60,la:5,ra:5,lh:2,rh:-2},{Lf:22,Rf:20,Le:92,Re:95,Lr:52,Rr:52,La:4,Ra:4,la:4,ra:4,hr:2,sp:2},{Lf:30,Le:98,Lr:44,La:5,Rf:4,Re:12,nk:16,la:3,ra:5}],
 sit:[{y:.53,sp:10,nk:4,lh:88,rh:86,lk:88,rk:90,la:5,ra:5,Lf:46,Rf:48,Le:46,Re:50,Lr:14,Rr:14},{y:.53,sp:16,nk:12,lh:90,rh:84,lk:84,rk:96,la:6,ra:4,Lf:52,Rf:40,Le:44,Re:64,Lr:22,Rr:18}],
 kneel:[{B:4,sp:14,nk:6,lh:98,lk:104,lf:2,rh:8,rk:96,rf:-38,la:8,ra:6,Lf:62,Rf:70,Le:96,Re:92,Lr:26,Rr:26,La:6,Ra:4}],gun:[{Lf:172,La:8,Le:4,Rf:28,Re:60,la:4,ra:4,nk:-8}],film:[{Rf:62,Re:92,Lf:66,Le:78,Lr:30,Rr:20,la:7,ra:7,sp:6,lh:8,rh:-6,rk:4}],talk:[{Rf:48,Re:96,Rr:24,Lf:4,Le:14,la:4,ra:4}]};
function man(top,bot=INK,long=false,sex){const g=new T.Group();g.userData={top,bot,sex:sex||(Math.random()<.36?'f':'m')};sc.add(g);return g}
function pose(g,k,vi){const u=g.userData,L=POSE[k]||POSE.stand,v=vi??(Math.random()*L.length|0),key=u.sex+k+v,geo=BK[key]||(BK[key]=[0,1,2].map(l=>HM.bake(u.sex,L[v],Math.max(l,LOD)))),neon=/^#(d2f23a|c8f03a)$/.test(u.top),sk=Math.random()*HM.SKIN.length|0,hr=Math.random()*HM.HAIR.length|0,mk=[u.sex,u.top,u.bot,sk,hr].join();
 if(!PM[mk]){const pk={type:neon?1:2,top:u.top,top2:'#171c22',bot:u.bot,skin:HM.SKIN[sk],hair:HM.HAIR[hr],shoe:'#e9edf0',seed:sk*1.7+hr*2.3+.4,face:hr};PM[mk]=HM.material(u.sex,pk);MATS.push(PM[mk]);PM[mk].lo=HM.material(u.sex,{...pk,low:1});MATS.push(PM[mk].lo)}g.clear();const m=new T.Mesh(geo[0],PM[mk]);OFFI.push({m,geo,hi:PM[mk],lo:PM[mk].lo,p:null});m.castShadow=m.receiveShadow=true;g.add(m);if(k!=='sit'){const o=ao(0,0,.1,-.05,g,.012);}return g}
const place=(g,x,y,z,ry)=>{g.position.set(x,y,z);g.rotation.y=ry};
// живые спортсмены
const LIVE=[],FN={};function athlete(sex,i,o={}){const k=KIT[i%KIT.length],h=new HM.Human(sex,{face:(FN[sex]=(FN[sex]||0)+1)*5+(FN[sex]/6|0),top:k[0],top2:k[1],skin:rnd(HM.SKIN),hair:rnd(HM.HAIR),shoe:SHOE[(i*2+1)%SHOE.length],bib:String(o.bib??100+(i*37)%290),seed:i*1.7,bot:i%3===2?'#24324a':'#12181f',...o},LOD);MATS.push(h.mat,h.matLo);h.cur=null;LIVE.push(h);{const q=(i*.618+(o.bib??0)*.137)%1;h.root.scale.setScalar(.965+q*.07)}(o.parent||sc).add(h.root);return h}
const qI=new T.Quaternion();
// применить кадр техники; soft: сгладить переход между фазами
function apply(h,f,dt,soft){let p=f.pose,Q=f.Q||qI;if(!h.cur){h.cur={...p};h.cq=Q.clone()}if(h.tr>0||soft){h.tr=(h.tr||0)-dt;const k=1-Math.exp(-dt*(soft||10));p=HM.blend(h.cur,p,k);if(h.cur.y==null||f.pose.y==null)delete p.y;h.cq.slerp(Q,k);Q=h.cq}else h.cq.copy(Q);h.cur={...p};
 h.sway=.25+.09*(f.v||0)+(f.v?Math.sin(performance.now()*.021)*.16:0);h.set({...p,Q,y:f.y??p.y});return h}

/* ---------- VIP-трибуна и галерея ---------- */
{const [a,b]=VP,w=b-a,cx=(a+b)/2,zf=z0+4*.78,or=cm('#d98a3c'),wh2=mat('#eef1f2'),gl=new T.MeshStandardMaterial({color:'#bfe0ea',transparent:true,opacity:.2,roughness:.05,metalness:.1,depthWrite:false,side:T.DoubleSide}),lt=mat('#1d2f55',{roughness:.38}),wd=mat('#7a5230',{roughness:.45}),cp=cm('#6b1f2b');
 // два широких уступа с ковром, кресла, столики
 box(w,2.98,1.02,cs,cx,1.49,zf+.5);box(w,.02,1.0,cp,cx,2.99,zf+.5);box(w,3.4,1.1,cs,cx,1.7,zf+1.55);box(w,.02,1.08,cp,cx,3.41,zf+1.55);
 const S=[],W=[],L=[];for(const i of[0,1])for(let j=0;j<16;j++){if(j===7||j===8)continue;const x=a+.75+j*.967,y=2.99+i*.42,z=zf+.55+i*1.02;S.push([x,y+.24,z,0,0,0,.62,.2,.56],[x,y+.62,z+.3,-.16,0,0,.62,.72,.13]);for(const s of[-.36,.36])S.push([x+s,y+.32,z+.02,0,0,0,.1,.4,.6]);W.push([x,y+.06,z,0,0,0,.5,.12,.44]);L.push([x,y+.86,z+.255,-.16,0,0,.34,.2,.02])}
 inst(uBox,lt,S,sc,1);inst(uBox,wd,W,sc);inst(uBox,wh2,L,sc);
 // стеклянный барьер спереди и по бокам, поручень
 for(const y of[4.0])box(w,.06,.07,steel,cx,y,zf-.02);{const g=add(new T.PlaneGeometry(w,.98),gl,cx,3.48,zf-.02);for(let i=0;i<=8;i++)box(.04,1,.04,steel,a+i*w/8,3.5,zf-.02)}
 for(const x of[a,b]){const g=add(new T.PlaneGeometry(2.1,1.2),gl,x,3.9,zf+1.05);g.rotation.y=Math.PI/2;box(.06,.06,2.1,steel,x,4.5,zf+1.05)}
 // остеклённая ложа в оранжевых рамах за креслами, козырёк
 const zb=zf+2.35,h=2.7,y0=3.4;add(new T.PlaneGeometry(w,h),gl,cx,y0+h/2,zb);for(let i=0;i<=8;i++)box(.12,h,.12,or,a+i*w/8,y0+h/2,zb);for(const y of[y0+.06,y0+2.05,y0+h])box(w+.12,.12,.13,or,cx,y,zb);
 for(const x of[a,b]){box(.12,h,.12,or,x,y0+h/2,HZ1-.4);const g=add(new T.PlaneGeometry(HZ1-.4-zb,h),gl,x,y0+h/2,(zb+HZ1-.4)/2);g.rotation.y=Math.PI/2;box(.12,.12,HZ1-.4-zb,or,x,y0+h,(zb+HZ1-.4)/2)}
 box(w+.9,.14,HZ1-zb+1.5,wh2,cx,y0+h+.13,(zb-1.5+HZ1)/2).castShadow=true;
 const t=tex(2048,128,(g,W,H)=>{crystal(g,W,H);fit(g,'VIP',W*.5,H*.53,W*.2,104,'#fff');drawBrand(g,0,W*.06,8,W*.26,H-16,'#ffffff');drawBrand(g,1,W*.68,8,W*.26,H-16,'#ffffff')},true),f=add(new T.PlaneGeometry(w+.9,.62),new Std({map:t,emissive:'#ffffff',emissiveMap:t,emissiveIntensity:.18}),cx,y0+h+.3,zb-1.52);f.rotation.y=Math.PI;
 box(w+.9,.66,.06,wh2,cx,y0+h+.3,zb-1.47);
 // люди в ложе и на галерее
 [[a+2.2,28.7,.3],[a+3,28.9,2.9],[a+8.4,28.6,1.5],[b-2.6,28.8,1.2],[b-3.4,28.7,1.9],[14.5,28.5,1.5],[15.4,28.6,1.7],[-19,28.5,1.4],[33,28.5,1.6],[34,28.6,1.4],[47,28.5,1.7]].forEach(([x,z,r],i)=>{const j=man(['#1b2530','#26323c','#e6e9ec','#1d2f55'][i%4],'#15191c');pose(j,i%3?'stand':'talk');place(j,x,3.42,z,r)});
 // номера секторов на средней линии перил
 for(let i=0;i<7;i++){const n=tex(96,128,(g,W,H)=>{g.fillStyle='#fff';g.fillRect(0,0,W,H);fit(g,String(i+1),W/2,H*.42,W*.7,86,NV);fit(g,'СЕКТОР',W/2,H*.85,W*.86,22,NV)}),x=cX-sx+8.4+i*16.35,m=add(new T.PlaneGeometry(.5,.66),new Std({map:n,side:T.DoubleSide}),x,3.0+.5,z0+3*.78-.05);m.rotation.y=Math.PI}}
/* ---------- оборудование ---------- */
const table=(x,z,ry,n=2)=>{const q=new T.Group();q.position.set(x,.02,z);q.rotation.y=ry;sc.add(q);q.userData.desk=n;box(.7,.04,n*.8,mat('#d8ab6e',{roughness:.5}),0,.74,0,q);box(.03,.55,n*.8-.08,mat('#c99a5e',{roughness:.55}),.3,.45,0,q);for(const a of[-.3,.3])for(const b of[-1,1])box(.04,.72,.04,steel,a,.36,b*(n*.4-.06),q);for(let i=0;i<n;i++){const j=man('#d2f23a','#1b2028',true);q.add(j);pose(j,'sit');j.position.set(-.55,0,(i-(n-1)/2)*.8);{const z=(i-(n-1)/2)*.8;box(.42,.035,.42,cm('#2b5fae'),-.6,.45,z,q);box(.03,.36,.42,cm('#2b5fae'),-.8,.72,z,q);for(const a of[-.78,-.42])for(const b of[-.18,.18])box(.025,.45,.025,steel,a,.22,z+b,q)}}};
const mini=(x,z,ry,txt)=>{const t=tex(256,128,(g,w,h)=>{g.fillStyle='#0f1a22';g.fillRect(0,0,w,h);fit(g,txt,w/2,h/2,w*.9,86,CY)});const q=new T.Group();q.position.set(x,.02,z);q.rotation.y=ry;sc.add(q);box(1.5,.8,.12,cm('#15191c'),0,1,0,q);box(.08,.65,.5,cm('#15191c'),0,.32,0,q);for(const s of[0,Math.PI]){const o=add(new T.PlaneGeometry(1.4,.7),new T.MeshBasicMaterial({map:t}),0,1,s?-.07:.07,q);o.rotation.y=s}};
// 60 м: колодки, тумбы дорожек
for(let i=0;i<8;i++){const z=-4.88+(i+.5)*1.22;box(.95,.06,.07,cm('#8b959c'),SX-.86,.05,z);for(const [dx,dz] of[[-.62,-.13],[-1.02,.13]]){const p=box(.05,.17,.13,cm('#c22e35'),SX+dx-.1,.12,z+dz);p.rotation.z=.7}const t=tex(128,128,(g,w,h)=>{g.fillStyle='#fff';g.fillRect(0,0,w,h);fit(g,String(i+1),w/2,h/2,w,112,NV)}),q=new T.CylinderGeometry(.2,.31,.5,4,1);q.rotateY(Math.PI/4);add(q,white,SX-1.95,.27,z+.36).castShadow=true;const f=add(new T.PlaneGeometry(.3,.38),new Std({map:t}),SX-1.95+.2,.27,z+.36);f.rotation.set(0,Math.PI/2,0);f.rotateX(-.16)}
{const j=man('#c8f03a','#1b2530',true);pose(j,'gun');place(j,SX-.9,.62,-6.5,-.1);box(.9,.6,.9,cm('#e8ecee'),SX-.9,.3,-6.5);
 const o=man('#15191c','#15191c',true);pose(o,'film');place(o,-34,.03,-6.5,Math.PI*.86);box(.55,.24,.2,cm('#0c0f11'),-34.52,1.56,-6.32);
}
// фотофиниш и вышка судей
{const m=cm('#aab4ba');for(const [x,z] of[[FX+.03,-5.5],[FX+.03,5.5]]){add(new T.CylinderGeometry(.05,.05,1.6,6),m,x,.8,z);box(.2,.2,.3,cm('#15191c'),x,1.65,z)}
 for(let i=0;i<5;i++)for(const s of[0,1])box(.42,.06,.42,cm('#2b5fae'),26.2+s*.7,.5+i*.42,-6.4-i*.5);for(const x of[25.9,27.2])for(const z of[-6.2,-8.6])add(new T.CylinderGeometry(.03,.03,z<-7?2.6:.6,5),m,x,z<-7?1.3:.3,z);for(let i=0;i<4;i++){const j=man('#d2f23a','#1b2028',true);pose(j,'sit');place(j,26.2+(i%2)*.7,.02+i*.42,-6.5-i*.5,-Math.PI/2)}}
// длина
const sandB=noiseT(512,256,(g,w,h)=>{g.fillStyle='#808080';g.fillRect(0,0,w,h);for(let i=0;i<14000;i++){const v=90+Math.random()*120|0;g.fillStyle=`rgba(${v},${v},${v},.5)`;g.fillRect(Math.random()*w,Math.random()*h,2,2)}for(let i=0;i<70;i++){const x=Math.random()*w,y=Math.random()*h,q=g.createRadialGradient(x,y,1,x,y,14);q.addColorStop(0,'#3a3a3a');q.addColorStop(.7,'#9a9a9a');q.addColorStop(1,'rgba(128,128,128,0)');g.fillStyle=q;g.fillRect(x-14,y-14,28,28)}}),sandM=grain(mat('#d3ae6b',{roughness:1,bumpMap:sandB,bumpScale:.08}),{sc:210,amt:.34,bump:1.1,wear:.16});
{const s=box(PIT.x1-PIT.x0,.06,PIT.z1-PIT.z0,sandM,(PIT.x0+PIT.x1)/2,.03,(PIT.z0+PIT.z1)/2);s.castShadow=false;const e=cm('#2b3f63');for(const z of[PIT.z0-.17,PIT.z1+.17])box(PIT.x1-PIT.x0+.35,.08,.35,e,(PIT.x0+PIT.x1)/2-.17,.04,z);box(.35,.08,PIT.z1-PIT.z0+.7,e,PIT.x0-.17,.04,(PIT.z0+PIT.z1)/2);table(-10,15.4,Math.PI/2,2)}
// шест
// мягкий мат в чехле: скруглённые края, провисание, складки
const wrinkle=noiseT(1024,1024,(g,w,h)=>{g.fillStyle='#808080';g.fillRect(0,0,w,h);for(let i=0;i<150;i++){const x=Math.random()*w,y=Math.random()*h,a=Math.random()*6.3,l=60+Math.random()*260,b=Math.random()<.5;g.save();g.translate(x,y);g.rotate(a);const q=g.createLinearGradient(0,-12,0,12);q.addColorStop(0,'rgba(128,128,128,0)');q.addColorStop(.42,b?'rgba(225,225,225,.55)':'rgba(40,40,40,.55)');q.addColorStop(.6,b?'rgba(60,60,60,.4)':'rgba(210,210,210,.4)');q.addColorStop(1,'rgba(128,128,128,0)');g.fillStyle=q;g.beginPath();g.ellipse(0,0,l,13,0,0,7);g.fill();g.restore()}});
const MATTS=[];
const DN=21;function softMat(w,h,d,side,topM,o={}){const g=new T.BoxGeometry(w,h,d,...(o.dent?[Math.round(w/.066),12,Math.round(d/.066)]:[56,12,48])),p=g.attributes.position,R=o.r||.17,v=new T.Vector3();const sd=o.seed||1,ns=(a,b)=>Math.sin(a*3.1+sd)*Math.sin(b*2.7+sd*2)*.6+Math.sin(a*7.3+b*3.1+sd)*.3+Math.sin(b*9.1-a*4.2)*.18;
 for(let i=0;i<p.count;i++){v.fromBufferAttribute(p,i);const x=v.x,y=v.y+h/2,z=v.z,ex=w/2-Math.abs(x),ez=d/2-Math.abs(z),e=Math.min(ex,ez);
  // скругление верхней кромки и углов
  const cx=Math.min(1,ex/R),cz=Math.min(1,ez/R),ty=Math.max(0,(y-(h-R))/R);let nx=x,ny=v.y,nz=z;if(cx<1&&cz<1){const a=1-cx,b=1-cz,l=Math.max(a,b)/Math.hypot(a,b);nx=Math.sign(x)*(w/2-R+a*R*l);nz=Math.sign(z)*(d/2-R+b*R*l)}
  if(ty>0&&e<R){const a=1-e/R,l=Math.max(a,ty)/Math.hypot(a,ty);ny=h/2-R+ty*R*l;const k=1-(1-l)*a;nx=Math.sign(nx)*(Math.abs(nx)-(ex<R?R*a*(1-l)*(ex<=ez?1:.3):0));nz=Math.sign(nz)*(Math.abs(nz)-(ez<R?R*a*(1-l)*(ez<=ex?1:.3):0))}
  if(y>h*.98)ny+=-.045*Math.sin(Math.PI*Math.min(1,ex/(w*.5)))*Math.sin(Math.PI*Math.min(1,ez/(d*.5)))+ns(x,z)*(o.fold||.022)+.02*Math.cos(x*Math.PI*2/1.6);
  else if(e<.002&&y<h-R*.4){const t=ex<ez?z:x,q=(1-y/h);const f=(Math.sin(t*5.2+sd)*.5+Math.sin(t*11.7+sd*3)*.3+Math.sin(t*2.1)*.4)*(o.drape||.045)*(.25+q)+.05*q*q;if(ex<ez)nx+=Math.sign(x)*f;else nz+=Math.sign(z)*f}
  p.setXYZ(i,nx,ny,nz)}
 g.computeVertexNormals();const m=new T.Mesh(g,[side,side,topM,topM,side,side]);
 if(o.dent){const U={value:Array.from({length:DN},()=>new T.Vector4(0,9,0,.1))};m.userData.D=U.value;const fnc=`uniform vec4 uD[${DN}];float dentF(vec3 p){float s=0.;for(int i=0;i<${DN};i++){float a=p.y-uD[i].y;if(a<=0.)continue;float e=max(0.,length(p.xz-uD[i].xz)-uD[i].w*.8);e*=e;s+=pow(a*4.*(.72*exp(-e/.02)+.28*exp(-e/.15)),14.);}return s>0.?pow(s,1./14.)*.25:0.;}\n`,mv='#include <begin_vertex>\ntransformed.y-=dentF(position);';
  const hook=(M,n)=>{const old=M.onBeforeCompile;M.onBeforeCompile=q=>{old&&old.call(M,q);q.uniforms.uD=U;q.vertexShader=fnc+q.vertexShader.replace('#include <begin_vertex>',mv);if(n)q.vertexShader=q.vertexShader.replace('#include <beginnormal_vertex>','#include <beginnormal_vertex>\n{float d0=dentF(position);if(d0>0.0005||dentF(position+vec3(.05,0.,.05))>0.0005){vec2 gd=vec2(dentF(position+vec3(.04,0.,0.))-dentF(position-vec3(.04,0.,0.)),dentF(position+vec3(0.,0.,.04))-dentF(position-vec3(0.,0.,.04)))/.08;objectNormal=normalize(objectNormal+max(0.,objectNormal.y)*vec3(gd.x,0.,gd.y));}}')}};
  hook(side,1);hook(topM,1);const dm=new T.MeshDepthMaterial({depthPacking:T.RGBADepthPacking});hook(dm);m.customDepthMaterial=dm}
m.castShadow=m.receiveShadow=true;return m}
const VIN={roughness:.5,bumpMap:wrinkle,bumpScale:.022};
const pvm=tex(2048,256,(g,w,h)=>{g.fillStyle='#4a1a26';g.fillRect(0,0,w,h);g.strokeStyle='#d8c6b4';g.lineWidth=3;g.setLineDash([16,9]);for(const y of[26,h-22]){g.beginPath();g.moveTo(0,y);g.lineTo(w,y);g.stroke()}g.setLineDash([]);logo(g,w*.5,h*.5,w*.42,h*.72,'#dccab6')});
const pvt=tex(1024,1024,(g,w,h)=>{g.fillStyle='#56202d';g.fillRect(0,0,w,h);g.strokeStyle='#c9b3a2';g.lineWidth=2.5;g.setLineDash([12,8]);for(let i=1;i<8;i++){g.beginPath();g.moveTo(0,i*h/8);for(let x=0;x<=w;x+=32)g.lineTo(x,i*h/8+Math.sin(x*.012+i)*7);g.stroke()}for(const x of[w*.06,w*.94]){g.beginPath();g.moveTo(x,0);g.lineTo(x,h);g.stroke()}g.setLineDash([]);logo(g,w*.5,h*.5,w*.72,h*.4,'rgba(216,196,176,.88)')});
const pvG=new T.Group();pvG.position.set(PVX,0,PVZ);sc.add(pvG);const gold=mat('#e0b04a',{metalness:.55,roughness:.34}),blk=cm('#15191c');
{const sd=new Std({map:pvm,...VIN}),tp=new Std({map:pvt,...VIN,bumpScale:.018});const m=softMat(6.3,.82,5.4,sd,tp,{fold:.03,drape:.06,dent:1});m.position.set(4.35,.42,0);pvG.add(m);MATTS.push(m);ao(4.3,0,7,5.9,pvG);
 // передние подушки: пологий скос, красный верх, синие бока; между ними красный вкладыш у ящика
 const red=new Std({color:'#cf2230',...VIN,bumpScale:.012}),blue=new Std({color:'#24469c',...VIN,bumpScale:.012});const sh=new T.Shape();sh.moveTo(-1.45,.05);sh.quadraticCurveTo(-1.42,.17,-1.25,.24);sh.quadraticCurveTo(-.5,.6,.1,.71);sh.quadraticCurveTo(.7,.79,1.25,.74);sh.lineTo(1.25,.05);sh.lineTo(-1.45,.05);
 for(const q of[-1,1]){const g=new T.ExtrudeGeometry(sh,{depth:1.75,bevelEnabled:true,bevelSize:.055,bevelThickness:.09,bevelSegments:4,curveSegments:14}),b=new T.Mesh(g,[blue,red]);b.position.set(0,0,q>0?.62:-2.37);b.castShadow=b.receiveShadow=true;pvG.add(b);
  const t=tex(512,128,(g,w,h)=>{g.clearRect(0,0,w,h);logo(g,w/2,h/2,w*.94,h*.94,'#ffd23e')}),l=add(new T.PlaneGeometry(1.35,.36),new Std({map:t,transparent:true,roughness:.4,polygonOffset:true,polygonOffsetFactor:-2}),-.62,.605,q*1.5,pvG);l.rotation.set(-Math.PI/2,0,0);l.geometry.rotateZ(q>0?0:Math.PI);l.rotation.order='ZXY';l.rotation.z=.50;
  // стойки
  const px=.5,pz=q*2.72;const p=box(.11,6.3,.15,gold,px,3.15,pz,pvG);box(.03,6.3,.03,blk,px-.06,3.15,pz,pvG);box(.95,.12,.42,blk,px,.08,pz,pvG);box(.9,.55,.3,new Std({color:'#24469c',roughness:.4}),px,.42,pz,pvG);box(.16,.2,.1,cm('#c22e35'),px,5.5,pz-q*.12,pvG);const rod=add(new T.CylinderGeometry(.016,.016,.5,6),steel,px,5.49,pz-q*.36,pvG);rod.rotation.x=Math.PI/2;ao(px,pz,.7,.3,pvG)}
 const mid=softMat(1.35,.5,1.2,red,red,{r:.12,fold:.01,drape:.01});mid.position.set(.72,.25,0);pvG.add(mid);
 box(.95,.012,.62,steel,-.45,.03,0,pvG,0);box(.8,.012,.44,cm('#1c2226'),-.42,.036,0,pvG,0);
 table(14.5,15.4,Math.PI/2,2)}
const pvBar=add(new T.CylinderGeometry(.016,.016,4.5,8),cm('#e8edf0'),0.5,5.5,0,pvG);pvBar.rotation.x=Math.PI/2;pvBar.castShadow=true;
// высота
const hjm=tex(1024,192,(g,w,h)=>drawBrand(g,2,0,0,w,h),true);
{const m=softMat(4,.78,6,new Std({map:hjm,...VIN,bumpScale:.014}),new Std({color:'#3c5686',...VIN}),{seed:3,fold:.016,drape:.02,dent:1});m.position.set(HJ.x-2.25,.4,HJ.z);sc.add(m);MATTS.push(m);ao(HJ.x-2.25,HJ.z,4.3,6.3);for(const q of[-1,1]){const x=HJ.x+.15,z=HJ.z+q*2.05;add(new T.CylinderGeometry(.035,.035,2.6,10),mat('#f2f5f7',{roughness:.4}),x,1.3,z).castShadow=true;box(.5,.05,.34,blk,x+.08,.045,z);box(.07,.12,.09,cm('#c22e35'),x,2.13,z);ao(x,z,.2,.1)}table(HJ.x+5.5,HJ.z-4.4,-Math.PI/2,2)}
const hjBar=add(new T.CylinderGeometry(.015,.015,4,8),cm(OR),HJ.x+.15,2.15,HJ.z);hjBar.rotation.x=Math.PI/2;hjBar.castShadow=true;
table(SP.x+3.8,SP.z-3,Math.PI,2);
// подиум и пресс-воллы
const wall=tex(1024,400,(g,w,h)=>{g.fillStyle='#fff';g.fillRect(0,0,w,h);const o=['c',0,1,2,'c',3,0];let k=0;for(let y=0;y<4;y++)for(let x=0;x<4;x++){const X=x*w/4+14,Y=y*h/4+12,q=(x+y)%2?((k++)%4):'c';if(q==='c'){fit(g,'МОГИЛЁВ 2027',X+w/8-14,Y+h/8-12,w/4-60,46,INK)}else drawBrand(g,q,X+16,Y+8,w/4-60,h/4-40)}},true);
const wm=new Std({map:wall});
const PD={x:0,z:-14.7,y:1.05};const pod=new T.Group();pod.position.set(PD.x,PD.y,PD.z);sc.add(pod);
{const sk=tex(1536,128,(g,w,h)=>{crystal(g,w,h,true);fit(g,'ОТКРЫТЫЙ ЧЕМПИОНАТ',w*.22,h/2,w*.34,70,NV);if(brands[0].img)drawBrand(g,0,w*.64,h*.06,w*.3,h*.88,'#ffffff');else fit(g,brands[0].n||'ВАШ ЛОГО',w*.79,h/2,w*.32,88,brands[0].c)},true),q=cm('#e4e8ea'),fr=new Std({map:sk});
 box(13,PD.y,4.4,[q,q,cm('#878d90'),q,fr,q],0,-PD.y/2,.15,pod);
 const rp=new T.Shape();rp.moveTo(0,0);rp.lineTo(2.3,0);rp.lineTo(0,PD.y);const rg=new T.ExtrudeGeometry(rp,{depth:2.4,bevelEnabled:false});rg.rotateY(-Math.PI/2);const ra=add(rg,cm('#2f5f86'),1.2,-PD.y,2.35,pod);ra.castShadow=true;
 const lw=9.2,lh=lw*.5625;box(lw+.2,lh+.2,.22,cm('#15191c'),0,lh/2+.25,-1.75,pod);add(new T.PlaneGeometry(lw,lh),scrM,0,lh/2+.25,-1.62,pod);
 const al=cm('#b9c1c6'),P=[];for(const x of[-5.3,5.3])for(const a of[-.17,.17])for(const b of[-.17,.17])P.push([x+a,b-1.8]);for(const [x,z] of P)add(new T.CylinderGeometry(.03,.03,7.6,5),al,x,2.75,z,pod);
 for(const x of[-5.3,5.3])for(let i=0;i<16;i++){const m=add(new T.CylinderGeometry(.018,.018,.58,4),al,x,-.8+i*.47,-1.63,pod);m.rotation.z=i%2?.75:-.75}
 for(const y of[6.2,6.55])for(const b of[-.17,.17]){const m=add(new T.CylinderGeometry(.03,.03,11,5),al,0,y,-1.8+b,pod);m.rotation.z=Math.PI/2}for(let i=0;i<24;i++){const m=add(new T.CylinderGeometry(.018,.018,.56,4),al,-5.2+i*.45,6.38,-1.63,pod);m.rotation.z=i%2?.9:-.9}
 [[0,.72,'1'],[-2.15,.5,'2'],[2.15,.32,'3']].forEach(([x,h,n],i)=>{const t=tex(512,160,(g,w,H)=>{g.fillStyle='#fff';g.fillRect(0,0,w,H);const c=['#1d3a8a','#5fb4f0','#0f8a8a','#e0862f'];for(let k=0;k<5;k++)for(const o of[0,w-150]){g.fillStyle=c[(k+i)%4];g.beginPath();g.moveTo(o+k*30,H);g.lineTo(o+k*30+34,H-60);g.lineTo(o+k*30+62,H-60);g.lineTo(o+k*30+26,H);g.fill()}fit(g,n,w/2,H*.42,w,100,NV)});const s=new Std({map:t}),q=cm('#f4f7f8');box(2.1,h,1.1,[q,q,q,q,s,q],x,h/2,.5,pod)})}
// виндеры у окон
const wdT=[0,1].map(i=>tex(128,512,(g,w,h)=>{const b=brands[i];g.fillStyle=b.c;g.fillRect(0,0,w,h);g.save();g.translate(w/2,h*.48);g.rotate(-Math.PI/2);if(b.img)drawBrand(g,i,-h*.4,-w*.4,h*.8,w*.8,'#ffffff');else fit(g,b.n||'ВАШ ЛОГО',0,0,h*.78,78,inkOn(b.c));g.restore()},true));let nW=0;
{const s=new T.Shape();s.moveTo(0,0);s.lineTo(.85,.25);s.lineTo(.95,2.5);s.quadraticCurveTo(.75,3.4,0,3.5);const g=new T.ShapeGeometry(s,10),u=g.attributes.uv,p=g.attributes.position;for(let i=0;i<u.count;i++)u.setXY(i,p.getX(i)/.95,p.getY(i)/3.5);const m=wdT.map(t=>new Std({map:t,side:T.DoubleSide}));for(let i=0;i<8;i++){const x=-7+i*3.3;add(g,m[i%2],x,.55,-22.3);add(new T.CylinderGeometry(.02,.03,4.1,5),steel,x,2.05,-22.3);nW++}}
const medal=[0,1,2].map(i=>{const h=athlete(i===1?'m':'m',i,{type:2,top:['#d6303a','#f4f7f8','#1d4a80'][i],bot:'#1b2530',bib:'',shoe:'#fff',parent:pod});h.root.position.set([0,-2.15,2.15][i],[.72,.5,.32][i],.5);h.root.rotation.y=-Math.PI/2;const d=add(new T.CylinderGeometry(.045,.045,.012,18),mat(['#f0b93a','#cfd6db','#c07a3a'][i],{metalness:.8,roughness:.28}),.155,.09,0,h.b[2]);d.rotation.z=Math.PI/2;for(const q of[-1,1]){const r=add(new T.BoxGeometry(.008,.3,.022),cm('#c8202f'),.135,.24,q*.045,h.b[2]);r.rotation.x=q*.3;r.rotation.z=.12}return h.root.userData.h=h,h.root});
{const q=new T.Group();q.position.set(51,0,12);q.rotation.y=-Math.PI/2+.35;sc.add(q);box(5.1,2.6,.08,cm('#dfe4e6'),0,1.3,-.06,q);add(new T.PlaneGeometry(5,2.5),wm,0,1.3,0,q);const a=man('#ff6b2c',INK,true);q.add(a);a.position.set(0,0,1);a.rotation.y=-Math.PI/2;pose(a,'stand');const b=man('#2f6fb5',INK,true);q.add(b);b.position.set(.9,0,1.9);b.rotation.y=2.4;pose(b,'talk');const c=man('#26323c',INK,true);q.add(c);c.position.set(-.6,0,4);c.rotation.y=Math.PI/2;pose(c,'film');box(.25,.3,.5,cm('#15191c'),-.6,1.6,3.6,q)}
// судьи по полю
[[SX-.4,5.9,-.2],[32.6,-6.1,2.6],[.4,11.5,1.2],[12,-6.4,.4],[17.6,15.2,-.6],[-27,5.6,.3],[-13.6,11.5,2],[37,7.4,2.8]].forEach(([x,z,r])=>{const j=man('#d2f23a','#1b2028',true);pose(j,'stand');place(j,x,.02,z,r)});

/* ---------- участники в секторах ---------- */
const V=new T.Vector3(),W2=new T.Vector3(),UP=new T.Vector3(0,1,0),ball=add(new T.SphereGeometry(.062,18,12),mat('#8d979e',{metalness:.7,roughness:.35}));ball.castShadow=true;
// шест: гнётся по дуге, длина постоянна
const poleM=mat('#f1e6c4',{roughness:.35}),poles=[0,1].map(()=>{const m=new T.Mesh(new T.BufferGeometry(),poleM);m.castShadow=true;m.frustumCulled=false;pvG.add(m);return m});
function bendPole(m,A,B,L,ext=.18){const c=A.distanceTo(B),sag=Math.sqrt(Math.max(0,(L*L-c*c)*3/8)),dx=B.x-A.x,dy=B.y-A.y,dz=B.z-A.z,l=Math.hypot(dx,dy)||1,nx=dy/l,ny=-dx/l,P=[];for(let i=0;i<=12;i++){const u=i/12*(1+ext/L),k=sag*4*u*(1-u);P.push(new T.Vector3(A.x+dx*u+nx*k,A.y+dy*u+ny*k,A.z+dz*u))}m.geometry.dispose();m.geometry=new T.TubeGeometry(new T.CatmullRomCurve3(P),18,.019,7);m.visible=true}
// путь возвращения к началу разбега: точки [x,y,z]
function trail(pts){const L=[0];for(let i=1;i<pts.length;i++)L.push(L[i-1]+Math.hypot(pts[i][0]-pts[i-1][0],pts[i][2]-pts[i-1][2]));const len=L[L.length-1];return{len,at(s){s=Math.min(len,Math.max(0,s));let i=0;while(i<L.length-2&&s>L[i+1])i++;const u=(s-L[i])/((L[i+1]-L[i])||1),a=pts[i],b=pts[i+1];return[a[0]+(b[0]-a[0])*u,a[1]+(b[1]-a[1])*u,a[2]+(b[2]-a[2])*u,Math.atan2(-(b[2]-a[2]),b[0]-a[0])]}}}
const yawTo=(a,b,k)=>{let d=(b-a)%(2*Math.PI);if(d>Math.PI)d-=2*Math.PI;if(d<-Math.PI)d+=2*Math.PI;return a+d*k};
// сектор: два спортсмена по очереди. Попытка, затем возвращение пешком или трусцой и подготовка
function sector({hs,mv,P,wait=1.6,world,back,yaw,extra,mat}){const st=hs.map((h,i)=>({h,M:mv[i%mv.length],t:i*P,ph:0,s:0,mode:'',yaw}));
 return dt=>{for(const o of st){const{h,M}=o;o.t+=dt;if(o.t>=2*P){o.t-=2*P;o.rel=null}const t=o.t-wait;let mode=t<M.dur?'go':'back';if(mode!==o.mode){if(o.mode)h.tr=.45;o.mode=mode;if(mode==='back'){const e=M.fn(M.dur-.001,h),w=world(e,M);if(o.sh){w[0]+=o.sh[0];w[2]+=o.sh[1];o.sh=o.fl=null}o.tr=trail(back(w,M));o.T=2*P-M.dur-wait;o.hold=M.hold||0;o.y0=o.yaw}}
  if(mode==='go'){const f=M.fn(t,h);h.root.rotation.y=o.yaw=yaw;const w=world(f,M);h.root.position.set(w[0],w[1],w[2]);if(t<0)apply(h,f,dt,7);else apply(h,f,dt);
   if(f.hand){h.body.position.set(0,0,0);h.root.updateMatrixWorld(true);const q=h.b[12].getWorldPosition(V);h.root.parent.worldToLocal(q);const g=f.hand;let px=g[0]-q.x,py=g[1]-q.y;h.body.position.set(px,py,0);if(f.blendG){const kk=f.blendG,y=h.body.position.y;h.body.position.y=y}}
   else{h.body.position.x=0;if(f.g)h.ground(w[1]+(f.hop||0))}if(f.ik){o.w=t<0?HM.sm((t+wait)/.7):t>M.dur-.5?1-.0*t:1;o.bp=M.solve(h,f,o.w)}if(mat){if(f.plant){let x=0,z=0;h.root.updateMatrixWorld(true);for(const i of[15,19]){h.b[i].getWorldPosition(sP);x+=sP.x/2;z+=sP.z/2}if(!o.fl)o.fl=[x,z];o.sh=[o.fl[0]-x,o.fl[1]-z];h.root.position.x+=o.sh[0];h.root.position.z+=o.sh[1]}if(!f.hand&&t>0)onMat(h,dt,f.y!=null&&(f.mat||f.v===3))}
   extra&&extra(o,f,t,dt)}
  else{const q=t-M.dur,mv=o.T-.9,v=o.tr.len/mv,s=Math.min(o.tr.len,q*v),a=o.tr.at(s),run=v>2.05,k=q<mv?1:0;o.ph+=dt*(run?HM.stepF(v):1.9)/2;let y=a[3];if(!k)y=yaw;o.yaw=yawTo(o.yaw,y,1-Math.exp(-dt*7));h.root.rotation.y=o.yaw;h.root.position.set(a[0],a[1],a[2]);h.body.position.x=0;apply(h,{pose:k?HM.gait(h.sex,v,o.ph,run?{}:{walk:1}):MV.breathe(tt),v:run?v:.6},dt,k?0:8);if(!k)h.ground(a[1]);if(mat)onMat(h,dt);extra&&extra(o,{},t,dt)}}}}
// высота поверхности мата в точке (мир); null вне мата
let matG=null;const matTop=(x,z)=>{if(!matG)matG=MATTS.map(m=>{m.updateWorldMatrix(true,false);const p=m.geometry.attributes.position,n=m.geometry.attributes.normal,v=new T.Vector3(),S=.1,b=new T.Box3().setFromObject(m),w=Math.ceil((b.max.x-b.min.x)/S)+1,d=Math.ceil((b.max.z-b.min.z)/S)+1,g=new Float32Array(w*d).fill(-1),sw=new Float32Array(w*d),sy=new Float32Array(w*d);for(let i=0;i<p.count;i++){if(n.getY(i)<.45)continue;v.fromBufferAttribute(p,i).applyMatrix4(m.matrixWorld);const a0=Math.round((v.x-b.min.x)/S),c0=Math.round((v.z-b.min.z)/S);for(let a=Math.max(0,a0-1);a<=Math.min(w-1,a0+1);a++)for(let c=Math.max(0,c0-1);c<=Math.min(d-1,c0+1);c++){const r=(v.x-b.min.x-a*S)**2+(v.z-b.min.z-c*S)**2,k=1/(r+.0008);sw[c*w+a]+=k;sy[c*w+a]+=k*v.y}}for(let i=0;i<g.length;i++)if(sw[i])g[i]=sy[i]/sw[i];return{b,w,d,g,S,m}});
 for(const m of matG){if(x<m.b.min.x+.04||x>m.b.max.x-.04||z<m.b.min.z+.04||z>m.b.max.z-.04)continue;const u=(x-m.b.min.x)/m.S,t=(z-m.b.min.z)/m.S,a=Math.min(m.w-2,u|0),c=Math.min(m.d-2,t|0),f=u-a,e=t-c,G=(i,j)=>{const y=m.g[j*m.w+i];return y<0?.6:y};return(G(a,c)*(1-f)+G(a+1,c)*f)*(1-e)+(G(a,c+1)*(1-f)+G(a+1,c+1)*f)*e}return null};
// точки опоры: кость, радиус тела, площадь; мат работает как нелинейная пружина с затуханием
const SUP=[[0,.11,1],[1,.105,.7],[2,.115,1.1],[4,.09,.35],[7,.045,.1],[8,.04,.08],[11,.045,.1],[12,.04,.08],[14,.055,.3],[15,.075,1.6],[16,.036,1.1],[18,.055,.3],[19,.075,1.6],[20,.036,1.1]],sP=new T.Vector3(),sP2=new T.Vector3();
const DP=[[0,0,0,.085],[1,1,0,.08],[2,2,0,.09],[2,3,.6,.075],[4,4,0,.07],[0,14,.35,.07],[0,18,.35,.07],[0,14,.7,.055],[0,18,.7,.055],[14,14,0,.045],[18,18,0,.045],[14,15,.5,.04],[18,19,.5,.04],[15,15,0,.055],[19,19,0,.055],[16,16,0,.025],[20,20,0,.025],[7,7,0,.035],[11,11,0,.035],[8,8,0,.03],[12,12,0,.03]];
function onMat(h,dt,fly){const S=h.ms||(h.ms={on:0,vy:0,py:null,mu:0}),by=h.body.position.y,ry=h.root.position.y;h.root.updateMatrixWorld(true);
 let over=0;const N=[];if(S.on||fly)for(const [i,r,w] of SUP){h.b[i].getWorldPosition(sP);const t=matTop(sP.x,sP.z);if(t!==null)over++;N.push([(t===null?FY:t)+r-sP.y,w,t===null])}
 const F=d=>{let f=0,q=0;for(const [n,w,hard] of N){const e=n-d;if(e>0){if(hard){f+=w*e*60;q=1}else f+=w*e*e/.1*(1+e*e*22)}}return[f/.28,q]};
 if(!S.on){const y=by+ry;if(fly){S.vy=S.py==null?0:(y-S.py)/dt;S.py=y;if(over&&S.vy<0&&F(0)[0]>.03){S.on=1;S.y=y}}else S.py=null;
  if(!S.on){if(S.mu){S.mu*=Math.exp(-dt*9);if(Math.abs(S.mu)<.002)S.mu=0;h.body.position.y+=S.mu}return}}
 else if(!over){S.on=0;S.py=null;S.mu=S.y-by-ry;h.body.position.y+=S.mu;return}
 const y0=by+ry,n=Math.ceil(dt/.004),q=dt/n;for(let k=0;k<n;k++){const [f,hd]=F(S.y-y0);const fe=S.vy>0&&f>1&&!hd?1+(f-1)*.12:Math.min(f,9);S.vy+=q*9.81*(fe-1);S.vy*=Math.exp(-q*(hd?55:Math.min(1,f*3)*(S.vy<0?9:12)));S.y+=S.vy*q}
 h.body.position.y=S.y-ry;h.root.updateMatrixWorld(true);
 h.b[0].getWorldPosition(sP);let g=null,bd=1e9;for(const m of matG){const d=(sP.x-(m.b.min.x+m.b.max.x)/2)**2+(sP.z-(m.b.min.z+m.b.max.z)/2)**2;if(d<bd){bd=d;g=m}}
 const c=g.m.matrixWorld.elements,D=g.m.userData.D;DP.forEach(([a,b,u,r],i)=>{h.b[a].getWorldPosition(sP);if(u)sP.lerp(h.b[b].getWorldPosition(sP2),u);const v=D[i],t=sP.y-r-c[13];v.x=sP.x-c[12];v.z=sP.z-c[14];v.w=r;v.y=Math.min(t,v.y+dt*2.2)})}
const matRelax=dt=>{for(const m of MATTS)for(const v of m.userData.D)if(v.y<1)v.y+=dt*1.1};
const A1=new T.Vector3(),A2=new T.Vector3(),hand=(h,n,p)=>{h.root.updateMatrixWorld(true);const q=h.b[n].getWorldPosition(new T.Vector3());return p?p.worldToLocal(q):q};
const FY=.03;
// длина и тройной: по очереди
const LB=PIT.x1+2.1,TB=PIT.x1+13.1,lj=MV.longJump('m',7.4,31),tj=MV.tripleJump('f',25);lj.bx=LB;tj.bx=TB;lj.bz=L2;tj.bz=LJ;
const secLJ=sector({hs:[athlete('m',1),athlete('f',0)],mv:[lj,tj],P:13,yaw:Math.PI,world:(f,M)=>[M.bx-f.x,FY+(f.sand?.02:0),M.bz],back:(w,M)=>[[w[0],FY,M.bz],[w[0]-.4,FY,M.bz+1],[w[0]+.6,FY,14.95],[PIT.x1+2,FY,14.3],[M.bx+M.run-2.2,FY,14.25],[M.bx+M.run,FY,M.bz]]});
// высота
const BX=HJ.x+.15,hjM=MV.highJump('m',2.15,.74),hjF=MV.highJump('f',2.0,.74),hj0=hjM.path(0),hjw=(x,z)=>[BX-x,HJ.z-z];hjF.path=hjM.path;
const secHJ=sector({mat:1,hs:[athlete('m',3),athlete('m',5)],mv:[hjM],P:12,yaw:Math.PI,world:f=>{const[x,z]=hjw(f.x,f.z);return[x,FY,z]},back:w=>{const s=hjw(...hj0);return[[w[0],.73,w[2]],[w[0],.74,HJ.z-2.7],[w[0]+.1,FY,HJ.z-3.55],[HJ.x+1.8,FY,HJ.z-3.4],[HJ.x+5,FY,HJ.z-1.5],[s[0]-1,FY,s[1]-1.6],[s[0],FY,s[1]]]}});
// шест
const pvM=MV.poleVault('m',5.5,.76,31.5),pvS=pvM.toX-pvM.run;
const secPV=sector({mat:1,hs:[athlete('m',1,{parent:pvG,bib:'113'}),athlete('m',4,{parent:pvG,bib:'161'})],mv:[pvM],P:15,wait:2.2,yaw:0,world:f=>[f.x||0,FY,f.z||0],back:w=>[[w[0],.78,0],[w[0]+.2,.8,2.62],[w[0],FY,3.2],[-.6,FY,3.35],[-3.2,FY,1.2],[pvS+3,FY,1.12],[pvS,FY,0]],
 extra(o,f,t,dt){const m=poles[o.h===LIVE[LIVE.indexOf(o.h)]&&o.h.pi||0],h=o.h,p=f.pole;if(!p){m.visible=o.fall!=null&&t<pvM.dur+3;return}if(p.fall!=null){const a=(91+Math.min(1,p.fall/1.25)**2*86)*Math.PI/180;A1.set(-.05-Math.min(1,p.fall)*.5,.06,0);A2.set(A1.x+Math.cos(a)*pvM.Lp,Math.max(.06,A1.y+Math.sin(a)*pvM.Lp),-Math.min(1,p.fall/1.25)*1.1);o.fall=1;bendPole(m,A1,A2,pvM.Lp,0);return}
  const R=hand(h,12,pvG);R.y+=.03;if(p.hold){A1.set(-.02,-.12,0);bendPole(m,A1,R,pvM.grip,.18);return}
  const g=pvM.grip;if(p.plant>0){const a=p.a*Math.PI/180,k=sm(p.plant);A1.set(R.x+Math.cos(a)*g*.985,Math.max(.05,R.y+Math.sin(a)*g),R.z*.8);A1.lerp(V.set(-.02,-.1,0),sm((p.plant-.45)/.55));A1.y=Math.max(A1.y,R.x+g<-.6?.05:-.12);const c=A1.distanceTo(R);if(c>g)A1.sub(R).multiplyScalar(g/c).add(R);bendPole(m,A1,R,g,.18);return}
  const Lh=hand(h,8,pvG);Lh.y+=.03;const dv=Lh.clone().sub(R),a=(p.a||70)*Math.PI/180;A1.set(R.x+Math.cos(a)*g,R.y+Math.sin(a)*g,R.z+dv.z*1.2);bendPole(m,A1,R,g,.18)}});
LIVE.filter(h=>h.root.parent===pvG).forEach((h,i)=>h.pi=i);
// ядро
const spA={...MV.shotPut},spW=[SP.x+2.4,SP.z+2.7];let shot=null;
const secSP=sector({hs:[athlete('m',0,{bib:'309'}),athlete('m',5,{bib:'95'})],mv:[spA],P:9.5,wait:1.2,yaw:Math.PI/2,world:f=>[SP.x,FY,SP.z-(f.x??-.74)],back:w=>[[w[0],FY,w[2]],[SP.x-1.5,FY,SP.z+.7],[SP.x-1.7,FY,SP.z+2.1],[SP.x-.4,FY,SP.z+3.6],[SP.x+1.7,FY,SP.z+3.3],[SP.x+2,FY,SP.z+2.2],[SP.x+1.2,FY,SP.z+1.5],[SP.x,FY,SP.z+.72]],
 extra(o,f,t){if(!f.pose)return;o.h.root.updateMatrixWorld(true);const q=o.h.root.localToWorld(o.bp.clone());if(t<spA.rel){ball.position.copy(q);shot=null;ball.visible=t>-1;return}if(!shot||shot.o!==o)shot={o,p:q.clone(),t0:t};const u=t-shot.t0,vh=11,vy=8.1,T1=(vy+Math.sqrt(vy*vy+2*9.81*(shot.p.y-.07)))/9.81;if(u<T1)ball.position.set(shot.p.x+(SP.x-shot.p.x)*u/T1*.6,shot.p.y+vy*u-4.905*u*u,shot.p.z-vh*u);else ball.position.set(shot.p.x+(SP.x-shot.p.x)*.6,.07,shot.p.z-vh*T1-1.1*(1-Math.exp(-(u-T1)*2)))}});
LIVE.slice(-2).forEach(h=>h.root.scale.set(1.07,1.05,1.12));
function fieldAnim(dt){if(!dt)return;matRelax(dt);secLJ(dt);secHJ(dt);secPV(dt);secSP(dt)}

/* ---------- бег по кругу ---------- */
let circ='run',cS=10,cv=6;const RB=R0+.45,CB=Math.PI*RB,CP=2*L+2*CB,tOf=s=>{const q=((s%CP)+CP)%CP;return q<L?q/L:q<L+CB?1+(q-L)/CB:q<2*L+CB?2+(q-L-CB)/L:3+(q-2*L-CB)/CB};
const pack=[0,-1.5,-2.5,-3.9,-4.9,-6.3,-7.6,-9.4,-12.6,-13.9].map((d,i)=>({h:athlete(i%2?'f':'m',i+2,{bib:String(21+i*13),short:0}),d,r:[.05,.75,.02,.85,.12,.8,.05,.7,.1,.75][i],ph:Math.random(),k:.97+Math.random()*.06,j:Math.random()*6}));
const onTrack=(h,t,r,v)=>{const p=pt(t,r),n=pt(t+.003,r),yaw=Math.atan2(-(n[2]-p[2]),n[0]-p[0]);h.root.position.set(p[0],p[1]+.005,p[2]);h.root.rotation.y=yaw;const tt4=((t%4)+4)%4,u=tt4%1,b=tt4>=1&&tt4<2||tt4>=3?sm(Math.min(u,1-u)*9+.35):sm(1-Math.min(u,1-u)*22)*.35;return new T.Quaternion().setFromAxisAngle(V.set(1,0,0),-Math.atan(v*v/9.81/r)*b*.92)};
function setCirc(m){circ=m;pack.forEach(o=>{o.h.root.visible=!!m;o.h.tr=.5});document.querySelectorAll('[data-circ]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.circ===m))}
function circle(dt){if(!circ||!dt||(race&&race.k===200))return;const w=circ==='walk',v0=w?3.35:5.9;cv+=(v0-cv)*Math.min(1,dt*2);cS+=cv*dt;for(const o of pack){o.ph+=dt*(w?3.2:HM.stepF(cv)*(o.h.sex==='f'?1.07:1))*o.k/2;const s=cS+o.d*(w?1.15:1)+Math.sin(tt*.23+o.j)*.35,r=RB+o.r+Math.sin(tt*.31+o.j)*.06,Q=onTrack(o.h,tOf(s),r,cv);apply(o.h,{pose:HM.gait(o.h.sex,cv,o.ph,{walk:w,f:(w?3.2:HM.stepF(cv)*(o.h.sex==='f'?1.07:1))*o.k}),Q,v:cv},dt)}}

/* ---------- забеги ---------- */
const run=[...Array(8)].map((_,i)=>athlete('m',i,{bib:String([391,113,315,161,215,95,309,392][i])}));run.forEach(o=>o.ph=0);const zL=i=>-4.88+(i+.5)*1.22;
// руки у стартовой линии: сдвиг таза измеряется по позе
const setX=(()=>{const h=run[0];h.set(MV.SET);h.root.position.set(0,0,0);h.root.rotation.set(0,0,0);return -.06-hand(h,8).x-.09})();
const hurd=new T.Group();sc.add(hurd);hurd.visible=false;{const w=mat('#f4f7f8'),b=cm('#1f4fb0'),st=mat('#c9d1d6',{metalness:.6,roughness:.35});for(let k=0;k<5;k++)for(let i=0;i<8;i++){const x=SX+MV.HD.first+MV.HD.gap*k,z=zL(i),q=new T.Group();q.position.set(x,0,z);hurd.add(q);box(.03,.08,1.16,w,0,1.027,0,q);for(const e of[-.42,0,.42])box(.032,.08,.2,b,0,1.027,e,q);for(const e of[-.5,.5]){box(.035,1,.035,st,0,.52,e,q);box(.66,.035,.05,st,-.3,.045,e,q)}}}
const lineup=()=>{hurd.visible=false;run.forEach((h,i)=>{h.root.visible=true;h.tr=.4})};
const idle=dt=>run.forEach((h,i)=>{h.root.rotation.y=0;if(mode==='final'){h.root.position.set(SX-2.5,gy(SX-2.5,zL(i)),zL(i));const w=i===(tt/2.6|0)%8?1:0,p=MV.breathe(tt+i);if(w)Object.assign(p,{Rf:168,Ra:14,Re:12+14*Math.sin(tt*7)});apply(h,{pose:p},dt,6).ground(gy(SX-2.5,zL(i)))}else{h.root.position.set(SX+setX,FY,zL(i));apply(h,{pose:{...MV.MARK,nk:MV.MARK.nk+Math.sin(tt*1.3+i)*3}},dt,6);h.ground(FY);fixHands(h)}});
const fixHands=h=>{const p=h.b[8].getWorldPosition(V);h.root.position.y+=Math.max(0,.1-p.y)};
function go(k,h=0){setMode('day');const vs=k===60?(h?[7.75,8.5]:[6.72,7.2]):[21.4,22.8];race={k,h,t:-3.4,done:0,v:run.map(()=>vs[0]+Math.random()*(vs[1]-vs[0]))};hurd.visible=!!h;run.forEach((q,i)=>{q.root.visible=k===60||i<4;q.tr=.5;q.ph=0});pack.forEach(o=>o.h.root.visible=!!circ&&k!==200);cheer=1;scr.redraw()}
let cheer=0;
function raceAnim(dt){if(!race){idle(dt);return}race.t+=dt;const t=race.t,D=race.k,best=Math.min(...race.v.slice(0,D===60?8:4));
 run.forEach((h,i)=>{if(D===200&&i>3)return;const Tm=race.v[i],c=D===60?1.18:1.05,vm=D/(Tm-c*(1-Math.exp(-Tm/c)));let s=0,v=0;
  if(t>0){if(t<Tm){v=vm*(1-Math.exp(-t/c));s=vm*(t-c*(1-Math.exp(-t/c)))}else{const q=t-Tm,ta=D===60?1.45:1.9;v=Math.max(1.35,vm*Math.exp(-q/ta));const qc=ta*Math.log(vm/1.35);s=D+(q<qc?vm*ta*(1-Math.exp(-q/ta)):vm*ta*(1-1.35/vm)+1.35*(q-qc));const lim=D+(D===60?13.2:22);if(s>lim){s=lim;v=0}}}
  let Q=null,p;const s1=s+(D===60?setX*Math.exp(-s/3):0);
  if(D===60){h.root.position.set(SX+s1,FY,zL(i));h.root.rotation.y=0}else{const rr=R0+i*LW+.42,per=2*L+2*Math.PI*(R0+i*LW+(i?.2:.3)),b0=FX2+L/2;let q=b0-200+s;q=((q%per)+per)%per;const B=(per-2*L)/2,tq=q<L?q/L:q<L+B?1+(q-L)/B:q<2*L+B?2+(q-L-B)/L:3+(q-2*L-B)/B;Q=onTrack(h,tq,rr,v)}
  if(t<0){p=t<-1.25?{...MV.MARK}:{...MV.SET};apply(h,{pose:p,Q},dt,t<-1.25?6:9);h.ground(h.root.position.y);fixHands(h);return}
  h.ph+=dt*(v<2?1.9:s<D&&v<9?MV.freq(v):HM.stepF(v))/2;
  if(race.h&&s>0&&s<D){p=MV.hurdleAt('m',s,Math.max(v,3));if(t<.3)p=HM.blend(MV.clear(t),p,HM.sm((t-.1)/.2));apply(h,{pose:p,v},dt);return}
  if(v===0)p=MV.breathe(tt+i);else if(v<2)p=HM.gait('m',v,h.ph,{walk:1});else p=s<D?MV.accel('m',v,s,h.ph+.5):HM.gait('m',v,h.ph+.5,{lean:3});
  if(t<.3){p=HM.blend(MV.clear(t),{...p,y:p.y},HM.sm((t-.12)/.18))}
  if(t>Tm-.22&&t<Tm+.25){const k=HM.sm(1-Math.abs(t-Tm)/.25);p.sp+=30*k;p.nk+=16*k;p.Lf-=40*k;p.Rf-=40*k}
  if((v===0)!==!!h.z0){h.z0=v===0;h.tr=.6}if((v<2)!==!!h.z1){h.z1=v<2;if(s>5)h.tr=.5}
  apply(h,{pose:p,Q,v},dt,v===0?6:0);if(v===0)h.ground(h.root.position.y)});
 if(t>=best&&!race.done){race.done=best;scr.redraw()}else if(!race.done&&t>=0&&(race.f=(race.f||0)+1)%4===0)scr.redraw();
 if(t>best+(D===60?9:12)){race=null;cheer=0;pack.forEach(o=>o.h.root.visible=!!circ);lineup();scr.redraw()}}
function awardAnim(t,dt){if(mode!=='award')return;medal.forEach((g,i)=>{const h=g.userData.h,w=Math.sin(t*6+i);apply(h,{pose:i===0?{...MV.breathe(t),Lf:158+4*w,Rf:158-4*w,La:26,Ra:26,Le:16,Re:16,nk:-10}:{...MV.breathe(t+i),Rf:142,Ra:24,Re:34+20*w,Lf:0}},dt,6).ground(g.getWorldPosition(bp).y)})}
// контактные пятна под спортсменами
const bT=(()=>{const c=document.createElement('canvas');c.width=c.height=64;const g=c.getContext('2d'),q=g.createRadialGradient(32,32,2,32,32,31);q.addColorStop(0,'rgba(10,6,4,.85)');q.addColorStop(.5,'rgba(10,6,4,.35)');q.addColorStop(1,'rgba(10,6,4,0)');g.fillStyle=q;g.fillRect(0,0,64,64);return new T.CanvasTexture(c)})(),bG=new T.PlaneGeometry(1,1);bG.rotateX(-Math.PI/2);
const bIM=new T.InstancedMesh(bG,new T.MeshBasicMaterial({map:bT,transparent:true,depthWrite:false,opacity:.62,polygonOffset:true,polygonOffsetFactor:-4,polygonOffsetUnits:-4}),LIVE.length*2);bIM.frustumCulled=false;bIM.renderOrder=2;sc.add(bIM);const bm=new T.Matrix4(),bq=new T.Quaternion(),bs=new T.Vector3(),bp=new T.Vector3();
function blobs(){let n=0;for(const h of LIVE){if(!h.root.visible||!h.root.parent.visible)continue;h.root.updateMatrixWorld(true);const g=h.root.getWorldPosition(W2).y;for(const i of[16,20]){h.b[i].getWorldPosition(bp);const d=bp.y-g-.03;if(d>.5)continue;const k=(.42+d*.7)*Math.max(.001,1-Math.max(0,d)/.5);bp.y=g+.012;bIM.setMatrixAt(n++,bm.compose(bp,bq,bs.set(k*1.15,1,k*.85)))}}bIM.count=n;bIM.instanceMatrix.needsUpdate=true}
// камера рядом с бегунами
var chase=false,cb=null;const cv1=new T.Vector3(),cv2=new T.Vector3();function chaseCam(dt){if(!chase)return;const a=pt(tOf(cS-3.5),RB+.4),b=pt(tOf(cS+3.6),RB-4.6);cv1.set(a[0],1.05,a[2]);cv2.set(b[0],1.75,b[2]);const k=1-Math.exp(-dt*3.5);ctl.target.lerp(cv1,k*1.4>1?1:k*1.4);cam.position.lerp(cv2,k)}

const pr0=sc.children.length;
/* ---------- инвентарь и мелочи зала ---------- */
{const wood=mat('#c99a62',{roughness:.55}),woodD=mat('#a8763f',{roughness:.6}),alu=mat('#cfd5d9',{metalness:.8,roughness:.3}),blkM=mat('#14181b',{roughness:.55}),blueM=cm('#24469c'),redM=cm('#c22e35'),wh=mat('#f1f3f4',{roughness:.5}),rub=mat('#1b1d1f',{roughness:.9}),org=cm('#ff7a1f'),yel=cm('#f2c230'),grn=cm('#2e8b57');
const G=(x,z,ry=0,p=sc)=>{const g=new T.Group();g.position.set(x,p===sc?gy(x,z):0,z);g.rotation.y=ry;p.add(g);return g},cyl=(r1,r2,h,m,x,y,z,p,n=14)=>{const o=add(new T.CylinderGeometry(r1,r2,h,n),m,x,y,z,p);o.castShadow=o.receiveShadow=true;return o},
 rod=(a,b,r,m,p)=>{const d=new T.Vector3(b[0]-a[0],b[1]-a[1],b[2]-a[2]),l=d.length(),o=add(new T.CylinderGeometry(r,r,l,8),m,(a[0]+b[0])/2,(a[1]+b[1])/2,(a[2]+b[2])/2,p);o.quaternion.setFromUnitVectors(new T.Vector3(0,1,0),d.normalize());o.castShadow=true;return o};
const rbox=(w,h,d,r)=>{const s=new T.Shape(),a=w/2-r,b=h/2-r;s.moveTo(-a,-h/2);s.lineTo(a,-h/2);s.quadraticCurveTo(w/2,-h/2,w/2,-b);s.lineTo(w/2,b);s.quadraticCurveTo(w/2,h/2,a,h/2);s.lineTo(-a,h/2);s.quadraticCurveTo(-w/2,h/2,-w/2,b);s.lineTo(-w/2,-b);s.quadraticCurveTo(-w/2,-h/2,-a,-h/2);const g=new T.ExtrudeGeometry(s,{depth:d-2*r,bevelEnabled:true,bevelSize:r*.8,bevelThickness:r,bevelSegments:3,curveSegments:5});g.translate(0,0,-d/2+r);return g};
// бутылка, сумка, полотенце, конус
const bottle=(p,x,y,z,c='#bfe3f2')=>{cyl(.032,.034,.17,mat(c,{transparent:true,opacity:.72,roughness:.12}),x,y+.085,z,p);cyl(.013,.03,.05,mat(c,{transparent:true,opacity:.72,roughness:.12}),x,y+.195,z,p);cyl(.016,.016,.025,blueM,x,y+.23,z,p)};
const bag=(p,x,z,ry,c)=>{const g=G(x,z,ry,p);const m=mat(c,{roughness:.8}),b=add(rbox(.62,.3,.3,.1),m,0,.16,0,g);b.castShadow=b.receiveShadow=true;for(const s of[-.13,.13]){const t=add(new T.TorusGeometry(.13,.012,6,18,Math.PI),blkM,0,.28,s*.8,g);t.castShadow=true}box(.5,.006,.012,alu,0,.313,0,g);for(const s of[-.18,.18])box(.035,.29,.32,blkM,s,.16,0,g);return g};
const towel=(p,x,y,z,ry,c)=>{const g=new T.PlaneGeometry(.5,.9,14,24),a=g.attributes.position;for(let i=0;i<a.count;i++)a.setZ(i,Math.sin(a.getX(i)*17+a.getY(i)*5)*.012+Math.sin(a.getY(i)*13)*.014+.02);g.computeVertexNormals();g.rotateX(-Math.PI/2);const o=add(g,mat(c,{side:T.DoubleSide,roughness:.95}),x,y,z,p);o.rotation.y=ry;o.castShadow=o.receiveShadow=true;return o};
const cone=(x,z)=>{const g=G(x,z);cyl(.02,.11,.32,org,0,.17,0,g,18);cyl(.055,.075,.07,wh,0,.19,0,g,18);box(.27,.02,.27,org,0,.01,0,g)};
// скамейка гимнастическая, как на фото
const bench=(x,z,ry,items)=>{const g=G(x,z,ry);for(const s of[-.08,.08])box(3,.04,.13,wood,0,.42,s,g);for(const q of[-1.2,0,1.2]){box(.06,.4,.3,woodD,q,.2,0,g);box(.08,.05,.36,blkM,q,.025,0,g)}if(items){towel(g,-.9,.445,0,1.5,rnd(['#e8edf0','#2f6fb5','#c22e35']));bag(g,.6,.55,.2,rnd(['#1f3f8f','#a8232c','#26323c','#2e8b57']));bag(g,-.4,.6,-.3,rnd(['#1f3f8f','#a8232c','#26323c']));bottle(g,.35,.44,0);bottle(g,.1,.44,.05,'#ffd9b0');bottle(g,1.2,0,.45)}return g};
bench(-3,15.7,0,1);bench(-6.6,15.7,0,1);bench(-19,-15.7,0,1);bench(9.5,-6.2,-.06,1);bench(-46.2,15.2,Math.PI/2,1);bench(8,16.2,0,0);
// тележка для барьеров
{const g=G(-10.5,-14.4,.35);const m=alu;for(const s of[-.32,.32]){box(1.5,.04,.05,m,0,.18,s,g);for(const x of[-.65,.65]){cyl(.075,.075,.04,rub,x,.075,s,g).rotation.x=Math.PI/2;rod([x,.18,s],[x,1.1,s],.016,m,g)}}for(let i=0;i<7;i++){const x=-.52+i*.17;box(.028,.08,1.14,wh,x,1.0,0,g);for(const s of[-.42,0,.42])box(.03,.08,.2,blueM,x,1.0,s,g);for(const s of[-.5,.5]){box(.03,.92,.03,m,x,.55,s,g);box(.34,.03,.04,m,x-.12,.12,s,g)}}rod([-.65,1.1,-.32],[-.65,1.1,.32],.016,m,g)}
// тележка для колодок
{const g=G(-36.6,7.3,.3);for(const s of[-.25,.25]){rod([-.6,.15,s],[.6,.15,s],.016,redM,g);for(const x of[-.5,.5])cyl(.07,.07,.04,rub,x,.07,s,g).rotation.x=Math.PI/2}rod([-.6,.15,-.25],[-.75,1,-.25],.014,redM,g);rod([-.6,.15,.25],[-.75,1,.25],.014,redM,g);rod([-.75,1,-.25],[-.75,1,.25],.014,redM,g);for(let i=0;i<5;i++){box(.92,.05,.07,alu,0,.22+i*.09,(i%2-.5)*.18,g);box(.05,.15,.12,redM,.2,.27+i*.09,(i%2-.5)*.18,g)}}
// корзины для формы за стартом 60 м, динамики за колодками, кабель
for(let i=0;i<8;i++){const z=-4.88+(i+.5)*1.22,g=G(SX-3.25,z,(i%3-1)*.08);const c=['#2f6fb5','#c22e35'][i%2],m=mat(c,{roughness:.45,side:T.DoubleSide});for(const s of[-1,1]){box(.56,.26,.015,m,0,.14,s*.19,g);box(.015,.26,.38,m,s*.28,.14,0,g)}box(.56,.015,.38,m,0,.012,0,g);for(const s of[-1,1])box(.6,.025,.03,m,0,.27,s*.2,g);const t=add(rbox(.4,.12,.28,.05),cm(['#26323c','#e9ecee','#1d4a80','#d6303a'][i%4]),0,.2,0,g);t.rotation.y=.3;t.castShadow=true;if(i%2)bottle(g,.36,0,.05);
 box(.2,.16,.24,blkM,SX-1.55,.11,z-.36);const q=add(new T.CircleGeometry(.07,16),cm('#3a4147'),SX-1.449,.12,z-.36);q.rotation.y=Math.PI/2}
const cable=(pts,r=.013,m=blkM)=>{const c=new T.CatmullRomCurve3(pts.map(p=>new T.Vector3(p[0],p[1]??.035,p[2])));const o=add(new T.TubeGeometry(c,pts.length*10,r,6),m);o.castShadow=true;return o};
cable([[SX-1.6,.04,-5.1],[SX-1.62,.04,-2],[SX-1.58,.04,1],[SX-1.62,.04,4.9],[SX-2.6,.04,6.1],[SX-4,.04,6.3]]);
cable([[FX+.05,.04,-5.7],[24,.04,-6.0],[25.4,.04,-6.3]]);cable([[PD.x+6.4,.04,-16.3],[8.6,.04,-16.2],[10.6,.04,-15.8],[12,.04,-14.8]],.018);
// напольный кабель-канал поперёк круга нельзя; короб вдоль бровки
for(let i=0;i<8;i++)box(.9,.045,.26,yel,8.4+i*.92,.05,16.35);
// столы судей: монитор, ноутбук, бумаги, папки
const deskGear=(q,n)=>{const g=new T.Group();g.position.set(0,.77,0);q.add(g);const scr0=new T.MeshBasicMaterial({color:'#7fb6e8'});for(let i=0;i<n;i++){const z=(i-(n-1)/2)*.8;if(i%2===0){box(.24,.014,.34,alu,-.06,.007,z,g);const l=box(.012,.22,.34,alu,.09,.115,z,g);l.rotation.z=-.28;const s=add(new T.PlaneGeometry(.31,.19),scr0,.08,.117,z,g);s.rotation.set(0,-Math.PI/2,0);s.rotation.order='ZYX';s.rotation.z=-.28}else{for(let k=0;k<3;k++){const p=box(.21,.003,.297,wh,-.1+k*.02,.004+k*.003,z+k*.03,g);p.rotation.y=.12*k}box(.012,.012,.14,redM,-.02,.012,z+.1,g).rotation.y=.5;box(.2,.02,.28,blueM,.13,.01,z-.12,g)}bottle(g,.2,0,z+.3)}cyl(.035,.035,.1,wh,.05,.05,.45,g)};
sc.children.slice().forEach(q=>{if(q.userData.desk)deskGear(q,q.userData.desk)});
// табло на стойке, как на фото: экран на колёсах
{const g=G(-7.2,-6.3,2.5);box(1.5,.9,.1,blkM,0,1.25,0,g);const t=tex(512,300,(g,w,h)=>{g.fillStyle='#0c1218';g.fillRect(0,0,w,h);fit(g,'60 М  ЗАБЕГ 3',w/2,44,w*.86,44,CY);for(let i=0;i<4;i++){g.fillStyle=i%2?'#131e27':'#1a2833';g.fillRect(16,78+i*54,w-32,50);fit(g,String(i+3),46,104+i*54,40,36,'#ffb13d');g.fillStyle='#3d5566';g.fillRect(84,96+i*54,190+((i*53)%90),14);fit(g,'6,'+(71+i*6),w-78,104+i*54,110,38,'#fff')}});add(new T.PlaneGeometry(1.4,.8),new T.MeshBasicMaterial({map:t}),0,1.25,.052,g);for(const s of[-.5,.5]){box(.05,.8,.05,alu,s,.45,0,g);box(.06,.05,.7,alu,s,.1,0,g);for(const z of[-.3,.3])cyl(.05,.05,.04,rub,s,.05,z,g).rotation.z=Math.PI/2}}
// колокол последнего круга и счётчик кругов у финиша
{const g=G(FX2+.4,16.1);rod([0,0,0],[0,1.35,0],.022,alu,g);box(.5,.03,.35,alu,0,.02,0,g);box(.5,.34,.05,blkM,0,1.5,0,g);const t=tex(128,88,(g,w,h)=>{g.fillStyle='#10161b';g.fillRect(0,0,w,h);fit(g,'7',w/2,h/2,w*.8,80,'#ffb13d')});for(const s of[0,Math.PI]){const o=add(new T.PlaneGeometry(.44,.3),new T.MeshBasicMaterial({map:t}),0,1.5,s?-.028:.028,g);o.rotation.y=s}rod([0,1.15,0],[.32,1.15,0],.014,alu,g);const b=add(new T.LatheGeometry([[0,.16],[.05,.155],[.07,.1],[.085,.04],[.12,0],[.115,0]].map(p=>new T.Vector2(...p)),24),mat('#d8a63a',{metalness:.85,roughness:.25,side:T.DoubleSide}),.3,.96,0,g);b.castShadow=true}
// штативы: фотофиниш, ТВ, дальномер у длины и ядра
const tripod=(x,z,h,ry,cam)=>{const g=G(x,z,ry);for(let i=0;i<3;i++){const a=i*2.094;rod([0,h-.12,0],[Math.cos(a)*.42,0,Math.sin(a)*.42],.014,blkM,g);cyl(.02,.02,.03,rub,Math.cos(a)*.42,.015,Math.sin(a)*.42,g)}cyl(.045,.05,.1,blkM,0,h-.06,0,g);if(cam==='tv'){box(.5,.2,.17,blkM,.02,h+.12,0,g);const l=cyl(.075,.085,.24,blkM,.38,h+.12,0,g,20);l.rotation.z=Math.PI/2;const q=add(new T.CircleGeometry(.062,20),mat('#22324a',{metalness:.6,roughness:.08}),.503,h+.12,0,g);q.rotation.y=Math.PI/2;box(.14,.1,.02,blkM,-.18,h+.27,.12,g);rod([-.2,h+.02,0],[-.6,h-.12,.12],.01,blkM,g)}else if(cam==='edm'){box(.16,.24,.16,yel,0,h+.13,0,g);const l=cyl(.04,.05,.17,blkM,.1,h+.16,0,g,18);l.rotation.z=Math.PI/2;box(.18,.02,.04,blkM,0,h+.27,0,g)}else{box(.24,.15,.14,blkM,0,h+.09,0,g);const l=cyl(.05,.055,.16,blkM,.19,h+.09,0,g,18);l.rotation.z=Math.PI/2}return g};
tripod(30.2,-6.2,1.35,Math.PI-.3,'tv');tripod(-35.6,9.4,1.45,1.2,'tv');tripod(-14.1,11.9,1.3,2.9,'edm');tripod(SP.x+3.6,SP.z+.9,1.3,2.1,'edm');tripod(8,-3.4-2.7,1.3,1.35,'tv');
// сектор длины: грабли, метла, пластилиновая планка, флажки судьи, маркеры разбега
{const g=G(-24.6,15.45);rod([0,.05,0],[1.7,.12,.25],.014,wood,g);const h=box(.05,.05,.62,alu,0,.06,0,g);for(let i=0;i<9;i++)box(.012,.07,.012,alu,0,.03,-.28+i*.07,g);rod([.2,.05,.5],[1.8,.1,.55],.014,wood,g);box(.08,.09,.5,redM,.2,.06,.5,g)}
for(const z of[LJ,L2])for(const d of[2,11,13]){box(.2,.012,1.22,wh,PIT.x1+d+.1,.03,z);box(.1,.014,1.22,cm('#5fae6b'),PIT.x1+d-.05,.031,z)}
for(const [x,z,c] of[[PIT.x1+20.5,L2-.85,yel],[PIT.x1+27.3,L2+.85,redM],[PIT.x1+30.5,LJ-.85,grn],[PVX-19.5,PVZ-.85,grn],[PVX-31,PVZ-.85,yel],[HJ.x+9.3,HJ.z-5.4,wh]])box(.12,.025,.05,c,x,.045,z);
// линейка вдоль ямы
{const t=tex(1024,32,(g,w,h)=>{g.fillStyle='#f6f3e6';g.fillRect(0,0,w,h);g.fillStyle='#15191c';for(let i=0;i<=90;i++)g.fillRect(i*w/90,0,2,i%10?h*.4:h*.9);for(let i=0;i<9;i++)fit(g,String(i+2),i*w/9+26,h*.62,30,22,'#c22e35')});const o=add(new T.PlaneGeometry(9,.12),new Std({map:t}),(PIT.x0+PIT.x1)/2,.09,PIT.z0-.17);o.rotation.x=-Math.PI/2;o.rotation.z=Math.PI}
// стойка с шестами и чехлы
{const g=G(-9,5.75);for(const x of[-1.7,1.7]){for(const s of[-.22,.22])rod([x,0,s],[x,.75,s*.6],.018,blkM,g);rod([x,.42,-.2],[x,.42,.2],.016,blkM,g);rod([x,.72,-.16],[x,.72,.16],.016,blkM,g)}const cs=['#f1e6c4','#f2c230','#e9ecee','#7fc4e8','#d6303a'];for(let i=0;i<5;i++){rod([-2.4,.47,-.13+i*.065],[2.4,.46,-.13+i*.065],.02,mat(cs[i],{roughness:.3}),g);for(const x of[-2.2,2.05])cyl(.0215,.0215,.32,blkM,x,.468,-.13+i*.065,g,8).rotation.z=Math.PI/2}const b=cyl(.09,.09,4.6,mat('#1f3f8f',{roughness:.8}),0,.8,0,g,16);b.rotation.z=Math.PI/2}
// подставка с магнезией
{const g=G(-15.2,5.8);cyl(.02,.02,.8,alu,0,.4,0,g);cyl(.16,.2,.04,blkM,0,.02,0,g);cyl(.2,.13,.14,mat('#d9dde0',{metalness:.6,roughness:.35}),0,.86,0,g,20);cyl(.17,.17,.02,mat('#ffffff',{roughness:1}),0,.925,0,g,20)}
// стойка с ядрами и возврат
{const g=G(SP.x+3.1,SP.z-1.2,.2);for(const y of[.32,.68]){box(1.1,.04,.05,blkM,0,y,-.09,g);box(1.1,.04,.05,blkM,0,y,.09,g);for(let i=0;i<5;i++){const b=add(new T.SphereGeometry(.05+(i%3)*.006,18,12),mat(['#8d979e','#b8862c','#3a4147'][i%3],{metalness:.75,roughness:.3}),-.42+i*.21,y+.065,0,g);b.castShadow=true}}for(const x of[-.55,.55]){box(.04,.78,.04,blkM,x,.39,0,g);box(.05,.04,.46,blkM,x,.02,0,g)}towel(g,.62,.5,.0,0,'#e8edf0').scale.set(.4,1,.4)}
// флажки судей
const flagset=(x,z,ry)=>{const g=G(x,z,ry);for(const [s,c] of[[-.12,redM],[.12,wh]]){rod([s,.05,0],[s,.05,.55],.009,wood,g);const f=add(new T.PlaneGeometry(.3,.26,8,1),new Std({color:c.color,side:T.DoubleSide}),s+.14,.055,.4,g);f.rotation.x=-Math.PI/2+.05}};flagset(-12.6,11.6,.4);flagset(HJ.x+4.7,HJ.z-3.4,1);
// конусы, огнетушители, урны, стулья вдоль стены окон
for(const [x,z] of[[-37.9,-7.4],[-37.9,6.1],[35,-5.5],[35,5.5],[-25,10.6],[12.2,5.9]])cone(x,z);
for(const x of[RX(3),RX(7),RX(11),RX(15)]){const g=G(x-.17,HZ0+.55);cyl(.075,.08,.46,redM,-.6,.85,-.05,g,18);cyl(.03,.05,.07,blkM,-.6,1.11,-.05,g);rod([-.6,1.1,0],[-.5,.78,.06],.01,blkM,g);const s=tex(64,64,(g,w,h)=>{g.fillStyle='#c8202f';g.fillRect(0,0,w,h);g.fillStyle='#fff';g.fillRect(24,20,16,32);g.fillRect(28,10,8,8)});add(new T.PlaneGeometry(.24,.24),new Std({map:s}),-.6,1.45,-.12,g)}
{const ch=[];for(let i=0;i<24;i++)ch.push([-44+i*.62+(i>11?52:0),HZ0+1.05]);const l1=[],l2=[],l3=[];ch.forEach(([x,z])=>{l1.push([x,.46,z,0,0,0,.44,.035,.42]);l2.push([x,.78,z-.21,-.12,0,0,.44,.38,.03]);for(const a of[-.19,.19])for(const b of[-.18,.18])l3.push([x+a,.23,z+b,0,0,0,.025,.46,.025])});inst(rbox(1,1,1,.02),blueM,l1,sc,1);inst(rbox(1,1,1,.02),blueM,l2,sc,1);inst(uBox,alu,l3,sc,1)}
for(const [x,z] of[[-47.5,-21.8],[33,-21.5],[41,14.5],[-28.6,14.4]]){const g=G(x,z);cyl(.2,.16,.62,mat('#59636a',{metalness:.5,roughness:.4}),0,.31,0,g,22);const r=add(new T.TorusGeometry(.2,.018,8,26),blkM,0,.62,0,g);r.rotation.x=Math.PI/2}
// заградительная сетка у ядра и синий занавес, как на фото
{const nt=noiseT(64,64,(g,w,h)=>{g.clearRect(0,0,w,h);g.fillStyle='rgba(18,30,92,.42)';g.fillRect(0,0,w,h);g.strokeStyle='#1a2a86';g.lineWidth=5;g.strokeRect(0,0,w,h)},1,1);nt.encoding=T.sRGBEncoding;const cur=(x0,z0,x1,z1,H)=>{const l=Math.hypot(x1-x0,z1-z0),n=Math.round(l*5),g=new T.PlaneGeometry(l,H,n,1),p=g.attributes.position;for(let i=0;i<p.count;i++){const u=p.getX(i);p.setZ(i,(Math.sin(u*4.2)*.13+Math.sin(u*9.7)*.05)*(p.getY(i)<0?1.25:.7))}g.computeVertexNormals();const t=nt.clone();t.needsUpdate=true;t.repeat.set(l*7,H*7);const o=add(g,new Std({map:t,transparent:true,side:T.DoubleSide,roughness:.9,depthWrite:false}),(x0+x1)/2,H/2+.05,(z0+z1)/2);o.rotation.y=-Math.atan2(z1-z0,x1-x0);rod([x0,H+.08,z0],[x1,H+.08,z1],.04,blkM,sc)};
 cur(-55.6,-13.2,-43.8,-13.2,8.6);cur(-43.8,-13.2,-43.8,-21.8,8.6);cur(-55.6,-13.2,-55.6,-21.8,8.6)}
// бадминтонная площадка за восточным виражом
{const t=tex(1024,512,(g,w,h)=>{g.clearRect(0,0,w,h);g.strokeStyle='#ffffff';g.lineWidth=4;const k=w/14;const R=(x,y,a,b)=>g.strokeRect((x+.3)*k,(y+.45)*k,a*k,b*k);R(0,0,13.4,6.1);R(0,.46,13.4,5.18);R(.76,0,11.88,6.1);R(4.72,0,3.96,6.1);g.beginPath();g.moveTo(.3*k,3.5*k);g.lineTo(5.02*k,3.5*k);g.moveTo(8.98*k,3.5*k);g.lineTo(13.7*k,3.5*k);g.stroke()});const o=add(new T.PlaneGeometry(14,7),new Std({map:t,transparent:true,polygonOffset:true,polygonOffsetFactor:-2}),52.5,.0,-9);o.rotation.set(-Math.PI/2,0,Math.PI/2)}
// тумбы, пожарный щит, часы над дверью
{const t=tex(256,256,(g,w,h)=>{g.fillStyle='#fff';g.beginPath();g.arc(128,128,124,0,7);g.fill();g.lineWidth=8;g.strokeStyle='#15191c';g.stroke();g.lineCap='round';for(let i=0;i<12;i++){g.save();g.translate(128,128);g.rotate(i*Math.PI/6);g.fillStyle='#15191c';g.fillRect(-4,-112,8,i%3?14:26);g.restore()}for(const [a,l,b] of[[5.55,62,11],[1.05,92,7]]){g.lineWidth=b;g.beginPath();g.moveTo(128,128);g.lineTo(128+Math.sin(a)*l,128-Math.cos(a)*l);g.stroke()}},0);const o=add(new T.CircleGeometry(.55,40),new Std({map:t}),HX0+.32,4.15,-8.5,B);o.rotation.y=Math.PI/2}
// фотографы на корточках у финиша и у прыжков: камера с объективом
const photog=(x,z,ry)=>{const j=man('#26323c','#15191c');pose(j,'kneel');place(j,x,.03,z,ry);box(.12,.1,.15,blkM,.33,.86,.0,j);const l=cyl(.045,.055,.22,blkM,.48,.87,0,j,18);l.rotation.z=Math.PI/2;cyl(.056,.056,.02,wh,.56,.87,0,j,18).rotation.z=Math.PI/2};
photog(31.8,6.1,Math.PI-.25);photog(33.4,6.2,Math.PI-.2);photog(-26.4,12.3,.05);photog(-26.3,14.3,-.15);photog(PD.x-3.5,-9.0,Math.PI/2-.25);photog(-35.7,-9.6,-.05)}

// объединить неподвижный инвентарь по материалам: меньше вызовов отрисовки
{const M=new Map(),del=[];sc.updateMatrixWorld(true);sc.children.slice(pr0).forEach(r=>r.traverse(o=>{if(!o.isMesh||o.isInstancedMesh||o.isSkinnedMesh||Array.isArray(o.material)||o.geometry.attributes.aux||o.renderOrder)return;const m=o.material,k=[m.type,m.color.getHexString(),m.roughness,m.metalness,m.opacity,m.transparent,m.side,m.map&&m.map.uuid,o.castShadow,o.receiveShadow].join();(M.get(k)||M.set(k,[]).get(k)).push(o)}));
 M.forEach(l=>{if(l.length<2)return;const P=[],N=[],U=[],v=new T.Vector3(),nm=new T.Matrix3();for(const o of l){const g=o.geometry.index?o.geometry.toNonIndexed():o.geometry,p=g.attributes.position,n=g.attributes.normal,u=g.attributes.uv;nm.getNormalMatrix(o.matrixWorld);for(let i=0;i<p.count;i++){v.fromBufferAttribute(p,i).applyMatrix4(o.matrixWorld);P.push(v.x,v.y,v.z);v.fromBufferAttribute(n,i).applyMatrix3(nm).normalize();N.push(v.x,v.y,v.z);u?U.push(u.getX(i),u.getY(i)):U.push(0,0)}del.push(o)}
  const g=new T.BufferGeometry();g.setAttribute('position',new T.Float32BufferAttribute(P,3));g.setAttribute('normal',new T.Float32BufferAttribute(N,3));g.setAttribute('uv',new T.Float32BufferAttribute(U,2));const q=new T.Mesh(g,l[0].material);q.castShadow=l[0].castShadow;q.receiveShadow=l[0].receiveShadow;sc.add(q)});del.forEach(o=>o.parent.remove(o))}

/* ---------- режимы света ---------- */
const beams=[];const spot=(c,x,y,z,tx,ty,tz,a,i)=>{const s=new T.SpotLight(c,0,60,a,.5,.6);s.position.set(x,y,z);s.target.position.set(tx,ty,tz);sc.add(s,s.target);const h=s.position.distanceTo(s.target.position),g=new T.ConeGeometry(Math.tan(a)*h*.9,h,28,1,true);g.translate(0,-h/2,0);const m=add(g,new T.MeshBasicMaterial({color:c,transparent:true,opacity:0,depthWrite:false,blending:T.AdditiveBlending,side:T.DoubleSide,fog:false}));m.position.set(x,y,z);m.quaternion.setFromUnitVectors(new T.Vector3(0,-1,0),s.target.position.clone().sub(s.position).normalize());m.visible=false;beams.push({s,m,i});return s};
spot('#fff2e0',-26,11,0,-40,0,0,.3,2.4);spot('#ff8a4c',-18,11,-8,-10,0,0,.24,1.7);spot('#5aa9ff',4,11,8,8,0,0,.24,1.8);
spot('#fff2e0',9,11,6,PD.x,2,PD.z,.24,2.2);spot('#5aa9ff',-6,11,4,PD.x,1.6,PD.z,.26,1.5);
const LV={day:[.42,1.5,.3,.35,1,.62],final:[.05,.04,.05,.02,.03,.1],award:[.12,.12,.1,.05,.08,.18]};let cur=[...LV.day],tgt=LV.day;
const gBase=wins.map(m=>m.color.clone()),lampC=new T.Color('#fffdf4');
function setMode(m){mode=m;tgt=LV[m];beams.forEach((b,i)=>b.on=m==='final'?i<3:m==='award'?i>2:false);if(m!=='day'&&race)race=null;if(!race)lineup();medal.forEach(q=>q.visible=m==='award');cheer=m==='award'?.6:0;document.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.mode===m));scr.redraw()}
function light(dt){const k=still?1:Math.min(1,dt*2.6);cur=cur.map((v,i)=>v+(tgt[i]-v)*k);hemi.intensity=cur[0];sun.intensity=cur[1];fill.intensity=cur[2];if(Math.abs((light.e??-1)-cur[5])>.004){light.e=cur[5];MATS.forEach(m=>m.envMapIntensity=cur[5])}wins[0].emissiveIntensity=cur[3];wins.slice(1).forEach((m,i)=>m.color.copy(gBase[i+1]).multiplyScalar(.04+.96*cur[4]));sc.userData.lamps.color.copy(lampC).multiplyScalar(.08+.92*cur[4]);sc.userData.glow.opacity=.9*cur[4];sc.userData.sunP.opacity=.34*Math.max(0,cur[4]-.1);beams.forEach(b=>{b.v=(b.v||0)+((b.on?1:0)-(b.v||0))*k;b.s.intensity=b.v*b.i*1.7;b.m.visible=b.v>.02;b.m.material.opacity=b.v*.075});const any=beams.some(b=>b.m.visible);beams.forEach(b=>b.s.visible=any)}

/* ---------- камеры ---------- */
const VW={photo:['Старт, как на фото',[-27.6,2.25,-1.2],[-40,1.75,.35]],main:['Общий вид',[47,9.2,9],[-8,.6,1.5]],stand:['С трибуны',[-13,5.1,26.4],[-3,.8,-7]],top:['План сверху',[2,82,4],[2,0,2.5]],cut:['Макет в разрезе',[20,42,56],[1,-3,3]],fin:['Финиш 60 м',[33,2.2,3.4],[-4,1,-.4]],win:['Со стороны окон',[-25,4.3,-17.2],[6,1.6,8]],start:['Со старта',[-46,3.4,1.5],[0,1,0]]};
const SEC={
 r60:['60 м и барьеры',[-45.5,3.6,5],[-22,.4,-1],[SX,1.6,0],'8 дорожек, финиш у восточного виража, дальше зона торможения.','Поверхности: тумбы дорожек, экран, борта по виражам.'],
 oval:['Круг 200 м',[44,8,30],[20,0,12],[34,3,-17.6],'4 дорожки с наклонными виражами: 200, 400, 800, 1500, 3000 м, ходьба, эстафета 4×400 м.','Поверхности: борта по всему кругу, попадают в каждый кадр трансляции.'],
 lj:['Длина и тройной',[-28,4.6,19],[-14,.3,11.2],[-19.5,1.2,11.6],'Ближний к трибуне сектор: две параллельные дорожки разбега и общая широкая яма. Бруски на 2, 11 и 13 м от ямы.','Поверхности: ряд щитков вдоль внутренней бровки.'],
 pv:['Шест',[11.5,4.2,2.2],[24.5,2.5,9.2],[PVX+3,6.6,PVZ],'Между прямой 60 м и сектором длины. Разбег с запада, приземление у восточного виража, рядом с финишем 60 м.','За матом баннер чемпионата на вираже: он попадает в каждый кадр прыжка.'],
 hj:['Высота',[-17,3.4,-4],[-31,1,-11],[HJ.x-1,3,HJ.z],'Разбег по дуге с центра поля, маты у западного виража.','Поверхности: боковины матов, табло.'],
 sp:['Ядро',[-51.5,4.6,21],[-49.4,.4,2],[SP.x,2.4,SP.z],'Отдельная зона за западным виражом: круг, сегмент, разметка 12–22 м.','С трибуны видно хуже всего, поэтому нужна камера с выводом на экран.'],
 pd:['Сцена и подиум',[-1.5,3.6,1.5],[0,3,-15.5],[PD.x,8.2,PD.z],'Сцена с подиумом и экраном у бровки дальней прямой, перед стеной с окнами, лицом к трибуне.','Поверхности: полоса логотипов на экране, юбка сцены, виндеры у окон.'],
 mz:['Флеш-интервью',[43.5,2.6,15.6],[51,1.2,12],[51,3.2,12],'За восточным виражом, сразу после финиша.','Пресс-волл, место для съёмочной группы.']};
let fly=null,tour=null;const to=(p,q,d=1.6)=>{chase=false;cb&&cb.setAttribute('aria-pressed',false);if(still){cam.position.set(...p);ctl.target.set(...q);return}fly={t:0,d,a:cam.position.clone(),b:new T.Vector3(...p),c:ctl.target.clone(),e:new T.Vector3(...q)}};
const card=(k)=>{const s=SEC[k];$('ct').textContent=s[0];$('c1').textContent=s[4];$('c2').textContent=s[5];$('card').hidden=false;to(s[1],s[2])};
const shut=()=>$('card').hidden=true;
VW.vip=['VIP-трибуна',[-1.8,5.1,20.6],[2.6,3.9,27]];VW.vipv=['Вид из VIP',[2,4.75,26.6],[1,.9,-8]];const mk=(p,t,f,c='b')=>{const b=document.createElement('button');b.className=c;b.textContent=t;b.onclick=f;p.append(b);return b};
for(const k of['main','photo','stand','vip','vipv','top','cut','fin','win','start'])mk($('views'),VW[k][0],()=>{endTour();shut();to(VW[k][1],VW[k][2])});
cb=mk($('views'),'Рядом с бегунами',()=>{endTour();shut();chase=!chase;if(chase&&!circ)setCirc('run');cb.setAttribute('aria-pressed',chase)});
const FL=[['foto1','Общий вид'],['foto2','Бег по кругу'],['foto3','Старт 60 м'],['foto4','60 м с барьерами'],['foto5','Награждение'],['foto6','Трибуна']];let fi0=0;const ph0=document.createElement('div');ph0.id='foto';ph0.hidden=true;ph0.innerHTML='<img alt=""><p></p><div class="row"><button class="b" type="button" aria-label="Предыдущее фото">←</button><button class="b" type="button" aria-label="Следующее фото">→</button><button class="b" type="button">Закрыть</button></div>';stage.append(ph0);
const phS=n=>{fi0=(n+FL.length)%FL.length;const [k,t]=FL[fi0],i=ph0.querySelector('img');i.src=(window.FOTO||{})[k]||k+'.jpg';i.alt=t;ph0.querySelector('p').innerHTML='<b>'+t+'</b>, '+(fi0+1)+' из '+FL.length+'. Создано нейросетью по кадру модели, мелкие надписи и число людей могут отличаться.'},[bP,bN,bC]=ph0.querySelectorAll('button');bP.onclick=()=>phS(fi0-1);bN.onclick=()=>phS(fi0+1);bC.onclick=()=>{ph0.hidden=true};let sx0=null;ph0.addEventListener('pointerdown',e=>{sx0=e.clientX});ph0.addEventListener('pointerup',e=>{if(sx0!==null&&Math.abs(e.clientX-sx0)>45)phS(fi0+(e.clientX<sx0?1:-1));sx0=null});
addEventListener('keydown',e=>{if(ph0.hidden)return;if(e.key==='Escape')ph0.hidden=true;else if(e.key==='ArrowRight')phS(fi0+1);else if(e.key==='ArrowLeft')phS(fi0-1)});
mk($('views'),'Фотогалерея',()=>{endTour();shut();phS(0);ph0.hidden=false},'b go');
const tb=mk($('views'),'Облёт',()=>tour?endTour():startTour(),'b go');
const TR=['main','photo','win','start','fin','stand'],endTour=()=>{tour=null;tb.textContent='Облёт'};
const startTour=()=>{shut();tour={i:0,w:0};tb.textContent='Остановить облёт';to(VW.main[1],VW.main[2],2)};
const labs=[];for(const k in SEC){mk($('secs'),SEC[k][0],()=>{endTour();card(k)});const b=mk($('labels'),SEC[k][0],()=>{endTour();card(k)},'');labs.push([b,new T.Vector3(...SEC[k][3])])}
$('cx').onclick=shut;ctl.addEventListener('start',()=>{fly=null;endTour()});
document.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>{endTour();shut();setMode(b.dataset.mode);const q={day:VW.main.slice(1),final:[[-23,4.2,-3.6],[-39,1.6,.4]],award:[[1.5,3.5,5.2],[3,3,-10]]}[b.dataset.mode];to(...q)});
$('r60').onclick=()=>{endTour();shut();go(60);to([27,5.2,-13],[-6,.6,0],1.2)};$('r60h').onclick=()=>{endTour();shut();go(60,1);to([-6,3.6,-12.5],[-9,.8,0],1.2)};document.querySelectorAll('[data-circ]').forEach(b=>b.onclick=()=>setCirc(b.dataset.circ));$('r200').onclick=()=>{endTour();shut();go(200);to([34,17,30],[0,0,0],1.2)};
const tog=(id,f)=>$(id).onclick=e=>{const v=e.currentTarget.getAttribute('aria-pressed')!=='true';e.currentTarget.setAttribute('aria-pressed',v);f(v)};
tog('crowd',v=>{sc.userData.cOn=v;crowdLod()});tog('flags',v=>{flagsA.visible=v;flagsB.visible=!v});tog('labs',v=>$('labels').hidden=!v);$('labels').hidden=true;$('labs').setAttribute('aria-pressed',false);

/* ---------- панель ---------- */
const tabs=[0,1,2,3,4];const tab=n=>tabs.forEach(i=>{$('t'+i).setAttribute('aria-selected',i===n);$('t'+i).tabIndex=i===n?0:-1;$('p'+i).hidden=i!==n});
tabs.forEach(i=>{$('t'+i).onclick=()=>tab(i);$('t'+i).onkeydown=e=>{const d=e.key==='ArrowRight'?1:e.key==='ArrowLeft'?-1:0;if(d){const n=(i+d+5)%5;tab(n);$('t'+n).focus()}}});tab(0);
const dock=v=>{$('dock').hidden=!v;$('show').hidden=v;$('labels').style.visibility=v?'':'hidden'};$('hide').onclick=()=>dock(false);$('show').onclick=()=>dock(true);
const paint=()=>painted.forEach(t=>t.redraw());let pt0;const later=()=>{clearTimeout(pt0);pt0=setTimeout(()=>{paint();save()},180)};
brands.forEach((b,i)=>{const d=document.createElement('div');d.innerHTML=`<label for="bn${i}">${i?'Партнёр '+(i+1):'Генеральный партнёр'}</label><div class="in"><input type="text" id="bn${i}" maxlength="28"><input type="color" id="bc${i}" aria-label="Цвет партнёра ${i+1}"></div><label class="file" for="bf${i}">Логотип<input type="file" id="bf${i}" accept="image/png,image/jpeg,image/svg+xml,image/webp"></label>`;$('brands').append(d);
 $('bn'+i).value=b.n;$('bc'+i).value=b.c;$('bn'+i).oninput=e=>{b.n=e.target.value;if(b.l){delete b.l;b.img=null;$('bf'+i).value=''}later()};$('bc'+i).oninput=e=>{b.c=e.target.value;later()};
 $('bf'+i).onchange=e=>{const f=e.target.files[0];if(!f)return;const u=URL.createObjectURL(f),im=new Image();im.onload=()=>{const w=im.width||600,h=im.height||300,k=Math.min(1,600/Math.max(w,h)),c=document.createElement('canvas');c.width=w*k;c.height=h*k;c.getContext('2d').drawImage(im,0,0,c.width,c.height);b.l=c.toDataURL('image/png');URL.revokeObjectURL(u);loadLogo(b,later)};im.src=u};
 if(b.l)loadLogo(b,later)});
[[`Борта: ${nB} шт.`,[-8,3.2,9],[-40,.9,14]],[`Щитки у дорожек: ${nA} шт.`,[-14.5,1.7,19.2],[2,.2,15.5]],['Экран на сцене',[0,3.6,-2],[0,3.6,-16]],['Юбка сцены',[1.5,1.9,-5.4],[0,.8,-14]],[`Виндеры: ${nW} шт.`,[3,3.6,-15.8],[5,2.2,-22.5]],['Подвесные баннеры: 3 шт.',[30,7.5,10],[-10,9.6,2]],['Маты высоты',[-22,2.6,-5],[-31,.5,-10.5]],['Пресс-волл',[43.5,2.6,15.6],[51,1.2,12]]].forEach(([t,p,q])=>mk($('surfs'),t,()=>{endTour();shut();to(p,q)}));

/* ---------- цикл ---------- */
let QL=phone?1:.86,qN=0,qT=0;const adapt=ms=>{if(ms>200||document.hidden){qN=qT=0;return}qT+=ms;if(++qN<36)return;const m=qT/qN;qN=qT=0;if(m>27&&QL>.5){QL=Math.max(.5,QL*.8);if(QL<.7&&sun.shadow.mapSize.x>2048){sun.shadow.mapSize.set(2048,2048);sun.shadow.map&&sun.shadow.map.dispose();sun.shadow.map=null}size()}};
function size(){const w=stage.clientWidth,h=stage.clientHeight;if(!w||!h)return;ren.setPixelRatio(Math.min(devicePixelRatio,w<700?1.5:1.75)*QL);ren.setSize(w,h);cam.aspect=w/h;cam.fov=cam.aspect<.8?72:cam.aspect<1.3?60:50;cam.updateProjectionMatrix()}
const ro=new ResizeObserver(size);ro.observe(stage);size();
cam.position.set(...VW.main[1]);ctl.target.set(...VW.main[2]);setMode('day');
const mainP=new T.Vector3(...VW.main[1]);let tt=0;const U=sc.userData.U;
const hd=document.querySelector('header');ren.domElement.addEventListener('webglcontextlost',e=>{e.preventDefault();$('load').hidden=false;$('load').textContent='Браузер остановил 3D. Обновите страницу.'});
sc.userData.cOn=true;const crowdLod=()=>{const p=sc.userData.pc,v=sc.userData.cOn!==false,c=cam.position,ph=!!p&&c.y<15&&c.z<z0+7&&(c.y-3)<1.1*Math.hypot(Math.max(0,Math.abs(c.x)-sx),z0-c.z);if(p)p.visible=v&&ph;(sc.userData.crowd3||sc.userData.crowd).forEach(o=>o.visible=v&&!ph)}; const lodP=new T.Vector3();let lodN=0;const lods=()=>{const fk=cam.fov/50;for(const h of LIVE)h.detail(cam.position.distanceTo(h.root.getWorldPosition(lodP))*fk);if(lodN++%10===0)for(const o of OFFI){if(!o.p)o.p=o.m.getWorldPosition(new T.Vector3());const d=cam.position.distanceTo(o.p)*fk;o.m.geometry=o.geo[d>24?2:d>9?1:0];o.m.material=d>13?o.lo:o.hi}};
let shN=0;ren.shadowMap.autoUpdate=false;function step(dt,skip){crowdLod();lods();ren.shadowMap.needsUpdate=!skip&&(shN++%2===0||QL===1);tt+=dt;hd.style.visibility=cam.position.distanceTo(mainP)<16?'':'hidden';
 if(fly){fly.t+=dt;const k=sm(fly.t/fly.d);cam.position.lerpVectors(fly.a,fly.b,k);ctl.target.lerpVectors(fly.c,fly.e,k);if(fly.t>=fly.d)fly=null}
 else if(tour){tour.w+=dt;const a=dt*.045;V.copy(cam.position).sub(ctl.target).applyAxisAngle(UP,a);cam.position.copy(ctl.target).add(V);if(tour.w>5){tour.w=0;tour.i=(tour.i+1)%TR.length;const v=VW[TR[tour.i]];to(v[1],v[2],3.2)}}
 ctl.update();if(cam.position.y<.5)cam.position.y=.5;
 const out=cam.position.y>roofR(Math.min(HZ1,Math.max(HZ0,cam.position.z)))-.5||cam.position.z>HZ1||cam.position.z<HZ0||cam.position.x>HX1||cam.position.x<HX0;ribs.visible=sc.userData.roof.visible=!out;
 {const d=still?(tt<.1?dt:0):dt;fieldAnim(d);circle(d)}raceAnim(dt);awardAnim(tt,dt);blobs();chaseCam(dt);shadowFit();light(dt);U.t.value=tt;U.c.value+=((still?0:cheer)-U.c.value)*Math.min(1,dt*3);
 if(skip)return;ren.render(sc,cam);
 const w=stage.clientWidth,h=stage.clientHeight,used=[];if(!$('labels').hidden)labs.map(([b,p])=>{V.copy(p).project(cam);return{b,x:(V.x*.5+.5)*w,y:(-V.y*.5+.5)*h,z:V.z,d:W2.copy(p).distanceTo(cam.position)}}).sort((a,b)=>a.d-b.d).forEach(o=>{const bw=o.b.offsetWidth||90,ok=o.z<1&&o.d>16&&o.x>bw/2+4&&o.x<w-bw/2-4&&o.y>(w<900?120:60)&&o.y<h-20&&!used.some(u=>Math.abs(u.x-o.x)<(u.w+bw)/2+4&&Math.abs(u.y-o.y)<32);o.b.style.visibility=ok?'inherit':'hidden';if(ok){used.push({x:o.x,y:o.y,w:bw});o.b.style.transform=`translate(${o.x-bw/2}px,${o.y-38}px)`}})}
window.__arena={LIVE,setCirc,get race(){return race},ren,sc,step,to,VW,SEC,setMode,go,cam,ctl};
requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(()=>{$('load').hidden=true})));
let last=performance.now();const loop=n=>{if(!window.__stop){adapt(n-last);step(Math.min(.05,(n-last)/1000))}last=n;requestAnimationFrame(loop)};requestAnimationFrame(loop);
}
const wait=document.fonts?Promise.race([Promise.all([document.fonts.load('900 40px "Sofia Sans Condensed"','Могилёв 2027'),document.fonts.load('900 40px "Sofia Sans Condensed"','2027')]),new Promise(r=>setTimeout(r,2500))]):Promise.resolve();
wait.catch(()=>{}).then(()=>{try{boot()}catch(e){console.error(e);$('load').hidden=false;$('load').textContent='Не удалось построить сцену: '+e.message}});
}
