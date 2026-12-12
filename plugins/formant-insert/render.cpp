#include "automation.hpp"
#include <iostream>
#include <vector>
#include <cstdio>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
using namespace mhac::spectral;
// Offline audition probe: raw interleaved binary32 stereo at 48 kHz, little-endian host.
// Stdout only, no file mutation or replacement; caller selects fresh output.
int main(){
#ifdef _WIN32
    if(_setmode(_fileno(stdin),_O_BINARY)<0||_setmode(_fileno(stdout),_O_BINARY)<0)return 2;
#endif
    constexpr int n=240000;
    std::vector<float> inter(2*n),l(n),r(n),a(n),b(n);
    std::cin.read(reinterpret_cast<char*>(inter.data()),8*n);
    // A failed terminal read is not proof of EOF. The default synchronized
    // C++ stream can report EOF for a C stdio read error.
    if(std::cin.gcount()!=8*n||std::cin.peek()!=EOF||std::cin.bad()||std::ferror(stdin))return 2;
    for(int i=0;i<n;++i){l[i]=inter[2*i];r[i]=inter[2*i+1];if(!std::isfinite(l[i])||!std::isfinite(r[i]))return 2;}
    const Point bypass[]={{24000,0},{216000,1}}, wet[]={{24000,.8}}, gain[]={{24000,2./3}};
    std::array<Point,41> morph{};
    for(unsigned i=0;i<morph.size();++i)morph[i]={24000+int(i)*4800,.5-.5*std::cos(i*mhac::pi/10)};
    const Queue q[]={{0,bypass,2},{1,morph.data(),int(morph.size())},{2,wet,1},{3,gain,1}};
    Processor p; Meter m{};
    if(!p.prepare(48000)||!p.process(l.data(),r.data(),a.data(),b.data(),n,q,4,m))return 3;
    for(int i=0;i<n;++i){inter[2*i]=a[i];inter[2*i+1]=b[i];}
    std::cout.write(reinterpret_cast<const char*>(inter.data()),8*n);
    std::cerr<<"peak="<<m.peak<<" rail_samples="<<m.rails<<"\n";
    return std::cout?0:4;
}
