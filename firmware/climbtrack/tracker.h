#pragma once
#include <stdint.h>
// Independent hysteresis/debounce logic; near = active/upper position.
// Start with a verified far baseline. Missing readings never count as movement.
struct Tracker {
  float nearCm=25, farCm=40;
  bool armed=false, active=false, candidate=false;
  unsigned stable=0, reps=0;
  uint32_t activeStart=0, maxHang=0;
  bool update(float cm,uint32_t now) {
    if(cm<2 || cm>400){stable=0;return false;}
    bool desired=active ? cm<farCm : cm<=nearCm;
    if(!armed){
      if(cm>=farCm){if(++stable>=3){armed=true;stable=0;}}else stable=0;
      return false;
    }
    if(desired==active){stable=0;return false;}
    if(stable==0 || candidate!=desired){candidate=desired;stable=1;return false;}
    if(++stable<3)return false;
    stable=0;active=desired;
    if(active) activeStart=now;
    else {++reps;uint32_t span=now-activeStart;if(span>maxHang)maxHang=span;}
    return true;
  }
  uint32_t hangMs(uint32_t now)const {
    uint32_t current=active?now-activeStart:0;
    return current>maxHang?current:maxHang;
  }
};
