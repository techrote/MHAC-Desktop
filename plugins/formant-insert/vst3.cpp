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
BEGIN_FACTORY_DEF("MHAC","https://github.com/techrote/MachineHumanAudioCybersemiotics","")
DEF_CLASS2(INLINE_UID_FROM_FUID(processorID),PClassInfo::kManyInstances,kVstAudioEffectClass,"MHAC FORMANT INSERT",Vst::kDistributable,"Fx|Filter","0.1.0",kVstVersionString,Effect::create)
DEF_CLASS2(INLINE_UID_FROM_FUID(controllerID),PClassInfo::kManyInstances,kVstComponentControllerClass,"MHAC FORMANT INSERT Controller",0,"","0.1.0",kVstVersionString,Controller::create)
END_FACTORY
