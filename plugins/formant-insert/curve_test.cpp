#include "live_state.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <new>
#include <vector>
using namespace mhac::spectral;
// Ordinary C++ allocation trap, scoped to the authored native callback.
thread_local bool no_alloc=false;
void* operator new(std::size_t n){if(no_alloc)std::abort();if(auto* p=std::malloc(n?n:1))return p;throw std::bad_alloc();}
void* operator new[](std::size_t n){return ::operator new(n);}
void operator delete(void* p) noexcept{std::free(p);}
void operator delete[](void* p) noexcept{std::free(p);}
void operator delete(void* p,std::size_t) noexcept{std::free(p);}
void operator delete[](void* p,std::size_t) noexcept{std::free(p);}
constexpr int N=2048;
using Audio=std::array<std::array<float,N>,2>;
using Points=std::array<std::vector<Point>,count>;
constexpr Values initial{0.,.25,.75,.125}, middle{0.,.75,.25,.5}, final{0.,.125,.875,.25};
void require(bool v,const char* why){if(!v){std::cerr<<"FAIL "<<why<<'\n';std::exit(2);}}
Audio input(double rate){Audio a{};for(int i=0;i<N;++i){
    const auto t=double(i)/rate;
    a[0][i]=float(.19*std::sin(2*mhac::pi*800*t)+.12*std::sin(2*mhac::pi*270*t));
    a[1][i]=float(.17*std::sin(2*mhac::pi*1150*t)+.1*std::sin(2*mhac::pi*3010*t));
}return a;}
double target(unsigned id,int i){ // independently constructed dense dyadic oracle
    const bool second=i>=1024;
    const auto t=static_cast<long double>(second?i-1023:i+1)/1024;
    const auto a=second?middle[id]:initial[id],b=second?final[id]:middle[id];
    return double((1-t)*a+t*b);
}
Points dense(){Points p{};for(unsigned id=1;id<count;++id)for(int i=0;i<N;++i)p[id].push_back({i,target(id,i)});return p;}
Points sparse(){Points p{};for(unsigned id=1;id<count;++id)p[id]={{1023,middle[id]},{2047,final[id]}};return p;}
bool process(Processor& p,const float* l,const float* r,float* ol,float* or_,int n,const Queue* q,unsigned nq,Meter& m,bool host){
    no_alloc=true;
#ifdef BASELINE
    (void)host;const bool ok=p.process(l,r,ol,or_,n,q,nq,m);
#else
    const bool ok=p.process(l,r,ol,or_,n,q,nq,m,host?AutomationMode::HostLinear:AutomationMode::Step);
#endif
    no_alloc=false;return ok;
}
bool block(Processor& p,const Audio& in,Audio& out,int offset,int frames,const Points& points,Meter& meter,bool host){
    std::array<Queue,count> q{};unsigned n=0;
    for(unsigned id=0;id<count;++id)if(!points[id].empty())q[n++]={id,points[id].data(),int(points[id].size())};
    return process(p,in[0].data()+offset,in[1].data()+offset,out[0].data()+offset,out[1].data()+offset,frames,q.data(),n,meter,host);
}
void warm(Processor& p,double rate,const Audio& a){require(p.prepare(rate),"prepare");require(p.restore(encode(initial)),"restore");Audio discard{};Meter m;for(int i=0;i<4;++i)require(block(p,a,discard,0,N,{},m,false),"warm");}
unsigned difference(const Audio& a,const Audio& b,double& peak){unsigned n=0;peak=0;for(int i=0;i<N;++i){if(a[0][i]!=b[0][i]||a[1][i]!=b[1][i])++n;for(unsigned c=0;c<2;++c)peak=std::max(peak,std::abs(double(a[c][i])-b[c][i]));}return n;}
void raw(const char* path,const Audio& a){std::ofstream out(path,std::ios::binary);for(int i=0;i<N;++i){out.write(reinterpret_cast<const char*>(&a[0][i]),4);out.write(reinterpret_cast<const char*>(&a[1][i]),4);}require(bool(out),"raw write");}
int main(int argc,char** argv){unsigned totalDense=0,totalPartition=0;for(double rate:{16000.,44100.,48000.,96000.,192000.}){
    const auto a=input(rate);Processor p,d,part,step;warm(p,rate,a);warm(d,rate,a);warm(part,rate,a);warm(step,rate,a);
    Audio x{},y{},z{},native{};Meter mx{},my{},mz{},ms{};
    require(block(p,a,x,0,N,sparse(),mx,true),"sparse");require(block(d,a,y,0,N,dense(),my,false),"dense");
    require(block(step,a,native,0,N,sparse(),ms,false),"native step");
    constexpr std::array<int,8> lens{128,384,256,256,512,128,128,256};int pos=0;float pk=0;unsigned rails=0;
    for(int n:lens){Points q{};for(unsigned id=1;id<count;++id)q[id]={{n-1,target(id,pos+n-1)}};
        require(block(part,a,z,pos,n,q,mz,true),"partition");pk=std::max(pk,mz.peak);rails+=mz.rails;pos+=n;}
    require(pos==N&&p.values()==final&&d.values()==final&&part.values()==final,"endpoints");
    double e1,e2;const auto n1=difference(x,y,e1),n2=difference(x,z,e2);totalDense+=n1;totalPartition+=n2;
    std::cout<<"rate "<<rate<<" sparse_dense_frames "<<n1<<" max "<<e1<<" sparse_partition_frames "<<n2<<" max "<<e2<<'\n';
    if(rate==48000&&argc==5){raw(argv[1],x);raw(argv[2],y);raw(argv[3],z);raw(argv[4],native);}
#ifndef BASELINE
    require(mx.peak==my.peak&&mx.peak==pk&&mx.rails==my.rails&&mx.rails==rails,"meter parity");
    // Discrete bypass must not start early when the host schedules a future point.
    Processor bp,bd;warm(bp,rate,a);warm(bd,rate,a);Points q{};q[0]={{257,1.},{1024,0.}};Audio u{},v{};
    require(block(bp,a,u,0,N,q,mx,true)&&block(bd,a,v,0,N,q,my,false)&&u==v,"discrete bypass");
    // A pending recall supplies the implicit offset -1; explicit offset zero wins.
    Processor ar,ref;warm(ar,rate,a);warm(ref,rate,a);LiveState ls;const Values recall{0.,.5,.5,.5};
    require(ls.request(encode(recall))&&ls.apply(ar),"recall");
    std::array<Point,count> flush{};std::array<Queue,count> fq{};for(unsigned id=0;id<count;++id){flush[id]={0,recall[id]};fq[id]={id,&flush[id],1};}
    require(process(ref,nullptr,nullptr,nullptr,nullptr,0,fq.data(),count,my,false),"reference flush");
    q={};q[1]={{0,.125},{0,.25},{1023,.75}};q[2]={{1023,.75}};q[3]={{0,.875}};
    Points oracle{};for(int i=0;i<N;++i){double t=std::min(1.,double(i)/1023.);oracle[1].push_back({i,.25+.5*t});
      oracle[2].push_back({i,.5+.25*std::min(1.,double(i+1)/1024.)});oracle[3].push_back({i,.875});}
    // The non-dyadic 1023 ramp uses the same endpoint expression as the contract.
    require(block(ar,a,u,0,N,q,mx,true)&&block(ref,a,v,0,N,oracle,my,false)&&u==v,"warm recall / duplicate zero / hold");
    ls.publish(ar);Wire got{};require(ls.snapshot(got)&&got==encode(ar.values()),"FM01 state after host curve");
    const auto old=ar.values();const auto before=u;const auto oldMeter=mx;
    q={};q[1]={{0,.3},{N,.9}};require(!block(ar,a,u,0,N,q,mx,true)&&ar.values()==old&&u==before&&mx.peak==oldMeter.peak&&mx.rails==oldMeter.rails,"malformed transaction");
    // Zero-frame flush has duplicate-last semantics, does not render audio.
    Point fp[2]{{0,.25},{0,.125}};Queue f{1,fp,2};require(process(ar,nullptr,nullptr,nullptr,nullptr,0,&f,1,mx,true)&&ar.values()[1]==.125,"zero-frame flush");
    // Maximum admitted point population and one-sample endpoint.
    std::array<Point,4096> max{};for(unsigned j=0;j<max.size();++j)max[j]={0,double(j%1024)/1024};
    Queue limit{1,max.data(),int(max.size())};require(process(ar,a[0].data(),a[1].data(),u[0].data(),u[1].data(),1,&limit,1,mx,true)&&ar.values()[1]==max.back().value,"maximum duplicate queue");
    const auto stable=ar.values();Point bad{0,std::numeric_limits<double>::quiet_NaN()};Queue invalid{1,&bad,1};
    require(!process(ar,nullptr,nullptr,nullptr,nullptr,0,&invalid,1,mx,true)&&ar.values()==stable,"nonfinite flush refusal");
    Queue duplicate[2]{{1,nullptr,0},{1,nullptr,0}};
    require(!process(ar,nullptr,nullptr,nullptr,nullptr,0,duplicate,2,mx,true)&&ar.values()==stable,"duplicate queue refusal");
    require(process(ar,nullptr,nullptr,nullptr,nullptr,0,nullptr,0,mx,true)&&ar.values()==stable,"empty flush hold");
#endif
    }
    std::cout<<"total_sparse_dense "<<totalDense<<" total_sparse_partition "<<totalPartition<<'\n';
    if(totalDense||totalPartition){std::cout<<"FAIL host curve equivalence\n";return 1;}
    std::cout<<"PASS host curve equivalence and changed-path controls\n";
}
