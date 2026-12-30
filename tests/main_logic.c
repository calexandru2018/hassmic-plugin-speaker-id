/* Compile the real, file-local main.c functions into this test only. Use a
 * controlled clock and embedding so exact decisions require neither a sleep
 * nor a specific recording. The broker tests run the unmodified executable. */
#undef NDEBUG
#include <assert.h>
#include <time.h>
#include "ecapa.h"

static unsigned millis;
static int test_clock(clockid_t id, struct timespec *ts)
{
    assert(id == CLOCK_MONOTONIC);
    ts->tv_sec = millis / 1000;
    ts->tv_nsec = (millis % 1000) * 1000000;
    return 0;
}

static int frames;
static int test_embed(ecapa *e, const float *f, int n, float *out);
#define main plugin_main
#define clock_gettime test_clock
#define ecapa_embed test_embed
#include "../src/main.c"
#undef ecapa_embed
#undef clock_gettime
#undef main

typedef float vector[ECAPA_EMB];
static uint8_t record[LOAD_MAX + 1];
static size_t length;
static int writes, fail_write, updates;
static char stats[256], speaker[256];
static int test_axis, embed_delay;
static ecapa *engine;

int hm_run(const struct hm_callbacks *cb, void *ctx)
{
    (void)cb; (void)ctx;
    abort();
}

int hm_file_read(const char *list, const char *item, const char *suffix,
                 size_t max, void **data, size_t *len)
{
    (void)list; (void)item; (void)suffix; (void)max; (void)data; (void)len;
    abort();
}

void hm_log(const char *fmt, ...) { (void)fmt; }
int hm_store_del(const char *key) { (void)key; abort(); }

int hm_store_get(const char *key, void *out, size_t cap, size_t *len)
{
    assert(!strcmp(key, STORE_KEY));
    *len = length;
    memcpy(out, record, length < cap ? length : cap);
    return 0;
}

int hm_store_put(const char *key, const void *buf, size_t len, int *why)
{
    assert(!strcmp(key, STORE_KEY) && len <= V3_MAX);
    if (fail_write) { *why = 1; return -1; }
    memcpy(record, buf, len);
    length = len;
    writes++;
    return 0;
}

int store_confirmed(const char *key, const void *buf, size_t len, int *why)
{
    assert(S.enroll.slot && S.enroll.count == CAPTURES);
    return hm_store_put(key, buf, len, why);
}

int hm_entity_state(const char *key, const char *value)
{
    assert(strlen(value) <= 255);
    if (!strcmp(key, "statistics")) strcpy(stats, value);
    if (!strcmp(key, "speaker")) strcpy(speaker, value);
    updates++;
    return 0;
}

static int test_embed(ecapa *e, const float *f, int n, float *out)
{
    assert(e == engine && f && n >= ECAPA_MIN_T);
    frames = n;
    memset(out, 0, sizeof(vector));
    out[0] = 2;  /* the callback must normalize this */
    if (test_axis < 0) out[0] = -1;
    if (test_axis > 0) { out[0] = 0.8f; out[test_axis] = 0.6f; }
    millis += embed_delay;
    return 0;
}

static void fresh(void)
{
    memset(&S, 0, sizeof S);
    S.eng = engine;
    fbank_init(&S.fb);
    S.last = -1;
    on_config(NULL, NULL, 0);
    millis = 100000;
    frames = writes = updates = fail_write = 0;
    test_axis = embed_delay = 0;
    stats[0] = speaker[0] = 0;
}

/* A unit vector whose cosine with the normalized test embedding is x. */
static void example(float *v, float x, int axis)
{
    memset(v, 0, sizeof(vector));
    v[0] = x;
    v[axis] = sqrtf(1 - x*x);
}

static void seed(int slot, float x)
{
    vector v;
    example(v, x, slot + 1);
    voice_from_center(&S.v[slot], v, 1, 1);
}

static void dense(float *v, int index)
{
    for (int i = 0; i < ECAPA_EMB; i++)
        v[i] = (float)(((i + 1) * (index + 17) + 71) % 521 - 260);
    normalize(v);
}

static void check_quantized(const float *v, const float *decoded)
{
    uint8_t bytes[QBYTES];
    q_put(bytes, v);
    float scale;
    memcpy(&scale, bytes, 4);
    double max = 0, error2 = 0;
    for (int i = 0; i < ECAPA_EMB; i++) {
        if (fabs(v[i]) > max) max = fabs(v[i]);
        double raw = (int8_t)bytes[4 + i] * (double)scale / 127;
        assert(fabs(raw - v[i]) <= scale / 254.0 + 1e-6);
        double d = v[i] - decoded[i];
        error2 += d*d;
    }
    assert(max == scale);
    assert(fabs(dot(decoded, decoded) - 1) < 1e-5);
    /* Normalizing adds at most the initial L2 error again (triangle inequality). */
    assert(sqrt(error2) <= 2 * sqrt(ECAPA_EMB) * scale / 254 + 1e-5);
}

static void empty_after_load(void)
{
    fresh();
    seed(0, 1);
    S.npool = 1;
    load();
    assert(!used_voices() && !S.npool && !S.store_crc && !S.tick);
    assert(!S.n_total && !writes && !S.dirty);
}

static void storage(void)
{
    fresh();
    vector v = {0}, decoded;
    uint8_t bytes[QBYTES];
    q_put(bytes, v);
    q_get(bytes, decoded);
    assert(dot(decoded, decoded) == 0);
    S.model_crc = 123;
    S.n_total = 43; S.n_known = 31; S.n_unknown = 10; S.n_short = 2;
    for (int i = 0; i < NV; i++) {
        S.v[i].flags = i == 1 ? ENROLLED : 0;
        S.v[i].learned = 11 + i;
        S.v[i].heard = 21 + i;
        S.v[i].nex = NEX;
        for (int j = 0; j < NEX; j++) {
            S.v[i].age[j] = ++S.tick;
            dense(S.v[i].ex[j], i*NEX + j);
        }
    }
    for (int i = 0; i < POOL; i++) {
        dense(v, NV*NEX + i);
        pool_add(v);
    }
    save();
    assert(length == 6460 && writes == 1 && !memcmp(record, "SPV4", 4));
    fresh();
    load();
    assert(S.store_crc == 123 && S.tick == NV*NEX && S.npool == POOL);
    assert(S.n_total == 43 && S.n_known == 31 && S.n_unknown == 10 && S.n_short == 2);
    for (int i = 0; i < NV; i++) {
        assert(S.v[i].flags == (i == 1 ? ENROLLED : 0));
        assert(S.v[i].learned == 11u + i && S.v[i].heard == 21u + i && S.v[i].nex == NEX);
        for (int j = 0; j < NEX; j++) {
            assert(S.v[i].age[j] == (unsigned)(i*NEX + j + 1));
            dense(v, i*NEX + j);
            check_quantized(v, S.v[i].ex[j]);
        }
    }
    for (int i = 0; i < POOL; i++) {
        dense(v, NV*NEX + i);
        check_quantized(v, S.pool[i]);
    }

    /* Every strict prefix, trailing garbage and a size beyond the SDK buffer. */
    for (size_t n = 0; n < V3_MAX; n++) assert(!load_samples(record, n));
    length = V3_MAX - 1; empty_after_load();
    length = V3_MAX + 1; empty_after_load();
    length = LOAD_MAX + 1; empty_after_load();
    length = V3_MAX;
    for (int field = 0; field < 6; field++) {
        if (field == 2) continue;  /* model CRC checked after loading the model */
        record[4*field] ^= 0x80;
        empty_after_load();
        record[4*field] ^= 0x80;
    }
    record[V3_HEAD+12] = 2;
    empty_after_load();
    record[V3_HEAD+12] = 0;
    uint8_t scale[4];
    memcpy(scale, record + V3_HEAD+20, 4);
    memset(record + V3_HEAD+20, 0xff, 4);
    empty_after_load();
    memcpy(record + V3_HEAD+20, scale, 4);

    /* Old reserved words, even nonzero ones, cannot grant enrollment. */
    record[3] = '3'; record[4] = 3;
    for (size_t n = 0; n < V3_MAX; n++) assert(!load_samples(record, n));
    fresh(); load();
    assert(S.dirty && S.npool == POOL && S.store_crc == 123 && used_voices() == NV);
    for (int i = 0; i < NV; i++) assert(!S.v[i].flags && S.v[i].nex == NEX);
    save();
    assert(!memcmp(record, "SPV4", 4) && !record[V3_HEAD+V3_VOICE+12]);
    fresh();
    S.model_crc = 456;
    mark();
    S.active = 1;
    on_tick(NULL);
    assert(!writes && S.dirty);
    S.active = 0;
    fail_write = 1;
    on_tick(NULL);
    assert(S.dirty && !writes);
    fail_write = 0;
    millis += SAVE_MS - 1;
    on_tick(NULL);
    assert(S.dirty && !writes);
    millis++;
    on_tick(NULL);
    assert(!S.dirty && writes == 1 && length == 44 + 3*1616);
    fresh();
    load();
    assert(S.store_crc == 456 && !used_voices() && !S.npool);
}

static void scoring(void)
{
    fresh();
    vector v = {1};
    assert(voice_score(0, v) == -2);
    seed(0, 0.6f);
    assert(fabs(voice_score(0, v) - 0.6) < 1e-6);
    S.v[0].nex = 4;
    example(S.v[0].ex[1], -0.5f, 2);
    example(S.v[0].ex[2], 0.9f, 3);
    example(S.v[0].ex[3], 0.7f, 4);
    assert(fabs(voice_score(0, v) - 0.8) < 1e-6);

    fresh();
    for (int j = 0; j < NEX; j++) {
        example(v, 0, j+1);
        voice_add(0, v);
    }
    assert(S.v[0].nex == NEX && S.tick == NEX && S.v[0].learned == NEX);
    example(v, 0, 1);
    voice_add(0, v);
    assert(S.v[0].age[0] == NEX+1);
    example(v, 0, NEX+1);
    voice_add(0, v);
    assert(S.v[0].age[1] == NEX+2 && S.v[0].ex[1][NEX+1] == 1);
    assert(S.v[0].ex[0][1] == 1 && S.v[0].nex == NEX);
    fresh();
    seed(0, 1);
    example(v, DUP_SIM + 0.001, 2);
    voice_add(0, v);
    assert(S.v[0].nex == 1 && S.v[0].ex[0][0] == 1 && S.v[0].age[0] == 1);
    example(v, DUP_SIM - 0.001, 2);
    voice_add(0, v);
    assert(S.v[0].nex == 2 && S.v[0].age[1] == 2 && S.v[0].learned == 3);
}

static void clustering(void)
{
    vector v;
    fresh();
    for (int j = 1; j <= POOL+2; j++) {
        example(v, 0, j);
        pool_add(v);
    }
    assert(S.npool == POOL);
    for (int j = 0; j < POOL; j++) assert(S.pool[j][j+3] == 1);
    assert(!try_new_voice(0) && !used_voices());

    /* The central example sees one neighbor just below and one just above NEW_SIM. */
    fresh();
    example(v, 1, 1); pool_add(v);
    example(v, NEW_SIM + 0.001, 2); pool_add(v);
    assert(!try_new_voice(0) && S.npool == NEW_COUNT-1);
    example(v, NEW_SIM - 0.001, 3); pool_add(v);
    assert(!try_new_voice(0) && S.npool == NEW_COUNT);
    example(v, NEW_SIM + 0.001, 4); pool_add(v);
    assert(try_new_voice(0) && free_slot() == 1 && S.dirty);
    assert(S.v[0].nex == 3 && S.v[0].heard == 3 && S.v[0].learned == 3);
    assert(S.npool == 1 && S.pool[0][3] > 0.8f);
    assert(S.v[0].age[2] == 3 && S.tick == 3);

    fresh();
    for (int j = 0; j < NEW_COUNT; j++) {
        example(v, 0.8f, j+1);
        pool_add(v);
    }
    example(v, 0, 9); pool_add(v);
    assert(!try_new_voice(0));  /* cluster created, latest observation outside it */
    assert(used_voices() == 1 && S.npool == 1 && S.pool[0][9] == 1);

    fresh();
    seed(0, 1);
    struct voice before = S.v[0];
    /* Each scores below threshold, but the normalized center scores above.
     * Common components give pairwise cosine 0.48^2 + 0.60^2. */
    for (int j = 0; j < NEW_COUNT; j++) {
        example(v, 0.48f, j+2);
        v[1] = 0.60f;
        v[j+2] = sqrtf(1 - 0.48f*0.48f - 0.60f*0.60f);
        assert(likeness(voice_score(0, v)) < S.threshold);
        pool_add(v);
    }
    assert(!try_new_voice(1) && !S.npool && free_slot() == 1);
    assert(!memcmp(&before, &S.v[0], sizeof before));
}

static void bounds(void)
{
    int16_t pcm[60 * 160] = {0};
    int b, e;
    speech_bounds(pcm, 159, &b, &e);
    assert(b == 0 && e == 0);
    for (int i = 0; i < 160; i++) pcm[25*160+i] = 30;
    speech_bounds(pcm, 60*160, &b, &e);
    assert(!b && !e);  /* exactly the absolute floor */
    pcm[25*160] = 31;
    speech_bounds(pcm, 60*160, &b, &e);
    assert(b == 15*160 && e == 36*160);
    for (int i = 0; i < 160; i++) {
        pcm[25*160+i] = 10000;
        pcm[i] = 99;
        pcm[59*160+i] = -99;
    }
    speech_bounds(pcm, 60*160, &b, &e);
    assert(b == 15*160 && e == 36*160);  /* relative floor now dominates */
    for (int i = 0; i < 160; i++) pcm[i] = pcm[59*160+i] = 101;
    speech_bounds(pcm, 60*160, &b, &e);
    assert(!b && e == 60*160);
}

static void request(int n, int why, int dropped)
{
    static int16_t pcm[BUF_SAMPLES];
    assert(n <= BUF_SAMPLES);
    for (int i = 0; i < n; i++) pcm[i] = i % 2 ? 300 : -300;
    frames = 0;
    on_request_start(NULL, 22, 1, 0, "");
    on_request_audio(NULL, 22, LEADIN, pcm, n);
    on_request_end(NULL, 22, why, LEADIN+n, dropped);
    assert(!S.active);
}

static void lifecycle(void)
{
    fresh();
    int16_t cross[] = {7, 8, 9, 10};
    on_request_start(NULL, 42, 1, 0, "");
    on_request_audio(NULL, 41, LEADIN, cross, 4);
    on_request_end(NULL, 41, HM_REQEND_HA, 4, 0);
    assert(S.active && !S.len);
    on_request_audio(NULL, 42, LEADIN-2, cross, 4);
    assert(S.len == 2 && S.buf[0] == 9 && S.buf[1] == 10);
    on_request_audio(NULL, 42, LEADIN+BUF_SAMPLES-1, cross, 4);
    assert(S.len == BUF_SAMPLES && S.buf[BUF_SAMPLES-1] == 7 && !S.buf[2]);
    on_request_end(NULL, 42, HM_REQEND_MUTED, 0, 0);
    assert(!S.active && !S.n_total && !updates);
    request(SR, HM_REQEND_MUTED, 0);
    assert(!frames && !S.n_total && !S.dirty && !S.npool);
    request(SR, HM_REQEND_HA, 17);
    assert(!frames && !S.n_total && !S.dirty && !S.npool);
    assert(strstr(stats, "17 samples missed"));
    request(MIN_SPEECH - 1, HM_REQEND_HA, 0);
    assert(!frames && S.n_short == 1 && S.n_total == 1 && !S.npool);
    request(MIN_SPEECH, HM_REQEND_HA, 0);
    assert(frames == 98 && S.n_total == 2 && S.n_unknown == 1 && S.npool == 1);
    request(5*SR, HM_REQEND_HA, 0);
    assert(frames == 398 && S.last_speech == 4);
    struct hm_setting config[] = {{"max_seconds", "2"}, {"threshold", "0"},
                                  {"learn_threshold", "100"}, {"voice_1_name", "  Test  "}};
    on_config(NULL, config, 4);
    assert(S.threshold == 20 && S.learn_thr == 95 && !strcmp(S.vname[0], "Test"));
    request(3*SR, HM_REQEND_HA, 0);
    assert(frames == 198 && S.last_speech == 2);
}

static void decisions(void)
{
    /* Scores either side of the rounded 50 and 60 thresholds. */
    const struct { float score; int last, learned, pooled; } cases[] = {
        {0.494f, -1, 1, 1}, {0.496f, 0, 1, 0}, {0.594f, 0, 1, 0}, {0.596f, 0, 2, 0}
    };
    for (size_t i = 0; i < sizeof cases / sizeof *cases; i++) {
        fresh();
        seed(0, cases[i].score);
        request(SR, HM_REQEND_HA, 0);
        assert(S.last == cases[i].last && S.npool == cases[i].pooled);
        assert(S.v[0].nex == cases[i].learned && S.v[0].learned == (unsigned)cases[i].learned);
        assert(S.v[0].heard == (S.last == 0 ? 2u : 1u));
    }
    for (int winner = 0; winner < NV; winner++) {
        int runner = (winner+1) % NV;
        fresh();
        seed(winner, 0.75f);
        seed(runner, 0.75 - MARGIN + 0.001);
        struct voice before[NV];
        memcpy(before, S.v, sizeof before);
        request(SR, HM_REQEND_HA, 0);
        assert(S.last == -1 && S.n_unknown == 1 && !S.npool && !S.tick);
        assert(!memcmp(before, S.v, sizeof before));
        seed(runner, 0.75 - MARGIN - 0.001);
        request(SR, HM_REQEND_HA, 0);
        assert(S.last == winner && S.n_known == 1 && S.v[winner].nex == 2);
        assert(S.v[runner].nex == 1 && !S.npool);
    }
}

static void press(const char *action)
{
    on_action(NULL, action, 0, NULL, 0);
}

static void actions(void)
{
    fresh();
    seed(0, 1); seed(1, 0);
    S.npool = 1;
    report(0, 0.75, 2, 1200, 0);
    assert(!strcmp(stats, "1 requests · 1 known · 0 unknown · 0 too short | Voice 1 1 · Voice 2 1 · Voice 3 free"
                          " | 1 unknown kept | last: Voice 1, likeness 75, 1.2 s"));
    assert(updates == 5);
    publish();
    assert(updates == 5);
    S.saved_ms = millis;
    press("forget_3");
    assert(!S.pend && strstr(stats, "Voice 3 is free already"));
    press("forget_1");
    assert(S.pend == 1 && used_voices() == 2 && !writes);
    millis += CONFIRM_MS;
    on_tick(NULL);
    assert(S.pend == 1);
    press("forget_1");
    assert(!S.pend && S.last == -1 && used_voices() == 1 && S.v[1].learned);
    assert(writes == 1 && !S.npool && S.n_total == 1);
    press("forget_2");
    millis += CONFIRM_MS + 1;
    on_tick(NULL);
    assert(!S.pend && !S.note[0] && used_voices() == 1);
    press("forget_2");
    assert(S.pend == 2 && used_voices() == 1);
    press("reset");
    assert(S.pend == 4 && used_voices() == 1);
    millis += CONFIRM_MS + 1;
    press("reset");  /* expired even without a tick */
    assert(S.pend == 4 && used_voices() == 1 && writes == 1);
    millis += CONFIRM_MS - 1;
    press("reset");
    assert(!S.pend && !used_voices() && writes == 2);
    assert(!S.n_total && !S.n_known && !S.n_short && !S.n_unknown);
    assert(strstr(stats, "all voices forgotten"));
}

static void mode(const char *value)
{
    struct hm_setting config = {"mode", value};
    on_config(NULL, &config, 1);
}

/* Different axes have mutual similarity 0.64. Pass lead-in, run numbers
 * and sample counts through the same callbacks as the broker. */
static void attempt(int run, int axis, int n, int why, int dropped, int clip, int gap)
{
    static int16_t pcm[LEADIN + BUF_SAMPLES + 1];
    memset(pcm, 0, sizeof pcm);
    for (int i = 0; i < n; i++) pcm[LEADIN+i] = i % 2 ? 300 : -300;
    if (clip) pcm[LEADIN] = clip;
    frames = 0;
    test_axis = axis;
    on_request_start(NULL, run, 1, 0, "");
    on_request_audio(NULL, run, gap, pcm + gap, LEADIN + n - gap);
    on_request_end(NULL, run, why, LEADIN + n, dropped);
    test_axis = 0;
    assert(!S.active && !S.len);
    for (int i = 0; i < BUF_SAMPLES; i++) assert(!S.buf[i]);
}

static void take(int run, int axis)
{
    attempt(run, axis, SR, HM_REQEND_HA, 0, 0, 0);
}

static void cleared(void)
{
    assert(!S.enroll.slot && !S.enroll.count);
    for (int i = 0; i < CAPTURES; i++)
        assert(!S.enroll.runs[i] && !dot(S.enroll.ex[i], S.enroll.ex[i]));
}

static void enrollment(void)
{
    fresh();
    S.model_crc = 123;
    assert(!S.enrolled_only);
    seed(0, 1);
    request(SR, HM_REQEND_HA, 0);
    assert(!strcmp(speaker, "Voice 1"));
    S.ready = 1;
    S.npool = 2;
    mode("enrolled");
    assert(S.enrolled_only && !S.npool && S.last == -1 && !strcmp(speaker, "unknown"));
    for (int i = 0; i < 4; i++) request(SR, HM_REQEND_HA, 0);
    assert(S.n_unknown == 4 && !S.npool && used_voices() == 1 && S.v[0].heard == 2);
    press("enroll_0"); press("enroll_4"); press("enroll_1x");
    cleared();
    on_request_start(NULL, 5, 1, 0, "");
    press("enroll_2");
    on_request_end(NULL, 5, HM_REQEND_HA, SR, 0);
    assert(strstr(stats, "Voice 2: 0/3") && !S.enroll.count);
    for (int why = HM_REQEND_CANCELLED; why <= HM_REQEND_MUTED; why++) {
        attempt(6, 4, SR, why, 0, 0, 0);
        assert(!frames && !S.enroll.count);
    }
    attempt(7, 4, SR, HM_REQEND_HA, 1, 0, 0);
    assert(!frames && strstr(stats, "missing audio"));
    attempt(8, 4, SR, HM_REQEND_HA, 0, 0, 1);
    assert(!frames && strstr(stats, "missing audio"));
    on_request_start(NULL, 9, 1, 0, "");
    on_request_end(NULL, 9, HM_REQEND_HA, 4, 0);
    assert(strstr(stats, "missing audio"));
    attempt(10, 4, SR-1, HM_REQEND_HA, 0, 0, 0);
    assert(!frames && strstr(stats, "too short"));
    attempt(11, 4, SR, HM_REQEND_HA, 0, INT16_MIN, 0);
    assert(!frames && strstr(stats, "clipped"));
    attempt(12, 4, SR, HM_REQEND_HA, 0, INT16_MAX, 0);
    assert(!frames && strstr(stats, "clipped"));
    attempt(13, 4, BUF_SAMPLES+1, HM_REQEND_HA, 0, 0, 0);
    assert(!frames && strstr(stats, "clipped"));
    attempt(14, 4, 5*SR, HM_REQEND_HA, 0, 0, 0);
    assert(!frames && strstr(stats, "length limit") && !S.enroll.count);
    take(15, 4);
    assert(strstr(stats, "1/3") && !S.v[1].learned);
    take(15, 5);
    assert(strstr(stats, "duplicate") && S.enroll.count == 1);
    take(16, 4);
    assert(strstr(stats, "duplicate") && S.enroll.count == 1);
    take(17, -1);
    assert(strstr(stats, "inconsistent") && S.enroll.count == 1);
    attempt(18, 5, SR, HM_REQEND_HEARD_HERE, 0, 0, 0);
    assert(strstr(stats, "2/3") && !writes);
    S.learn_thr = 65;
    take(19, 6);
    assert(strstr(stats, "threshold") && !writes && S.enroll.count == 2);
    S.learn_thr = 60; S.threshold = 65;
    take(20, 6);
    assert(strstr(stats, "threshold") && !writes);
    S.threshold = 50;
    take(21, 6);
    cleared();
    assert(writes == 1 && strstr(stats, "enrolled (3/3)") && S.v[1].flags == ENROLLED);
    assert(S.v[1].nex == 3 && !S.npool && !strcmp(speaker, "unknown"));
    assert(length == 44+3*1616 && record[44+1616+12] == 1);
    fresh();
    mode("enrolled"); load();
    assert(S.model_crc == 123 && !S.v[0].flags && S.v[1].flags == ENROLLED);
    struct voice before = S.v[1];
    uint32_t tick = S.tick;
    request(SR, HM_REQEND_HA, 0);
    assert(S.last == 1 && !strcmp(speaker, "Voice 2") && S.v[1].heard == before.heard+1);
    before.heard++;
    assert(!memcmp(&S.v[1], &before, sizeof before) && tick == S.tick);
    press("enroll_3"); take(30, 7);
    assert(!S.enroll.count && strstr(stats, "another enrolled voice"));
    press("enroll_2"); take(31, 4); take(32, 5);
    uint8_t prior[V3_MAX]; memcpy(prior, record, length);
    fail_write = 1;
    take(33, 6);
    cleared();
    assert(strstr(stats, "not saved") && !writes && S.tick == tick);
    assert(!memcmp(prior, record, length) && !memcmp(&before, &S.v[1], sizeof before));
    fail_write = 0;
    press("enroll_2"); take(34, 4); press("enroll_2");
    cleared();
    assert(strstr(stats, "cancelled") && !memcmp(&before, &S.v[1], sizeof before));
    press("enroll_2"); take(35, 4);
    millis += ENROLL_MS-1; S.saved_ms = millis; on_tick(NULL);
    assert(S.enroll.count == 1);
    millis++; on_tick(NULL); cleared();
    assert(strstr(stats, "expired") && !memcmp(&before, &S.v[1], sizeof before));
    press("enroll_2"); take(36, 4); take(37, 5);
    embed_delay = ENROLL_MS;
    take(38, 6); cleared();
    assert(!writes && !memcmp(&before, &S.v[1], sizeof before));
    embed_delay = 0;
    press("enroll_2"); take(39, 4); mode("automatic"); cleared();
    assert(!S.enrolled_only && !S.npool);
    press("enroll_2"); take(40, 4);
    on_files(NULL, MODEL_LIST, &(struct hm_item){.id="replacement"}, 1);
    cleared();
    assert(S.need_load && !memcmp(&before, &S.v[1], sizeof before));

    fresh();
    mode("enrolled");
    S.threshold = 60;
    seed(0, 0.68f); S.v[0].flags = ENROLLED; /* other score .544, margin .096 */
    press("enroll_2"); take(1, 4); take(2, 5); take(3, 6);
    assert(strstr(stats, "ambiguous") && S.enroll.count == 2 && !writes);
    press("reset"); cleared(); press("reset");
    assert(!used_voices() && !S.v[0].flags);
    press("enroll_1"); take(4, 4); take(5, 5); take(6, 6);
    assert(S.v[0].flags == ENROLLED);
    press("forget_1"); press("forget_1");
    assert(!S.v[0].flags && !S.v[0].learned);
}

static void enrollment_transitions(void)
{
    fresh();
    S.model_crc = 123;
    press("enroll_3");
    take(101, 4); take(102, 5); take(103, 6);
    assert(S.v[2].flags == ENROLLED && writes == 1);
    struct voice before = S.v[2];
    press("enroll_3");
    take(104, 7); take(105, 8);
    assert(!memcmp(&before, &S.v[2], sizeof before) && writes == 1);
    take(106, 9);
    assert(writes == 2 && S.v[2].flags == ENROLLED && S.v[2].age[0] == 4);
    assert(!S.v[2].ex[0][4] && S.v[2].ex[0][7] > 0.5f);
    fresh(); load();
    assert(S.v[2].flags == ENROLLED && S.v[2].ex[0][7] > 0.5f);
    before = S.v[2];
    request(SR, HM_REQEND_HA, 0);
    before.heard++;
    assert(!S.enrolled_only && S.last == 2 && !memcmp(&before, &S.v[2], sizeof before));

    /* A request interrupted by cancellation or a mode change cannot turn
     * into ordinary training data when its final packet arrives. */
    for (int cancel = 0; cancel < 2; cancel++) {
        press("enroll_1");
        take(107, -1);
        assert(S.enroll.count == 1);
        on_request_start(NULL, 108, 1, 0, "");
        int16_t pcm = 900;
        on_request_audio(NULL, 108, LEADIN, &pcm, 1);
        assert(S.buf[0] == pcm);
        if (cancel) press("enroll_1");
        else mode("enrolled");
        on_request_end(NULL, 108, HM_REQEND_HA, LEADIN+1, 0);
        cleared();
        assert(!S.active && !S.buf[0] && S.n_total == 1 && !S.npool);
    }
    S.npool = 2;
    mode("automatic");
    assert(!S.npool);
    S.eng = NULL;
    press("enroll_1");
    cleared();
}

void check_logic(ecapa *model)
{
    engine = model;
    storage();
    scoring();
    clustering();
    bounds();
    lifecycle();
    decisions();
    actions();
    enrollment();
    enrollment_transitions();
    puts("main.c storage, matching, lifecycle, actions and enrollment passed");
}
