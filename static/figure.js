// Sensor-driven 3D athlete (Three.js). NOT skeleton tracking: the pose is chosen by the exercise and ONE number
// computed from the measured distance and the station's calibration:
//   repetition exercises (pushup, squat): p = (d - cal_a) / (cal_b - cal_a), 0 = start position, 1 = full depth
//   position exercises (plank, hang): inPos = cal_a <= d <= cal_b, plus the offset of d inside that band
// Nothing else moves the figure. No measurement -> the figure freezes and turns grey.
//
// Anatomy: joint positions are solved in world space for every frame (hands and feet stay on the floor / holds,
// two-bone IK for elbows and knees), then tapered limb meshes are placed between the joints.
// Coordinates: x = athlete's left, y = up, z = athlete's front when standing. Units: metres (~1.75 m athlete).
import * as THREE from "./three.module.min.js";

const D2R=Math.PI/180;
const lerp=(a,b,t)=>a+(b-a)*t;
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
const V=(x,y,z)=>new THREE.Vector3(x,y,z);
const LEN={ua:.30,fa:.27,th:.44,sh:.43,torso:.50,shW:.19,hipW:.10};
const UP=V(0,1,0);

// Two-bone IK: elbow/knee position for root A, end T, lengths l1,l2; pole = side the joint bends towards.
function ik(A,T,l1,l2,pole){
  const d0=T.clone().sub(A),d=clamp(d0.length(),Math.abs(l1-l2)+1e-3,l1+l2-1e-4),dir=d0.normalize();
  const a=(l1*l1-l2*l2+d*d)/(2*d),h=Math.sqrt(Math.max(0,l1*l1-a*a));
  const perp=pole.clone().sub(dir.clone().multiplyScalar(pole.dot(dir)));
  if(perp.lengthSq()<1e-8)perp.copy(UP);perp.normalize();
  return {mid:A.clone().add(dir.clone().multiplyScalar(a)).add(perp.multiplyScalar(h)),end:A.clone().add(dir.multiplyScalar(d))};
}
const side=(v,s)=>V(v.x*s,v.y,v.z);
function limbs(J,poleArm,poleLeg){   // fill elbows/knees from shoulders/hands and hips/ankles
  for(const [k,s] of [["L",1],["R",-1]]){
    const a=ik(J["sh"+k],J["wr"+k],LEN.ua,LEN.fa,side(poleArm,s));J["el"+k]=a.mid;J["wr"+k]=a.end;
    const l=ik(J["hp"+k],J["an"+k],LEN.th,LEN.sh,side(poleLeg,s));J["kn"+k]=l.mid;J["an"+k]=l.end;
  }
  return J;
}
// Build symmetric joints from mid-line points (shoulder mid, hip mid) and a lateral width.
function base(shMid,hipMid){
  return {shL:shMid.clone().add(V(LEN.shW,0,0)),shR:shMid.clone().add(V(-LEN.shW,0,0)),
          hpL:hipMid.clone().add(V(LEN.hipW,0,0)),hpR:hipMid.clone().add(V(-LEN.hipW,0,0))};
}
function headFrom(J,look=0){   // neck + head continue the spine; look tilts the head forward (rad)
  const sm=J.shL.clone().add(J.shR).multiplyScalar(.5),hm=J.hpL.clone().add(J.hpR).multiplyScalar(.5);
  const up=sm.clone().sub(hm).normalize(),lat=J.shL.clone().sub(J.shR).normalize(),front=lat.clone().cross(up).normalize();
  const dir=up.clone().multiplyScalar(Math.cos(look)).add(front.clone().multiplyScalar(Math.sin(look)));
  J.neck=sm.clone().add(up.clone().multiplyScalar(.07));J.head=J.neck.clone().add(dir.multiplyScalar(.13));
  return J;
}

// ---- poses (one scalar each) ----
const TOE_Z=-.83,ANK_Y=.10,BODY=LEN.th+LEN.sh+LEN.torso;
const pushTopS=.60,thTop=Math.asin((pushTopS-ANK_Y)/BODY),HAND_Z=TOE_Z+BODY*Math.cos(thTop)+.03;
function pushup(p){
  const hs=lerp(pushTopS,.16,p),th=Math.asin((hs-ANK_Y)/BODY),b=V(0,Math.sin(th),Math.cos(th));
  const ank=V(0,ANK_Y,TOE_Z),hip=ank.clone().add(b.clone().multiplyScalar(LEN.th+LEN.sh)),sh=ank.clone().add(b.clone().multiplyScalar(BODY));
  const J=base(sh,hip);
  for(const [k,s] of [["L",1],["R",-1]]){
    J["wr"+k]=V(.25*s,.035,HAND_Z);J["an"+k]=V(.09*s,ANK_Y,TOE_Z);J["to"+k]=V(.09*s,.015,TOE_Z+.05);
  }
  limbs(J,V(.9,.5,-.7),V(0,1,0));
  return headFrom(J,.25);
}
function squat(p){
  const hip=V(0,lerp(.93,.47,p),lerp(-.02,-.25,p)),lean=lerp(4,42,p)*D2R;
  const sh=hip.clone().add(V(0,Math.cos(lean),Math.sin(lean)).multiplyScalar(LEN.torso));
  const J=base(sh,hip),arm=lerp(12,88,p)*D2R,ad=V(0,-Math.cos(arm),Math.sin(arm)).multiplyScalar(.55);
  for(const [k,s] of [["L",1],["R",-1]]){
    J["an"+k]=V(.16*s,.08,0);J["to"+k]=V(.21*s,.02,.17);J["wr"+k]=J["sh"+k].clone().add(ad).add(V(-.03*s,0,0));
  }
  limbs(J,V(.3,-1,-.3),V(.35,0,1));
  return headFrom(J,lerp(.05,-.45,p));   // head stays level while the torso leans
}
function plank(band){   // forearm plank, elbows under shoulders; band: chest height inside the calibrated band
  const sh=V(0,.35,.45),ankZ=.45-Math.sqrt(BODY*BODY-.25*.25);
  const J=base(sh,V(0,0,0));
  const ank=V(0,ANK_Y,ankZ),b=sh.clone().sub(ank).normalize(),hip=ank.clone().add(b.multiplyScalar(LEN.th+LEN.sh));hip.y+=.045*band;
  Object.assign(J,base(sh,hip));
  for(const [k,s] of [["L",1],["R",-1]]){
    J["el"+k]=V(.17*s,.05,.46);J["wr"+k]=V(.11*s,.04,.72);
    J["an"+k]=V(.09*s,ANK_Y,ankZ);J["to"+k]=V(.09*s,.015,ankZ+.05);
    J["kn"+k]=J["hp"+k].clone().lerp(J["an"+k],.5);
  }
  return headFrom(J,.3);
}
function kneel(){   // resting between plank holds
  const hip=V(0,.50,-.02),sh=hip.clone().add(V(0,.49,.08)),J=base(sh,hip);
  for(const [k,s] of [["L",1],["R",-1]]){
    J["kn"+k]=V(.11*s,.06,0);J["an"+k]=V(.11*s,.07,-.42);J["to"+k]=V(.11*s,.02,-.55);
    J["wr"+k]=J["sh"+k].clone().add(V(.03*s,-.54,.06));
  }
  for(const [k,s] of [["L",1],["R",-1]]){const a=ik(J["sh"+k],J["wr"+k],LEN.ua,LEN.fa,V(0,0,-1));J["el"+k]=a.mid;J["wr"+k]=a.end}
  return headFrom(J,0);
}
const HOLD_Y=2.22,HOLD_Z=.09;
function hang(band){   // hanging from the board, feet off the floor; band: small body swing
  const sh=V(0,HOLD_Y-.555,.03+.02*band),hip=V(0,sh.y-LEN.torso,.0+.05*band),J=base(sh,hip);
  for(const [k,s] of [["L",1],["R",-1]]){
    J["wr"+k]=V(.21*s,HOLD_Y,HOLD_Z);J["an"+k]=hip.clone().add(V(.09*s,-.84,.02));J["to"+k]=J["an"+k].clone().add(V(0,-.05,.13));
  }
  limbs(J,V(1,0,-.6),V(0,0,1));
  return headFrom(J,-.12);
}
function stand(){
  const hip=V(0,.93,0),sh=V(0,1.43,.02),J=base(sh,hip);
  for(const [k,s] of [["L",1],["R",-1]]){
    J["an"+k]=V(.12*s,.08,0);J["to"+k]=V(.14*s,.02,.17);J["wr"+k]=J["sh"+k].clone().add(V(.05*s,-.55,.03));
  }
  limbs(J,V(0,0,-1),V(0,0,1));
  return headFrom(J,0);
}
function mixJ(A,B,t){const o={};for(const k in A)o[k]=A[k].clone().lerp(B[k],t);return o}

// Camera presets: az 0 = pure side view from the athlete's left, 90 = front. el = elevation (deg).
const CAM={pushup:{az:28,el:14,dist:3.0,t:V(0,.32,-.15)},plank:{az:28,el:14,dist:3.0,t:V(0,.28,-.15)},
           squat:{az:40,el:9,dist:3.9,t:V(0,.86,-.08)},hang:{az:-58,el:4,dist:4.6,t:V(0,1.3,.05)}};

export class Figure{
  constructor(canvas,{accent="#5ab0ff"}={}){
    this.canvas=canvas;
    const r=this.renderer=new THREE.WebGLRenderer({canvas,antialias:true,alpha:true,preserveDrawingBuffer:true});
    r.setPixelRatio(Math.min(2,window.devicePixelRatio||1));r.shadowMap.enabled=true;r.shadowMap.type=THREE.PCFSoftShadowMap;
    r.outputColorSpace=THREE.SRGBColorSpace;
    this.scene=new THREE.Scene();this.scene.fog=new THREE.Fog(0x0b1015,6,12);
    this.camera=new THREE.PerspectiveCamera(36,1,0.05,40);
    this.scene.add(new THREE.HemisphereLight(0xdbe8ff,0x1a2026,.9));
    const key=new THREE.DirectionalLight(0xffffff,2.0);key.position.set(2.5,4.5,3);key.castShadow=true;
    key.shadow.mapSize.set(1024,1024);Object.assign(key.shadow.camera,{left:-2.5,right:2.5,top:3,bottom:-1.5,near:.5,far:12});key.shadow.bias=-.0005;
    this.scene.add(key);
    const rim=new THREE.DirectionalLight(new THREE.Color(accent),.9);rim.position.set(-3,2.5,-3);this.scene.add(rim);
    // floor + subtle grid
    const floor=new THREE.Mesh(new THREE.CircleGeometry(4,64),new THREE.MeshStandardMaterial({color:0x121a20,roughness:.95}));
    floor.rotation.x=-Math.PI/2;floor.receiveShadow=true;this.scene.add(floor);
    const grid=new THREE.GridHelper(6,24,0x22313a,0x18242b);grid.position.y=.001;this.scene.add(grid);
    // materials
    this.accent=new THREE.Color(accent);this.grey=new THREE.Color(0x56636a);
    this.mJersey=new THREE.MeshStandardMaterial({color:accent,roughness:.6});
    this.mSkin=new THREE.MeshStandardMaterial({color:0xd3dde2,roughness:.55});
    this.mShorts=new THREE.MeshStandardMaterial({color:0x2c3a44,roughness:.7});
    this.mShoe=new THREE.MeshStandardMaterial({color:0x1c262d,roughness:.5});
    this.buildBody();this.buildProps();
    this.sensor=new THREE.Mesh(new THREE.BoxGeometry(.12,.035,.07),new THREE.MeshStandardMaterial({color:0x1f9e72,roughness:.4}));
    this.sensor.castShadow=true;this.scene.add(this.sensor);
    this.beam=new THREE.Mesh(new THREE.CylinderGeometry(.01,.045,1,16,1,true),new THREE.MeshBasicMaterial({color:0x4fd1a5,transparent:true,opacity:.28,depthWrite:false}));
    this.scene.add(this.beam);
    this.state={exercise:"pushup",p:0,inPos:false,band:0,ok:false,d:null};
    this.sm={p:0,s:0,band:0};          // smoothed inputs (short smoothing only, never invented motion)
    this.cam={...CAM.pushup,t:CAM.pushup.t.clone()};this.user={az:0,el:0};
    this.bindDrag();this.resize();this.frame(0);
  }
  bone(r1,r2,mat){const m=new THREE.Mesh(new THREE.CylinderGeometry(r2,r1,1,14),mat);m.castShadow=true;this.scene.add(m);return m}
  ball(r,mat,sx=1,sy=1,sz=1){const m=new THREE.Mesh(new THREE.SphereGeometry(r,18,14),mat);m.scale.set(sx,sy,sz);m.castShadow=true;this.scene.add(m);return m}
  buildBody(){
    const B=this.b={};
    // torso: chest, abdomen, pelvis ellipsoids in one group oriented by the spine
    const t=B.torso=new THREE.Group();t.matrixAutoUpdate=false;this.scene.add(t);
    const add=(r,sx,sy,sz,y,mat)=>{const m=new THREE.Mesh(new THREE.SphereGeometry(r,22,16),mat);m.scale.set(sx,sy,sz);m.position.y=y;m.castShadow=true;t.add(m);return m};
    add(1,.18,.17,.115,.37,this.mJersey);add(1,.145,.15,.10,.19,this.mJersey);add(1,.155,.11,.105,.02,this.mShorts);
    B.neck=this.bone(.045,.05,this.mSkin);B.head=this.ball(.105,this.mSkin,.92,1.08,1);
    B.face=new THREE.Mesh(new THREE.BoxGeometry(.11,.035,.03),new THREE.MeshStandardMaterial({color:0x10171c,roughness:.3}));this.scene.add(B.face);
    for(const k of ["L","R"]){
      B["ua"+k]=this.bone(.052,.042,this.mJersey);B["fa"+k]=this.bone(.04,.031,this.mSkin);
      B["th"+k]=this.bone(.078,.056,this.mShorts);B["sh"+k]=this.bone(.054,.038,this.mSkin);
      B["jS"+k]=this.ball(.055,this.mJersey);B["jE"+k]=this.ball(.041,this.mSkin);B["jK"+k]=this.ball(.057,this.mSkin);
      B["hand"+k]=this.ball(.045,this.mSkin,.8,1.2,.55);B["foot"+k]=new THREE.Mesh(new THREE.BoxGeometry(.09,.07,1),this.mShoe);
      B["foot"+k].castShadow=true;this.scene.add(B["foot"+k]);
    }
  }
  buildProps(){
    const P=this.props={};
    P.mat=new THREE.Mesh(new THREE.BoxGeometry(.75,.012,1.9),new THREE.MeshStandardMaterial({color:0x1c3b35,roughness:.9}));
    P.mat.position.set(0,.006,-.2);P.mat.receiveShadow=true;this.scene.add(P.mat);
    const wood=new THREE.MeshStandardMaterial({color:0x8a6a48,roughness:.7});
    P.hang=new THREE.Group();this.scene.add(P.hang);
    const wall=new THREE.Mesh(new THREE.BoxGeometry(1.6,2.9,.06),new THREE.MeshStandardMaterial({color:0x1a242b,roughness:.9}));wall.position.set(0,1.45,.2);wall.receiveShadow=true;
    const board=new THREE.Mesh(new THREE.BoxGeometry(.72,.16,.07),wood);board.position.set(0,HOLD_Y+.05,.14);board.castShadow=true;
    const lip=new THREE.Mesh(new THREE.BoxGeometry(.66,.025,.05),wood);lip.position.set(0,HOLD_Y-.015,.1);
    P.hang.add(wall,board,lip);
  }
  seg(m,A,B,len){   // place a unit-length bone between two points
    const d=B.clone().sub(A),l=d.length()||1e-4;m.position.copy(A).add(B).multiplyScalar(.5);
    m.quaternion.setFromUnitVectors(UP,d.divideScalar(l));m.scale.set(1,len??l,1);
  }
  pose(J){
    const B=this.b,sm=J.shL.clone().add(J.shR).multiplyScalar(.5),hm=J.hpL.clone().add(J.hpR).multiplyScalar(.5);
    const up=sm.clone().sub(hm),tl=up.length();up.normalize();
    const x=J.shL.clone().sub(J.shR).add(J.hpL.clone().sub(J.hpR)).normalize(),z=x.clone().cross(up).normalize();x.copy(up.clone().cross(z));
    B.torso.matrix.makeBasis(x,up.clone().multiplyScalar(tl/LEN.torso),z).setPosition(hm);B.torso.matrixWorldNeedsUpdate=true;
    this.seg(B.neck,sm.clone().add(up.clone().multiplyScalar(.02)),J.head);B.neck.scale.y*=.8;
    B.head.position.copy(J.head);B.head.quaternion.setFromUnitVectors(UP,J.head.clone().sub(J.neck).normalize());
    // face visor: on the front of the head
    const hd=J.head.clone().sub(J.neck).normalize(),fz=x.clone().cross(hd).normalize();
    B.face.position.copy(J.head).add(fz.clone().multiplyScalar(.092)).add(hd.clone().multiplyScalar(.015));
    B.face.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(x,hd,fz));
    for(const k of ["L","R"]){
      this.seg(B["ua"+k],J["sh"+k],J["el"+k]);this.seg(B["fa"+k],J["el"+k],J["wr"+k]);
      this.seg(B["th"+k],J["hp"+k],J["kn"+k]);this.seg(B["sh"+k],J["kn"+k],J["an"+k]);
      B["jS"+k].position.copy(J["sh"+k]);B["jE"+k].position.copy(J["el"+k]);B["jK"+k].position.copy(J["kn"+k]);
      const fd=J["wr"+k].clone().sub(J["el"+k]).normalize();
      B["hand"+k].position.copy(J["wr"+k]).add(fd.clone().multiplyScalar(.05));B["hand"+k].quaternion.setFromUnitVectors(UP,fd);
      const f=B["foot"+k],a=J["an"+k],t=J["to"+k],dir=t.clone().sub(a),fl=Math.max(.16,dir.length()+.06);
      f.position.copy(a).add(t).multiplyScalar(.5);f.lookAt(t.clone().add(dir));f.scale.set(1,1,fl);
    }
  }
  bindDrag(){   // drag = orbit around the athlete, double-click = default camera
    let drag=null;const c=this.canvas;c.style.touchAction="pan-y";c.style.cursor="grab";
    c.addEventListener("pointerdown",e=>{drag={x:e.clientX,y:e.clientY,az:this.user.az,el:this.user.el};c.setPointerCapture(e.pointerId);c.style.cursor="grabbing"});
    c.addEventListener("pointermove",e=>{if(!drag)return;this.user.az=clamp(drag.az-(e.clientX-drag.x)*.4,-160,160);this.user.el=clamp(drag.el+(e.clientY-drag.y)*.25,-8,55)});
    const end=()=>{drag=null;c.style.cursor="grab"};c.addEventListener("pointerup",end);c.addEventListener("pointercancel",end);
    c.addEventListener("dblclick",()=>{this.user.az=0;this.user.el=0});
  }
  resize(){
    const w=this.canvas.clientWidth||300,h=this.canvas.clientHeight||240;
    this.renderer.setSize(w,h,false);this.camera.aspect=w/h;this.camera.updateProjectionMatrix();
  }
  // measurement -> state. d in cm (null = no reading), cal=[a,b]
  setMeasurement(exercise,d,cal,ok){
    const s=this.state;s.exercise=exercise in CAM?exercise:"pushup";s.ok=!!ok&&d!=null&&cal&&cal[0]!=null&&cal[1]!=null;
    if(!s.ok)return;                                     // freeze: keep the last pose
    const [a,b]=cal;
    if(s.exercise==="pushup"||s.exercise==="squat"){s.p=clamp((d-a)/(b-a),-0.1,1.15)}
    else{s.inPos=d>=a&&d<=b;s.band=s.inPos?clamp((d-(a+b)/2)/((b-a)/2),-1,1):0}
    s.d=d;s.cal=cal;
  }
  joints(){
    const s=this.state,m=this.sm;
    switch(s.exercise){
      case "pushup":return pushup(clamp(m.p,0,1));
      case "squat":return squat(clamp(m.p,0,1));
      case "plank":return mixJ(kneel(),plank(m.band),m.s);
      default:return mixJ(stand(),hang(m.band),m.s);
    }
  }
  sensorPose(){
    const s=this.state,ex=s.exercise,len=s.ok&&s.d!=null?clamp(s.d/100,0.02,2.2):0;
    this.props.hang.visible=ex==="hang";this.props.mat.visible=ex==="pushup"||ex==="plank";
    if(ex==="hang"){this.sensor.position.set(0,1.3,.16);this.sensor.rotation.set(Math.PI/2,0,0);
      this.beam.position.set(0,1.3,.16-len/2);this.beam.rotation.set(-Math.PI/2,0,0);}
    else{const z=ex==="squat"?-.2:.3;this.sensor.position.set(0,.03,z);this.sensor.rotation.set(0,0,0);
      this.beam.position.set(0,.03+len/2,z);this.beam.rotation.set(Math.PI,0,0);}
    this.beam.scale.set(1,Math.max(len,0.001),1);this.beam.visible=len>0;
  }
  frame(dt){
    const s=this.state,m=this.sm,k=1-Math.exp(-dt*14);   // ~70 ms smoothing
    if(s.ok||dt===0){m.p=lerp(m.p,clamp(s.p,0,1),dt?k:1);m.s=lerp(m.s,s.inPos?1:0,dt?1-Math.exp(-dt*6):1);m.band=lerp(m.band,s.band,dt?k:1)}
    this.pose(this.joints());this.sensorPose();
    this.mJersey.color.lerp(s.ok?this.accent:this.grey,.15);
    // camera: preset of the exercise + user orbit, eased
    const P=CAM[s.exercise],c=this.cam,e=dt?1-Math.exp(-dt*4):1;
    c.az=lerp(c.az,P.az+this.user.az,e);c.el=lerp(c.el,P.el+this.user.el,e);c.dist=lerp(c.dist,P.dist,e);c.t.lerp(P.t,e);
    const az=c.az*D2R,el=c.el*D2R;
    this.camera.position.set(c.t.x+c.dist*Math.cos(el)*Math.cos(az),c.t.y+c.dist*Math.sin(el),c.t.z+c.dist*Math.cos(el)*Math.sin(az));
    this.camera.lookAt(c.t);
    this.renderer.render(this.scene,this.camera);
  }
}
