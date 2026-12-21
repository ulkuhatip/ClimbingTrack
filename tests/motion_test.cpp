// Hareket analizi (firmware/climbtrack_duo/motion.h) birim testleri. Gercek donanimin yerini TUTMAZ.
// g++ -std=c++17 -Ifirmware/climbtrack_duo tests/motion_test.cpp -o motion_test && ./motion_test
#include <cassert>
#include <cstdio>
#include <cmath>
#include "../firmware/climbtrack_duo/motion.h"

static uint32_t t=0;
static int feed(Motion& m,float d,int n=1){int r=0;for(int i=0;i<n;i++){t+=80;int x=m.update(d,t);if(x)r=x;}return r;}
// ust -> hedef derinlik -> ust, adim adim (80 ms ornekleme)
static int move(Motion& m,float top,float depth,int steps=6){
  int r=0;
  for(int i=1;i<=steps;i++){int x=feed(m,top+(depth-top)*i/steps);if(x)r=x;}
  for(int i=steps-1;i>=0;i--){int x=feed(m,top+(depth-top)*i/steps);if(x)r=x;}
  int x=feed(m,top,2); if(x)r=x;
  return r;
}

int main(){
  // ---- 1) Sinav: arkadasin esikleri (ust 32 cm, alt 18 cm), sensor gogus altinda ----
  Motion m; m.begin(EX_PUSHUP,{32,18},t);
  assert(!m.armed); feed(m,33,3); assert(m.armed);                 // baslangic konumu onayi
  assert(move(m,33,17)==1 && m.full==1);                          // tam tekrar
  assert(move(m,33,17)==1 && m.full==2);
  assert(move(m,33,25)==2 && m.half==1 && m.full==2);              // %50 derinlik = yarim tekrar (25 cm)
  assert(move(m,33,30)==0 && m.full==2 && m.half==1);              // kucuk titreme sayilmaz
  // tek ornekli parazit (5 cm) tekrar sayilmaz
  feed(m,33,2); feed(m,5); feed(m,33,3); assert(m.full==2 && m.spikes>=1);
  // yanki yok (-1): olcum yok, hareket yok
  feed(m,-1,4); feed(m,33,3); assert(m.full==2);
  // tekrar sirasinda uzun kesinti: yarim kalan tekrar iptal, sayilmaz
  feed(m,26);feed(m,22);feed(m,20); feed(m,-1,10); feed(m,33,4);
  assert(m.full==2 && m.rejected>=1 && m.gaps>=1);
  assert(move(m,33,17)==1 && m.full==3);
  SetMetrics s=m.finish(t);
  assert(s.full==3 && s.half==1);
  assert(s.repMeanS>0.5 && s.repMeanS<2.0);
  assert(s.romMeanCm>6 && s.romMeanCm<=14.01);                   // ust-alt araligi 14 cm
  assert(s.tempoRpm>20 && s.tempoRpm<120);
  assert(s.consistency>=0 && s.consistency<=100);
  assert(s.invalidRatio>0 && s.invalidRatio<0.3);
  std::printf("pushup: full=%u half=%u rej=%u rep=%.2fs rom=%.1fcm tempo=%.0f/dk tutarlilik=%.0f invalid=%.2f\n",
    s.full,s.half,s.rejected,s.repMeanS,s.romMeanCm,s.tempoRpm,s.consistency,s.invalidRatio);

  // ---- 2) Cok hizli "tekrar" (parazit) sayilmaz ----
  Motion f; f.begin(EX_PUSHUP,{32,18},t); feed(f,33,3);
  feed(f,17);feed(f,17);feed(f,33);feed(f,33);    // 320 ms < minRepMs
  assert(f.full==0);

  // ---- 3) Squat, sensor USTTE asagi bakiyor: a<b (ayakta 40 cm, comelince 80 cm) ----
  Motion q; q.begin(EX_SQUAT,{40,80},t); feed(q,38,3); assert(q.armed);
  assert(move(q,38,84,8)==1 && q.full==1);
  assert(move(q,38,62,8)==2 && q.half==1);

  // ---- 4) Ayni tempo ve derinlik = yuksek tutarlilik; degisken = dusuk ----
  Motion c1; c1.begin(EX_PUSHUP,{32,18},t); feed(c1,33,3); for(int i=0;i<5;i++)move(c1,33,17,6);
  Motion c2; c2.begin(EX_PUSHUP,{32,18},t); feed(c2,33,3); int st[]={4,9,5,12,6}; for(int i=0;i<5;i++)move(c2,33,i%2?16:19,st[i]);
  SetMetrics k1=c1.finish(t),k2=c2.finish(t);
  assert(k1.full==5&&k2.full==5); assert(k1.consistency>k2.consistency+10);
  std::printf("tutarlilik: duzenli=%.0f duzensiz=%.0f\n",k1.consistency,k2.consistency);

  // ---- 5) Plank: bant 12-45 cm. Giris/cikis 3 ornek onayi, kopma sayisi, en uzun tutus ----
  Motion p; p.begin(EX_PLANK,{12,45},t);
  feed(p,60,5); assert(!p.holding);
  uint32_t t0=t; feed(p,30,3); assert(p.holding && p.holdStart==t0+80);
  feed(p,31,60);                                                   // ~4.8 s
  feed(p,60,3); assert(!p.holding && p.breaks==1);                 // kopma
  feed(p,28,30);                                                   // ~2.4 s, STOP'ta suruyor
  SetMetrics h=p.finish(t);
  assert(h.breaks==1);                                             // STOP ile biten tutus kopma degil
  assert(fabsf(h.holdLongestS-5.04f)<0.25f);
  assert(h.holdTotalS>h.holdLongestS+2.0f);
  assert(h.holdStabCm>=0 && h.holdStabCm<2);
  std::printf("plank: en uzun=%.2fs toplam=%.2fs kopma=%u stabilite=%.2fcm\n",h.holdLongestS,h.holdTotalS,h.breaks,h.holdStabCm);

  // ---- 6) Hang: sensor kesilirse (600 ms+) tutus son gecerli olcumde biter ----
  Motion g; g.begin(EX_HANG,{5,40},t); feed(g,20,20); assert(g.holding);
  uint32_t lastValid=t; feed(g,-1,10); assert(!g.holding && g.holdTotal==lastValid-g.holdStart);
  // ---- 7) Kalibrasyon dogrulama ----
  assert(calibValid(EX_PUSHUP,{32,18}) && calibValid(EX_SQUAT,{40,80}) && !calibValid(EX_PUSHUP,{20,18}));
  assert(!calibValid(EX_PLANK,{45,12}) && calibValid(EX_PLANK,{12,45}) && !calibValid(EX_HANG,{1,40}));
  assert(exFromKey("squat")==EX_SQUAT && exFromKey("pullup")==-1);
  std::printf("Motion tests passed\n");
}
