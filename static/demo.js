// DEMO MODE: two VIRTUAL athletes, generated in the browser only.
// - Nothing is sent to the server and nothing is written to SQLite: demo data can never mix with athlete records.
// - Every value produced here is marked simulated:true and the panel labels it "SİMÜLASYON".
// - The distance signal is generated with the firmware's default calibrations and counted with the same rules
//   (start position < 10 % of the range, full rep >= 90 %, half rep 50-90 %; position = inside the band).
export const DEMO_CAL={pushup:[32,18],squat:[80,50],plank:[12,45],hang:[5,40]};
export const DEMO_TARGET={pushup:10,squat:12,plank:30,hang:20};
const REP=new Set(["pushup","squat"]);
const REST_PLAN=15;            // short rest so the demo cycles quickly
const SAMPLE_MS=80;            // same sample period as the two-sensor firmware (12.5 Hz)

function rng(seed){let s=seed>>>0||1;return()=>((s=Math.imul(s^(s>>>15),2246822507)^Math.imul(s^(s>>>13),3266489909),(s^=s>>>16)>>>0)/4294967296)}

export class VirtualAthlete{
  constructor(id,name,exercise,seed){this.id=id;this.name=name;this.rand=rng(seed);this.exercise=exercise;this.lastSet=null;this.reset()}
  setExercise(ex){this.exercise=ex;this.lastSet=null;this.reset()}
  reset(){
    this.state="IDLE";this.clock=0;this.nextSample=0;this.buf=[];this.setIndex=1;this.elapsed=0;this.rest=null;
    this.reps=0;this.half=0;this.hold=0;this.longest=0;this.breaks=0;this.armed=false;this.maxP=0;
    this.phase=0;this.pause=.4;this.newRep();this.breakLeft=0;this.nextBreak=8+this.rand()*8;
    this.d=this.restDistance();
  }
  get cal(){return DEMO_CAL[this.exercise]}
  get target(){return DEMO_TARGET[this.exercise]}
  newRep(){   // duration and depth of the next repetition (later sets are slower)
    const ex=this.exercise,slow=1+.06*(this.setIndex-1)+.015*this.reps;
    this.repDur=(ex==="squat"?2.5:1.9)*slow*(.9+this.rand()*.25);
    this.depth=this.rand()<.12?.6+this.rand()*.15:.97+this.rand()*.1;
  }
  restDistance(){const [a,b]=this.cal;return REP.has(this.exercise)?a+(b-a)*.02:b+(this.exercise==="hang"?40:22)}
  start(){if(this.state!=="RUN")this.beginSet()}
  stop(){this.state="IDLE";this.rest=null;this.elapsed=0;this.d=this.restDistance()}
  beginSet(){
    this.state="RUN";this.elapsed=0;this.rest=null;this.reps=0;this.half=0;this.hold=0;this.longest=0;this.breaks=0;
    this.armed=false;this.maxP=0;this.phase=0;this.pause=.6;this.newRep();this.nextBreak=8+this.rand()*8;this.breakLeft=0;
  }
  finishSet(){
    const rep=REP.has(this.exercise);
    this.lastSet={exercise:this.exercise,set_index:this.setIndex,target:this.target,actual:rep?this.reps:Math.round(this.longest*10)/10,half:this.half,breaks:this.breaks};
    this.state="REST";this.rest=0;this.setIndex++;
  }
  signal(dt){   // next distance value (cm)
    const [a,b]=this.cal,noise=(this.rand()-.5)*.6;
    if(this.state!=="RUN")return this.restDistance()+noise;
    if(REP.has(this.exercise)){
      if(this.pause>0){this.pause-=dt;return a+noise}
      this.phase+=dt/this.repDur;
      if(this.phase>=1){this.phase=0;this.pause=.25+this.rand()*.35;this.newRep();return a+noise}
      const p=this.depth*(1-Math.cos(2*Math.PI*this.phase))/2;
      return a+(b-a)*p+noise;
    }
    // plank / hang: inside the band with a small sway, occasional short break out of position
    this.nextBreak-=dt;
    if(this.breakLeft>0){this.breakLeft-=dt;return b+(this.exercise==="hang"?40:22)+noise}
    if(this.nextBreak<=0){this.nextBreak=9+this.rand()*10;if(this.rand()<.35){this.breakLeft=1.2+this.rand()}}
    return (a+b)/2+Math.sin(this.clock*1.3)*(b-a)*.12+noise;
  }
  count(dt){
    const [a,b]=this.cal,d=this.d;
    if(REP.has(this.exercise)){
      const p=(d-a)/(b-a);
      if(!this.armed){if(p<.1)this.armed=true;return}
      if(p>this.maxP)this.maxP=p;
      if(p<.1&&this.maxP>=.5){if(this.maxP>=.9)this.reps++;else this.half++;this.maxP=0}
      else if(p<.1)this.maxP=0;
      if(this.reps>=this.target||this.elapsed>this.target*6)this.finishSet();
    }else{
      const inPos=d>=a&&d<=b;this.armed=true;
      if(inPos){this.hold+=dt;this.longest=Math.max(this.longest,this.hold)}
      else{if(this.hold>0)this.breaks++;this.hold=0}
      if(this.longest>=this.target||this.elapsed>this.target*3)this.finishSet();
    }
  }
  step(dt){
    dt=Math.min(dt,.1);this.clock+=dt;
    if(this.state==="RUN"){this.elapsed+=dt}
    else if(this.state==="REST"){this.rest+=dt;if(this.rest>=REST_PLAN)this.beginSet()}
    this.d=this.signal(dt);
    if(this.state==="RUN")this.count(dt);
    const ms=this.clock*1000;
    if(ms>=this.nextSample){this.buf.push({t:ms,d:Math.round(this.d*10)/10});this.nextSample=ms+SAMPLE_MS}
    if(this.buf.length&&this.buf[0].t<ms-25000)this.buf.shift();
    return this.d;
  }
  // Same field names as a station row of the live API, plus simulated:true.
  live(){
    const run=this.state==="RUN",rep=REP.has(this.exercise),[a,b]=this.cal;
    return {simulated:true,connected:true,sensor_ok:true,user_id:this.id,user_name:this.name,exercise:this.exercise,state:this.state,
      armed:run&&this.armed,reps:run?this.reps:0,half_reps:run?this.half:0,hang:run&&!rep?this.hold:null,hold_longest:run&&!rep?this.longest:0,
      target:this.target,elapsed:run?this.elapsed:null,rest:this.state==="REST"?this.rest:null,rest_plan:REST_PLAN,
      cal_a:a,cal_b:b,distance:this.d,set_index:this.setIndex,rate_hz:1000/SAMPLE_MS};
  }
}
