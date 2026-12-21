#pragma once
// Iki HC-SR04 icin BLOKLAMAYAN, SIRALI olcum.
// - pulseIn() kullanilmaz (30 ms'ye kadar bekletir). Echo pini kesme (interrupt) ile izlenir.
// - Her SENSOR_SLOT_MS'de yalnizca BIR sensor tetiklenir; sonraki yuvada digeri. Boylece bir sensorun
//   ses dalgasi digerinin yankisi gibi algilanmaz (ultrasonik girisim azalir).
// - Bir yuvanin sonunda sonuc okunur ve sahibine (istasyona) teslim edilir. Yanki yoksa -1.
#include <Arduino.h>
#include "config.h"

#ifndef IRAM_ATTR
#define IRAM_ATTR
#endif

struct EchoCh {
  uint8_t trig=0, echo=0;
  volatile uint32_t riseUs=0, widthUs=0;
  volatile bool rising=false, done=false;
};
static EchoCh g_echo[2];

static void IRAM_ATTR echoIsr(EchoCh& c){
  uint32_t t=micros();
  if(digitalRead(c.echo)==HIGH){c.riseUs=t;c.rising=true;}
  else if(c.rising){c.widthUs=t-c.riseUs;c.rising=false;c.done=true;}
}
static void IRAM_ATTR echoIsr0(){echoIsr(g_echo[0]);}
static void IRAM_ATTR echoIsr1(){echoIsr(g_echo[1]);}

struct Ultrasonic {
  uint8_t n=1, cur=0; bool fired=false; uint32_t slotAt=0, firedAt=0;
  void begin(){
#if ENABLE_STATION2
    n=2;
#else
    n=1;
#endif
    g_echo[0].trig=PIN_TRIG1; g_echo[0].echo=PIN_ECHO1;
    g_echo[1].trig=PIN_TRIG2; g_echo[1].echo=PIN_ECHO2;
    for(uint8_t i=0;i<n;i++){
      pinMode(g_echo[i].trig,OUTPUT); digitalWrite(g_echo[i].trig,LOW);
      pinMode(g_echo[i].echo,INPUT);
    }
    attachInterrupt(digitalPinToInterrupt(g_echo[0].echo),echoIsr0,CHANGE);
    if(n>1)attachInterrupt(digitalPinToInterrupt(g_echo[1].echo),echoIsr1,CHANGE);
  }
  // loop() icinde her turda cagirin. Bir olcum tamamlaninca true doner: ch (0/1), cm (-1 = gecersiz), at (tetik ani, ms).
  bool poll(uint32_t now,uint8_t& ch,float& cm,uint32_t& at){
    if(fired && now-slotAt<SENSOR_SLOT_MS) return false;
    bool got=false;
    if(fired){
      EchoCh& c=g_echo[cur];
      noInterrupts(); bool d=c.done; uint32_t w=c.widthUs; bool r=c.rising; interrupts();
      ch=cur; at=firedAt;
      cm=(d && !r && w>=116 && w<=ECHO_MAX_US) ? w*0.0343f/2 : -1;   // 116 us = 2 cm (sensorun kor bolgesi)
      got=true;
      cur=(cur+1)%n;
    }
    // Siradaki sensoru tetikle (10 us'lik darbe; tek bloklayan kisim budur).
    EchoCh& c=g_echo[cur];
    noInterrupts(); c.done=false; c.rising=false; interrupts();
    digitalWrite(c.trig,LOW); delayMicroseconds(2);
    digitalWrite(c.trig,HIGH); delayMicroseconds(10);
    digitalWrite(c.trig,LOW);
    fired=true; slotAt=now; firedAt=now;
    return got;
  }
};
