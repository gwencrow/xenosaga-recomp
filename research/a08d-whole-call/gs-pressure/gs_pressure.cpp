// Exercise the unchanged GS producer and consumer, with a bounded worker barrier.
#include "runtime/gs/gs_frontend.h"
#include "runtime/gs/gs_device.h"
#include "runtime/gs/gs_pgs_device.h"
#include "runtime/ps2_memory.h"
#include "runtime/ps2_stall_probe.h"

#include <array>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <future>
#include <thread>

using namespace std::chrono_literals;

struct Trace
{
    unsigned received = 0, errors = 0, flushes = 0, destroyed = 0;
    std::thread::id worker;
    static constexpr unsigned size = 32768;

    void packet(GifPathId path, const uint8_t *data, uint32_t bytes)
    {
        const unsigned n = received++;
        if (bytes != size || unsigned(path) != 1 + n % 3 || std::this_thread::get_id() != worker)
        {
            ++errors;
            return;
        }
        uint64_t tag = 0;
        std::memcpy(&tag, data, sizeof(tag));
        if (tag != ((size / 16 - 1) | 0x8000ull | (1ull << 60)) || data[8] != 0xe)
            ++errors;
        for (unsigned i = 16; i < size; ++i)
        {
            const auto expected = i % 16 == 8 ? uint8_t(0x7f) : i % 16 > 8 ? uint8_t(0) : uint8_t(n * 29 + i);
            if (data[i] != expected)
            {
                ++errors;
                break;
            }
        }
    }
};

struct Consumer final : GSGifDevice
{
    Trace &trace;
    explicit Consumer(Trace &t) : trace(t) {}
    ~Consumer() override { ++trace.destroyed; }
    const char *Name() const override { return "test consumer"; }
    void GifTransfer(GifPathId p, const uint8_t *d, uint32_t s) override { trace.packet(p, d, s); }
    void WriteRegister(uint8_t, uint64_t) override {}
    uint32_t ReadLocalToHost(uint8_t *, uint32_t) override { return 0; }
    PresentationFrame Present(const GSPresentationRequest &) override { return {}; }
    uint32_t ReadVram(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t) override { return 0; }
    void WriteVram(uint32_t, uint32_t, uint32_t, uint32_t, uint32_t, uint32_t) override {}
    void SnapshotVram(std::vector<uint8_t> &) override {}
    void IdleFlush() override { ++trace.flushes; }
    void Reset() override {}
    std::string StatsReport() override { return {}; }
};

int main(int argc, char **argv)
{
    const std::string mode = argc == 2 ? argv[1] : "";
    if (mode != "device" && mode != "cpu" && mode != "no-pressure" && mode != "reorder" && mode != "vulkan")
        return 2;
    const bool pressure = mode != "no-pressure";
    const unsigned packets = pressure ? 384 : 16;
    unsigned failures = 0;
    for (unsigned iteration = 0; iteration < 3; ++iteration)
    {
        Trace trace;
        GS gs;
        GSRegisters registers{};
        std::vector<uint8_t> vram(PS2_GS_VRAM_SIZE);
        gs.init(vram.data(), uint32_t(vram.size()), &registers);
        gs.setAsync(true);
        std::string error;
        if (mode == "vulkan")
        {
            PgsDeviceConfig cfg{};
            cfg.samples = 4;
            cfg.idleFlush = true;
            cfg.privRegs = &registers;
            cfg.initialVram = vram.data();
            cfg.vramSize = uint32_t(vram.size());
            PgsDeviceInfo info;
            if (!gs.installGifDevice([&](std::string &detail) { return ps2x_createPgsDevice(cfg, detail, &info); }, error) ||
                !gs.hasGifDevice() || info.samplesEffective != 4)
            {
                std::fprintf(stderr, "Vulkan device unavailable: %s (effective %d)\n", error.c_str(), info.samplesEffective);
                return 3;
            }
            std::printf("Vulkan device=%s effective=%d\n", info.deviceName.c_str(), info.samplesEffective);
            gs.setGifIngressObserver([&](GifPathId p, const uint8_t *d, uint32_t s) { trace.packet(p, d, s); });
            gs.WriteVram(0, 0, 1, 2, 3, 0xcba98765);
            if (gs.ReadVram(0, 0, 1, 2, 3) != 0xcba98765)
            {
                std::fputs("Vulkan ordered VRAM readback failed\n", stderr);
                return 4;
            }
        }
        else if (mode == "cpu")
            gs.setGifIngressObserver([&](GifPathId p, const uint8_t *d, uint32_t s) { trace.packet(p, d, s); });
        else if (!gs.installGifDevice([&](std::string &) { return std::make_unique<Consumer>(trace); }, error))
            return 2;

        std::promise<void> entered, release;
        auto gate = release.get_future();
        auto ready = entered.get_future();
        std::atomic<bool> expired = false;
        std::thread blocker([&] {
            gs.runOnWorker([&] {
                trace.worker = std::this_thread::get_id();
                entered.set_value();
                expired = gate.wait_for(8s) != std::future_status::ready;
            });
        });
        if (ready.wait_for(4s) != std::future_status::ready)
            std::abort();

        std::atomic<unsigned> submitted = 0;
        std::thread producer([&] {
            std::array<uint8_t, Trace::size> payload{};
            const uint64_t tag = (Trace::size / 16 - 1) | 0x8000ull | (1ull << 60);
            std::memcpy(payload.data(), &tag, sizeof(tag));
            payload[8] = 0xe;
            for (unsigned n = 0; n < packets; ++n)
            {
                const unsigned serial = mode == "reorder" && n == 12 ? 13 : n;
                for (unsigned i = 16; i < payload.size(); ++i)
                    payload[i] = i % 16 == 8 ? 0x7f : i % 16 > 8 ? 0 : uint8_t(serial * 29 + i);
                gs.processGIFPacket(GifPathId(1 + n % 3), payload.data(), uint32_t(payload.size()));
                ++submitted;
            }
        });

        bool waiting = false;
        const auto limit = std::chrono::steady_clock::now() + 5s;
        while (std::chrono::steady_clock::now() < limit && submitted.load() < packets)
        {
            if (ps2x_stallProbeReport().find("waiting in GS queue full") != std::string::npos)
            {
                waiting = true;
                break;
            }
            std::this_thread::sleep_for(1ms);
        }
        const unsigned blockedAt = submitted.load();
        release.set_value();
        producer.join();
        blocker.join();
        if (iteration != 2)
            gs.sync();
        const std::string stats = gs.gifDeviceStatsReport();
        const auto marker = stats.find("producer waits ");
        unsigned long long waits = 0;
        if (marker == std::string::npos || std::sscanf(stats.c_str() + marker, "producer waits %llu", &waits) != 1)
            return 2;
        gs.setAsync(false); // Last iteration uses shutdown itself to drain queued work.
        const bool lifecycle = mode == "cpu" || mode == "vulkan" || (trace.destroyed == 1 && trace.flushes > 0);
        const bool correctPackets = trace.received == packets && trace.errors == 0;
        const bool covered = waiting && waits > 0 && blockedAt >= 240 && blockedAt <= 260 && !expired;
        const bool pass = covered && correctPackets && lifecycle;
        failures += !pass;
        std::printf("pressure mode=%s iteration=%u sent=%u ordered=%u errors=%u blocked_at=%u waits=%llu active_wait=%d flushes=%u destroyed=%u pass=%d\n",
                    mode.c_str(), iteration, packets, trace.received, trace.errors, blockedAt, waits, waiting,
                    trace.flushes, trace.destroyed, pass);
    }
    return failures ? 1 : 0;
}
