#pragma once
#include <cmath>
namespace mhac::spectral {
// VST3 normalized discrete parameter values are quantized at ingress only.
// FM01 and native automation retain the original strict binary ABI.
inline bool normalizeHostPoint(unsigned id,double& v) noexcept {
    if(id>=4||!std::isfinite(v)||v<0.||v>1.)return false;
    if(id==0)v=v>=.5?1.:0.;
    return true;
}
}
