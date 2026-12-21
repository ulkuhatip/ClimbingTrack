// Sensor-driven 3D figure (Three.js). NOT skeleton tracking: the pose is chosen by the exercise and ONE number
// computed from the measured distance and the station's calibration:
//   repetition exercises (pushup, squat): p = (d - cal_a) / (cal_b - cal_a), 0 = start position, 1 = full depth
//   position exercises (plank, hang): inPos = cal_a <= d <= cal_b, plus the offset of d inside that band
// Nothing else moves the figure. No measurement -> the figure freezes and turns grey.
import * as THREE from "./three.module.min.js";

const D2R=Math.PI/180;
const lerp=(a,b,t)=>a+(b-a)*t;
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));

// Joint angles (degrees) and root transform for keyframes. x = forward/back swing.
// root: [x,y,z] position of hips, rot: body pitch (deg, +forward), each limb: [x-swing, z-spread]
const POSES={
  // values solved so hands/feet stay near the floor or bar (limb lengths: arm .30+.28, leg .44+.44, hip->shoulder .50)
  stand:   {root:[0,0.95,0],    rot:0, spine:0, neck:0,  sh:[0,8],   el:0,   hip:[0,4],  kn:0},
  pushTop: {root:[0,0.37,0],    rot:65,spine:0, neck:-15,sh:[65,8],  el:0,   hip:[0,4],  kn:0},
  pushBot: {root:[0,0.23,-0.08],rot:75,spine:0, neck:-20,sh:[43,30], el:-100,hip:[0,4],  kn:0},
  sqTop:   {root:[0,0.95,0],    rot:0, spine:0, neck:0,  sh:[85,8],  el:0,   hip:[0,6],  kn:0},
  sqBot:   {root:[0,0.42,-0.32],rot:0, spine:35,neck:-25,sh:[70,8],  el:0,   hip:[95,14],kn:-110},
  plankOn: {root:[0,0.18,0],    rot:78,spine:0, neck:-15,sh:[78,10], el:-90, hip:[0,4],  kn:0},
  kneel:   {root:[0,0.50,0],    rot:0, spine:0, neck:0,  sh:[10,8],  el:-20, hip:[0,6],  kn:-90},
  hangOn:  {root:[0,1.07,0],    rot:0, spine:0, neck:0,  sh:[180,10],el:0,   hip:[5,4],  kn:-10},
  hangOff: {root:[0,0.95,0],    rot:0, spine:0, neck:0,  sh:[0,8],   el:0,   hip:[0,4],  kn:0},
};
function mix(a,b,t){
  const o={};for(const k in a){const va=a[k],vb=b[k];o[k]=Array.isArray(va)?va.map((x,i)=>lerp(x,vb[i],t)):lerp(va,vb,t)}return o;
}

export class Figure{
  constructor(canvas,{accent="#5fb4ff"}={}){
    this.canvas=canvas;
    this.renderer=new THREE.WebGLRenderer({canvas,antialias:true,alpha:true,preserveDrawingBuffer:true});
    this.renderer.setPixelRatio(Math.min(2,window.devicePixelRatio||1));
    this.scene=new THREE.Scene();
    this.camera=new THREE.PerspectiveCamera(38,1,0.05,50);
    this.camera.position.set(1.8,1.05,2.0);this.camera.lookAt(0,0.45,0);
    this.scene.add(new THREE.HemisphereLight(0xdfefff,0x1a2226,1.1));
    const sun=new THREE.DirectionalLight(0xffffff,1.3);sun.position.set(2,4,3);this.scene.add(sun);
    const grid=new THREE.GridHelper(4,16,0x35505a,0x22343a);this.scene.add(grid);
    this.matBody=new THREE.MeshStandardMaterial({color:accent,roughness:.55,metalness:.05});
    this.matJoint=new THREE.MeshStandardMaterial({color:0xe9f1f4,roughness:.6});
    this.accent=new THREE.Color(accent);this.grey=new THREE.Color(0x56636a);
    this.build();
    // sensor: small box + beam whose length is the MEASURED distance (scaled), so the viewer sees the input
    this.sensor=new THREE.Mesh(new THREE.BoxGeometry(.12,.04,.08),new THREE.MeshStandardMaterial({color:0x2d9c6a}));
    this.scene.add(this.sensor);
    this.beamMat=new THREE.MeshBasicMaterial({color:0x52e0a0,transparent:true,opacity:.35});
    this.beam=new THREE.Mesh(new THREE.CylinderGeometry(.012,.05,1,12,1,true),this.beamMat);this.scene.add(this.beam);
    this.bar=new THREE.Mesh(new THREE.BoxGeometry(.9,.06,.12),new THREE.MeshStandardMaterial({color:0x9a7a55}));
    this.bar.position.set(0,2.15,0);this.scene.add(this.bar);
    this.state={exercise:"pushup",p:0,inPos:false,band:0,ok:false};
    this.cur=mix(POSES.stand,POSES.stand,0);
    this.resize();
    this.frame(0);   // draw the idle figure once
  }
  limb(len,r){   // capsule hanging down from its pivot (group origin)
    const g=new THREE.Group();
    const m=new THREE.Mesh(new THREE.CapsuleGeometry(r,len-2*r,6,12),this.matBody);m.position.y=-len/2;g.add(m);
    const j=new THREE.Mesh(new THREE.SphereGeometry(r*1.15,12,10),this.matJoint);g.add(j);
    g.userData.len=len;return g;
  }
  build(){
    const root=this.root=new THREE.Group();this.scene.add(root);
    const spine=this.spine=new THREE.Group();root.add(spine);
    const torso=new THREE.Mesh(new THREE.CapsuleGeometry(.13,.36,6,14),this.matBody);torso.position.y=.27;torso.scale.set(1,1,.72);spine.add(torso);
    const neck=this.neck=new THREE.Group();neck.position.y=.56;spine.add(neck);
    const head=new THREE.Mesh(new THREE.SphereGeometry(.11,20,16),this.matJoint);head.position.y=.12;neck.add(head);
    const arm=s=>{const u=this.limb(.3,.045);u.position.set(.2*s,.5,0);spine.add(u);const l=this.limb(.28,.04);l.position.y=-.3;u.add(l);return [u,l]};
    const leg=s=>{const u=this.limb(.44,.065);u.position.set(.1*s,0,0);root.add(u);const l=this.limb(.44,.055);l.position.y=-.44;u.add(l);return [u,l]};
    [this.shL,this.elL]=arm(1);[this.shR,this.elR]=arm(-1);[this.hpL,this.knL]=leg(1);[this.hpR,this.knR]=leg(-1);
  }
  resize(){
    const w=this.canvas.clientWidth||300,h=this.canvas.clientHeight||240;
    this.renderer.setSize(w,h,false);this.camera.aspect=w/h;this.camera.updateProjectionMatrix();
  }
  // measurement -> state. d in cm (null = no reading), cal=[a,b]
  setMeasurement(exercise,d,cal,ok){
    const s=this.state;s.exercise=exercise;s.ok=!!ok&&d!=null&&cal&&cal[0]!=null&&cal[1]!=null;
    if(!s.ok)return;                                     // freeze: keep the last pose
    const [a,b]=cal;
    if(exercise==="pushup"||exercise==="squat"){s.p=clamp((d-a)/(b-a),-0.1,1.15)}
    else{s.inPos=d>=a&&d<=b;s.band=s.inPos?clamp((d-(a+b)/2)/((b-a)/2),-1,1):0;s.d=d}
    s.d=d;s.cal=cal;
  }
  target(){
    const s=this.state,p=clamp(s.p,0,1);
    switch(s.exercise){
      case "pushup":return mix(POSES.pushTop,POSES.pushBot,p);
      case "squat":return mix(POSES.sqTop,POSES.sqBot,p);
      // plank: the sensor under the chest measures chest height -> small hip/torso height change inside the band
      case "plank":{const t=mix(POSES.kneel,POSES.plankOn,s.inPos?1:0);if(s.inPos){t.root=[0,0.18+0.05*s.band,0];t.rot=78-4*s.band}return t}
      default:{const t=mix(POSES.hangOff,POSES.hangOn,s.inPos?1:0);if(s.inPos)t.root=[0,1.07,0.06*s.band];return t}
    }
  }
  apply(P){
    this.root.position.set(...P.root);this.root.rotation.x=P.rot*D2R;
    this.spine.rotation.x=P.spine*D2R;this.neck.rotation.x=P.neck*D2R;
    for(const [u,l,s] of [[this.shL,this.elL,1],[this.shR,this.elR,-1]]){u.rotation.set(P.sh[0]*D2R*-1,0,P.sh[1]*D2R*s);l.rotation.x=P.el*D2R}
    for(const [u,l,s] of [[this.hpL,this.knL,1],[this.hpR,this.knR,-1]]){u.rotation.set(P.hip[0]*D2R*-1,0,P.hip[1]*D2R*s*.3);l.rotation.x=-P.kn*D2R}
  }
  sensorPose(){
    const s=this.state,ex=s.exercise,len=s.ok&&s.d!=null?clamp(s.d/100,0.02,2.2):0;
    this.bar.visible=ex==="hang";
    if(ex==="hang"){this.sensor.position.set(0,1.4,0.9);this.sensor.rotation.set(Math.PI/2,0,0);
      this.beam.position.set(0,1.4,0.9-len/2);this.beam.rotation.set(-Math.PI/2,0,0);}
    else{const z=ex==="squat"?-0.16:0.28;this.sensor.position.set(0,0.02,z);this.sensor.rotation.set(0,0,0);
      this.beam.position.set(0,0.02+len/2,z);this.beam.rotation.set(Math.PI,0,0);}
    this.beam.scale.set(1,Math.max(len,0.001),1);this.beam.visible=len>0;
  }
  frame(dt){
    const T=this.target(),k=1-Math.exp(-dt*14);   // short smoothing only (~70 ms), never invented motion
    if(this.state.ok){this.cur=mix(this.cur,T,k)}
    this.apply(this.cur);this.sensorPose();
    const want=this.state.ok?this.accent:this.grey;this.matBody.color.lerp(want,.15);
    const ex=this.state.exercise;
    if(ex==="hang"){this.camera.position.set(2.7,1.6,3.1);this.camera.lookAt(0,1.2,0)}
    else if(ex==="squat"){this.camera.position.set(2.3,1.2,2.6);this.camera.lookAt(0,0.75,-0.15)}
    else{this.camera.position.set(1.8,1.05,2.0);this.camera.lookAt(0,0.42,-0.15)}
    this.renderer.render(this.scene,this.camera);
  }
}
