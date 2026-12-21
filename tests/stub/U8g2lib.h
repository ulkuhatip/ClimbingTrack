#pragma once
#include <string>
#define U8G2_R0 0
#define U8X8_PIN_NONE 255
struct u8font{}; static u8font u8g2_font_6x10_tf,u8g2_font_logisoso24_tn,u8g2_font_5x7_tf;
struct U8G2_SSD1306_128X64_NONAME_F_HW_I2C{ std::string screen;
 U8G2_SSD1306_128X64_NONAME_F_HW_I2C(int,int,int,int){}
 void setI2CAddress(int){} bool begin(){return true;} void setBusClock(long){}
 void clearBuffer(){screen.clear();} void setFont(const u8font&){} void drawStr(int x,int y,const char*s){screen+=std::string(s)+" | ";}
 void drawHLine(int,int,int){} void drawFrame(int,int,int,int){} void drawBox(int,int,int,int){} void sendBuffer(){} };
typedef U8G2_SSD1306_128X64_NONAME_F_HW_I2C U8G2_SH1106_128X64_NONAME_F_HW_I2C;
