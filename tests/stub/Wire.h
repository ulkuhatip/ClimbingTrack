#pragma once
struct WireT{void begin(int,int){} void begin(){} void setClock(long){} void beginTransmission(int){} int endTransmission(){return 0;}}; extern WireT Wire;
