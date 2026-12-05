#include "automation.hpp"
#include <cassert>
#include <iostream>
#include <vector>
using namespace mhac::spectral;
int main(){
  constexpr int n=48000;
  std::vector<float> l(n),r(n),a(n),b(n),c(n),d(n);
  for(int i=0;i<n;++i){l[i]=float(std::sin(2*mhac::pi*800*i/48000));r[i]=-.25f*l[i];}
  Processor p,s; Meter m{},z{}; assert(p.prepare(48000)&&s.prepare(48000));
  assert(p.process(l.data(),r.data(),a.data(),b.data(),n,nullptr,0,m));
  assert(a==l&&b==r); assert(p.values()==defaults);
  const Point bypass[]={{100,0},{32000,1}}, morph[]={{100,0},{10000,.5},{20000,0}}, wet[]={{100,1}}, gain[]={{100,1}};
  const Queue q[]={{0,bypass,2},{1,morph,3},{2,wet,1},{3,gain,1}};
  assert(p.process(l.data(),r.data(),a.data(),b.data(),n,q,4,m));
  assert(m.rails>0&&m.peak==1); assert(a[99]==l[99]&&b[99]==r[99]);
  for(int i=32576;i<n;++i) assert(a[i]==l[i]&&b[i]==r[i]);
  // Independent slicing of identical absolute events; no block-dependent modulation.
  for(int start=0;start<n;start+=127){
    const int len=std::min(127,n-start); Point points[4][3]{}; Queue qs[4]{};
    for(unsigned k=0;k<4;++k){qs[k]={k,points[k],0};for(int j=0;j<q[k].size;++j){const auto x=q[k].points[j];if(x.offset>=start&&x.offset<start+len)points[k][qs[k].size++]={x.offset-start,x.value};}}
    assert(s.process(l.data()+start,r.data()+start,c.data()+start,d.data()+start,len,qs,4,z));
  }
  assert(!std::memcmp(a.data(),c.data(),n*4)&&!std::memcmp(b.data(),d.data(),n*4));
  assert(p.values()==s.values()); auto wire=encode(p.values()); assert(s.restore(wire)); assert(encode(s.values())==wire);
  auto bad=wire;bad[0]=0;assert(!s.restore(bad)&&encode(s.values())==wire);
  bad=encode({1,.5,.85,std::numeric_limits<double>::quiet_NaN()});assert(!s.restore(bad)&&encode(s.values())==wire);
  Point invalid[]={{0,.1},{n,.2}}; Queue badq{1,invalid,2}; a[0]=123; const auto old=m;
  assert(!p.process(l.data(),r.data(),a.data(),b.data(),n,&badq,1,m)); assert(a[0]==123&&encode(p.values())==wire&&m.rails==old.rails);
  Queue dup[]={{1,nullptr,0},{1,nullptr,0}}; assert(!p.process(nullptr,nullptr,nullptr,nullptr,0,dup,2,m));
  Point flush[]={{0,.25},{0,.75}}; Queue fq{1,flush,2}; assert(p.process(nullptr,nullptr,nullptr,nullptr,0,&fq,1,m)&&p.values()[1]==.75);
  assert(p.restore(encode(defaults))); l[0]=-0.f; l[1]=std::numeric_limits<float>::quiet_NaN();
  assert(p.process(l.data(),r.data(),l.data(),r.data(),n,nullptr,0,m)); assert(std::signbit(l[0])&&std::isnan(l[1]));
  std::cout<<"AUTOMATION_STATE_PASS 48000 frames, exact 127-sample partition, bypass, rail meter, state and invalid queue refusal; active rail samples="<<old.rails<<"\n";
}
