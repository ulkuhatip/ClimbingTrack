#include <cassert>
#include <iostream>
#include "../firmware/climbtrack/tracker.h"
int main(){
    Tracker t;
    for(int i=0;i<3;i++)t.update(50,i*100);
    assert(t.armed);
    t.update(20,300); t.update(-1,400); t.update(20,500); t.update(20,600);
    assert(!t.active);
    t.update(20,700); assert(t.active); assert(t.reps==0);
    t.update(35,800);t.update(50,900);t.update(50,1000);t.update(50,1100);
    assert(!t.active && t.reps==1 && t.maxHang==400);
    t.update(20,1200);t.update(20,1300);t.update(20,1400);assert(t.active);
    assert(t.hangMs(2400)==1000);
    std::cout<<"Tracker tests passed\n";
}
