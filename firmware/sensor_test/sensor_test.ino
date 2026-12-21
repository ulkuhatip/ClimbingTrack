// Kablolama testi: iki HC-SR04'u SIRAYLA olcer ve Serial Monitor'e yazar (115200).
// Pinler arkadasin devresi + ikinci sensor (PIN_TABLOSU.md). Kart secimi: Deneyap Kart / Deneyap Kart 1A.
// HC-SR04: VCC=5V, GND=GND. ECHO -> 1k -> pin, pin -> 2k -> GND (gerilim bolucu ZORUNLU).
// Bu test pulseIn kullanir (basit olsun diye); asil firmware (climbtrack_duo) kesme ile bloklamadan olcer.
const int TRIG1=D0, ECHO1=D1;   // Istasyon 1 (GPIO23 / GPIO22)
const int TRIG2=D9, ECHO2=D13;  // Istasyon 2 (GPIO2 / GPIO12) - ikinci sensor yoksa "NO_ECHO" yazar
// D9 (GPIO2) ve D13 (GPIO12) ESP32 acilis pinleridir: yukleme/acilis sorunlari icin PIN_TABLOSU.md
float olc(int trig,int echo){
  digitalWrite(trig,LOW); delayMicroseconds(2);
  digitalWrite(trig,HIGH); delayMicroseconds(10); digitalWrite(trig,LOW);
  unsigned long us=pulseIn(echo,HIGH,25000);
  return us?us*0.0343f/2:-1;
}
void setup(){
  Serial.begin(115200);
  pinMode(TRIG1,OUTPUT); pinMode(ECHO1,INPUT); digitalWrite(TRIG1,LOW);
  pinMode(TRIG2,OUTPUT); pinMode(ECHO2,INPUT); digitalWrite(TRIG2,LOW);
}
void loop(){
  float a=olc(TRIG1,ECHO1); delay(40);   // sirali: once 1, 40 ms sonra 2
  float b=olc(TRIG2,ECHO2); delay(40);
  if(a<0) Serial.print("S1 NO_ECHO   "); else Serial.printf("S1 %6.1f cm  ",a);
  if(b<0) Serial.println("S2 NO_ECHO");   else Serial.printf("S2 %6.1f cm\n",b);
}
