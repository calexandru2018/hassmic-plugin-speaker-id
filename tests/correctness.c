/* Loader and workspace regressions, built with the plugin's fast-math flags. */
#include "ecapa.h"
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

int main(int argc, char **argv)
{
    assert(argc == 2);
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
