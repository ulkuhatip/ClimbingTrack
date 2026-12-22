#pragma once
// Hareket analizi: tek bir mesafe sensorunun olcumlerinden tekrar / pozisyon suresi.
// Saf mantik (Arduino'ya bagli degil): bilgisayarda tests/motion_test.cpp ile test edilir.
//
// SINIRLAMA: Tek HC-SR04 yalnizca sensor ile en yakin yuzey arasindaki mesafeyi olcer.
// Eklem acisini, vucut formunu, kalca dusmesini ya da hangboard'a binen YUKU olcemez.
// "Tam/yarim tekrar" kalibrasyonda girilen iki mesafeye gore hesaplanir; biyomekanik form degerlendirmesi degildir.
#include <stdint.h>
#include <math.h>

enum Exercise : uint8_t { EX_PUSHUP=0, EX_SQUAT=1, EX_PLANK=2, EX_HANG=3, EX_COUNT=4 };
inline const char* exKey(uint8_t e){static const char* k[]={"pushup","squat","plank","hang"};return e<EX_COUNT?k[e]:"?";}
inline const char* exLabel(uint8_t e){static const char* k[]={"PUSHUP","SQUAT","PLANK","HANG"};return e<EX_COUNT?k[e]:"?";}
inline bool exIsReps(uint8_t e){return e==EX_PUSHUP||e==EX_SQUAT;}
inline int exFromKey(const char* s){for(int i=0;i<EX_COUNT;i++){const char*k=exKey(i);int j=0;while(k[j]&&k[j]==s[j])j++;if(!k[j]&&!s[j])return i;}return -1;}

// Kalibrasyon. Tekrar egzersizleri: a = baslangic/ust konum mesafesi, b = alt (tam hareket) mesafesi.
// a>b de a<b de olabilir (sensor altta yukari bakiyor ya da ustte asagi bakiyor).
// Pozisyon egzersizleri: a..b = "pozisyonda" sayilan mesafe bandi (a<b).
struct Calib { float a, b; };
// Varsayilanlar: masaustu/salon duzenine gore joystick menusu veya "S1 CAL a b" ile ayarlayin.
inline Calib defaultCalib(uint8_t e){
  switch(e){
    case EX_PUSHUP: return {32,18};  // arkadasin esikleri: sensor gogus altinda yukari bakiyor
    case EX_SQUAT:  return {80,50};  // sensor yerde, kalca altinda yukari bakiyor (ayakta uzak, comelince yakin)
    case EX_PLANK:  return {12,45};  // sensor yerde gogus altinda: plank pozisyonunda gogus 12-45 cm
    default:        return {5,40};   // hangboard vekil olcumu: sensor govdeye bakiyor, sporcu 5-40 cm'de = asili kabul
  }
}
inline bool calibValid(uint8_t e,Calib c){
  if(c.a<2||c.b<2||c.a>400||c.b>400)return false;
  float span=c.a>c.b?c.a-c.b:c.b-c.a;
  if(span<4)return false;                  // HC-SR04 gurultusu ~1 cm: en az 4 cm aralik
  if(!exIsReps(e)&&c.a>=c.b)return false;  // bant: min<max
  return true;
}

struct MotionCfg {
  float fullP=0.90f, halfP=0.50f;   // kalibre araligin %90'i = tam, %50'si = yarim tekrar
  float leaveP=0.25f, returnP=0.10f;// ust konumdan ayrilma / geri donme esikleri
  uint8_t confirm=2;                // durum degisimi icin ardisik gecerli ornek
  uint8_t armConfirm=3;             // set basinda baslangic konumu onayi
  float maxJumpCm=25;               // tek ornekte bundan buyuk sicrama = parazit (3 kez tekrarlanirsa kabul)
  uint32_t gapMs=600;               // bundan uzun gecersiz olcum = devam eden tekrar/tutus iptal
  uint32_t minRepMs=350, maxRepMs=10000;
};

struct RepInfo { uint16_t durMs, downMs; uint16_t romMm; bool full; };
#define MAX_REPS_KEPT 40

struct SetMetrics {
  uint16_t full=0, half=0, rejected=0;
  float repMeanS=0, repStdS=0, romMeanCm=0, romStdCm=0, downMeanS=0, upMeanS=0, tempoRpm=0, consistency=-1;
  float setDurS=0, holdTotalS=0, holdLongestS=0, holdStabCm=-1; uint16_t breaks=0;
  float invalidRatio=0; uint32_t maxGapMs=0; uint16_t gaps=0, spikes=0;
};

struct Motion {
  MotionCfg cfg; uint8_t ex=EX_PUSHUP; Calib cal{32,18};
  // ortak
  bool armed=false; uint32_t samples=0, invalid=0, lastValidMs=0, startMs=0; bool anyValid=false;
  float lastD=-1; float spikeD=-1; uint8_t spikeN=0; uint32_t spikeAt=0, jumpAt=0; uint8_t jumpN=0; uint16_t gaps=0, spikes=0; uint32_t maxGap=0; bool inGap=false;
  uint8_t stable=0;
  // tekrar
  enum RepPhase : uint8_t { RP_WAIT_TOP, RP_TOP, RP_MOVING } phase=RP_WAIT_TOP;
  uint32_t repStart=0, bottomAt=0; float maxP=0; uint16_t full=0, half=0, rejected=0;
  RepInfo reps[MAX_REPS_KEPT]; uint8_t nReps=0;
  // pozisyon
  bool holding=false; uint32_t holdStart=0, holdTotal=0, holdLongest=0, candAt=0; uint16_t breaks=0;
  double hN=0,hMean=0,hM2=0;   // Welford: tutus sirasindaki mesafe dagilimi (stabilite)

  void begin(uint8_t e,Calib c,uint32_t now){
    MotionCfg k=cfg; *this=Motion(); cfg=k; ex=e; cal=c; startMs=now; lastValidMs=now;
  }
  float progress(float d)const{   // 0 = ust/baslangic, 1 = alt/tam hareket
    float span=cal.b-cal.a; if(span==0)return 0;
    float p=(d-cal.a)/span; if(p<-0.5f)p=-0.5f; if(p>1.5f)p=1.5f; return p;
  }
  bool inBand(float d)const{return d>=cal.a&&d<=cal.b;}
  // Gecersiz/parazit kontrolu. Donus: kabul edilen mesafe ya da -1.
  // Buyuk sicrama 3 ardisik ornekte tekrarlanirsa gercek konum degisimi kabul edilir; o zaman atlanan
  // ornekler geri sayilir (jumpAt/jumpN), boylece pozisyon suresi kaybolmaz.
  float filter(float d,uint32_t now){
    if(!(d>=2&&d<=400))return -1;
    if(lastD>=0 && !inGap && fabsf(d-lastD)>cfg.maxJumpCm){
      if(spikeD>=0&&fabsf(d-spikeD)<8){ if(++spikeN<3){spikeD=d;return -1;} jumpAt=spikeAt;jumpN=spikeN-1;--spikes;invalid-=jumpN; }
      else { spikeD=d;spikeN=1;spikeAt=now;++spikes;return -1; }
    }
    spikeD=-1;spikeN=0;return d;
  }
  // Her sensor olcumunde cagirin. d<0 = yanki yok. Donus: bu ornekte tekrar tamamlandi mi (1 tam, 2 yarim).
  int update(float raw,uint32_t now){
    ++samples;
    float d=filter(raw,now);
    if(d<0){
      ++invalid; stable=0;
      uint32_t gap=now-lastValidMs;
      if(gap>maxGap)maxGap=gap;
      if(gap>cfg.gapMs&&!inGap){
        inGap=true;++gaps;
        if(phase==RP_MOVING){phase=RP_WAIT_TOP;++rejected;}   // olcum kesildi: yarim kalan tekrar sayilmaz
        if(holding)endHold(lastValidMs);
      }
      return 0;
    }
    inGap=false; lastValidMs=now; lastD=d; anyValid=true;
    int r=exIsReps(ex)?repStep(d,now):(holdStep(d,now),0);
    jumpN=0;
    return r;
  }
  int repStep(float d,uint32_t now){
    float p=progress(d);
    switch(phase){
      case RP_WAIT_TOP:
        if(p<=cfg.returnP){ if(++stable>=cfg.armConfirm){stable=0;phase=RP_TOP;armed=true;} } else stable=0;
        return 0;
      case RP_TOP:
        if(p>cfg.leaveP){ if(stable==0)repStart=now; if(++stable>=cfg.confirm){stable=0;phase=RP_MOVING;maxP=p;bottomAt=now;} }
        else stable=0;
        return 0;
      case RP_MOVING:
        if(p>maxP){maxP=p;bottomAt=now;}
        if(now-repStart>cfg.maxRepMs){phase=RP_WAIT_TOP;++rejected;stable=0;return 0;}
        if(p<=cfg.returnP){
          if(++stable<cfg.confirm)return 0;
          stable=0;phase=RP_TOP;
          uint32_t dur=now-repStart;
          if(dur<cfg.minRepMs||maxP<cfg.halfP){ if(maxP>=cfg.halfP)++rejected; return 0; }  // cok hizli = parazit; kucuk titreme = hareket degil
          bool isFull=maxP>=cfg.fullP;
          if(isFull)++full; else ++half;
          if(nReps<MAX_REPS_KEPT){
            float span=fabsf(cal.b-cal.a);
            float mp=maxP>1.0f?1.0f:maxP;
            reps[nReps++]={(uint16_t)(dur>65535?65535:dur),(uint16_t)(bottomAt-repStart),(uint16_t)(mp*span*10),isFull};
          }
          return isFull?1:2;
        }
        stable=0;return 0;
    }
    return 0;
  }
  void endHold(uint32_t end){
    if(!holding)return;
    holding=false;
    uint32_t h=end>holdStart?end-holdStart:0; holdTotal+=h; if(h>holdLongest)holdLongest=h; ++breaks;
  }
  void holdStep(float d,uint32_t now){
    bool in=inBand(d);
    if(!armed)armed=true;   // pozisyon modunda baslangic konumu sarti yok
    if(in==holding){stable=0; if(holding){hN++;double dl=d-hMean;hMean+=dl/hN;hM2+=dl*(d-hMean);} return;}
    if(stable==0){candAt=jumpN?jumpAt:now;stable=jumpN;}
    if(++stable<cfg.armConfirm)return;
    stable=0;
    if(in){holding=true;holdStart=candAt;}
    else endHold(candAt);
  }
  uint32_t currentHoldMs(uint32_t now)const{return holding?now-holdStart:0;}
  uint32_t longestHoldMs(uint32_t now)const{uint32_t c=currentHoldMs(now);return c>holdLongest?c:holdLongest;}
  uint32_t totalHoldMs(uint32_t now)const{return holdTotal+currentHoldMs(now);}
  bool sensorOk(uint32_t now)const{return anyValid&&now-lastValidMs<=cfg.gapMs;}

  // Set sonu (STOP). Tutus devam ediyorsa STOP aninda kapatilir.
  SetMetrics finish(uint32_t now){
    SetMetrics m;
    if(holding){endHold(now);--breaks;}   // STOP ile biten tutus bir "kopma" degildir
    m.full=full;m.half=half;m.rejected=rejected;
    m.setDurS=(now-startMs)/1000.0f;
    m.invalidRatio=samples?(float)invalid/samples:1;
    m.maxGapMs=maxGap;m.gaps=gaps;m.spikes=spikes;
    if(nReps){
      double sd=0,sr=0,sdn=0;for(int i=0;i<nReps;i++){sd+=reps[i].durMs;sr+=reps[i].romMm;sdn+=reps[i].downMs;}
      double md=sd/nReps,mr=sr/nReps;double vd=0,vr=0;
      for(int i=0;i<nReps;i++){vd+=(reps[i].durMs-md)*(reps[i].durMs-md);vr+=(reps[i].romMm-mr)*(reps[i].romMm-mr);}
      vd=sqrt(vd/nReps);vr=sqrt(vr/nReps);
      m.repMeanS=md/1000;m.repStdS=vd/1000;m.romMeanCm=mr/10;m.romStdCm=vr/10;
      m.downMeanS=sdn/nReps/1000;m.upMeanS=m.repMeanS-m.downMeanS;
      m.tempoRpm=md>0?60000.0/md:0;
      if(nReps>=2){   // tutarlilik: 100 = her tekrar ayni sure ve ayni mesafede; sure ve mesafe varyasyon katsayilarinin ortalamasi
        double cv=0.5*(md>0?vd/md:0)+0.5*(mr>0?vr/mr:0);
        double c=100*(1-cv);m.consistency=c<0?0:c;
      }
    }
    m.holdTotalS=holdTotal/1000.0f;m.holdLongestS=holdLongest/1000.0f;m.breaks=breaks;
    if(hN>=2)m.holdStabCm=sqrt(hM2/hN);
    return m;
  }
};
