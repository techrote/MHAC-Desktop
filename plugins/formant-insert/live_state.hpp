#pragma once
#include "automation.hpp"
namespace mhac::spectral {
// Single audio/lifecycle writer; concurrent control requests may be refused.
// All atomics are sequentially consistent; the audio reader never spins.
struct RecallSnapshot { Values values=defaults; std::uint64_t ticket=0; };
class AtomicRecallSnapshot {
    static_assert(std::atomic<double>::is_always_lock_free);
    static_assert(std::atomic<std::uint64_t>::is_always_lock_free);
    std::atomic<std::uint64_t> seq_{0}, ticket_{0};
    std::array<std::atomic<double>,count> values_{};
public:
    AtomicRecallSnapshot() noexcept { for(unsigned i=0;i<count;++i) values_[i].store(defaults[i]); }
    void put(const RecallSnapshot& x) noexcept {
        seq_.fetch_add(1);
        for(unsigned i=0;i<count;++i) values_[i].store(x.values[i]);
        ticket_.store(x.ticket); seq_.fetch_add(1);
    }
    bool get(RecallSnapshot& out,unsigned attempts=1) const noexcept {
        for(unsigned i=0;i<attempts;++i){
            const auto s=seq_.load(); if(s&1u) continue;
            RecallSnapshot x; for(unsigned j=0;j<count;++j)x.values[j]=values_[j].load();
            x.ticket=ticket_.load(); if(seq_.load()==s){out=x;return true;}
        }
        return false;
    }
};
class LiveState {
    AtomicRecallSnapshot requested_,published_;
    std::atomic_flag writer_=ATOMIC_FLAG_INIT;
    std::uint64_t next_=0,applied_=0; // separate control / audio ownership
public:
    bool request(const Wire& wire) noexcept {
        Values v{}; if(!decode(wire,v)||writer_.test_and_set())return false;
        const bool ok=next_!=UINT64_MAX;
        if(ok)requested_.put({v,++next_});
        writer_.clear(); return ok;
    }
    // At the block boundary, preserve warm resonators: apply normalized values
    // via the exact donor's zero-frame automation path. Latest request wins.
    // A concurrent publication is deferred, not waited upon.
    bool apply(Processor& core,bool stopped=false) noexcept {
        RecallSnapshot x; if(!requested_.get(x)||x.ticket==applied_)return true;
        if(stopped){if(!core.restore(encode(x.values)))return false;}
        else {
            std::array<Point,count> points{};std::array<Queue,count> queues{};
            for(unsigned i=0;i<count;++i){points[i]={0,x.values[i]};queues[i]={i,&points[i],1};}
            Meter meter{};if(!core.process(nullptr,nullptr,nullptr,nullptr,0,queues.data(),count,meter))return false;
        }
        applied_=x.ticket;publish(core);return true;
    }
    void publish(const Processor& core) noexcept {published_.put({core.values(),applied_});}
    // Pending accepted recall is visible even before its first audio callback.
    bool snapshot(Wire& wire) const noexcept {
        RecallSnapshot req,pub;
        // Read the published state first: a newer accepted request must not
        // be masked by a later publication carrying an older recall ticket.
        if(!published_.get(pub,16)||!requested_.get(req,16))return false;
        wire=encode(req.ticket>pub.ticket?req.values:pub.values);return true;
    }
};
}
