/* A second, separate implementation of Add Grain's raw noise for one 32-pixel tile, written from a separate reading
   of the plug-in code. No Adobe code is linked or loaded. For positive, nonzero tile seeds. Output order: pixel, then
   channel (96 values per tile). tools/crosscheck_c.py compares it with tools/addgrain_noise.py. */
#include <stdint.h>
#include <math.h>
#include <stddef.h>

#define M1 2147483563
#define M2 2147483399
typedef struct {
    int32_t first, second, last, table[32];
} Shuffle;

static int32_t advance(int32_t state, int32_t multiplier, int32_t modulus) {
    return (int64_t)state * multiplier % modulus;
}

static float symmetric(Shuffle *s) {
    s->first = advance(s->first, 40014, M1);
    s->second = advance(s->second, 40692, M2);
    int slot = s->last / (1 + (M1 - 1) / 32);
    s->last = s->table[slot] - s->second;
    if (s->last <= 0) s->last += M1 - 1;
    s->table[slot] = s->first;
    float unit = fminf(s->last * 0x1.000002p-31f, 0x1.fffffcp-1f);
    return (float)(2.0 * unit - 1.0);
}

void generate(const int32_t *seeds, size_t count, float *out) {
    for (size_t tile = 0; tile < count; ++tile) {
        Shuffle s;
        s.first = s.second = seeds[tile];
        for (int k = 39; k >= 0; --k) {
            s.first = advance(s.first, 40014, M1);
            if (k < 32) s.table[k] = s.first;
        }
        s.last = s.table[0];
        for (int i = 0; i < 96; i += 2) {
            float a, b, r;
            do {
                a = symmetric(&s);
                b = symmetric(&s);
                r = fmaf(a, a, b*b);
            } while (r >= 1 || r == 0);
            float scale = (float)sqrt(-2.0 * logf(r) / r);
            *out++ = a * scale;
            *out++ = b * scale;
        }
    }
}
