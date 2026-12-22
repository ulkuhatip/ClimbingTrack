// climbtrack_duo.ino'yu taklit Arduino ile calistirir ve stdin/stdout uzerinden surulur (tests/test_plan_link.py).
// Boylece GERCEK firmware kodu ile GERCEK Python sunucu kodu karsilikli konusur. Gercek kartin yerini TUTMAZ.
// Satirlar: RUN ms | DIST ist cm | CARD uid | CMD metin | ACCEPT ist | REJECT ist | SHOW ist | STATE ist
// Her satirdan sonra cikti "." satiri ile biter.
#include <iostream>
#include <map>
#include "Arduino.h"
#include "Wire.h"
#include "config.h"
uint32_t g_ms=0; std::vector<ToneEv> g_tones; SerialT Serial; WireT Wire;
static std::map<int,float> dist={{22,34},{12,80}}; static std::map<int,int> trigOf={{23,22},{2,12}};
static int trigHigh=-1; static int echoLevel[64];
int (*g_analogRead)(int)=[](int)->int{return 2048;};
int (*g_digitalRead)(int)=[](int p)->int{return p>=0&&p<64&&p!=14?echoLevel[p]:HIGH;};
unsigned long (*g_pulseIn)(int)=nullptr;
static void onWrite(int pin,int v){
  if(!trigOf.count(pin))return;
  if(v==HIGH){trigHigh=pin;return;}
  if(trigHigh!=pin)return;
  trigHigh=-1; int e=trigOf[pin]; float d=dist[e]; if(d<0)return;
  g_usOverride=g_ms*1000+500; echoLevel[e]=HIGH; g_isr[e]();
  g_usOverride+=(uint32_t)(d*2/0.0343f); echoLevel[e]=LOW; g_isr[e]();
  g_usOverride=-1;
}
static int initHook=(g_onDigitalWrite=onWrite,0);
#include "../firmware/climbtrack_duo/climbtrack_duo.ino"
static void run(uint32_t ms){uint32_t end=g_ms+ms;while(g_ms<end){g_ms+=5;loop();}}
int main(int argc,char** argv){
  srand(argc>1?atoi(argv[1]):1);                     // farkli tohum = farkli acilis (boot) kimligi
  setup(); run(300); std::cout<<"."<<std::endl;
  std::string l;
  while(std::getline(std::cin,l)){
    size_t sp=l.find(' '); std::string k=l.substr(0,sp), a=sp==std::string::npos?"":l.substr(sp+1); int i=atoi(a.c_str())-1;
    if(k=="RUN")run(atoi(a.c_str()));
    else if(k=="DIST")dist[i?12:22]=atof(a.c_str()+2);
    else if(k=="CARD"){MFRC522::g_card()=a;run(300);}
    else if(k=="CMD"){Serial.in.push_back(a);run(20);}
    else if(k=="ACCEPT"){bool r=planAccept(i);std::cout<<"#"<<r<<"\n";}
    else if(k=="REJECT"){bool r=planReject(i);std::cout<<"#"<<r<<"\n";}
    else if(k=="SHOW"){const PlanOffer* o=planOffer(i);
      if(o)std::cout<<"#"<<o->id<<" "<<o->user<<" "<<exKey(o->ex)<<" "<<o->target<<" "<<o->rest<<" "<<(int)o->setNo<<" "<<(int)o->setTotal<<" "<<o->kind<<"\n";
      else std::cout<<"#none "<<planWaiting(i)<<"\n";}
    else if(k=="STATE")std::cout<<"#"<<st[i].user<<" "<<exKey(st[i].ex)<<" "<<st[i].target[st[i].ex]<<" "<<st[i].restPlan<<" "<<stStateKey(st[i].state)<<"\n";
    fflush(stdout); std::cout<<"."<<std::endl;
  }
}
