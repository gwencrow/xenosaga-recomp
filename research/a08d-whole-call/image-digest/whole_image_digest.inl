// Full microstore SHA-256, including unloaded areas and auxiliary VU code.
// Calculate only when the tracked microstore generation changes.
using WholeDigest = std::array<uint32_t, 8>;

WholeDigest wholeImageDigest(const uint8_t *code)
{
    static constexpr uint32_t constants[64] = {
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
        0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
        0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
        0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
        0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
        0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
    };
    WholeDigest digest{0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                       0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    static_assert(PS2_VU1_CODE_SIZE % 64 == 0 && PS2_VU1_CODE_SIZE < (1u << 29));
    for (unsigned offset = 0; offset <= PS2_VU1_CODE_SIZE; offset += 64)
    {
        uint32_t words[64];
        if (offset < PS2_VU1_CODE_SIZE)
        {
            for (unsigned i = 0; i < 16; ++i)
            {
                const uint8_t *bytes = code + offset + 4 * i;
                words[i] = (uint32_t(bytes[0]) << 24) | (uint32_t(bytes[1]) << 16) |
                           (uint32_t(bytes[2]) << 8) | bytes[3];
            }
        }
        else
        {
            std::fill_n(words, 16, 0u);
            words[0] = 0x80000000u;
            words[15] = PS2_VU1_CODE_SIZE * 8u;
        }
        for (unsigned i = 16; i < 64; ++i)
        {
            const uint32_t x = words[i - 15], y = words[i - 2];
            const uint32_t s0 = std::rotr(x, 7) ^ std::rotr(x, 18) ^ (x >> 3);
            const uint32_t s1 = std::rotr(y, 17) ^ std::rotr(y, 19) ^ (y >> 10);
            words[i] = words[i - 16] + s0 + words[i - 7] + s1;
        }
        auto [a, b, c, d, e, f, g, h] = digest;
        for (unsigned i = 0; i < 64; ++i)
        {
            const uint32_t s1 = std::rotr(e, 6) ^ std::rotr(e, 11) ^ std::rotr(e, 25);
            const uint32_t choose = (e & f) ^ (~e & g);
            const uint32_t t1 = h + s1 + choose + constants[i] + words[i];
            const uint32_t s0 = std::rotr(a, 2) ^ std::rotr(a, 13) ^ std::rotr(a, 22);
            const uint32_t majority = (a & b) ^ (a & c) ^ (b & c);
            h = g;
            g = f;
            f = e;
            e = d + t1;
            d = c;
            c = b;
            b = a;
            a = t1 + s0 + majority;
        }
        const WholeDigest block{a, b, c, d, e, f, g, h};
        for (unsigned i = 0; i < digest.size(); ++i)
            digest[i] += block[i];
    }
    return digest;
}
