#include "automation.hpp"
#include "host_ingress.hpp"
#include <iostream>
#include <limits>
#include <cstdlib>
using namespace mhac::spectral;
#define req(b) do { if(!(b)){std::cerr<<"FAIL "<<__LINE__<<" "<<#b<<"\n";std::abort();} } while(0)
int main(){
  for(double rate:{1000.,1234.568,12345.678,16000.,44100.,48000.,96000.,192000.,384000.,1234567.8,1250000.}){
    mhac::Morph m;req(m.prepare(rate));
    constexpr double f[2][3]={{800,1150,2900},{270,2290,3010}};
    constexpr double bw[3]={110,150,220};
    for(unsigned v=0;v<2;++v)for(unsigned j=0;j<3;++j){auto& r=m.bank[0][v][j]; if(f[v][j]>.45*rate){req(r.a==0&&r.b==0&&r.k==0);}else{req(std::hypot(r.a,r.b)<1&&r.k>0);req(std::abs(std::atan2(r.b,r.a)*rate/(2*mhac::pi)-f[v][j])<1e-8);req(std::abs(r.k-(1-std::exp(-mhac::pi*bw[j]/rate)))<1e-15);}}
    req(m.alpha==-std::expm1(-1/(.012*rate)));
    mhac::MorphInsert<mhac::Morph> ins;req(ins.prepare(rate));req(ins.transitionSamples()==std::ceil(.012*rate));
    for(int i=0;i<int(std::ceil(.06*rate));++i){auto y=ins.tick({float(.4*std::sin(.13*i)),float(.3*std::cos(.03*i))},{true,.25,.85,4.});req(std::isfinite(y[0])&&std::isfinite(y[1])&&std::abs(y[0])<=1&&std::abs(y[1])<=1);}
    for(unsigned i=0;i<ins.transitionSamples();++i)ins.tick({.1f,-.2f},{false,.25,.85,4.});req(ins.bypassed());req((ins.tick({.1f,-.2f},{false,.25,.85,4.})==std::array<float,2>{.1f,-.2f}));
    Processor a,b;req(a.prepare(rate)&&b.prepare(rate));
    constexpr int n=4096;std::array<float,n> l{},r{},x{},y{},u{},v{};for(int i=0;i<n;++i){l[i]=float(.4*std::sin(.13*i));r[i]=float(.3*std::cos(.03*i));}
    Point p[]={{31,.49},{1024,.5},{2047,.1}}, q[]={{31,0},{1024,1},{2047,0}};
    for(auto& t:p)req(normalizeHostPoint(0,t.value));
    Queue qa{0,p,3},qb{0,q,3}; Meter ma{},mb{};
    req(a.process(l.data(),r.data(),x.data(),y.data(),n,&qa,1,ma,AutomationMode::HostLinear));
    req(b.process(l.data(),r.data(),u.data(),v.data(),n,&qb,1,mb,AutomationMode::Step));req(x==u&&y==v&&a.values()==b.values());
    for(int i=0;i<n;++i)req(std::isfinite(x[i])&&std::isfinite(y[i])&&std::abs(x[i])<=1&&std::abs(y[i])<=1);
    for(int i=0;i<31;++i)req(x[i]==l[i]&&y[i]==r[i]);
    Point z{0,.75};req(normalizeHostPoint(0,z.value));Queue flush{0,&z,1};req(a.process(nullptr,nullptr,nullptr,nullptr,0,&flush,1,ma)&&a.values()[0]==1.);
    z.value=.25;auto old=a.values();req(!a.process(nullptr,nullptr,nullptr,nullptr,0,&flush,1,ma)&&a.values()==old);Values bad=old;bad[0]=.25;req(!a.restore(encode(bad))&&a.values()==old);
    std::cout<<"PASS rate "<<rate<<" actual clock, cutoff, bypass parity, wire refusal\n";
  }
  for(double v:{-1.,1.01,std::numeric_limits<double>::infinity(),std::numeric_limits<double>::quiet_NaN()})req(!normalizeHostPoint(0,v));
  for(double r:{0.,999.,1250001.,std::numeric_limits<double>::infinity(),std::numeric_limits<double>::quiet_NaN()}){Processor p;req(!p.prepare(r));}

  // Rejected reconfiguration is transactional for the core; this is not
  // a claim that a host may continue processing after failed SDK setup.
  for(double rate:{16000.,44100.,48000.,96000.,192000.}){
    for(double bad:{-1.,0.,999.,1250001.,std::numeric_limits<double>::infinity(),
                    -std::numeric_limits<double>::infinity(),std::numeric_limits<double>::quiet_NaN()}){
      Processor a,b,cold;
      Meter ma{},mb{};
      Point enable{0,0.}; Queue q{0,&enable,1};
      req(!cold.prepare(bad));
      req(!cold.process(nullptr,nullptr,nullptr,nullptr,0,&q,1,ma));
      req(a.prepare(rate)&&b.prepare(rate));
      constexpr int n=257;
      std::array<float,n> l{},r{},x{},y{},u{},v{};
      for(int i=0;i<n;++i){l[i]=float(.4*std::sin(.13*i));r[i]=float(.3*std::cos(.03*i));}
      req(a.process(l.data(),r.data(),x.data(),y.data(),n,&q,1,ma));
      req(b.process(l.data(),r.data(),u.data(),v.data(),n,&q,1,mb));
      req(x==u&&y==v);
      const auto before=encode(a.values());
      req(!a.prepare(bad)&&encode(a.values())==before);
      Point morph{0,.375}; Queue flush{1,&morph,1};
      req(a.process(nullptr,nullptr,nullptr,nullptr,0,&flush,1,ma));
      req(b.process(nullptr,nullptr,nullptr,nullptr,0,&flush,1,mb));
      req(a.process(l.data(),r.data(),x.data(),y.data(),n,nullptr,0,ma));
      req(b.process(l.data(),r.data(),u.data(),v.data(),n,nullptr,0,mb));
      req(x==u&&y==v&&ma.peak==mb.peak&&ma.rails==mb.rails&&encode(a.values())==encode(b.values()));
      req(a.prepare(48000.)&&b.prepare(48000.)&&cold.prepare(48000.));
      req(a.process(l.data(),r.data(),x.data(),y.data(),n,nullptr,0,ma));
      req(b.process(l.data(),r.data(),u.data(),v.data(),n,nullptr,0,mb));
      req(x==u&&y==v&&encode(a.values())==encode(b.values()));
      std::cout<<"PASS core rejected-rate recovery "<<rate<<" / "<<bad<<"\n";
    }
  }
}
