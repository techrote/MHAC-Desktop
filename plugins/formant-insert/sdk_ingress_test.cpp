#include "live_state.hpp"
#include "host_ingress.hpp"
#include "public.sdk/source/vst/vstaudioeffect.h"
#include "public.sdk/source/vst/vsteditcontroller.h"
#include "public.sdk/source/main/pluginfactory.h"
#include "pluginterfaces/base/ibstream.h"
#include "pluginterfaces/vst/ivstparameterchanges.h"
#include "pluginterfaces/vst/vstspeaker.h"
using namespace Steinberg;
using namespace Steinberg::Vst;
namespace {
using namespace mhac::spectral;
const FUID processorID(0x5C1F12A8,0x64DC4A13,0xA298AC47,0xE3CFBC25);
const FUID controllerID(0x37BEEA43,0x4A7C42F0,0xB97DC180,0xAB6F5E51);
constexpr ParamID first=3100, peakID=3104, railID=3105;
static_assert(std::atomic<double>::is_always_lock_free);
static_assert(std::atomic<std::uint64_t>::is_always_lock_free);
bool read(IBStream* s,Wire& w){
    int32 n=0; if(!s||s->read(w.data(),int32(w.size()),&n)!=kResultOk||n!=int32(w.size()))return false;
    std::uint8_t extra=0;n=0;const auto end=s->read(&extra,1,&n);
    return n==0&&(end==kResultOk||end==kResultFalse);
}
tresult write(IBStream* s,Wire w){
    int32 n=0;return s&&s->write(w.data(),int32(w.size()),&n)==kResultOk&&n==int32(w.size())?kResultOk:kResultFalse;
}
class Effect final:public AudioEffect {
    Processor core_;
    std::array<std::array<Point,4096>,count> points_{};
    LiveState state_;
    std::atomic<bool> running_{false};
    std::atomic<uint32> tail_{48000};
    int32 maxFrames_=0;
    void publish() noexcept {state_.publish(core_);}
public:
    Effect(){setControllerClass(controllerID);publish();}
    static FUnknown* create(void*){return static_cast<IAudioProcessor*>(new Effect);}
    tresult PLUGIN_API initialize(FUnknown* context) override {
        const auto r=AudioEffect::initialize(context);if(r!=kResultOk)return r;
        addAudioInput(STR16("Stereo In"),SpeakerArr::kStereo);
        addAudioOutput(STR16("Stereo Out"),SpeakerArr::kStereo);return kResultOk;
    }
    tresult PLUGIN_API setBusArrangements(SpeakerArrangement* in,int32 ni,SpeakerArrangement* out,int32 no) override {
        if(ni!=1||no!=1||!in||!out||in[0]!=SpeakerArr::kStereo||out[0]!=SpeakerArr::kStereo)return kResultFalse;
        return AudioEffect::setBusArrangements(in,ni,out,no);
    }
    tresult PLUGIN_API canProcessSampleSize(int32 s) override{return s==kSample32?kResultTrue:kResultFalse;}
    tresult PLUGIN_API setupProcessing(ProcessSetup& s) override {
        if(running_.load()||s.symbolicSampleSize!=kSample32||s.maxSamplesPerBlock<=0||!core_.prepare(s.sampleRate))return kResultFalse;
        const auto result=AudioEffect::setupProcessing(s);if(result!=kResultOk)return result;
        maxFrames_=s.maxSamplesPerBlock;tail_.store(uint32(std::ceil(s.sampleRate)));return kResultOk;
    }
    tresult PLUGIN_API setProcessing(TBool state) override {
        if(state&&maxFrames_<=0)return kResultFalse;
        core_.reset();running_.store(state!=0);
        if(!state&&!state_.apply(core_,true))return kResultFalse;
        publish();return kResultOk;
    }
    uint32 PLUGIN_API getTailSamples() override{return tail_.load();}
    tresult PLUGIN_API getState(IBStream* s) override {
        Wire w{};return state_.snapshot(w)?write(s,w):kResultFalse;
    }
    tresult PLUGIN_API setState(IBStream* s) override {
        // Lifecycle calls and stopped restores must be serialized by the host.
        // Active state requests publish only to the control mailbox.
        Wire w{};if(!read(s,w)||!state_.request(w))return kResultFalse;
        if(!running_.load()&&!state_.apply(core_,true))return kResultFalse;
        return kResultOk;
    }
    tresult PLUGIN_API process(ProcessData& d) override {
        if(d.symbolicSampleSize!=kSample32||d.numSamples<0||d.numSamples>maxFrames_)return kResultFalse;
        float *l=nullptr,*r=nullptr,*ol=nullptr,*or_=nullptr;
        bool ia=true,oa=true;
        if(d.numSamples){
            if(!running_.load())return kResultFalse;
            // SDK lifecycle serializes bus activation with processing. Missing
            // bus objects are not equivalent to inactive initialized buses.
            const auto* in=getAudioInput(0);const auto* out=getAudioOutput(0);
            if(!in||!out)return kResultFalse;
            ia=in->isActive()!=0;oa=out->isActive()!=0;
            const auto shape=[](int32 n,const AudioBusBuffers* b,bool active){
                if(n==0)return !active;
                return n==1&&b&&b[0].numChannels==2&&b[0].channelBuffers32;
            };
            if(!shape(d.numInputs,d.inputs,ia)||!shape(d.numOutputs,d.outputs,oa))return kResultFalse;
            if(ia){l=d.inputs[0].channelBuffers32[0];r=d.inputs[0].channelBuffers32[1];if(!l||!r)return kResultFalse;}
            if(oa){ol=d.outputs[0].channelBuffers32[0];or_=d.outputs[0].channelBuffers32[1];if(!ol||!or_||ol==or_)return kResultFalse;}
        }
        std::array<Queue,count> qs{};unsigned nq=0,seen=0;
        if(auto* changes=d.inputParameterChanges){const int32 n=changes->getParameterCount();if(n<0||n>int32(count))return kResultFalse;
            for(int32 i=0;i<n;++i){auto* q=changes->getParameterData(i);if(!q)return kResultFalse;
                const auto id=q->getParameterId();const int32 m=q->getPointCount();if(id<first||id>=first+count||m<0||m>4096)return kResultFalse;
                const unsigned index=unsigned(id-first);
                if(seen&(1u<<index))return kResultFalse;
                seen|=1u<<index;int32 last=-1;
                for(int32 j=0;j<m;++j){
                    auto& point=points_[nq][j];
                    point={-1,std::numeric_limits<double>::quiet_NaN()};
                    if(q->getPoint(j,point.offset,point.value)!=kResultTrue||!normalizeHostPoint(index,point.value)||
                       point.offset<0||point.offset<last||(d.numSamples?point.offset>=d.numSamples:point.offset!=0))return kResultFalse;
                    last=point.offset;
                }
                qs[nq]={index,points_[nq].data(),m};++nq;}}
        if(!state_.apply(core_,!running_.load()))return kResultFalse;
        Meter m{};if(!core_.processBuses(l,r,ol,or_,d.numSamples,qs.data(),nq,m,ia,oa,AutomationMode::HostLinear))return kResultFalse;
        publish();
        if(d.numSamples){
            if(oa){d.outputs[0].silenceFlags=0;
                for(unsigned c=0;c<2;++c){bool silent=true;const auto* p=d.outputs[0].channelBuffers32[c];for(int32 i=0;i<d.numSamples;++i)if(p[i]!=0){silent=false;break;}if(silent)d.outputs[0].silenceFlags|=uint64(1)<<c;}}
            if(auto* out=d.outputParameterChanges){int32 index=0,point=0;
                if(auto* q=out->addParameterData(peakID,index))q->addPoint(d.numSamples-1,std::min(1.,double(m.peak)),point);
                if(auto* q=out->addParameterData(railID,index))q->addPoint(d.numSamples-1,double(m.rails)/(2.*d.numSamples),point);}}
        return kResultOk;
    }
};
class Controller final:public EditController {
public:
    static FUnknown* create(void*){return static_cast<IEditController*>(new Controller);}
    tresult PLUGIN_API initialize(FUnknown* context) override {
        const auto r=EditController::initialize(context);if(r!=kResultOk)return r;
        parameters.addParameter(STR16("Bypass"),nullptr,1,1.,ParameterInfo::kCanAutomate|ParameterInfo::kIsBypass,first);
        parameters.addParameter(STR16("Formant morph A to I"),nullptr,0,.5,ParameterInfo::kCanAutomate,first+1);
        parameters.addParameter(STR16("Wet mix"),nullptr,0,.85,ParameterInfo::kCanAutomate,first+2);
        parameters.addParameter(STR16("Wet gain (1 to 4x)"),nullptr,0,0.,ParameterInfo::kCanAutomate,first+3);
        parameters.addParameter(STR16("Output peak (0 to 1)"),nullptr,0,0.,ParameterInfo::kIsReadOnly,peakID);
        parameters.addParameter(STR16("Output rail fraction"),nullptr,0,0.,ParameterInfo::kIsReadOnly,railID);
        return kResultOk;
    }
    tresult PLUGIN_API setComponentState(IBStream* s) override {
        Wire w{};Values v{};if(!read(s,w)||!decode(w,v))return kResultFalse;
        for(unsigned i=0;i<count;++i)setParamNormalized(first+i,v[i]);return kResultOk;
    }
};
}

#include "public.sdk/source/vst/hosting/parameterchanges.h"
#include "public.sdk/source/vst/hosting/hostclasses.h"
#include "public.sdk/source/common/memorystream.h"
#include <iostream>
#include <memory>
#include <cstdlib>
#include <cmath>
#define REQUIRE(b) do{if(!(b)){std::cerr<<"FAIL SDK adapter line "<<__LINE__<<" "<<#b<<"\n";std::exit(2);}}while(0)
constexpr int N=4096;
using Stereo=std::array<std::array<float,N>,2>;
void point(ParameterChanges& changes,int32 offset,double value){
    int32 ix=0;auto* q=changes.addParameterData(first,ix);REQUIRE(q);REQUIRE(q->addPoint(offset,value,ix)==kResultTrue);
    int32 gotOffset=-1;double gotValue=0;REQUIRE(q->getPoint(ix,gotOffset,gotValue)==kResultTrue);REQUIRE(gotOffset==offset&&(gotValue==value||(std::isnan(gotValue)&&std::isnan(value))));
}
Values snapshot(Effect& e){
    MemoryStream stream;REQUIRE(e.getState(&stream)==kResultOk);REQUIRE(stream.getSize()==36);
    Wire w{};std::memcpy(w.data(),stream.getData(),w.size());Values v{};REQUIRE(decode(w,v));return v;
}
tresult block(Effect& e,Stereo& in,Stereo& out,ParameterChanges& changes,int32 frames){
    float* ib[]={in[0].data(),in[1].data()};float* ob[]={out[0].data(),out[1].data()};
    AudioBusBuffers i{},o{};i.numChannels=o.numChannels=2;i.channelBuffers32=ib;o.channelBuffers32=ob;
    ProcessData d{};d.symbolicSampleSize=kSample32;d.numSamples=frames;d.numInputs=d.numOutputs=frames?1:0;
    d.inputs=frames?&i:nullptr;d.outputs=frames?&o:nullptr;d.inputParameterChanges=&changes;
    return e.process(d);
}

void lifecycleRecovery(){
    // Direct SDK Effect instance, not loaded-module or DAW evidence.
    // Valid setup and retry occur disabled; prior-config continuation is
    // separately labelled an adverse diagnostic, not normal host behavior.
    HostApplication host;
    for(int scenario=0;scenario<9;++scenario){
        auto a=std::make_unique<Effect>(),b=std::make_unique<Effect>();
        for(auto* e:{a.get(),b.get()}){
            REQUIRE(e->initialize(&host)==kResultOk);
            SpeakerArrangement in=SpeakerArr::kStereo,out=SpeakerArr::kStereo;
            REQUIRE(e->setBusArrangements(&in,1,&out,1)==kResultOk);
        }
        ProcessSetup setup{};setup.processMode=kRealtime;setup.symbolicSampleSize=kSample32;
        setup.maxSamplesPerBlock=64;setup.sampleRate=44100.;
        auto bad=setup;
        switch(scenario){
            case 0: bad.sampleRate=0.;break;
            case 1: bad.sampleRate=999.;break;
            case 2: bad.sampleRate=1250001.;break;
            case 3: bad.sampleRate=std::numeric_limits<double>::quiet_NaN();break;
            case 4: bad.sampleRate=std::numeric_limits<double>::infinity();break;
            case 5: bad.sampleRate=-std::numeric_limits<double>::infinity();break;
            case 6: bad.symbolicSampleSize=kSample64;break;
            case 7: bad.maxSamplesPerBlock=0;break;
            case 8: bad.maxSamplesPerBlock=-1;break;
        }
        Stereo in{},x{},y{};
        for(int i=0;i<N;++i){in[0][i]=float(.4*std::sin(.13*i));in[1][i]=float(.3*std::cos(.03*i));}
        ParameterChanges empty(1),enable(1);point(enable,0,0.);
        REQUIRE(a->setupProcessing(bad)==kResultFalse); // cold refusal
        REQUIRE(encode(snapshot(*a))==encode(defaults));
        // Adverse cold calls: no successful setup or activation has occurred.
        // These refusals are defensive observations, not ordinary host conformance.
        const auto coldState=encode(snapshot(*a));
        x[0].fill(.125f); x[1].fill(-.25f);
        const auto coldOutput=x;
        REQUIRE(a->setProcessing(true)==kResultFalse);
        REQUIRE(encode(snapshot(*a))==coldState);
        REQUIRE(block(*a,in,x,enable,0)==kResultFalse);
        REQUIRE(x==coldOutput&&encode(snapshot(*a))==coldState);
        REQUIRE(block(*a,in,x,enable,64)==kResultFalse);
        REQUIRE(x==coldOutput&&encode(snapshot(*a))==coldState);
        std::cout<<"PASS SDK adverse cold processing/flush refusal "<<scenario<<"\n";
        x={}; // Restore identical initial buffers for the normal twin sequence.
        REQUIRE(a->setupProcessing(setup)==kResultOk&&b->setupProcessing(setup)==kResultOk);
        for(auto* e:{a.get(),b.get()}){
            REQUIRE(e->activateBus(kAudio,kInput,0,true)==kResultOk);
            REQUIRE(e->activateBus(kAudio,kOutput,0,true)==kResultOk);
            REQUIRE(e->setActive(true)==kResultOk);
            REQUIRE(e->setProcessing(true)==kResultOk);
        }
        REQUIRE(block(*a,in,x,enable,64)==kResultOk&&block(*b,in,y,enable,64)==kResultOk);
        REQUIRE(x==y&&encode(snapshot(*a))==encode(snapshot(*b)));
        for(auto* e:{a.get(),b.get()}){
            REQUIRE(e->setProcessing(false)==kResultOk);
            REQUIRE(e->setActive(false)==kResultOk);
        }
        const auto before=encode(snapshot(*a));
        REQUIRE(a->setupProcessing(bad)==kResultFalse);
        REQUIRE(a->getTailSamples()==44100&&encode(snapshot(*a))==before);
        // Adverse diagnostic: restart using prior valid configuration without
        // a successful replacement setup. Do not count as ordinary host conformance.
        for(auto* e:{a.get(),b.get()}){
            REQUIRE(e->setActive(true)==kResultOk);
            REQUIRE(e->setProcessing(true)==kResultOk);
        }
        const auto old=x;
        REQUIRE(block(*a,in,x,empty,65)==kResultFalse&&x==old&&encode(snapshot(*a))==before);
        REQUIRE(block(*a,in,x,empty,64)==kResultOk&&block(*b,in,y,empty,64)==kResultOk);
        REQUIRE(x==y&&encode(snapshot(*a))==encode(snapshot(*b)));
        for(auto* e:{a.get(),b.get()}){
            REQUIRE(e->setProcessing(false)==kResultOk);
            REQUIRE(e->setActive(false)==kResultOk);
        }
        std::cout<<"PASS adverse prior-configuration diagnostic "<<scenario<<"\n";
        // Ordinary retry after rejection: valid new rate and block size.
        REQUIRE(a->setupProcessing(bad)==kResultFalse);
        setup.sampleRate=96000.;setup.maxSamplesPerBlock=32;
        REQUIRE(a->setupProcessing(setup)==kResultOk&&b->setupProcessing(setup)==kResultOk);
        for(auto* e:{a.get(),b.get()}){
            REQUIRE(e->getTailSamples()==96000);
            REQUIRE(e->setActive(true)==kResultOk);
            REQUIRE(e->setProcessing(true)==kResultOk);
        }
        const auto prior=x;
        REQUIRE(block(*a,in,x,empty,33)==kResultFalse&&x==prior&&encode(snapshot(*a))==before);
        REQUIRE(block(*a,in,x,empty,32)==kResultOk&&block(*b,in,y,empty,32)==kResultOk);
        REQUIRE(x==y&&encode(snapshot(*a))==encode(snapshot(*b))&&encode(snapshot(*a))==before);
        for(auto* e:{a.get(),b.get()}){
            REQUIRE(e->setProcessing(false)==kResultOk);
            REQUIRE(e->setActive(false)==kResultOk);
            REQUIRE(e->terminate()==kResultOk);
        }
        std::cout<<"PASS SDK disabled setup/retry lifecycle "<<scenario<<"\n";
    }
}


bool finiteNonzero(const Stereo& audio){
    for(const auto& channel:audio){
        bool nonzero=false;
        for(float sample:channel){
            if(!std::isfinite(sample))return false;
            nonzero=nonzero||sample!=0.f;
        }
        if(!nonzero)return false;
    }
    return true;
}
Wire stoppedWire(Effect& e){
    MemoryStream s; REQUIRE(e.getState(&s)==kResultOk);
    REQUIRE(s.getSize()==36 && s.getData());
    Wire w{}; std::memcpy(w.data(),s.getData(),w.size()); return w;
}
void stoppedAllParameterFlush(){
    // Reproduce the producer-side boundary of the actual 48 kHz host failure.
    // Direct SDK instances only: no claim about an ordinary host delivering
    // these queues or calling process while stopped. No host patch here.
    constexpr Wire stale{0x46,0x4d,0x30,0x31,0x00,0x00,0x00,0x00,0x00,0x00,0xf0,0x3f,0x00,0x00,0x00,0x00,0x00,0x00,0xe0,0x3f,0x33,0x33,0x33,0x33,0x33,0x33,0xeb,0x3f,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00};
    constexpr Wire target{0x46,0x4d,0x30,0x31,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x60,0x66,0x66,0xd6,0x3f,0x00,0x00,0x00,0x00,0x00,0x00,0xe8,0x3f,0x00,0x00,0x00,0x40,0x33,0x33,0xc3,0x3f};
    const Values requested{0.,double(.35f),.75,double(.15f)};
    REQUIRE(encode(defaults)==stale&&encode(requested)==target);
    HostApplication host;
    auto a=std::make_unique<Effect>(),control=std::make_unique<Effect>(),fresh=std::make_unique<Effect>();
    Controller controller;
    REQUIRE(controller.initialize(&host)==kResultOk);
    ProcessSetup setup{};setup.processMode=kRealtime;setup.symbolicSampleSize=kSample32;
    setup.maxSamplesPerBlock=N;setup.sampleRate=48000.;
    for(auto* e:{a.get(),control.get(),fresh.get()}){
        REQUIRE(e->initialize(&host)==kResultOk);
        SpeakerArrangement in=SpeakerArr::kStereo,out=SpeakerArr::kStereo;
        REQUIRE(e->setBusArrangements(&in,1,&out,1)==kResultOk);
        REQUIRE(e->setupProcessing(setup)==kResultOk);
        REQUIRE(e->activateBus(kAudio,kInput,0,true)==kResultOk);
        REQUIRE(e->activateBus(kAudio,kOutput,0,true)==kResultOk);
    }
    Stereo in{},x{},y{},z{};
    for(int i=0;i<N;++i){in[0][i]=float(.4*std::sin(.13*i));in[1][i]=float(.3*std::cos(.03*i));}
    ParameterChanges empty(4);
    for(auto* e:{a.get(),control.get()}){
        REQUIRE(e->setActive(true)==kResultOk);
        REQUIRE(e->setProcessing(true)==kResultOk);
        REQUIRE(block(*e,in,x,empty,N)==kResultOk);
        REQUIRE(e->setProcessing(false)==kResultOk);
        REQUIRE(e->setActive(false)==kResultOk);
        REQUIRE(stoppedWire(*e)==stale);
    }
    for(unsigned i=0;i<count;++i){
        REQUIRE(controller.setParamNormalized(first+i,requested[i])==kResultOk);
        REQUIRE(controller.getParamNormalized(first+i)==requested[i]);
    }
    // Controller-only updates are not a component automation transaction.
    REQUIRE(stoppedWire(*a)==stale&&stoppedWire(*control)==stale);
    auto makeQueues=[&](ParameterChanges& changes,bool malformed){
        for(unsigned i:{3u,1u,0u,2u}){
            int32 index=0;
            auto* q=changes.addParameterData(first+i,index); REQUIRE(q);
            const int32 offset=(malformed&&i==2)?1:0;
            REQUIRE(q->addPoint(offset,requested[i],index)==kResultTrue);
            int32 actualOffset=-1; double actualValue=-1.;
            REQUIRE(q->getPoint(index,actualOffset,actualValue)==kResultTrue);
            REQUIRE(actualOffset==offset&&actualValue==requested[i]);
        }
        REQUIRE(changes.getParameterCount()==int32(count));
    };
    ParameterChanges invalid(4),flush(4);
    makeQueues(invalid,true);
    REQUIRE(block(*a,in,x,invalid,0)==kResultFalse);
    REQUIRE(stoppedWire(*a)==stale);
    makeQueues(flush,false);
    REQUIRE(block(*a,in,x,flush,0)==kResultOk);
    REQUIRE(stoppedWire(*a)==target&&stoppedWire(*control)==stale);
    // Save actual component bytes before any resumed audio, then restore a
    // separately initialized component from that exact returned stream.
    MemoryStream saved;
    REQUIRE(a->getState(&saved)==kResultOk&&saved.getSize()==36);
    REQUIRE(std::memcmp(saved.getData(),target.data(),target.size())==0);
    REQUIRE(saved.seek(0,IBStream::kIBSeekSet,nullptr)==kResultOk);
    REQUIRE(fresh->setState(&saved)==kResultOk&&stoppedWire(*fresh)==target);
    x={};y={};z={};
    for(auto* e:{a.get(),control.get(),fresh.get()}){
        REQUIRE(e->setActive(true)==kResultOk);
        REQUIRE(e->setProcessing(true)==kResultOk);
    }
    REQUIRE(block(*a,in,x,empty,N)==kResultOk);
    REQUIRE(block(*fresh,in,y,empty,N)==kResultOk);
    REQUIRE(block(*control,in,z,empty,N)==kResultOk);
    REQUIRE(finiteNonzero(x)&&finiteNonzero(y));
    REQUIRE(std::memcmp(x.data(),y.data(),sizeof(x))==0);
    REQUIRE(std::memcmp(z.data(),in.data(),sizeof(z))==0);
    REQUIRE(std::memcmp(x.data(),z.data(),sizeof(x))!=0);
    for(auto* e:{a.get(),control.get(),fresh.get()}){
        REQUIRE(e->setProcessing(false)==kResultOk);
        REQUIRE(e->setActive(false)==kResultOk);
        REQUIRE(e->terminate()==kResultOk);
    }
    REQUIRE(controller.terminate()==kResultOk);
    std::cout<<"PASS SDK direct stopped all-four flush / exact FM01 / fresh restore / negative control (adverse diagnostic)\n";
}

// Direct SDK test: native execution required; not DAW acceptance.
void inactiveBusLifecycle(){
    constexpr int frames=256;
    HostApplication host;
    for(double rate:{44100.,48000.,96000.,192000.})
    for(bool ia:{false,true})for(bool oa:{false,true})for(int form=0;form<3;++form){
        if(ia&&oa&&form!=0)continue;
        auto e=std::make_unique<Effect>();
        REQUIRE(e->initialize(&host)==kResultOk);
        SpeakerArrangement in=SpeakerArr::kStereo,out=SpeakerArr::kStereo;
        REQUIRE(e->setBusArrangements(&in,1,&out,1)==kResultOk);
        ProcessSetup setup{};setup.processMode=kRealtime;setup.symbolicSampleSize=kSample32;
        setup.maxSamplesPerBlock=frames;setup.sampleRate=rate;
        REQUIRE(e->setupProcessing(setup)==kResultOk);
        REQUIRE(e->activateBus(kAudio,kInput,0,ia)==kResultOk);
        REQUIRE(e->activateBus(kAudio,kOutput,0,oa)==kResultOk);
        REQUIRE(e->setActive(true)==kResultOk&&e->setProcessing(true)==kResultOk);
        Stereo signal{},zero{},actual{},expected{};
        for(int i=0;i<frames;++i){signal[0][i]=float(.4*std::sin(.13*i));signal[1][i]=float(.3*std::cos(.03*i));}
        actual[0].fill(.125f);actual[1].fill(-.25f);expected=actual;
        const auto canary=actual,original=signal;
        ParameterChanges params(4),meters(2);point(params,0,0.);
        int32 ix=0;auto* morph=params.addParameterData(first+1,ix);REQUIRE(morph);
        REQUIRE(morph->addPoint(frames-1,.9,ix)==kResultTrue);
        float* ib[]={ia||form==1?signal[0].data():nullptr,ia||form==1?signal[1].data():nullptr};
        float* ob[]={oa||form==1?actual[0].data():nullptr,oa||form==1?actual[1].data():nullptr};
        AudioBusBuffers i{},o{};i.numChannels=o.numChannels=2;i.channelBuffers32=ib;o.channelBuffers32=ob;
        o.silenceFlags=3;
        ProcessData d{};d.processMode=kRealtime;d.symbolicSampleSize=kSample32;d.numSamples=frames;
        d.numInputs=ia||form!=2?1:0;d.numOutputs=oa||form!=2?1:0;
        d.inputs=d.numInputs?&i:nullptr;d.outputs=d.numOutputs?&o:nullptr;
        d.inputParameterChanges=&params;d.outputParameterChanges=&meters;
        Processor oracle;REQUIRE(oracle.prepare(rate));
        Point bp{0,0.},mp{frames-1,.9};Queue qs[]={{0,&bp,1},{1,&mp,1}};Meter m{};
        REQUIRE(oracle.process(ia?signal[0].data():zero[0].data(),ia?signal[1].data():zero[1].data(),expected[0].data(),expected[1].data(),frames,qs,2,m,AutomationMode::HostLinear));
        REQUIRE(e->process(d)==kResultOk);
        const auto saved=snapshot(*e);
        REQUIRE(saved==oracle.values()&&signal==original);
        REQUIRE(oa?actual==expected:(actual==canary&&o.silenceFlags==3));
        if(oa){uint64 flags=0;for(unsigned c=0;c<2;++c){bool silent=true;for(int k=0;k<frames;++k)if(actual[c][k]!=0.f)silent=false;if(silent)flags|=uint64(1)<<c;}REQUIRE(o.silenceFlags==flags);}
        REQUIRE(meters.getParameterCount()==2);bool peak=false,rail=false;
        for(int32 k=0;k<2;++k){auto* q=meters.getParameterData(k);int32 offset=-1;double v=-1.;REQUIRE(q&&q->getPointCount()==1&&q->getPoint(0,offset,v)==kResultTrue&&offset==frames-1);
            if(q->getParameterId()==peakID){peak=true;REQUIRE(v==(oa?std::min(1.,double(m.peak)):0.));}
            else if(q->getParameterId()==railID){rail=true;REQUIRE(v==(oa?double(m.rails)/(2.*frames):0.));}
            else REQUIRE(false);
        }
        REQUIRE(peak&&rail);
        REQUIRE(e->setProcessing(false)==kResultOk&&e->setActive(false)==kResultOk);
        REQUIRE(e->activateBus(kAudio,kInput,0,true)==kResultOk&&e->activateBus(kAudio,kOutput,0,true)==kResultOk);
        REQUIRE(e->setActive(true)==kResultOk&&e->setProcessing(true)==kResultOk);
        Processor reset;REQUIRE(reset.prepare(rate)&&reset.restore(encode(saved)));
        actual={};expected={};ParameterChanges empty(1);
        REQUIRE(reset.process(signal[0].data(),signal[1].data(),expected[0].data(),expected[1].data(),frames,nullptr,0,m));
        REQUIRE(block(*e,signal,actual,empty,frames)==kResultOk&&actual==expected);
        const auto old=actual;const auto stable=snapshot(*e);
        d.inputParameterChanges=&empty;d.outputParameterChanges=nullptr;
        d.numInputs=d.numOutputs=1;d.inputs=&i;d.outputs=&o;
        ib[0]=signal[0].data();ib[1]=signal[1].data();ob[0]=actual[0].data();ob[1]=actual[1].data();
        const auto refusal=[&](){REQUIRE(e->process(d)==kResultFalse&&actual==old&&snapshot(*e)==stable);};
        ib[0]=nullptr;refusal();ib[0]=signal[0].data();
        ob[0]=nullptr;refusal();ob[0]=actual[0].data();
        d.numInputs=0;d.inputs=nullptr;refusal();d.numInputs=1;d.inputs=&i;
        d.numOutputs=0;d.outputs=nullptr;refusal();d.numOutputs=1;d.outputs=&o;
        i.channelBuffers32=nullptr;refusal();i.channelBuffers32=ib;
        o.channelBuffers32=nullptr;refusal();o.channelBuffers32=ob;
        // Bridge the exact-start core witness through the existing SDK adapter.
        // One ordinary stereo in-place case and one malformed duplicate-output
        // control per rate; no extra CTest target or standalone campaign.
        if(ia&&oa){
            ParameterChanges rejected(1);point(rejected,0,1.);
            meters.clearQueue();o.silenceFlags=3;
            ob[1]=ob[0];d.inputParameterChanges=&rejected;d.outputParameterChanges=&meters;
            refusal();
            REQUIRE(signal==original&&o.silenceFlags==3&&meters.getParameterCount()==0);
            // The existing separate-buffer oracle retains exactly the same
            // preceding history. Rejecting the queue must not advance it.
            expected=signal;
            REQUIRE(reset.process(signal[0].data(),signal[1].data(),expected[0].data(),expected[1].data(),frames,nullptr,0,m,AutomationMode::HostLinear));
            REQUIRE(expected!=original&&finiteNonzero(expected));
            ob[0]=ib[0];ob[1]=ib[1];d.inputParameterChanges=&empty;d.outputParameterChanges=nullptr;
            REQUIRE(e->process(d)==kResultOk);
            for(unsigned c=0;c<2;++c)REQUIRE(std::memcmp(signal[c].data(),expected[c].data(),sizeof(signal[c]))==0);
            REQUIRE(actual==old&&encode(snapshot(*e))==encode(reset.values())&&o.silenceFlags==0);
        }
        REQUIRE(e->setProcessing(false)==kResultOk&&e->setActive(false)==kResultOk);
        REQUIRE(e->terminate()==kResultOk);
        std::cout<<"PASS SDK inactive bus lifecycle rate "<<rate<<" input "<<ia<<" output "<<oa<<" form "<<form<<" / six active refusals\n";
    }
}
int main(){
    lifecycleRecovery();
    stoppedAllParameterFlush();
    HostApplication host;
    for(double rate:{1234.568,12345.678,48000.,384000.,1234567.8}){
        auto a=std::make_unique<Effect>(),b=std::make_unique<Effect>();
        ProcessSetup setup{};setup.processMode=kRealtime;setup.symbolicSampleSize=kSample32;setup.maxSamplesPerBlock=N;setup.sampleRate=rate;
        for(auto* e:{a.get(),b.get()}){
            REQUIRE(e->initialize(&host)==kResultOk);
            SpeakerArrangement in=SpeakerArr::kStereo,out=SpeakerArr::kStereo;
            REQUIRE(e->setBusArrangements(&in,1,&out,1)==kResultOk);
            REQUIRE(e->setupProcessing(setup)==kResultOk);
            REQUIRE(e->activateBus(kAudio,kInput,0,true)==kResultOk);
            REQUIRE(e->activateBus(kAudio,kOutput,0,true)==kResultOk);
            REQUIRE(e->setActive(true)==kResultOk);
        }
        REQUIRE(a->getTailSamples()==uint32(std::ceil(rate)));
        REQUIRE(a->setProcessing(true)==kResultOk&&b->setProcessing(true)==kResultOk);
        Stereo in{},x{},y{};for(int i=0;i<N;++i){in[0][i]=float(.4*std::sin(.13*i));in[1][i]=float(.3*std::cos(.03*i));}
        ParameterChanges f(1),q(1);point(f,31,.49);point(f,1024,.5);point(f,2047,.1);point(q,31,0);point(q,1024,1);point(q,2047,0);
        REQUIRE(block(*a,in,x,f,N)==kResultOk&&block(*b,in,y,q,N)==kResultOk);
        REQUIRE(x==y&&snapshot(*a)==snapshot(*b));for(int i=0;i<31;++i)REQUIRE(x[0][i]==in[0][i]&&x[1][i]==in[1][i]);
        f.clearQueue();point(f,0,.75);REQUIRE(block(*a,in,x,f,0)==kResultOk&&snapshot(*a)[0]==1.);
        const auto stable=snapshot(*a);const auto old=x;
        for(double bad:{-0.1,1.1,std::numeric_limits<double>::quiet_NaN()}){
            f.clearQueue();point(f,0,bad);REQUIRE(block(*a,in,x,f,N)==kResultFalse&&snapshot(*a)==stable&&x==old);
        }
        f.clearQueue();point(f,N,.25);REQUIRE(block(*a,in,x,f,N)==kResultFalse&&snapshot(*a)==stable&&x==old);
        REQUIRE(a->setProcessing(false)==kResultOk);
        f.clearQueue();point(f,0,.25);REQUIRE(block(*a,in,x,f,0)==kResultOk&&snapshot(*a)[0]==0.);
        REQUIRE(b->setProcessing(false)==kResultOk);
        for(auto* e:{a.get(),b.get()}){
            REQUIRE(e->setActive(false)==kResultOk);
            REQUIRE(e->terminate()==kResultOk);
        }
        std::cout<<"PASS actual SDK IParameterChanges / Effect::process rate "<<rate<<" fractional offsets 31/1024/2047, zero-frame, malformed refusal\n";
    }
    inactiveBusLifecycle();
}
