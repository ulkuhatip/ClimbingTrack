// Joystick cozucu birim testi (saf mantik, Arduino gerekmez).
// g++ -std=c++17 tests/joystick_test.cpp -o jt && ./jt
#include <cassert>
#include <iostream>
#include "../firmware/climbtrack/joystick.h"
int main(){
  assert(JoyDecoder::direction(2048,2048)==JOY_NONE);
  assert(JoyDecoder::direction(1900,2200)==JOY_NONE);          // orta nokta sapmasi olay degil
  assert(JoyDecoder::direction(0,2048)==JOY_LEFT && JoyDecoder::direction(4095,2048)==JOY_RIGHT);
  assert(JoyDecoder::direction(2048,0)==JOY_UP && JoyDecoder::direction(2048,4095)==JOY_DOWN);
  assert(JoyDecoder::direction(200,3200)==JOY_LEFT);            // caprazda daha cok sapan eksen
  assert(JoyDecoder::direction(800,4095)==JOY_DOWN);
  JoyDecoder j; uint32_t t=0; int n=0;
  // Buton: 10 ms'lik sicrama (bounce) olay degil; 30 ms+ basili = tek PRESS, birakmak olay degil.
  assert(j.update(2048,2048,true,t)==JOY_NONE); assert(j.update(2048,2048,false,t+=10)==JOY_NONE);
  for(int i=0;i<10;i++) if(j.update(2048,2048,true,t+=5)==JOY_PRESS) n++;
  assert(n==1); for(int i=0;i<10;i++) assert(j.update(2048,2048,false,t+=5)!=JOY_PRESS);
  // Sag basili 1 sn: ilk olay + otomatik tekrar (450, 630, 810, 990 ms) = 5 olay.
  n=0; for(int i=0;i<=100;i++) if(j.update(4095,2048,false,t+=10)==JOY_RIGHT) n++;
  assert(n==5);
  // Asagi basili 1 sn: tekrar yok, tek olay.
  j.update(2048,2048,false,t+=10); n=0;
  for(int i=0;i<=100;i++) if(j.update(2048,4095,false,t+=10)==JOY_DOWN) n++;
  assert(n==1);
  RestClock r; assert(r.seconds(5000)<0); r.onStop(5000); assert(r.seconds(52360)>47.35f&&r.seconds(52360)<47.37f);
  r.reset(); assert(!r.has);
  std::cout<<"Joystick + RestClock tests passed\n";
}
