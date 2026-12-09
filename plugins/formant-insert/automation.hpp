#pragma once
#include "formant_core.hpp"
#include "insert.hpp"
#include <atomic>
#include <cstring>
#include <limits>
namespace mhac::spectral {
// Version 1 normalized parameter ABI: bypass, morph, wet, wet gain.
constexpr unsigned count=4;
using Values=std::array<double,count>;
constexpr Values defaults{1.,.5,.85,0.};
using Wire=std::array<std::uint8_t,36>;
inline bool valid(unsigned id,double x) noexcept {
    return id<count && std::isfinite(x) && x>=0 && x<=1 && (id!=0 || x==0 || x==1);
}
inline Wire encode(const Values& v) noexcept {
    static_assert(sizeof(double)==8 && std::numeric_limits<double>::is_iec559);
    Wire w{'F','M','0','1'};
    for(unsigned i=0;i<count;++i) {
        std::uint64_t b; std::memcpy(&b,&v[i],8);
        for(unsigned j=0;j<8;++j) w[4+i*8+j]=std::uint8_t(b>>(j*8));
    }
    return w;
}
inline bool decode(const Wire& w,Values& v) noexcept {
    if(w[0]!='F'||w[1]!='M'||w[2]!='0'||w[3]!='1') return false;
    Values candidate{};
    for(unsigned i=0;i<count;++i) {
        std::uint64_t b=0;
        for(unsigned j=0;j<8;++j) b|=std::uint64_t(w[4+i*8+j])<<(j*8);
        std::memcpy(&candidate[i],&b,8);
        if(!valid(i,candidate[i])) return false;
    }
    v=candidate; return true;
}
struct Point {std::int32_t offset; double value;};
struct Queue {unsigned id; const Point* points; std::int32_t size;};
struct Meter {float peak=0; std::uint32_t rails=0;};
// Host queues encode linear curve segments; native clients retain step targets.
// Bypass (parameter 0) is discrete under either contract.
enum class AutomationMode : std::uint8_t { Step, HostLinear };
class CurveCursor {
    Queue q_{};
    std::int32_t next_=0, previousAt_=-1, targetAt_=0;
    double previous_=0, target_=0;
    bool available_=false;
    void load() noexcept {
        available_=next_<q_.size;
        if(!available_)return;
        targetAt_=q_.points[next_].offset;
        do {target_=q_.points[next_++].value;}
        while(next_<q_.size&&q_.points[next_].offset==targetAt_);
    }
public:
    void begin(Queue q,double previous) noexcept {
        q_=q;next_=0;previousAt_=-1;previous_=previous;load();
    }
    void sample(std::int32_t frame,double& value) noexcept {
        if(!available_)return;
        if(frame==targetAt_) {
            value=previous_=target_;previousAt_=targetAt_;load();
        } else {
            value=std::clamp(previous_+(target_-previous_)*double(frame-previousAt_)/double(targetAt_-previousAt_),0.,1.);
        }
    }
};
// Snapshot parameter state only, not resonator memory. Caller serializes lifecycle.
// Fixed bounded work: up to four queues, 4096 points each; no callback allocation.
class Processor {
    MorphInsert<Morph> insert_{};
    Values values_=defaults;
    bool prepared_=false;
public:
    bool prepare(double rate) noexcept {
        if(!insert_.prepare(rate)) return false;
        prepared_=true; return true;
    }
    void reset() noexcept {insert_.reset();}
    Values values() const noexcept {return values_;}
    bool restore(const Wire& w) noexcept {
        Values v{}; if(!decode(w,v)) return false;
        values_=v; reset(); return true;
    }
    // Native steps or host-linear continuous targets, followed by unchanged donor smoothing. Duplicates: last point wins.
    // Zero-frame parameter flush accepts offset zero only. Unknown/duplicate queues reject transactionally.
    bool process(const float* l,const float* r,float* ol,float* or_,std::int32_t frames,
                 const Queue* q,unsigned nq,Meter& meter,AutomationMode mode=AutomationMode::Step) noexcept {
        return processBuses(l,r,ol,or_,frames,q,nq,meter,true,true,mode);
    }
    // Candidate policy: inactive input is silence, inactive output is discarded.
    // Keep parameter/DSP progression without touching inactive host buffers.
    // Inactive output meters report zero (no delivered output).
    bool processBuses(const float* l,const float* r,float* ol,float* or_,std::int32_t frames,
                      const Queue* q,unsigned nq,Meter& meter,bool inputActive,bool outputActive,
                      AutomationMode mode=AutomationMode::Step) noexcept {
        if(!prepared_||frames<0||nq>count||(nq&&!q)||
           (frames&&((inputActive&&(!l||!r))||(outputActive&&(!ol||!or_||ol==or_))))) return false;
        unsigned seen=0;
        for(unsigned k=0;k<nq;++k) {
            if(q[k].id>=count || (seen&(1u<<q[k].id)) || q[k].size<0 || q[k].size>4096 || (q[k].size&&!q[k].points)) return false;
            seen|=1u<<q[k].id; std::int32_t last=-1;
            for(std::int32_t j=0;j<q[k].size;++j) {
                const auto p=q[k].points[j];
                if(p.offset<0||p.offset<last||(frames?p.offset>=frames:p.offset!=0)||!valid(q[k].id,p.value)) return false;
                last=p.offset;
            }
        }
        std::array<std::int32_t,count> pos{};
        std::array<CurveCursor,count> curves{};
        const bool linear=frames!=0&&mode==AutomationMode::HostLinear;
        if(linear)for(unsigned k=0;k<nq;++k)
            if(q[k].id!=0)curves[k].begin(q[k],values_[q[k].id]);
        auto apply=[&](std::int32_t frame) {
            for(unsigned k=0;k<nq;++k) {
                if(linear&&q[k].id!=0)curves[k].sample(frame,values_[q[k].id]);
                else while(pos[k]<q[k].size&&q[k].points[pos[k]].offset==frame)
                    values_[q[k].id]=q[k].points[pos[k]++].value;
            }
        };
        Meter m{};
        if(!frames) apply(0);
        for(std::int32_t i=0;i<frames;++i) {
            apply(i);
            auto y=insert_.tick({inputActive?l[i]:0.f,inputActive?r[i]:0.f},{values_[0]==0,values_[1],values_[2],1+3*values_[3]});
            if(!outputActive) continue;
            ol[i]=y[0]; or_[i]=y[1];
            for(float x:y) if(std::isfinite(x)) {
                const float a=std::abs(x); m.peak=std::max(m.peak,a);
                if(a>=1 && m.rails!=UINT32_MAX) ++m.rails;
            }
        }
        meter=m; return true;
    }
};
}
