/* test_fbank in.s16le out.f32 [cmn] */
#include "../src/fbank.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv)
{
    static fbank_ctx c;
    fbank_init(&c);
    if (argc == 2 && !strcmp(argv[1], "--mel")) {
        /* Expand the sparse filters to compare every coefficient before the FFT or log. */
        for (int m = 0; m < FB_NMEL; m++) {
            double row[FB_NBIN] = {0};
            memcpy(row + c.mel_lo[m], c.mel_w[m], c.mel_n[m] * sizeof(double));
            if (fwrite(row, sizeof(double), FB_NBIN, stdout) != FB_NBIN) return 1;
        }
        return 0;
    }
    if (argc < 3) { fprintf(stderr, "usage: %s in.s16le out.f32 [cmn]\n", argv[0]); return 2; }
    FILE *fi = fopen(argv[1], "rb");
    if (!fi) { perror("in"); return 1; }
    fseek(fi, 0, SEEK_END); long sz = ftell(fi); fseek(fi, 0, SEEK_SET);
    int n = (int)(sz / 2);
    int16_t *pcm = malloc(sz ? sz : 2);
    if (fread(pcm, 2, n, fi) != (size_t)n) { fprintf(stderr, "short read\n"); return 1; }
    fclose(fi);
    int nf = fbank_num_frames(n);
    float *out = malloc(sizeof(float) * (nf ? nf : 1) * FB_NMEL);
    fbank_compute(&c, pcm, n, out);
    if (argc > 3 && !strcmp(argv[3], "cmn")) fbank_cmn(out, nf);
    FILE *fo = fopen(argv[2], "wb");
    fwrite(out, sizeof(float), (size_t)nf * FB_NMEL, fo);
    fclose(fo);
    printf("%d\n", nf);
    return 0;
}
