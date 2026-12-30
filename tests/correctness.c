/* Loader and workspace regressions, built with the plugin's fast-math flags. */
#include "ecapa.h"
#include "fbank.h"
#include <float.h>
#include <math.h>
#undef NDEBUG  /* zig cc defines it at -O3 */
#include <assert.h>
#include <stdio.h>
#include <string.h>

/* A single tensor with a fresh CRC so malformed data reaches the table checks. */
static int parse(int dtype, uint32_t rows, uint32_t cols, uint32_t word, uint32_t bytes)
{
    uint8_t buf[128] = "SPKM";
    uint32_t header[] = {1, 1, 64, 96, 32};
    memcpy(buf + 4, header, sizeof header);
    buf[64] = 1; buf[66] = 'x'; buf[67] = dtype; buf[68] = 2;
    uint32_t entry[] = {rows, cols, 0, bytes};
    memcpy(buf + 69, entry, sizeof entry);
    memcpy(buf + 96, &word, 4);
    buf[100] = 2;  /* first int8 code */
    uint32_t crc = spk_crc32(0, buf + 64, sizeof buf - 64);
    memcpy(buf + 24, &crc, 4);
    spk_model m;
    int r = spk_model_parse(&m, buf, sizeof buf, 0);
    spk_model_free(&m);
    return r;
}

static void rejected(const spk_model *m, int error)
{
    ecapa *e;
    assert(ecapa_check(m) == error);
    assert(ecapa_init(&e, m) == error && !e);
}

void check_logic(ecapa *model);

static void features(void)
{
    static fbank_ctx ctx;
    int16_t pcm[FB_WIN + FB_HOP] = {0};
    float out[2 * FB_NMEL + 1];
    fbank_init(&ctx);
    assert(fbank_num_frames(-1) == 0 && fbank_num_frames(0) == 0);
    for (int n = FB_WIN-1; n <= FB_WIN + FB_HOP; n++) {
        int expected = n < FB_WIN ? 0 : n < FB_WIN + FB_HOP ? 1 : 2;
        out[expected * FB_NMEL] = 123;
        assert(fbank_compute(&ctx, pcm, n, out) == expected);
        assert(out[expected * FB_NMEL] == 123);
        for (int i = 0; i < expected * FB_NMEL; i++)
            assert(fabs(out[i] - log(FLT_EPSILON)) < 1e-5);
    }
    for (int i = 0; i < FB_NMEL; i++) {
        out[i] = i;
        out[FB_NMEL + i] = i + 2;
    }
    fbank_cmn(out, 2);
    for (int i = 0; i < FB_NMEL; i++)
        assert(out[i] == -1 && out[i+FB_NMEL] == 1);
    assert(fbank_num_frames(16000) == 98 && fbank_num_frames(160000) == 998);
}

static void model_edges(spk_model *m)
{
    /* The on-disk buffer is still owned by m. Parse borrowed views only. */
    spk_model view;
    assert(spk_model_parse(&view, m->buf, 63, 0) == SPK_E_SHORT);
    assert(spk_model_parse(&view, m->buf, m->size - 1, 0) == SPK_E_SIZE);
    const struct { size_t offset; uint8_t mask; int error; } cases[] = {
        {0, 1, SPK_E_MAGIC}, {4, 1, SPK_E_VERSION}, {12, 1, SPK_E_SIZE},
        {16, 1, SPK_E_SIZE}, {24, 1, SPK_E_CRC}, {64, 1, SPK_E_CRC}
    };
    for (size_t i = 0; i < sizeof cases / sizeof *cases; i++) {
        m->buf[cases[i].offset] ^= cases[i].mask;
        assert(spk_model_parse(&view, m->buf, m->size, 0) == cases[i].error);
        m->buf[cases[i].offset] ^= cases[i].mask;
    }
    spk_tensor *first = &m->t[0];
    char saved = first->name[0];
    first->name[0] = 0;
    rejected(m, ECAPA_E_MISSING);
    first->name[0] = saved;

    ecapa *engine;
    assert(ecapa_init(&engine, m) == 0);
    float input[ECAPA_MIN_T * FB_NMEL] = {0}, out[ECAPA_EMB + 1] = {0};
    out[ECAPA_EMB] = 42;
    for (int t = -1; t < ECAPA_MIN_T; t++)
        assert(ecapa_embed(engine, input, t, out) == ECAPA_E_SHORT);
    assert(ecapa_embed(engine, input, ECAPA_MIN_T, out) == 0);
    assert(out[ECAPA_EMB] == 42);
    double norm = 0;
    for (int i = 0; i < ECAPA_EMB; i++) {
        uint32_t bits;
        memcpy(&bits, out + i, 4);
        assert((bits & 0x7f800000u) != 0x7f800000u);
        norm += (double)out[i] * out[i];
    }
    assert(norm > 0);
    check_logic(engine);
    ecapa_free(engine);
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    features();
    assert(parse(3, 1, 1, 0, 4) == SPK_E_TABLE);
    assert(parse(SPK_DT_F16, 1, 1, 0x7e00, 2) == SPK_E_TABLE);
    assert(parse(SPK_DT_F32, 1, 1, 0xff800000, 4) == SPK_E_TABLE);
    assert(parse(SPK_DT_I8, 1, 1, 0x7fc00000, 5) == SPK_E_TABLE);
    assert(parse(SPK_DT_I8, 1, 1, 0, 4) == SPK_E_TABLE);
    assert(parse(SPK_DT_F32, 1, 9, 0, 36) == SPK_E_TABLE);
    assert(parse(SPK_DT_F32, 1, 1, 0, 4) == SPK_OK);
    assert(parse(SPK_DT_F16, 1, 1, 0, 2) == SPK_OK);
    assert(parse(SPK_DT_I8, 1, 1, 0x3f800000, 5) == SPK_OK);
    assert(parse(SPK_DT_I8, 0, 1, 0, 0) == SPK_E_TABLE);
    assert(parse(SPK_DT_F32, 65536, 65536, 0, 0) == SPK_E_TABLE);
    assert(parse(SPK_DT_F16, 1, 0x80000001, 0, 2) == SPK_E_TABLE);
    assert(parse(SPK_DT_I8, 0x40000001, 4, 0, 8) == SPK_E_TABLE);
    assert(parse(SPK_DT_F32, 1, 1, 0, 3) == SPK_E_TABLE);
    assert(parse(SPK_DT_F32, 1, 1, 0x7fc00000, 4) == SPK_E_TABLE);
    assert(parse(SPK_DT_F16, 1, 1, 0xfc00, 2) == SPK_E_TABLE);
    assert(parse(SPK_DT_I8, 1, 1, 0x7f800000, 5) == SPK_E_TABLE);
    assert(parse(SPK_DT_I8, 1, 1, 0x7f7fffff, 5) == SPK_E_TABLE);

    spk_model m;
    assert(spk_model_load(&m, argv[1]) == SPK_OK);
    assert(ecapa_check(&m) == 0);
    model_edges(&m);
    const spk_tensor *conv = spk_model_find(&m, "model.layer1.conv.weight");
    assert(conv);
    spk_tensor *t = &m.t[conv - m.t];
    spk_tensor original = *t;
    t->dims[0] = 80; t->dims[1] = 512;  /* same element count */
    rejected(&m, ECAPA_E_SHAPE);
    t->ndim = 2; t->dims[0] = 512; t->dims[1] = 400;
    rejected(&m, ECAPA_E_SHAPE);
    *t = original;

    const spk_tensor *var = spk_model_find(&m, "model.layer1.bn.running_var");
    assert(var && var->dtype == SPK_DT_F32);
    uint8_t *first = m.buf + (var->data - m.buf);
    uint32_t bits = 0;
    memcpy(first, &bits, 4);
    assert(ecapa_check(&m) == 0);  /* zero is valid with BN epsilon */
    bits = 0x80000001;  /* negative subnormal */
    memcpy(first, &bits, 4);
    rejected(&m, ECAPA_E_VALUE);
    bits = 0xbf800000;
    memcpy(first, &bits, 4);
    rejected(&m, ECAPA_E_VALUE);
    spk_model_free(&m);

#if SIZE_MAX == UINT32_MAX
    /* First frame count whose scratch byte count wraps a 32-bit size_t. */
    assert(ecapa_embed(NULL, NULL, SIZE_MAX / (3345 * sizeof(float)) + 1, NULL) == ECAPA_E_NOMEM);
#endif
    puts("correctness checks passed");
    return 0;
}
