#pragma once
// Adafruit_SSD1306 taklidi: cizim komutlarini yok sayar (ekran metni ui.screen'de tutulur).
#include "Wire.h"
#define SSD1306_SWITCHCAPVCC 2
#define SSD1306_WHITE 1
#define SSD1306_BLACK 0
struct Adafruit_SSD1306{
  Adafruit_SSD1306(int,int,WireT*,int){}
  bool begin(int,int){return true;}
  void clearDisplay(){} void display(){} void setTextSize(int){} void setTextColor(int){} void setTextWrap(bool){}
  void setCursor(int,int){} void print(const char*){} void fillRect(int,int,int,int,int){} void drawRect(int,int,int,int,int){}
  void drawLine(int,int,int,int,int){}
};
