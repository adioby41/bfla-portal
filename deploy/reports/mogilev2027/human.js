// Люди: скелет, форма, походка и техника видов. Локальные оси тела: +x вперёд, +y вверх, +z вправо. Углы в градусах.
window.makeHumans=function(T,opt={}){
const D=Math.PI/180,BN=['hips','spine','chest','neck','head','clL','uaL','faL','haL','clR','uaR','faR','haR','thL','shL','ftL','toL','thR','shR','ftR','toR'],PAR=[-1,0,1,2,3,2,5,6,7,2,9,10,11,0,13,14,15,0,17,18,19];
const X=new T.Vector3(1,0,0),Y=new T.Vector3(0,1,0),Z=new T.Vector3(0,0,1),DN=new T.Vector3(0,-1,0);
const V3=a=>new T.Vector3(...a),clamp=(x,a,b)=>Math.min(b,Math.max(a,x)),sm=x=>{x=clamp(x,0,1);return x*x*(3-2*x)},lerp=(a,b,k)=>a+(b-a)*k;
const dec=(s,C)=>{const b=atob(s),u=new Uint8Array(b.length);for(let i=0;i<b.length;i++)u[i]=b.charCodeAt(i);return new C(u.buffer)};

/* ---------- геометрия и скелет ---------- */
const S={};
for(const sex of['m','f']){const o=window.PEOPLE[sex],J=o.j.map(V3),q0={};
 const dir=(a,b)=>J[BN.indexOf(b)].clone().sub(J[BN.indexOf(a)]).normalize();
 for(const s of['L','R']){q0['ua'+s]=new T.Quaternion().setFromUnitVectors(dir('ua'+s,'fa'+s),DN);q0['fa'+s]=new T.Quaternion().setFromUnitVectors(dir('fa'+s,'ha'+s),DN);
  q0['th'+s]=new T.Quaternion().setFromUnitVectors(dir('th'+s,'sh'+s),DN);q0['sh'+s]=new T.Quaternion().setFromUnitVectors(dir('sh'+s,'ft'+s),DN);
  const f=dir('ft'+s,'to'+s);q0['ft'+s]=new T.Quaternion().setFromAxisAngle(Y,Math.atan2(f.z,f.x)*.75)}
 const inv={};for(const k in q0)inv[k]=q0[k].clone().invert();
 const lod=o.lod.map(l=>{const g=new T.BufferGeometry(),p=dec(l.p,Int16Array),P=new Float32Array(p.length);for(let i=0;i<p.length;i++)P[i]=p[i]/15000;const n=dec(l.N,Int8Array),N=new Float32Array(n.length);for(let i=0;i<n.length;i++)N[i]=n[i]/127;const w=dec(l.w,Uint8Array),W=new Float32Array(w.length);for(let i=0;i<w.length;i++)W[i]=w[i]/255;const a=dec(l.a,Uint8Array),A=new Float32Array(a.length);for(let i=0;i<a.length;i++)A[i]=a[i]/255;
  const pa=new T.BufferAttribute(P,3);g.setAttribute('position',pa);g.setAttribute('rest',new T.BufferAttribute(P.slice(),3));g.setAttribute('normal',new T.BufferAttribute(N,3));g.setAttribute('aux',new T.BufferAttribute(A,2));g.setAttribute('skinIndex',new T.BufferAttribute(new Uint16Array(dec(l.b,Uint8Array)),4));g.setAttribute('skinWeight',new T.BufferAttribute(W,4));g.setIndex(new T.BufferAttribute(dec(l.i,Uint16Array),1));g.boundingSphere=new T.Sphere(new T.Vector3(0,.9,0),3);
  let ey=0,ez=0,c=0;for(let i=0;i<P.length/3;i++)if(A[i*2+1]>.5&&P[i*3+2]>0){ey+=P[i*3+1];ez+=P[i*3+2];c++}g.userData.eye=c?[ey/c,ez/c]:null;return g});
 const eye=lod[0].userData.eye;
 S[sex]={J,q0,inv,lod,eye,h:o.h,L1:J[13].distanceTo(J[14]),L2:J[14].distanceTo(J[15]),hip:J[13].y,ank:J[15].y,ball:J[16].x-J[15].x,by:J[16].y,hz:Math.abs(J[13].z)}}

/* ---------- раскраска: кожа, волосы, форма, шиповки, номер ---------- */
const GL_COMMON=`
uniform float uSty;uniform float uH;uniform vec2 uEye;uniform vec4 uKit; // kit: тип, длина шорт, волосы, рисунок
#ifdef LOWREL
float hn(vec3 p){return .5;}
#else
float hn(vec3 p){vec3 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);vec4 a=vec4(0.,57.,113.,170.);
#define HH(o) fract(sin(dot(i+o,vec3(127.1,311.7,74.7)))*43758.5453)
 return mix(mix(mix(HH(vec3(0,0,0)),HH(vec3(1,0,0)),f.x),mix(HH(vec3(0,1,0)),HH(vec3(1,1,0)),f.x),f.y),mix(mix(HH(vec3(0,0,1)),HH(vec3(1,0,1)),f.x),mix(HH(vec3(0,1,1)),HH(vec3(1,1,1)),f.x),f.y),f.z);}
#endif
float styF(){return uSty>-.5?uSty:uKit.y>.85?.9:fract(uKit.w*.618+.21);}
float hairF(vec3 p){float e=uEye.x;float x=p.x;float t=x>.06?mix(.012,.068,clamp((x-.06)/.085,0.,1.)):mix(-.085,.012,clamp((x+.01)/.07,0.,1.));t+=.012*smoothstep(.018,.05,abs(p.z))*smoothstep(.09,.125,x);t+=(hn(p*vec3(130.,30.,130.)+uKit.w)-.5)*.012;{float s=styF();if(s>=.34&&s<.72)t-=smoothstep(.09,.13,x)*(.010+.016*hn(vec3(p.z*95.,uKit.w,2.)));else if(s<.34)t+=.006;}float f=(p.y-e)-t;float ear=smoothstep(.066,.074,abs(p.z))*smoothstep(-.05,-.035,x)*(1.-smoothstep(.006,.02,p.y-e));float sw=styF()<.34?.016:.009;return smoothstep(-.005,sw,f)*step(1.45,p.y)*(1.-ear);}
float strand(vec3 p){float w=hn(p*28.)*2.2,s=styF();float l=mix(hn(vec3(p.z*330.+w,p.x*22.,p.y*22.)),hn(vec3(p.y*300.+p.x*110.+w,p.x*20.,p.z*20.)),smoothstep(.05,.075,abs(p.z)));
 if(s<.34)return .35+.65*hn(p*620.);
 if(s<.72){float c=hn(p*vec3(62.,70.,88.));float m=mix(hn(vec3(p.z*260.+c*7.,p.x*70.+c*4.,p.y*40.)),hn(vec3(p.z*70.,p.x*230.+c*6.,p.y*60.+p.x*90.)),smoothstep(.05,.075,abs(p.z)));return m*.6+c*.4;}
 return s<.86?mix(hn(vec3(p.x*300.+p.z*150.+w,p.z*18.,p.y*20.)),l,smoothstep(.045,.07,abs(p.z))):l;}
`;
const GL_PAINT=`
float h21(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
void paint(vec3 p,float arm,float eye,vec3 cSkin,vec3 cHair,vec3 cTop,vec3 cTop2,vec3 cBot,vec3 cShoe,inout vec3 col,inout float rough){
 col=cSkin;rough=.62;float az=abs(p.z);
 if(eye>.5){float dy=p.y-uEye.x,d=length(vec2(dy,az-uEye.y));vec3 ir=mix(vec3(.16,.09,.045),vec3(.13,.22,.28),step(.55,fract(uKit.w*.37)));ir*=.7+.6*h21(floor(vec2(atan(dy,az-uEye.y)*9.,3.)));col=mix(vec3(.62,.58,.55),vec3(.78,.76,.73),smoothstep(.013,.006,d));col=mix(col,ir,smoothstep(.0066,.0058,d));col=mix(col,vec3(.012),smoothstep(.0030,.0024,d));col*=mix(1.,.55,smoothstep(.0,.007,dy));if(length(vec2(dy-.0022,az-uEye.y-.002))<.0011)col=vec3(1.);rough=.12;return;}
 // кожа: тон, румянец, поры, суставы
 {float n=hn(p*38.),n2=hn(p*210.);col*=.93+.13*n;col*=.97+.06*n2;col=mix(col,col*vec3(1.1,.86,.82),.35*smoothstep(.55,.8,hn(p*14.+7.)));if(arm>.5)col=mix(col,col*vec3(1.08,.82,.76),.5*smoothstep(.05,.0,abs(length(p.yz-vec2(1.4424,sign(p.z)*.2173))-.29)));}
 if(p.y>1.45&&arm<.4){float hd=hairF(p),fy=p.y-uEye.x;
  float face=smoothstep(.06,.1,p.x);
  col=mix(col,col*vec3(1.12,.78,.74),face*.55*smoothstep(.028,.008,length(vec2(fy+.034,az-.042))));       // щёки
  col=mix(col,col*vec3(1.1,.76,.7),.5*smoothstep(.016,.004,length(vec3(p.x-.165,fy+.036,p.z))));                // нос
  col*=1.-.55*face*smoothstep(.0055,.0025,length(vec2(fy+.0465,az-.0085)));                                       // ноздри
  col*=1.-.30*face*smoothstep(.02,.008,length(vec2((fy)*1.3,az-uEye.y)));                                         // глазницы
  {float ld=abs(fy-.0068+.35*pow(abs(az-uEye.y),1.4));col*=1.-.75*step(.1,p.x)*smoothstep(.0026,.0008,ld)*smoothstep(.0175,.013,abs(az-uEye.y));}  // ресницы
  {vec2 l=vec2(fy+.067,az);float up=smoothstep(.0085,.006,length(vec2(l.x>0.?l.x*1.25:l.x*.95,l.y*.36)));vec3 lip=mix(cSkin,vec3(.50,.13,.11),.5);if(p.x>.11){col=mix(col,lip*(l.x>0.?.86:1.03),up*.85);col*=1.-.6*smoothstep(.0016,.0004,abs(l.x+.0004))*smoothstep(.026,.02,az);}}  // губы
  {float by=fy-(.0205-.10*abs(az-.036)+.0),w=.0044*smoothstep(.058,.034,az)*smoothstep(.010,.018,az);float hr=.55+.45*sin(p.z*1500.+p.y*900.);if(p.x>.09)col=mix(col,cHair*.8,smoothstep(w+.0012,w*.35,abs(by))*(.55+.4*hr)*step(.0005,w));}  // брови
  if(uKit.y<.85){float bd=smoothstep(-.036,-.06,fy)*smoothstep(-.135,-.095,fy)*smoothstep(-.01,.03,p.x)*step(p.y,uEye.x)*(1.-smoothstep(.012,.0,length(vec2(fy+.067,az*.4)))),k=fract(uKit.w*.731);bd=max(bd,.8*smoothstep(-.02,-.03,fy)*smoothstep(-.09,-.06,fy)*smoothstep(.04,.0,abs(p.x-.03))*smoothstep(.05,.06,az));col=mix(col,mix(col*.62,cHair,step(.7,k)*.75),bd*(k>.7?.85:.28+.3*k)*(.7+.3*hn(p*600.)));}  // щетина или борода
  float st=strand(p);vec3 hc=cHair*(.55+.75*st)*(.85+.3*hn(p*24.));col=mix(col,hc,hd*uKit.z*(styF()<.34?.62+.3*smoothstep(.3,.7,st):1.));rough=mix(rough,.46+.2*st,hd);if(hd>.5&&uKit.z>.5)return;
  col*=1.-.32*smoothstep(-.105,-.14,fy)*smoothstep(-.03,.05,p.x)*smoothstep(1.45,1.53,p.y);                                                  // тень под подбородком
 }
 float neck=p.x>.03?1.402+7.5*az*az:1.50-.0*az;
 if(uKit.x<.5){ // соревновательная форма
  bool torso=arm<.5&&p.y<neck&&!(az>.152&&p.y>1.30+max(0.,.02-p.x)*.2)&&p.y>.98;
  float dz=fract(uKit.w*.447+.13);
  if(torso&&dz<.45){vec2 g=vec2(p.z*.86+p.y*.5,p.y*.86-p.z*.5)*vec2(17.,11.);g.x+=floor(g.y)*.5;vec2 id=floor(g),f=fract(g);float tr=step(f.x+f.y,1.);float r=h21(id+tr*7.3+uKit.w);float dens=mix(.12,.62,smoothstep(1.38,1.02,p.y));col=r<dens?mix(cTop2,cTop,.12*r/dens):cTop*(r>.9?.78:1.);if(az>.128&&p.y<1.3)col=cTop*.85;rough=.82;}
  else if(torso){col=cTop;rough=.8;if(dz<.62){float q=p.y-1.24+abs(p.z)*.55;col=mix(col,cTop2,step(abs(q),.028)+step(abs(q-.055),.008));}else if(dz<.8){col=mix(cTop,cTop2,smoothstep(1.16,1.0,p.y)*.9);}else{float q=p.z*.9+p.y*.7-.78;col=mix(col,cTop2,step(abs(q),.05));col=mix(col,cBot,step(abs(q-.066),.01));}if(az>.128&&p.y<1.3)col=mix(col,cBot,.75);}
  if(torso){float ed=min(neck-p.y,abs(az-.152)+step(p.y,1.30));if(ed<.009&&p.y>1.3)col=cTop2*.92;}
  if(p.y<=1.0&&p.y>uKit.y&&arm<.4){col=cBot;rough=.85;if(p.y<uKit.y+.012||(az>.17&&p.y<.93&&abs(p.x-.01)<.012))col=mix(cBot,cTop2,.7);}
 }else{ // костюм или футболка судьи
  if(p.y<neck+.03&&p.y>.97&&arm<.5){col=cTop;rough=.85;if(abs(p.z)<.004&&p.x>0.&&uKit.x>1.5)col*=.4;if(uKit.x>1.5&&p.y<1.0)col*=.72;if(uKit.x<1.5&&p.x>0.){float y1=1.43-p.y;if(p.y>1.17&&abs(az-(.058-.2*y1))<.0055)col=vec3(.08,.2,.55);if(p.y>1.075&&p.y<1.175&&az<.036){col=vec3(.93);if(p.y>1.15)col=vec3(.75,.05,.08);else if(p.y>1.10&&p.y<1.142&&p.z<-.004)col=vec3(.45,.5,.55);else if(fract(p.y*95.)<.35&&p.z>.002)col=vec3(.25);}if(p.y>neck-.012)col=cTop2;}}
  if(arm>=.5){bool sl=uKit.x>1.5?length(p-vec3(.212,1.118,sign(p.z)*.52))>.05&&az<.53:true;float d=length(p.yz-vec2(1.4424,sign(p.z)*.2173));col=uKit.x>1.5?(sl&&d<.44?cTop:cSkin):(d<.2?cTop:(d<.43?cTop2:cSkin));rough=.85;}
  if(p.y<=.99&&p.y>.085&&arm<.4){col=cBot;rough=.85;if(az>.1&&abs(p.x-.02)<.008&&uKit.x>1.5)col=mix(cBot,cTop,.8);}
 }
 {float lg=fract(uKit.w*.271+.6);float sh=lg<.45?.165:lg<.72?.21:.40;if(uKit.x<.5&&arm<.4&&p.y<sh&&p.y>.08){col=lg<.72?vec3(.88):mix(cBot,cTop,.25);if(p.y>sh-.012&&lg<.72)col=cTop;rough=.9;}
  if(arm>.5&&uKit.x<1.5){float al=length(p.yz-vec2(1.4424,sign(p.z)*.2173));if(p.z<0.&&abs(al-.485)<.011){col=vec3(.03);rough=.3;}else if(uKit.x<.5&&lg>.8&&p.z>0.&&al>.26&&al<.46){col=cBot;rough=.8;}}}
 if(p.y<.098-.12*clamp(p.x-.03,0.,.25)*step(.0,p.x)&&arm<.4||p.y<.07&&arm<.4){col=cShoe;rough=.5;if(p.y<.024)col=vec3(.93);else if(p.y<.032)col=mix(cShoe,vec3(.1),.6);else if(p.x>.03&&p.x<.12&&az<.17&&fract(p.x*46.+p.y*20.)<.3)col=vec3(.95);else if(p.x<-.06&&p.y>.07)col=cShoe*.6;}
 if(arm<.5){col*=1.-.38*smoothstep(.055,.0,az)*smoothstep(.95,.86,p.y)*smoothstep(.5,.75,p.y);col*=1.-.28*smoothstep(.13,.17,az)*smoothstep(1.2,1.36,p.y)*step(p.y,1.42);}
}
// рельеф: складки и переплетение ткани, пряди, поры
float relief(vec3 p,float arm,float eye){if(eye>.5)return 0.;bool head=p.y>1.47&&arm<.4;if(head){float h=hairF(p)*uKit.z;float s=styF();return h*(strand(p)*(s<.34?.0009:s<.72?.0042:.0032)+hn(p*26.)*.003)+(1.-h)*(hn(p*420.)*.00012+hn(p*vec3(30.,12.,30.))*.0011*smoothstep(1.58,1.49,p.y));}
 float al=length(p.yz-vec2(1.4424,sign(p.z)*.2173)),e;
 if(uKit.x>.5)e=arm>.5?smoothstep(.43,.39,al):smoothstep(.1,.14,p.y)*smoothstep(1.47,1.43,p.y);else e=arm>.5?0.:smoothstep(uKit.y,uKit.y+.03,p.y)*smoothstep(1.40,1.34,p.y)*(1.-smoothstep(.13,.15,abs(p.z))*smoothstep(1.27,1.3,p.y));
 float sk=hn(p*420.)*.00012+hn(p*vec3(30.,12.,30.))*.0011;if(e<=0.)return sk;
 float f1=hn(vec3(p.x*9.,p.y*21.+hn(p*9.)*3.,p.z*9.))*.012+hn(vec3(p.x*30.,p.y*46.+hn(p*17.)*4.,p.z*30.))*.0035,f2=hn(vec3(p.x*22.+hn(p*7.)*3.,p.y*7.,p.z*22.))*.007+hn(vec3(p.x*16.,p.y*26.,p.z*16.))*.003;
 float f=uKit.x<.5?mix(f1*.7,f2*.7,smoothstep(.95,1.05,p.y)):f1*(1.+.5*exp(-pow((p.y-.5)*9.,2.)));return mix(sk,f,e);}
`;
const texBib={};
function bib(n){if(texBib[n])return texBib[n];const c=document.createElement('canvas');c.width=128;c.height=96;const g=c.getContext('2d');g.fillStyle='#fff';g.fillRect(0,0,128,96);g.fillStyle='#2456b4';g.fillRect(0,0,128,24);g.fillStyle='#16212a';g.font='900 62px "Sofia Sans Condensed","Arial Narrow",sans-serif';g.textAlign='center';g.textBaseline='middle';g.fillText(n,64,62);const t=new T.CanvasTexture(c);t.encoding=T.sRGBEncoding;return texBib[n]=t}
const C=c=>new T.Color(c);
const FC=(window.FACES||{}).c||[],faceT=new T.Texture();faceT.encoding=T.sRGBEncoding;faceT.anisotropy=8;if(window.FACES){const F=window.FACES,go=(s,n)=>{const i=new Image();i.onload=()=>{if(n<(faceT.userData||0))return;faceT.userData=n;faceT.dispose();faceT.image=i;faceT.needsUpdate=true};i.src=s};if(F.lo)go(F.lo,1);go(F.src+(F.src.length<99?window.VQ||'':''),2)}
const STY=[.1,.75,.78,.74,.8,.1];
const GL_FACE=`
uniform sampler2D uFace;uniform float uFI;
vec3 faceTex(float id,vec2 uv){vec2 c=vec2(mod(id,6.),floor(id/6.+.001));uv=clamp(uv,vec2(.012),vec2(.988));return texture2D(uFace,vec2((c.x+uv.x)/6.,1.-(c.y+1.-uv.y)/2.)).rgb;}
float faceW(vec3 p,float arm){if(arm>.4||p.y<1.45)return 0.;float fy=p.y-uEye.x,an=atan(abs(p.z),p.x+.012);return (1.-smoothstep(.82,1.12,an))*(1.-smoothstep(.072,.1,fy))*smoothstep(-.128,-.106,fy);}
vec2 faceUV(vec3 p){return vec2(.5-p.z/.19,(p.y-uEye.x+.14)/.25);}
`;
const SKIN=['#dca07c','#d0946f','#e4b08d','#c4865f','#dfa683'],HAIR=['#2a1c14','#4a3020','#8a6234','#1a1411','#6b4a2c','#b98c50'];
function material(sex,k={}){const fi=k.face==null||!FC.length?-1:k.face%6+(sex==='f'?6:0);if(fi>=0)k={...k,skin:FC[fi][0],hair:FC[fi][1]};const s=S[sex],m=new T.MeshStandardMaterial({roughness:.7,metalness:0});
 const U={uFace:{value:faceT},uFI:{value:fi},uSty:{value:fi>=0&&sex==='m'?STY[fi]:-1},uH:{value:1.8/s.h},uEye:{value:new T.Vector2(s.eye[0]*1.8/s.h,s.eye[1]*1.8/s.h)},uKit:{value:new T.Vector4(k.type||0,k.shorts??(sex==='f'?.86:.7),k.bald?0:1,k.seed||0)},cSkin:{value:C(k.skin||SKIN[0])},cHair:{value:C(k.hair||HAIR[0])},cTop:{value:C(k.top||'#2f6fb5')},cTop2:{value:C(k.top2||'#ffffff')},cBot:{value:C(k.bot||'#16202b')},cShoe:{value:C(k.shoe||'#ff5a36')},uBib:{value:bib(k.bib||'')},uHas:{value:k.bib?1:0}};
 m.userData.U=U;m.onBeforeCompile=q=>{Object.assign(q.uniforms,U);
  q.vertexShader='attribute vec3 rest;attribute vec2 aux;varying vec3 vR;varying vec2 vX;'+GL_COMMON+q.vertexShader.replace('#include <begin_vertex>',`#include <begin_vertex>
   vR=rest*uH;vX=aux;{float hw=smoothstep(1.46,1.54,vR.y)*step(aux.x,.4);vec4 fv=fract(uKit.w*vec4(.377,.619,.853,.291)+vec4(.1,.4,.7,.2))-.5;
    float jw=smoothstep(uEye.x-.03,uEye.x-.09,vR.y),nz=exp(-dot(vec3(vR.x-.155,(vR.y-uEye.x+.03)*.8,vR.z),vec3(vR.x-.155,(vR.y-uEye.x+.03)*.8,vR.z))*2600.);
    transformed.z*=1.+hw*(fv.x*.10+jw*fv.y*.20);transformed.x+=hw*(jw*fv.z*.012*step(.05,vR.x)+nz*fv.w*.012);transformed.y+=hw*(vR.y-1.54)*fv.z*.07;transformed.z+=nz*sign(vR.z)*fv.y*.006;
    if(hw<.01&&aux.x<.3)transformed.xz*=1.+fv.x*.05;}
   {float hh=hairF(vR)*uKit.z*(1.-aux.y);float cl=0.;if(uKit.x>.5){cl=(vR.y>.1&&vR.y<1.47)?.012:0.;if(aux.x>.9)cl*=.6;}else if(vR.y<1.0&&vR.y>uKit.y-.01&&aux.x<.3)cl=.009;float sty=styF();float top=smoothstep(uEye.x+.03,uEye.x+.11,vR.y);float vol=uKit.y>.85?.011+.004*top:sty<.34?.004:sty<.72?.008+.016*top*(.55+.9*hn(vR*vec3(60.,40.,75.))):uSty>-.5?.008+.009*top:.009+.02*top+.010*top*smoothstep(-.03,.05,vR.z);if(uKit.y>.85&&vR.y>1.1&&vR.y<1.42&&aux.x<.5&&aux.y<.5){float ex=max(0.,vR.x-.095);transformed.x-=ex*.55;};transformed+=objectNormal*(hh*(vol+.004*hn(vR*46.))+cl*(.8+.9*hn(vR*vec3(11.,17.,11.)+uKit.w)));}`);
  q.fragmentShader='varying vec3 vR;varying vec2 vX;uniform vec3 cSkin,cHair,cTop,cTop2,cBot,cShoe;uniform sampler2D uBib;uniform float uHas;'+GL_COMMON+GL_FACE+GL_PAINT+q.fragmentShader.replace('#include <color_fragment>',`#include <color_fragment>
 float pr;float isSk=0.;{vec3 c;paint(vR,vX.x,vX.y,cSkin,cHair,cTop,cTop2,cBot,cShoe,c,pr);if(uHas>.5&&abs(vR.z)<.1&&vR.y>1.1&&vR.y<1.25&&vX.x<.3){vec2 u=vec2(vR.x>0.?.5-vR.z/.2:.5+vR.z/.2,(vR.y-1.1)/.15);c=texture2D(uBib,u).rgb;pr=.8;}{float fw=uFI>-.5?faceW(vR,vX.x):0.;if(fw>0.){vec3 ft=faceTex(uFI,faceUV(vR));c=mix(c,ft,fw);pr=mix(pr,vX.y>.5?.18:.58,fw);}}isSk=smoothstep(.16,.05,distance(normalize(c+.001),normalize(cSkin)));diffuseColor.rgb=c;}`).replace('#include <lights_fragment_end>',`#include <lights_fragment_end>
#if NUM_DIR_LIGHTS > 0
{float nl=dot(normal,directionalLights[0].direction);float wr=smoothstep(-.35,.05,nl)*(1.-smoothstep(.05,.45,nl));reflectedLight.directDiffuse+=diffuseColor.rgb*directionalLights[0].color*vec3(.07,.022,.014)*wr*isSk;}
#endif`).replace('#include <roughnessmap_fragment>','float roughnessFactor=pr;').replace('#include <normal_fragment_maps>',`#include <normal_fragment_maps>
  #ifndef LOWREL
  {float d=length(vViewPosition);if(d<16.){float h=relief(vR,vX.x,vX.y);if(uFI>-.5)h*=1.-.93*faceW(vR,vX.x);vec3 sx=dFdx(-vViewPosition),sy=dFdy(-vViewPosition),r1=cross(sy,normal),r2=cross(normal,sx);float dt=dot(sx,r1);vec3 gr=sign(dt)*(dFdx(h)*r1+dFdy(h)*r2);normal=normalize(mix(normal,normalize(abs(dt)*normal-gr*1.15),smoothstep(15.,7.,d)));}}
  #endif`)};
 if(k.low)m.defines={...m.defines,LOWREL:1};m.customProgramCacheKey=()=>'human'+(k.low?1:0);return m}

/* ---------- человек ---------- */
const tq=new T.Quaternion(),tq2=new T.Quaternion(),tq3=new T.Quaternion(),tv=new T.Vector3(),tv2=new T.Vector3();
const qa=(q,ax,d)=>q.setFromAxisAngle(ax,d*D);
const DEF={B:0,Bt:0,Br:0,hp:0,hy:0,hr:0,sp:0,st:0,ss:0,nk:0,Lf:0,La:6,Lr:0,Le:12,Rf:0,Ra:6,Rr:0,Re:12,lh:0,la:0,lr:0,lk:0,lf:0,lt:0,rh:0,ra:0,rr:0,rk:0,rf:0,rt:0,y:null},KEYS=Object.keys(DEF).filter(k=>k!=='y');
class Human{
 constructor(sex='m',kit={},lod=0){if(kit.face!=null&&FC.length)kit={...kit,hair:FC[kit.face%6+(sex==='f'?6:0)][1]};this.sex=sex;this.s=S[sex];this.mat=material(sex,kit);this.matLo=material(sex,{...kit,low:1});this.kl=lod;this.root=new T.Group();this.body=new T.Group();this.root.add(this.body);
  this.b=BN.map(()=>new T.Bone());const J=this.s.J;BN.forEach((n,i)=>{const p=PAR[i];if(p<0){this.b[i].position.set(0,0,0);this.body.add(this.b[i])}else{this.b[i].position.copy(J[i]).sub(J[p]);this.b[p].add(this.b[i])}});
  const inv=J.map(j=>new T.Matrix4().makeTranslation(-j.x,-j.y,-j.z));this.sk=new T.Skeleton(this.b,inv);
  this.mesh=new T.SkinnedMesh(this.s.lod[lod],this.mat);this.mesh.bind(this.sk,new T.Matrix4());this.mesh.frustumCulled=false;this.mesh.castShadow=true;this.mesh.receiveShadow=true;this.root.add(this.mesh);
  this.hipY=J[0].y;this.p={...DEF};
  if(sex==='f'&&!kit.short&&(kit.seed||0)%1>.62){const g=new T.SphereGeometry(.036,16,12),p=g.attributes.position;for(let i=0;i<p.count;i++){const k=1+.07*Math.sin(p.getY(i)*260+p.getZ(i)*160);p.setXYZ(i,p.getX(i)*.8*k,p.getY(i)*k,p.getZ(i)*k)}g.computeVertexNormals();const o=new T.Mesh(g,new T.MeshStandardMaterial({color:C(kit.hair||HAIR[0]),roughness:.6}));o.castShadow=true;o.position.set(-.096,.112,0);this.b[4].add(o)}else if(sex==='f'&&!kit.short){this.tail=new T.Group();const g=new T.CylinderGeometry(.022,.006,.27,7,5);g.translate(0,-.135,0);const m=new T.MeshStandardMaterial({color:C(kit.hair||HAIR[0]),roughness:.7}),o=new T.Mesh(g,m);o.castShadow=true;this.tail.add(o);this.tail.position.set(-.115,.115,0);this.b[4].add(this.tail)}
 }
 // поза: углы относительно корпуса; ноги не зависят от наклона таза
 set(p){const b=this.b,q0=this.s.q0,iv=this.s.inv,o=this.p;for(const k of KEYS)o[k]=p[k]??DEF[k];
  this.body.quaternion.copy(p.Q||tq.set(0,0,0,1)).multiply(qa(tq,Y,o.Bt)).multiply(qa(tq,X,o.Br)).multiply(qa(tq,Z,-o.B));
  b[0].quaternion.copy(qa(tq,Y,o.hy)).multiply(qa(tq2,X,o.hr)).multiply(qa(tq3,Z,-o.hp));const hi=this._hi=(this._hi||new T.Quaternion()).copy(b[0].quaternion).invert();
  for(const i of[1,2])b[i].quaternion.copy(qa(tq,Y,o.st/2)).multiply(qa(tq2,X,o.ss/2)).multiply(qa(tq3,Z,-o.sp/2));
  b[3].quaternion.copy(qa(tq,Z,-o.nk*.4)).multiply(qa(tq2,Y,-(o.st+o.hy)*.45));b[4].quaternion.copy(qa(tq,Z,-o.nk*.6)).multiply(qa(tq2,Y,-(o.st+o.hy)*.45));
  const arm=(s,c,f,a,r,e)=>{const g=s==='L'?1:-1;b[c].quaternion.copy(qa(tq,X,g*clamp((Math.abs(f)+a-60)*.22,0,28)));const ci=tq3.copy(b[c].quaternion).invert();
   b[c+1].quaternion.copy(ci).multiply(qa(tq,X,g*a)).multiply(qa(tq,Z,f)).multiply(qa(tq,Y,g*-r)).multiply(q0['ua'+s]);
   b[c+2].quaternion.copy(iv['ua'+s]).multiply(qa(tq,Z,e)).multiply(q0['fa'+s]);b[c+3].quaternion.copy(qa(tq,Z,0))};
  arm('L',5,o.Lf,o.La,o.Lr,o.Le);arm('R',9,o.Rf,o.Ra,o.Rr,o.Re);
  const leg=(s,c,h,a,r,k,f,t)=>{const g=s==='L'?1:-1;b[c].quaternion.copy(hi).multiply(qa(tq,X,g*a)).multiply(qa(tq,Z,h)).multiply(qa(tq,Y,g*r)).multiply(q0['th'+s]);
   b[c+1].quaternion.copy(iv['th'+s]).multiply(qa(tq,Z,-k)).multiply(q0['sh'+s]);b[c+2].quaternion.copy(iv['sh'+s]).multiply(qa(tq,Z,f)).multiply(q0['ft'+s]);b[c+3].quaternion.copy(qa(tq,Z,t))};
  leg('L',13,o.lh,o.la,o.lr,o.lk,o.lf,o.lt);leg('R',17,o.rh,o.ra,o.rr,o.rk,o.rf,o.rt);
  this.body.position.y=p.y??this.hipY;if(this.tail)this.tail.rotation.z=clamp((this.sway||0),-.2,1.5);return this}
 detail(d){const l=Math.max(this.kl,d>24?2:d>9?1:0);if(l!==this.cl){this.cl=l;this.mesh.geometry=this.s.lod[l];}const m=d>13?this.matLo:this.mat;if(this.mesh.material!==m)this.mesh.material=m}
 // обратная кинематика конечности в координатах root: t цель (голеностоп или кисть), pole куда смотрит сустав, s: 1 колено, -1 локоть
 fk(i){const P=[];while(i>=0){P.unshift(i);i=PAR[i]}const p=this.body.position.clone(),q=this.body.quaternion.clone();for(const k of P){p.add(tv.copy(this.b[k].position).applyQuaternion(q));q.multiply(this.b[k].quaternion)}return{p,q}}
 limb(n,t,pole,w=1,foot){const c=BN.indexOf(n),leg=n[0]==='t',s=n.slice(-1),b=this.b,q0=this.s.q0,A=this.fk(c).p,pq=this.fk(PAR[c]).q,L1=b[c+1].position.length(),L2=b[c+2].position.length(),u=new T.Vector3().copy(t).sub(A),d=clamp(u.length(),.12,(L1+L2)*.998),k=Math.acos(clamp((d*d-L1*L1-L2*L2)/(2*L1*L2),-1,1)),hh=Math.atan2(L2*Math.sin(k),L1+L2*Math.cos(k)),g=leg?1:-1;
  const y=u.normalize().negate(),x=pole.clone().multiplyScalar(g);x.addScaledVector(y,-x.dot(y)).normalize();const B=new T.Quaternion().setFromRotationMatrix(new T.Matrix4().makeBasis(x,y,new T.Vector3().crossVectors(x,y))),R=B.multiply(qa(new T.Quaternion(),Z,g*hh/D)),W1=R.clone().multiply(q0[(leg?'th':'ua')+s]),R2=R.clone().multiply(qa(new T.Quaternion(),Z,-g*k/D)),W2=R2.clone().multiply(q0[(leg?'sh':'fa')+s]);
  const put=(i,par,W)=>{const l=par.clone().invert().multiply(W);w<1?b[i].quaternion.slerp(l,w):b[i].quaternion.copy(l)};put(c,pq,W1);put(c+1,W1,W2);
  if(foot){const W3=qa(new T.Quaternion(),Y,foot[0]).multiply(qa(new T.Quaternion(),Z,foot[1])).multiply(q0['ft'+s]);put(c+2,W2,W3);b[c+3].quaternion.slerp(qa(new T.Quaternion(),Z,Math.max(0,-foot[1])*.7),w)}else if(!leg)b[c+2].quaternion.slerp(qa(new T.Quaternion(),Z,this.wr||0),w);return this}
 bone(n,out=new T.Vector3()){this.root.updateMatrixWorld(true);return this.b[BN.indexOf(n)].getWorldPosition(out)}
 // поставить на опору: нижняя точка стоп на высоту h (мир)
 ground(h=0){this.root.updateMatrixWorld(true);let m=1e9;for(const [n,r] of[['ftL',.075],['ftR',.075],['toL',.034],['toR',.034]]){this.b[BN.indexOf(n)].getWorldPosition(tv);m=Math.min(m,tv.y-r)}for(const n of['ftL','ftR']){const b=this.b[BN.indexOf(n)];tv.set(-.055,-.045,0).applyMatrix4(b.matrixWorld);m=Math.min(m,tv.y-.028)}this.body.position.y+=h-m;return this}
 at(x,y,z,yaw=0){this.root.position.set(x,y,z);this.root.rotation.set(0,yaw,0);return this}
}
/* запечь позу в обычную сетку */
function bake(sex,pose,lod=1){const h=new Human(sex,{short:1},lod);h.set(pose);if(pose.y==null)h.ground(0);h.root.updateMatrixWorld(true);h.sk.update();const g=S[sex].lod[lod].clone(),P=g.attributes.position,N=g.attributes.normal,n=P.count,v=new T.Vector3(),w=new T.Vector3(),m=h.mesh,si=g.attributes.skinIndex,sw=g.attributes.skinWeight,M=new T.Matrix4(),r=new T.Vector3(),a=new T.Vector3();
 const mats=h.b.map((b,i)=>new T.Matrix4().multiplyMatrices(b.matrixWorld,h.sk.boneInverses[i]));
 for(let i=0;i<n;i++){v.fromBufferAttribute(P,i);w.fromBufferAttribute(N,i);r.set(0,0,0);a.set(0,0,0);for(let k=0;k<4;k++){const q=sw.array[i*4+k];if(!q)continue;const mm=mats[si.array[i*4+k]];r.addScaledVector(tv.copy(v).applyMatrix4(mm),q);a.addScaledVector(tv.copy(w).transformDirection(mm),q)}P.setXYZ(i,r.x,r.y,r.z);a.normalize();N.setXYZ(i,a.x,a.y,a.z)}
 g.deleteAttribute('skinIndex');g.deleteAttribute('skinWeight');g.computeBoundingSphere();return g}

/* ---------- ключевые позы ---------- */
function keys(K){const ts=K.map(k=>k[0]),all={};for(const k of KEYS.concat('y','x','z')){if(!K.some(q=>q[1][k]!=null))continue;let last=null;const v=K.map(q=>{if(q[1][k]!=null)last=q[1][k];return last??K.find(z=>z[1][k]!=null)[1][k]});const n=v.length,m=v.map((_,i)=>i===0||i===n-1?0:((v[i]-v[i-1])*(v[i+1]-v[i])<=0?0:(v[i+1]-v[i-1])/(ts[i+1]-ts[i-1])));all[k]={v,m}}
 return t=>{let i=0;while(i<ts.length-2&&t>ts[i+1])i++;const d=ts[i+1]-ts[i],u=clamp((t-ts[i])/d,0,1),u2=u*u,u3=u2*u,o={};for(const k in all){const{v,m}=all[k];o[k]=(2*u3-3*u2+1)*v[i]+(u3-2*u2+u)*d*m[i]+(3*u2-2*u3)*v[i+1]+(u3-u2)*d*m[i+1]}return o}}
const blend=(a,b,k)=>{const o={};for(const q of KEYS)o[q]=lerp(a[q]??DEF[q],b[q]??DEF[q],k);if(a.y!=null&&b.y!=null)o.y=lerp(a.y,b.y,k);return o};
const curve=pts=>{const n=pts.length,m=pts.map((p,i)=>i===0?(pts[1][1]-p[1])/(pts[1][0]-p[0]):i===n-1?(p[1]-pts[i-1][1])/(p[0]-pts[i-1][0]):(pts[i+1][1]-pts[i-1][1])/(pts[i+1][0]-pts[i-1][0]));return x=>{if(x<=pts[0][0])return pts[0][1];if(x>=pts[n-1][0])return pts[n-1][1];let i=0;while(x>pts[i+1][0])i++;const d=pts[i+1][0]-pts[i][0],u=(x-pts[i][0])/d,u2=u*u,u3=u2*u;return(2*u3-3*u2+1)*pts[i][1]+(u3-2*u2+u)*d*m[i]+(3*u2-2*u3)*pts[i+1][1]+(u3-u2)*d*m[i+1]}};
const tab=(xs,ys)=>v=>{if(v<=xs[0])return ys[0];for(let i=1;i<xs.length;i++)if(v<=xs[i])return lerp(ys[i-1],ys[i],(v-xs[i-1])/(xs[i]-xs[i-1]));return ys[ys.length-1]};

/* ---------- бег и ходьба: опорная нога по обратной кинематике, маховая по кривым углов ---------- */
const VV=[2,3.5,5,6.5,8,9.5,10.5],fF=tab(VV,[2.6,2.8,3.05,3.35,3.95,4.4,4.6]),fC=tab(VV,[.29,.225,.18,.148,.118,.1,.093]),fK=tab(VV,[72,92,108,118,126,130,130]),fH=tab(VV,[26,36,47,57,68,76,78]),fArm=tab(VV,[22,28,34,42,55,64,66]);
const ik=(s,ax,ay)=>{const L=s.L1+s.L2,d=Math.min(Math.hypot(ax,ay),L*.9985),k=Math.acos(clamp((s.L1**2+s.L2**2-d*d)/(2*s.L1*s.L2),-1,1)),g=Math.acos(clamp((s.L1**2+d*d-s.L2**2)/(2*s.L1*d),-1,1));return[(Math.atan2(ax,-ay)+g)/D,(Math.PI-k)/D]};
const stepF=v=>fF(v);
function gait(sex,v,ph,o={}){const s=S[sex],k=s.h/1.8,walk=o.walk,f=o.f||(walk?(v>2.5?3.2:1.9):fF(v)*(sex==='f'?1.07:1)),Tc=2/f,tc=walk?Tc*(v>2.5?.505:.6):(o.tc||fC(v)*(sex==='f'?.93:1)),du=Math.min(tc/Tc,.62),tr=v*tc,bias=o.bias??(walk?(v>2.5?.56:.55):.45),a=tr*bias,b=tr-a;
 const lean=o.lean??(walk?(v>2.5?3:2):tab(VV,[4,5,6,6,5.5,5,4.5])(v)),race=walk&&v>2.5;
 // угол стопы в опоре: + носок вверх
 const fp=race?curve([[0,24],[.12,5],[.25,0],[.55,0],[.8,-22],[1,-48]]):walk?curve([[0,18],[.15,0],[.55,0],[.8,-18],[1,-45]]):v>7||o.fore?curve([[0,-9],[.25,-5],[.5,-12],[.8,-38],[1,-62]]):curve([[0,7],[.14,0],[.5,-2],[.8,-28],[1,-56]]);
 const ank=(u)=>{const p=fp(u)*D,bx=a-tr*u,by=s.by,vx=-s.ball,vy=s.ank-s.by,c=Math.cos(p),n=Math.sin(p);let x=bx+(vx*c-vy*n),y=by+(vx*n+vy*c);if(p>0){const hx=-.05,x0=a-tr*u-s.ball;x=x0+0;y=s.ank+Math.sin(p)*.055}return[x,y]};
 const E=ank(1),L=(s.L1+s.L2);const yT=E[1]+Math.sqrt(Math.max(.05,(L*.997)**2-(E[0]+.012)**2)),A0=ank(0),yC=A0[1]+Math.sqrt(Math.max(.05,(L*(race?.9985:.975))**2-A0[0]**2));let yc=Math.min(yT,yC,s.hip+.02);if(o.hip)yc=Math.min(yc,o.hip);
 const tf=Math.max(0,Tc/2-tc),rise=9.81*tf*tf/8,dip=race?-.03:walk?-.022:tab(VV,[.05,.055,.055,.05,.04,.032,.03])(v);
 const st=((ph*2)%1+1)%1,ud=du*2,yy=st<ud||ud>=1?yc-dip*Math.sin(Math.PI*Math.min(1,st/Math.min(1,ud))):yc+rise*4*((st-ud)/(1-ud))*(1-(st-ud)/(1-ud));
 const P={y:yy},yaw=race?16:walk?6:tab(VV,[5,6,7,8,9,10,10])(v),hz=s.hz,hxF=q=>-hz*Math.sin(yaw*D*Math.cos(2*Math.PI*(q-.2)));
 const yAt=q=>{const w=((q*2)%1+1)%1;return w<ud||ud>=1?yc-dip*Math.sin(Math.PI*Math.min(1,w/Math.min(1,ud))):yc+rise*4*((w-ud)/(1-ud))*(1-(w-ud)/(1-ud))};
 const leg=q=>{q=((q%1)+1)%1;if(q<du){const u=q/du,[x,y]=ank(u),[h,kn]=ik(s,x-hxF(q),y-yy);const fa=fp(u);return{h,k:kn,f:fa-(h-kn),t:fa<0?-fa*.92:0}}
  const u=(q-du)/(1-du),[h0,k0]=ik(s,E[0]-hxF(du),E[1]-yAt(du)),[h1,k1]=ik(s,A0[0]-hxF(1),A0[1]-yAt(1)),K=race?52:walk?62:(o.knee||fK(v)),H=race?24:walk?26:(o.lift||fH(v));
  const h=curve([[0,h0],[.12,h0+3],[.32,lerp(h0,H,.62)],[.58,H],[.84,lerp(H,h1,.35)],[1,h1]])(u),kn=curve([[0,k0],[.14,k0+(K-k0)*.42],[.32,K],[.5,K*.97],[.66,K*.72],[.83,K*.36],[.94,Math.max(k1+3,K*.16)],[1,k1]])(u);
  const f0=fp(1)-(h0-k0),f1=fp(0)-(h1-k1);return{h,k:kn,f:curve([[0,f0],[.18,-12],[.45,4],[.8,7],[1,f1]])(u),t:u<.12?-fp(1)*.9*(1-u/.12):0}};
 const l=leg(ph),r=leg(ph+.5),c=Math.cos(2*Math.PI*(ph-.2)),am=o.arm??(race?34:walk?20:fArm(v));
 Object.assign(P,{lh:l.h,lk:l.k,lf:l.f,lt:l.t,rh:r.h,rk:r.k,rf:r.f,rt:r.t});
 P.hy=yaw*Math.cos(2*Math.PI*(ph-.2));P.hr=(race?7:3.5)*Math.sin(2*Math.PI*(ph-.02));P.hp=lean*.6;P.sp=lean*.4+(race?-2:2);P.nk=-lean*.8-(o.head||0);P.st=-P.hy*2.1;P.ss=-P.hr*1.2;
 const el=race?88:walk?24:tab(VV,[88,92,96,96,92,88,86])(v),eo=walk&&!race?8:tab(VV,[5,7,9,12,20,28,30])(v),m0=race?-6:walk?0:tab(VV,[-6,-5,-3,-1,0,2,2])(v);
 P.Lf=m0+am*c;P.Rf=m0-am*c;P.Le=el+eo*(c>0?c:c*.55);P.Re=el+eo*(c<0?-c:-c*.55);P.La=race?14:10;P.Ra=P.La;P.Lr=race?38:walk?10:26-6*c;P.Rr=race?38:walk?10:26+6*c;
 P.la=race?-4:-2.5;P.ra=P.la;return P}

return{Human,bake,gait,keys,blend,curve,tab,stepF,material,S,SKIN,HAIR,BN,sm,lerp,clamp,DEF,GL_COMMON,GL_PAINT,bib,D}};
