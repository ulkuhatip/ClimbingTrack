#pragma once
// Joystick ile OLED menusu: kullanici, egzersiz, hedef, planlanan dinlenme, SET BASLAT.
// Degerleri climbtrack.ino'daki globallerde degistirir (seri komutlarla ayni degiskenler).
// Set baslatma/durdurma isini kendisi yapmaz, MenuAct dondurur; climbtrack.ino uygular.
#include "joystick.h"
#include <cstdio>

extern String user, userName, cardUid, mode;
extern float target, rest;

enum MenuItem { MI_USER, MI_MODE, MI_TARGET, MI_REST, MI_START, MI_COUNT };
enum MenuAct  { MA_NONE, MA_START, MA_STOP, MA_CHANGED };

static int menuSel=MI_USER;
static bool menuOpen=false;   // dinlenme ekranindayken joystick oynatilinca menu acilir
static char menuMsg[40]="";   // son degisiklik, seri monitore yazilir

#define MENU_USERS 9          // U01..U09; RFID karti ile gelen baska kod da gosterilir

static int menuUserNo(){      // "U03" -> 3, baska format -> 0
  if(user.length()==3&&user[0]=='U'&&user[1]>='0'&&user[1]<='9'&&user[2]>='0'&&user[2]<='9')
    return (user[1]-'0')*10+(user[2]-'0');
  return 0;
}

static void menuAdjust(int dir){
  char b[8];
  switch(menuSel){
    case MI_USER:{
      int n=menuUserNo()+dir;
      if(n<1)n=MENU_USERS;
      if(n>MENU_USERS)n=1;
      snprintf(b,sizeof b,"U%02d",n);
      // Joystick ile secilen kullanici, onceki RFID kartini gecersiz kilar (USER komutuyla ayni kural).
      user=b;userName="";cardUid="";
      snprintf(menuMsg,sizeof menuMsg,"user=%s",user.c_str());break;}
    case MI_MODE:
      mode=mode=="pullup"?"hang":"pullup";
      target=mode=="pullup"?5:10;   // her egzersizin makul varsayilan hedefi
      snprintf(menuMsg,sizeof menuMsg,"mode=%s target=%.0f",mode.c_str(),target);break;
    case MI_TARGET:{
      float mx=mode=="pullup"?30:120;
      target+=dir;
      if(target<1)target=1;
      if(target>mx)target=mx;
      snprintf(menuMsg,sizeof menuMsg,"target=%.0f",target);break;}
    case MI_REST:
      rest+=15*dir;
      if(rest<0)rest=0;
      if(rest>600)rest=600;
      snprintf(menuMsg,sizeof menuMsg,"rest_plan=%.0f",rest);break;
  }
}

// resting: set bitti, dinlenme/ozet ekrani gosteriliyor.
inline MenuAct menuHandle(JoyEv e,bool running,bool resting){
  if(e==JOY_NONE)return MA_NONE;
  if(running) return e==JOY_PRESS?MA_STOP:MA_NONE;           // set sirasinda: butona bas = STOP
  if(resting&&!menuOpen){                                    // dinlenme ekrani
    if(e==JOY_PRESS)return MA_START;                         // bas = sonraki set
    menuOpen=true;menuSel=MI_START;return MA_NONE;           // oynat = menuyu ac
  }
  switch(e){
    case JOY_UP:   menuSel=(menuSel+MI_COUNT-1)%MI_COUNT;return MA_NONE;
    case JOY_DOWN: menuSel=(menuSel+1)%MI_COUNT;return MA_NONE;
    case JOY_LEFT: case JOY_RIGHT:
      if(menuSel==MI_START)return MA_NONE;
      menuAdjust(e==JOY_RIGHT?1:-1);return MA_CHANGED;
    case JOY_PRESS:
      if(menuSel==MI_START)return MA_START;
      menuSel++;return MA_NONE;                              // bas = sonraki satir
    default:return MA_NONE;
  }
}
inline void menuOnStop(){menuOpen=false;menuSel=MI_START;}   // set bitince dinlenme ekrani gelir

// OLED satiri (feedback.h ciziyor). i: MenuItem.
inline void menuLine(int i,char* b,int n){
  const char* s=menuSel==i?">":" ";
  switch(i){
    case MI_USER:
      if(userName.length())snprintf(b,n,"%sKullanici %s %s",s,user.c_str(),userName.c_str());
      else snprintf(b,n,"%sKullanici %s%s",s,user.c_str(),cardUid.length()?" (kart)":"");
      break;
    case MI_MODE:  snprintf(b,n,"%sEgzersiz  %s",s,mode=="pullup"?"BARFIKS":"HANGBOARD");break;
    case MI_TARGET:snprintf(b,n,"%sHedef     %.0f %s",s,target,mode=="pullup"?"tekrar":"sn");break;
    case MI_REST:  snprintf(b,n,"%sDinlenme  %.0f sn (plan)",s,rest);break;
    default:       snprintf(b,n,"%s[ SET BASLAT ]",s);break;
  }
}
