// ESKI TEK ISTASYON FIRMWARE (v1): ESKI PIN PLANI (ECHO=A0, joystick A4/A5). Mevcut devrede A0 artik joystick X!
// Guncel devre icin firmware/climbtrack_duo kullanin (ENABLE_STATION2 0 = tek sensor). Bu klasor yalnizca karsilastirma/test icin tutuldu.
// Bench MVP. One HC-SR04, two modes. USB serial commands.
// Assumes Deneyap Kart 1A pinout; check actual revision before wiring.
// Near zone must correspond to upper pull-up / proxy hang pose; calibrate experimentally.
#include "tracker.h"
#include "pins.h"
#include "rfid_reader.h"
#include <ctype.h>
#include <cstdio>
// For optional local Wi-Fi, copy wifi_config.h.example to wifi_config.h and enable.
#define ENABLE_WIFI 0
// Joystick takili degilse 0 yapin: bos (floating) analog pinler rastgele menu hareketi uretebilir.
#define ENABLE_JOYSTICK 1
#if ENABLE_WIFI
#include <WiFi.h>
#include <HTTPClient.h>
#include "wifi_config.h"
#endif
const int TRIG=PIN_TRIG,ECHO=PIN_ECHO;  // pins.h
Tracker tracker;
String user="U01",session="bench01",mode="pullup";
String userName="";  // display name sent by the USB bridge after an RFID scan (for OLED)
String cardUid="";   // last scanned RFID card; sent with each set so the PC can map card -> user
int setIndex=1;float target=5,rest=90;  // rest = PLANNED rest (countdown); measured rest is below
#include "joystick.h"
RestClock restClock;                     // real rest: previous STOP -> this START
float lastRestS=0;bool lastRestMeasured=false;
#include "feedback.h"  // OLED + buzzer + joystick menu (globals above must be declared first)
JoyDecoder joy;
bool running=false,valid=true,reportDistance=true;
uint32_t lastSample=0, lastPrint=0, lastValid=0;
float measure(){
  digitalWrite(TRIG,LOW);delayMicroseconds(2);
  digitalWrite(TRIG,HIGH);delayMicroseconds(10);digitalWrite(TRIG,LOW);
  unsigned long us=pulseIn(ECHO,HIGH,25000);
  return us?us*0.0343f/2:-1;
}
bool safeId(String s){
  if(s.length()==0||s.length()>32)return false;
  for(unsigned i=0;i<s.length();i++)if(!isalnum(s[i])&&s[i]!='-'&&s[i]!='_')return false;
  return true;
}
void startSet(){
  float n=tracker.nearCm,f=tracker.farCm;
  tracker=Tracker();tracker.nearCm=n;tracker.farCm=f;
  running=true;valid=true;lastValid=millis();
  // Measured rest of this set. First set of a session/user has no previous STOP: planned value, flagged.
  float r=restClock.seconds(millis());
  lastRestMeasured=r>=0;lastRestS=lastRestMeasured?r:rest;
  Serial.printf("START set=%d user=%s mode=%s target=%.0f rest_before=%.1f s (%s)\n",setIndex,user.c_str(),mode.c_str(),target,lastRestS,lastRestMeasured?"measured":"planned, first set");
  Serial.println("START: establish FAR position first");
  fbOnStart();
}
void stopSet(){
  if(!running)return;
  uint32_t now=millis();running=false;
  valid=valid&&tracker.armed&&!tracker.active&&(now-lastValid<500);
  float actual=mode=="pullup"?tracker.reps:tracker.hangMs(now)/1000.0f;
  // Include only verified sensor results in the real dataset.
  char payload[480];
  snprintf(payload,sizeof(payload),"{\"type\":\"set\",\"user_id\":\"%s\",\"session_id\":\"%s\",\"set_index\":%d,\"exercise\":\"%s\",\"target\":%.2f,\"actual\":%.2f,\"rest_before_s\":%.2f,\"rest_measured\":%s,\"rfid_uid\":\"%s\",\"valid\":%s}\n",
    user.c_str(),session.c_str(),setIndex,mode.c_str(),target,actual,lastRestS,lastRestMeasured?"true":"false",cardUid.c_str(),valid?"true":"false");
  Serial.print(payload);
  restClock.onStop(now);   // rest of the next set starts now
  fbOnStop(valid,actual,target,setIndex);
#if ENABLE_WIFI
  if(valid && WiFi.status()==WL_CONNECTED){
    HTTPClient request;
    request.setConnectTimeout(2000);
    request.setTimeout(3000);
    if(request.begin(CLIMBTRACK_URL)){
      request.addHeader("Content-Type","application/json");
      request.addHeader("X-ClimbTrack-Token",CLIMBTRACK_TOKEN);
      int code=request.POST(String(payload));
      Serial.printf("Wi-Fi HTTP status: %d\n",code);
      request.end();
    }
  } else if(valid) Serial.println("Wi-Fi offline — USB output retained.");
#endif
  ++setIndex;
}
void command(String s){
  s.trim();
  if(s=="STOP"){stopSet();return;}
  if(s=="START"){if(!running)startSet();return;}
  if(running){Serial.println("Stop current set first");return;}
  if(s=="PULL"){mode="pullup";Serial.println(mode);return;}
  if(s=="HANG"){mode="hang";Serial.println(mode);return;}
  // Manual USER clears the card, so a typed user is never overridden by an old card on the PC side.
  // A different user never inherits the previous user's rest timer.
  if(s.startsWith("USER ")){String v=s.substring(5);if(safeId(v)){if(v!=user)restClock.reset();user=v;userName="";cardUid="";Serial.println("USER="+user);}return;}
  // Sent by usb_bridge.py after it found the scanned card in SQLite.
  if(s.startsWith("CARDUSER ")){String v=s.substring(9);if(safeId(v)&&cardUid.length()){if(v!=user)restClock.reset();user=v;userName="";Serial.println("USER="+user+" (RFID)");}return;}
  if(s.startsWith("NAME ")){String v=s.substring(5);v.trim();bool ok=v.length()>0&&v.length()<=20;for(unsigned i=0;ok&&i<v.length();i++)ok=isalnum(v[i])||v[i]==' '||v[i]=='-'||v[i]=='_'||v[i]=='.';if(ok){userName=v;Serial.println("NAME="+userName);}return;}
  if(s=="CARD UNKNOWN"){Serial.println("RFID card not registered on PC: sets will be rejected until it is (python users.py add ...)");return;}
  if(s.startsWith("SESSION ")){String v=s.substring(8);if(safeId(v)){session=v;setIndex=1;restClock.reset();Serial.println("SESSION="+session);}return;}
  if(s.startsWith("TARGET ")){float v=s.substring(7).toFloat();if(v>0)target=v;return;}
  if(s.startsWith("REST ")){float v=s.substring(5).toFloat();if(v>=0)rest=v;return;}
  if(s.startsWith("CAL ")){float n,f;if(sscanf(s.c_str(),"CAL %f %f",&n,&f)==2 && n>=2 && f>n+2 && f<=400){tracker.nearCm=n;tracker.farCm=f;Serial.println("Calibration accepted");}else Serial.println("Invalid calibration");return;}
  Serial.println("Commands: USER U01 | SESSION S01 | NAME Ayse | PULL | HANG | TARGET 5 | REST 90 | CAL 25 40 | START | STOP");
  Serial.println("Joystick: up/down = menu row, left/right = change value, press = next row / START / STOP. REST = planned rest; real rest is measured STOP->START.");
}
// Joystick: menu events. Every change is printed so the serial monitor proves what the OLED shows.
void joystickPoll(){
#if !ENABLE_JOYSTICK
  return;
#endif
  uint32_t now=millis();
  JoyEv e=joy.update(analogRead(PIN_JOY_X),analogRead(PIN_JOY_Y),digitalRead(PIN_JOY_SW)==LOW,now);
  if(e==JOY_NONE)return;
  String before=user;
  bool resting=!running&&(fbPhase==FB_REST||fbPhase==FB_SUMMARY);
  MenuAct a=menuHandle(e,running,resting);
  Serial.printf("JOY %s",joyName(e));
  if(a==MA_START){Serial.println(" -> START");startSet();}
  else if(a==MA_STOP){Serial.println(" -> STOP");stopSet();}
  else if(a==MA_CHANGED){
    if(user!=before)restClock.reset();   // same rule as the USER command
    Serial.printf(" -> %s\n",menuMsg);
  } else Serial.println();
}
void setup(){
  Serial.begin(115200);Serial.setTimeout(50);
  pinMode(TRIG,OUTPUT);pinMode(ECHO,INPUT);digitalWrite(TRIG,LOW);
  pinMode(PIN_JOY_SW,INPUT_PULLUP);  // X/Y are analog inputs (ADC1), no pinMode needed
  fbBegin();
#if ENABLE_WIFI
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID,WIFI_PASSWORD);
#endif
  rfidSetup();
  command("HELP");
}
void loop(){
  if(Serial.available())command(Serial.readStringUntil('\n'));
  joystickPoll();
  fbUpdate();
  // Cards are read only between sets, so a scan never changes the user of a running set.
  String uid;
  if(!running&&rfidPoll(uid)){cardUid=uid;Serial.printf("{\"type\":\"rfid\",\"uid\":\"%s\"}\n",uid.c_str());}
  uint32_t now=millis();
  if(now-lastSample<80)return;lastSample=now;
  float cm=measure();now=millis();
  fbSetDistance(cm);
  if(cm>=2&&cm<=400){
    lastValid=now;
    if(running&&tracker.update(cm,now)){Serial.println(tracker.active?"NEAR":"FAR");fbOnTransition(tracker.active);}
  }else if(running){
    tracker.update(-1,now);
    if(now-lastValid>500){valid=false;}
  }
  if(now-lastPrint>=300){
    lastPrint=now;
    Serial.printf("distance=%.1f cm reps=%u hang=%.2f s %s",cm,tracker.reps,tracker.hangMs(now)/1000.0,running?"RUN":"IDLE");
    if(!running&&restClock.has)Serial.printf(" rest=%.1f",restClock.seconds(now));  // live rest for the dashboard
    Serial.println();
  }
}
