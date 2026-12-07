// MHAC #823: experimental phonetic spectral morph, creative interpretation.
// Host-independent C++17 DSP; no VST adapter or human-evidence claim.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <fstream>
#include <filesystem>
#include <random>
#include <limits>
#include <stdexcept>
#include <vector>

namespace mhac {
constexpr double pi=3.14159265358979323846;
struct Resonator {
    double a=0,b=0,k=0,x=0,y=0;
    void prepare(double sr,double f,double bw) {
        const double r=std::exp(-pi*bw/sr), w=2*pi*f/sr;
        a=r*std::cos(w); b=r*std::sin(w); k=1-r; x=y=0;
    }
    double tick(double s) noexcept {
        const double u=a*x-b*y+k*s, v=b*x+a*y;
        x=std::abs(u)<1e-24?0:u; y=std::abs(v)<1e-24?0:v;
        return x;
    }
};
struct Morph {
    std::array<std::array<std::array<Resonator,3>,2>,2> bank{};
    double mix=0,wet=0,alpha=0;
    bool prepare(double sr) noexcept {
        if(!std::isfinite(sr)||sr<16000||sr>192000)return false;
        constexpr double f[2][3]={{800,1150,2900},{270,2290,3010}};
        constexpr double bw[3]={110,150,220};
        for(auto& ch:bank)for(unsigned v=0;v<2;++v)for(unsigned j=0;j<3;++j)
            ch[v][j].prepare(sr,f[v][j],bw[j]);
        alpha=-std::expm1(-1/(.012*sr)); mix=wet=0; return true;
    }
    std::array<float,2> tick(float l,float r,double target,double amount) noexcept {
        if(!std::isfinite(target))target=mix;
        if(!std::isfinite(amount))amount=wet;
        mix+=alpha*(std::clamp(target,0.,1.)-mix);
        wet+=alpha*(std::clamp(amount,0.,1.)-wet);
        std::array<float,2> out{}, in{l,r};
        constexpr double weights[3]={.5,.3,.2};
        for(unsigned c=0;c<2;++c) {
            const double s=std::isfinite(in[c])?std::clamp(double(in[c]),-1.,1.):0;
            double v[2]={};
            for(unsigned i=0;i<2;++i)for(unsigned j=0;j<3;++j)
                v[i]+=weights[j]*bank[c][i][j].tick(s);
            out[c]=float(std::clamp((1-wet)*s+wet*((1-mix)*v[0]+mix*v[1]),-1.,1.));
        }
        return out;
    }
};
}
void require(bool b){if(!b)throw std::runtime_error("test failed");}
void test(){
    for(double sr:{16000.,44100.,48000.,96000.,192000.}){
        mhac::Morph a,b; require(a.prepare(sr)&&b.prepare(sr));
        for(int i=0;i<1000;++i)require(a.tick(0,0,1,1)==(std::array<float,2>{0,0}));
        require(a.prepare(sr));
        std::vector<std::array<float,2>> expected;
        for(int i=0;i<12000;++i){float x=float(std::sin(i*.13)); auto y=a.tick(x,0,(i%2000)/1999.,.9);require(std::isfinite(y[0])&&std::abs(y[0])<=1&&y[1]==0);expected.push_back(y);}
        for(int base=0;base<12000;base+=137)for(int i=base;i<std::min(base+137,12000);++i)require(b.tick(float(std::sin(i*.13)),0,(i%2000)/1999.,.9)==expected[i]);
        auto y=b.tick(std::numeric_limits<float>::infinity(),0,NAN,NAN);require(std::isfinite(y[0]));
        require(b.prepare(sr));for(int i=0;i<1000;++i)require(b.tick(.25f,-.25f,0,0)==(std::array<float,2>{.25f,-.25f}));
        require(b.prepare(sr)); b.tick(1,0,0,1); for(int i=0;i<int(sr);++i)y=b.tick(0,0,0,1);require(std::abs(y[0])<1e-12);
    }
    mhac::Morph a,b;require(a.prepare(48000)&&b.prepare(48000)); double e0=0,e1=0;
    for(int i=0;i<48000;++i){float x=float(std::sin(2*mhac::pi*800*i/48000)); auto u=a.tick(x,0,0,1),v=b.tick(x,0,1,1);if(i>24000){e0+=u[0]*u[0];e1+=v[0]*v[0];}}
    require(e0>4*e1);require(!a.prepare(0));std::cout<<"PASS five rates, silence, bypass, bounded/finite output, channel isolation, partition parity, impulse decay, formant contrast ratio "<<e0/e1<<"\n";
}
// Offline CLI only. The DSP above is unchanged.
namespace fs = std::filesystem;
struct Staging {
    fs::path dir;
    ~Staging() { if(!dir.empty()) { std::error_code ec; fs::remove_all(dir,ec); } }
    Staging(const Staging&) = delete;
    Staging& operator=(const Staging&) = delete;
    explicit Staging(const fs::path& parent) {
        std::random_device random;
        for(unsigned attempt=0;attempt<32;++attempt) {
            auto candidate=parent/(".mhac-morph-"+std::to_string(random())+"-"+std::to_string(random()));
            if(fs::create_directory(candidate)) { dir=std::move(candidate); return; }
        }
        throw std::runtime_error("cannot reserve staging directory");
    }
};
int main(int argc,char** argv){
    try {test(); if(argc==1)return 0; if(argc!=3)return 2;
        const fs::path input=fs::absolute(argv[1]), output=fs::absolute(argv[2]);
        using Frame=std::array<float,2>;
        if(!fs::is_regular_file(input))throw std::runtime_error("input must be a regular file");
        const auto size=fs::file_size(input);
        if(size%sizeof(Frame)!=0)throw std::runtime_error("input contains a partial stereo frame");
        if(fs::exists(fs::symlink_status(output)))throw std::runtime_error("output already exists; choose a new path");
        std::ifstream in(input,std::ios::binary);
        if(!in)throw std::runtime_error("cannot open input");
        Staging staging(output.parent_path());
        const auto temporary=staging.dir/"render.raw";
        std::ofstream out(temporary,std::ios::binary);
        if(!out)throw std::runtime_error("cannot open staging output");
        mhac::Morph m;require(m.prepare(48000));Frame s;std::uint64_t i=0;
        while(in.read(reinterpret_cast<char*>(s.data()),sizeof(s))){double t=double(i++)/48000;auto y=m.tick(s[0],s[1],.5-.5*std::cos(2*mhac::pi*.4*t),.85);out.write(reinterpret_cast<const char*>(y.data()),sizeof(y));if(!out)throw std::runtime_error("output write failed");}
        if(in.gcount()!=0||!in.eof()||in.bad()||i!=size/sizeof(Frame))throw std::runtime_error("input read failed or size changed");
        out.close();
        if(!out||fs::file_size(temporary)!=size)throw std::runtime_error("output close or length check failed");
        // Atomic no-clobber publication on filesystems supporting hard links.
        // No rename-overwrite fallback, even if a destination appears mid-render.
        fs::create_hard_link(temporary,output);
    } catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
