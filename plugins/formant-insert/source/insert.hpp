#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>

// MHAC #823: opt-in stereo insert for the exact #875 Morph contract.
// The caller owns sample-offset events and calls prepare off the audio thread.
namespace mhac {
struct InsertControls {
    bool enabled=false;
    double morph=.5, wet=.85, wetGain=1.;
};
template<class Core> class MorphInsert {
    Core core_{};
    std::uint32_t fade_=0, position_=0;
    double gain_=1., amount_=0., alpha_=0.;
    static double valid(double x,double lo,double hi,double fallback) noexcept {
        return std::isfinite(x)?std::clamp(x,lo,hi):fallback;
    }
public:
    bool prepare(double rate) noexcept {
        if(!core_.prepare(rate)) return false;
        fade_=static_cast<std::uint32_t>(std::ceil(.012*rate));
        alpha_=-std::expm1(-1/(.012*rate));
        reset(); return true;
    }
    void reset() noexcept {
        position_=0; gain_=1.; amount_=0.;
        for(auto& ch:core_.bank) for(auto& voice:ch) for(auto& r:voice) r.x=r.y=0.;
        core_.mix=.5; core_.wet=1.;
    }
    std::array<float,2> tick(std::array<float,2> in,InsertControls c) noexcept {
        // True bypass: no DSP, clipping, sanitization, or arithmetic on input.
        if(!fade_ || (!c.enabled && position_==0)) return in;
        if(c.enabled && position_<fade_) ++position_;
        if(!c.enabled && position_>0) --position_;
        if(position_==0) { reset(); return in; }
        gain_+=alpha_*(valid(c.wetGain,1.,4.,gain_)-gain_);
        amount_+=alpha_*(valid(c.wet,0.,1.,amount_)-amount_);
        const auto y=core_.tick(in[0],in[1],c.morph,1.);
        const double w=amount_*double(position_)/double(fade_);
        for(unsigned ch=0;ch<2;++ch) {
            const double dry=valid(in[ch],-1.,1.,0.);
            in[ch]=static_cast<float>(std::clamp(dry+w*(gain_*double(y[ch])-dry),-1.,1.));
        }
        return in;
    }
    bool bypassed() const noexcept {return position_==0;}
    std::uint32_t transitionSamples() const noexcept {return fade_;}
};
}
