#include "Vm.h"
#include "verilated.h"
#include <cstdio>
#include <cstdint>
static uint32_t rng=12345; static uint32_t rnd(){rng^=rng<<13;rng^=rng>>17;rng^=rng<<5;return rng;}
int main(){
  Vm* m=new Vm; uint64_t n=200000, mm=0;
  auto eval=[&](uint32_t a,uint32_t b,uint32_t c){
    m->w0=a;m->w1=b;m->w2=c;m->eval();
    uint32_t x = (uint32_t)m->g_status | ((uint32_t)m->h_status<<8) | ((uint32_t)(m->diff)<<16);
    return x;
  };
  for(uint64_t i=0;i<n;i++){
    uint32_t a=rnd(),b=rnd(),c=rnd();
    if(i%3==0) a=0xA5000000 | (rnd()&0xFFFFFF);          // magic-correct bias
    if(i%7==0) c=rnd()%1000002;                           // timeout in range
    m->w0=a;m->w1=b;m->w2=c;m->eval();
    if(m->diff){
      printf("DIVERGE w0=%08x w1=%08x w2=%08x g_status=%02x h_status=%02x g_pin=%d h_pin=%d dmask=%02x\n",
        a,b,c,(unsigned)m->g_status,(unsigned)m->h_status,(int)m->g_pin,(int)m->h_pin,(unsigned)m->diff);
      if(++mm>=5) break;
    }
  }
  printf("DIFFSUM vectors=%llu divergences=%llu\n",(unsigned long long)n,(unsigned long long)mm);
  return 0;
}
