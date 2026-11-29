// VU1 schedule analyzer for port/tools/vu1regiongen.py (developer tool, never part of the game build). Build it
// against a vu1_replay build with port/tools/vu1analyze_build.py. It reuses the runtime's own decoder (decodeInstructionPair) and static
// scheduler (buildStaticBlock): every schedule fact the region generator uses comes from F's code.
//
//   dump <vbl> <out.txt>
//       Per VBL block: F's StaticBlock (offsets, plain, live-ins, final writes, FDIV/EFU firsts, XGKICK) and,
//       per pair, the decoded InstructionUsage of upper and lower. Plain text, one record per line.
//   succ <capture> <out.txt> [passes=1]
//       Native replay (budget 65536, as the benchmark) with a per-block trampoline: counts per block key and
//       per transition (key -> next native block key, or the dynamic interpreter / program end) with the
//       cycle gap between the block's finish and the next native entry.

#include <algorithm>
#include <array>
#include <cinttypes>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iterator>
#include <map>
#include <memory>
#include <string>
#include <unordered_map>
#include <vector>

#define private public
#include "runtime/ps2_vu1.h"
#undef private

#include "ps2_runtime.h"
#include "runtime/ps2_memory.h"
#include "runtime/ps2_vu1_fastops.h"
#include "runtime/gs/gs_frontend.h"
#include "runtime/gs/ps2_gif_arbiter.h"

namespace
{
using Vu = VU1Interpreter;

void usage(FILE *f, const char *tag, const Vu::InstructionUsage &u)
{
    std::fprintf(f, " %s:pipe=%u,lat=%u,vflat=%u,vilat=%u,vfw=%u/%u,vfr=%u", tag, (unsigned)u.pipeline, u.latency,
                 u.vfLatency, u.viLatency, u.vfWrite.reg, u.vfWrite.lanes, u.vfReadCount);
    for (uint32_t r = 0; r < u.vfReadCount; ++r)
        std::fprintf(f, ",%u/%u", u.vfRead[r].reg, u.vfRead[r].lanes);
    std::fprintf(f, ",vir=%u,viw=%u,accr=%u,accw=%u,wq=%u,wp=%u,rclip=%u,wclip=%u,dbr=%u,res=%u", u.viRead, u.viWrite,
                 u.accRead, u.accWrite, u.waitQ, u.waitP, u.readsClip, u.writesClip, u.delaysNextBranchRead,
                 u.reserved);
}

int dump(int argc, char **argv)
{
    if (argc < 4)
        return 2;
    std::ifstream in(argv[2], std::ios::binary);
    std::vector<uint8_t> data((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    FILE *out = std::fopen(argv[3], "w");
    if (!out)
        return 1;
    auto vu = std::make_unique<Vu>(Vu::Unit::VU1);
    std::vector<uint8_t> code(PS2_VU1_CODE_SIZE);
    size_t i = 0;
    uint64_t n = 0, bad = 0;
    while (i + 20 <= data.size())
    {
        if (std::memcmp(&data[i], "VBL1", 4) != 0)
        {
            std::fprintf(stderr, "bad VBL record at %zu\n", i);
            return 1;
        }
        uint64_t key;
        uint32_t start, count;
        std::memcpy(&key, &data[i + 4], 8);
        std::memcpy(&start, &data[i + 12], 4);
        std::memcpy(&count, &data[i + 16], 4);
        i += 20;
        std::fill(code.begin(), code.end(), uint8_t{0});
        for (uint32_t k = 0; k < count; ++k, i += 9)
            std::memcpy(&code[(start + k) * 8u], &data[i], 8);
        Vu::StaticBlock b;
        // The VBL holds only the block's own pairs. The code size decides whether the last pair has a successor
        // (classification) and where a 64-pair block stops; try the truncated size first (as the 'sched' mode),
        // then one zero pair more, and accept only a rebuild that reproduces F's own key exactly.
        uint32_t usedSize = 0;
        for (uint32_t size : {(start + count) * 8u, (start + count + 1u) * 8u})
        {
            if (size > PS2_VU1_CODE_SIZE)
                continue;
            ++vu->m_decodeEpoch;
            vu->buildStaticBlock(b, code.data(), size, start);
            if (b.usable && b.pairCount == count && b.key == key)
            {
                usedSize = size;
                break;
            }
        }
        if (!usedSize)
        {
            ++bad;
            std::fprintf(stderr, "block %016" PRIx64 ": rebuilt usable=%d pairs=%u key=%016" PRIx64 "\n", key, b.usable,
                         b.pairCount, b.key);
            continue;
        }
        std::fprintf(out, "block %016" PRIx64 " start=%u count=%u last=%u finalmax=%u xgkick=%u fdiv=%u efuop=%u efuentry=%u size=%u\n",
                     key, start, count, b.lastOffset, b.finalMax, b.hasXgkick, b.fdivFirst, b.efuOpFirst, b.efuEntryFirst,
                     usedSize);
        std::fprintf(out, "off");
        for (uint16_t o : b.offsets)
            std::fprintf(out, " %u", o);
        std::fprintf(out, "\nplain");
        for (uint8_t p : b.plain)
            std::fprintf(out, " %u", p);
        std::fprintf(out, "\nlivein");
        for (const auto &l : b.liveIns)
            std::fprintf(out, " %u:%u:%u:%u", l.kind, l.reg, l.lane, l.offset);
        std::fprintf(out, "\nfinalvf");
        for (const auto &f : b.finalVf)
            std::fprintf(out, " %u:%u:%u,%u,%u,%u", f.reg, f.mask, f.offset[0], f.offset[1], f.offset[2], f.offset[3]);
        std::fprintf(out, "\nfinalw");
        for (const auto &l : b.finalWrites)
            std::fprintf(out, " %u:%u:%u:%u", l.kind, l.reg, l.lane, l.offset);
        std::fprintf(out, "\n");
        for (uint32_t k = 0; k < count; ++k)
        {
            const Vu::DecodedInstructionPair d = vu->decodeInstructionPair(code.data(), (start + k) * 8u);
            std::fprintf(out, "pair %u lower=%08x upper=%08x i=%u e=%u m=%u d=%u t=%u shadow=%u suppress=%u", k, d.lower,
                         d.upper, d.iBit, d.eBit, d.mBit, d.dBit, d.tBit, d.upperVfShadowReg, d.suppressedLowerVf);
            usage(out, "U", d.upperUsage);
            usage(out, "L", d.lowerUsage);
            std::fprintf(out, "\n");
        }
        ++n;
    }
    std::fclose(out);
    std::printf("dump: %" PRIu64 " blocks, %" PRIu64 " not reproducible\n", n, bad);
    return bad ? 3 : 0;
}

struct Record
{
    uint32_t kind, startPC, top, itop;
    VU1State state;
    std::vector<uint8_t> code, data;
};

bool load(const char *path, std::vector<Record> &out)
{
    std::ifstream in(path, std::ios::binary);
    uint32_t header[4]{};
    in.read(reinterpret_cast<char *>(header), sizeof(header));
    if (!in || header[0] != 0x31555658u || header[1] != 1 || header[2] != sizeof(VU1State) || header[3] != 0)
        return false;
    for (;;)
    {
        Record r;
        uint32_t rec[4];
        if (!in.read(reinterpret_cast<char *>(rec), sizeof(rec)))
            break;
        r.kind = rec[0]; r.startPC = rec[1]; r.top = rec[2]; r.itop = rec[3];
        in.read(reinterpret_cast<char *>(&r.state), sizeof(VU1State));
        r.code.resize(PS2_VU1_CODE_SIZE);
        r.data.resize(PS2_VU1_DATA_SIZE);
        in.read(reinterpret_cast<char *>(r.code.data()), PS2_VU1_CODE_SIZE);
        in.read(reinterpret_cast<char *>(r.data.data()), PS2_VU1_DATA_SIZE);
        if (!in)
            return false;
        out.push_back(std::move(r));
    }
    return !out.empty();
}

std::unordered_map<const Vu::StaticBlock *, Vu::CompiledBlockFn> g_orig;
uint64_t g_prevKey = 0;      // last native block key in this call (0 = none yet)
uint64_t g_prevEndCycle = 0; // m_cycle after its finish
uint32_t g_prevEndPc = 0;
std::map<uint64_t, uint64_t> g_count;
std::map<std::pair<uint64_t, uint64_t>, std::array<uint64_t, 3>> g_edge; // count, gap0 count, pc-adjacent count

bool tramp(Vu &vu, const Vu::StaticBlock &b, uint32_t s, uint32_t cs, uint8_t *d, uint32_t ds, GS &gs, PS2Memory *m)
{
    if (g_prevKey != 0)
    {
        auto &e = g_edge[{g_prevKey, b.key}];
        ++e[0];
        if (vu.m_cycle == g_prevEndCycle)
            ++e[1];
        if (s * 8u == g_prevEndPc)
            ++e[2];
    }
    const bool ended = g_orig.at(&b)(vu, b, s, cs, d, ds, gs, m);
    ++g_count[b.key];
    g_prevKey = ended ? 0 : b.key;
    if (ended)
        ++g_edge[{b.key, 0}][0];
    g_prevEndCycle = vu.m_cycle;
    g_prevEndPc = vu.m_state.pc;
    return ended;
}

int succ(int argc, char **argv)
{
    if (argc < 4)
        return 2;
    const int passes = argc > 4 ? std::atoi(argv[4]) : 1;
    std::vector<Record> recs;
    if (!load(argv[2], recs))
        return 1;
    PS2Memory memory;
    GS gs;
    GifArbiter arbiter;
    auto vu = std::make_unique<Vu>(Vu::Unit::VU1);
    if (!memory.initialize())
        return 1;
    gs.init(memory.getGSVRAM(), static_cast<uint32_t>(PS2_GS_VRAM_SIZE), &memory.gs());
    arbiter.setProcessPacketFn([](const uint8_t *, uint32_t) {});
    memory.setGifArbiter(&arbiter);
    vu->reset();
    uint64_t calls = 0, endCalls = 0;
    for (int p = 0; p < passes; ++p)
        for (const Record &r : recs)
        {
            if (std::memcmp(memory.getVU1Code(), r.code.data(), PS2_VU1_CODE_SIZE) != 0)
            {
                std::memcpy(memory.getVU1Code(), r.code.data(), PS2_VU1_CODE_SIZE);
                memory.markVU1CodeModified();
            }
            std::memcpy(memory.getVU1Data(), r.data.data(), PS2_VU1_DATA_SIZE);
            vu->restoreReplayState(r.state);
            g_prevKey = 0;
            Vu::ReplayDispatch disp;
            if (r.kind == 0)
                vu->execute(memory.getVU1Code(), PS2_VU1_CODE_SIZE, memory.getVU1Data(), PS2_VU1_DATA_SIZE, gs, &memory,
                            r.startPC, r.top, r.itop, 65536, &disp);
            else
                vu->resume(memory.getVU1Code(), PS2_VU1_CODE_SIZE, memory.getVU1Data(), PS2_VU1_DATA_SIZE, gs, &memory,
                           r.top, r.itop, 65536, &disp);
            arbiter.drain();
            if (g_prevKey != 0)
                ++g_edge[{g_prevKey, 1}][0]; // call ended without a native program end (budget/stop/dynamic tail)
            ++calls;
            endCalls += disp.completedPrograms;
            for (auto &blk : vu->m_staticBlocks)
                if (blk.compiled && blk.compiled != &tramp)
                {
                    g_orig[&blk] = blk.compiled;
                    blk.compiled = &tramp;
                }
        }
    FILE *out = std::fopen(argv[3], "w");
    if (!out)
        return 1;
    std::fprintf(out, "# succ %s passes=%d calls=%" PRIu64 " (first pass unwrapped: blocks built during it)\n", argv[2], passes, calls);
    for (auto &[k, c] : g_count)
        std::fprintf(out, "count %016" PRIx64 " %" PRIu64 "\n", k, c);
    for (auto &[k, e] : g_edge)
        std::fprintf(out, "edge %016" PRIx64 " %016" PRIx64 " %" PRIu64 " gap0=%" PRIu64 " adj=%" PRIu64 "\n", k.first, k.second,
                     e[0], e[1], e[2]);
    std::fclose(out);
    std::printf("succ %s calls=%" PRIu64 "\n", argv[2], calls);
    return 0;
}
} // namespace

int main(int argc, char **argv)
{
    if (argc >= 2 && std::strcmp(argv[1], "dump") == 0)
        return dump(argc, argv);
    if (argc >= 2 && std::strcmp(argv[1], "succ") == 0)
        return succ(argc, argv);
    std::fprintf(stderr, "usage: dump <vbl> <out> | succ <capture> <out> [passes]\n");
    return 2;
}
