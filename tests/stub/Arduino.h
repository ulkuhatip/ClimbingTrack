#pragma once
// Bilgisayar testleri icin minimal Arduino taklidi (gercek donanim davranisi DEGIL).
#include <string>
#include <cstdio>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <cstdarg>
#include <cctype>
#include <vector>
#include <deque>
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define INPUT 0
#define INPUT_PULLUP 2
extern uint32_t g_ms; inline uint32_t millis(){return g_ms;}
// ---- climbtrack_duo simulasyonu icin ek kancalar (inline: eski testler tanimlamak zorunda degil) ----
#define CHANGE 3
#define IRAM_ATTR
inline int64_t g_usOverride=-1;
inline uint32_t micros(){return g_usOverride>=0?(uint32_t)g_usOverride:g_ms*1000u;}
inline void (*g_isr[64])()={};
inline void attachInterrupt(int pin,void(*f)(),int){if(pin>=0&&pin<64)g_isr[pin]=f;}
inline int digitalPinToInterrupt(int p){return p;}
inline void noInterrupts(){} inline void interrupts(){}
inline void (*g_onDigitalWrite)(int,int)=nullptr;
// Deneyap Kart (v1) pin adlari (resmi cekirdek variants/deneyapkart/pins_arduino.h)
static const uint8_t D0=23,D1=22,D4=21,D5=19,D6=18,D7=5,D9=2,D10=4,D11=15,D12=13,D13=12,D14=14,D15=27;
static const uint8_t A0=36,A1=39,A2=34,A3=35,A4=32,A5=33,DAC1=25,DAC2=26;
static const uint8_t SCK=19,MISO=18,MOSI=5,SS=21;
struct ToneEv{uint32_t t;int hz;}; extern std::vector<ToneEv> g_tones;
inline void tone(int,unsigned hz){g_tones.push_back({g_ms,(int)hz});}
inline void noTone(int){g_tones.push_back({g_ms,0});}
inline void pinMode(int,int){} inline void digitalWrite(int p,int v){if(g_onDigitalWrite)g_onDigitalWrite(p,v);}
inline void delay(unsigned ms){g_ms+=ms;} inline void delayMicroseconds(unsigned){}
// Tam firmware simulasyonu (firmware_sim.cpp) bu kancalari doldurur; diger testler kullanmaz.
extern int (*g_analogRead)(int); extern int (*g_digitalRead)(int); extern unsigned long (*g_pulseIn)(int);
inline int analogRead(int p){return g_analogRead?g_analogRead(p):2048;}
inline int digitalRead(int p){return g_digitalRead?g_digitalRead(p):HIGH;}
inline unsigned long pulseIn(int p,int,unsigned long){return g_pulseIn?g_pulseIn(p):0;}
struct String: std::string{
  String(const char*s=""):std::string(s){} String(const std::string&s):std::string(s){}
  const char* c_str()const{return std::string::c_str();}
  unsigned length()const{return (unsigned)size();}
  bool operator==(const char*o)const{return std::string(*this)==o;}
  bool startsWith(const char*p)const{return rfind(p,0)==0;}
  String substring(unsigned a)const{return a<size()?String(substr(a)):String("");}
  String substring(unsigned a,unsigned b)const{return a<size()?String(substr(a,b-a)):String("");}
  void trim(){size_t a=find_first_not_of(" \t\r\n");if(a==npos){clear();return;}size_t b=find_last_not_of(" \t\r\n");*this=String(substr(a,b-a+1));}
  float toFloat()const{return (float)atof(c_str());}
};
inline String operator+(const char*a,const String&b){return String(std::string(a)+std::string(b));}
inline String operator+(const String&a,const char*b){return String(std::string(a)+b);}
struct SerialT{
  std::string out; std::deque<std::string> in;   // out: firmware ciktisi, in: gonderilecek komutlar
  void begin(long){} void setTimeout(long){}
  void print(const char*s){std::fputs(s,stdout);out+=s;}
  void println(const char*s=""){print(s);print("\n");}
  void println(const std::string&s){println(s.c_str());}
  void printf(const char*f,...){char b[600];va_list a;va_start(a,f);vsnprintf(b,sizeof b,f,a);va_end(a);print(b);}
  int available(){return !in.empty();}
  int read(){if(in.empty())return -1;std::string&f=in.front();if(f.empty()){in.pop_front();return '\n';}int c=(unsigned char)f[0];f.erase(0,1);return c;}
  void println(float v,int d){char b[32];snprintf(b,32,"%.*f",d,v);println(b);}
  String readStringUntil(char){String s(in.front());in.pop_front();return s;}
}; extern SerialT Serial;
