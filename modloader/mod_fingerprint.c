#include "mod_fingerprint.h"

#include <stdlib.h>

void mf_init(mf_hash *s) { s->h = MF_FNV_OFFSET; }

void mf_update(mf_hash *s, const void *data, size_t n) {
    const unsigned char *p = (const unsigned char *)data;
    uint64_t h = s->h;
    for (size_t i = 0; i < n; i++) {
        h ^= p[i];
        h *= MF_FNV_PRIME;
    }
    s->h = h;
}

static char norm(char c) {
    if (c == '/') return '\\';
    if (c >= 'A' && c <= 'Z') return (char)(c - 'A' + 'a');
    return c;
}

void mf_add_path(mf_hash *s, const char *rel_path) {
    for (const char *p = rel_path; *p; p++) {
        char c = norm(*p);
        mf_update(s, &c, 1);
    }
    mf_update(s, "", 1);
}

void mf_end_file(mf_hash *s) { mf_update(s, "", 1); }

static int cmp_path(const void *a, const void *b) {
    const char *x = *(const char *const *)a, *y = *(const char *const *)b;
    for (;; x++, y++) {
        char cx = norm(*x), cy = norm(*y);
        if (cx != cy) return (unsigned char)cx - (unsigned char)cy;
        if (!cx) return 0;
    }
}

void mf_sort_paths(char **paths, int n) { qsort(paths, (size_t)n, sizeof(char *), cmp_path); }

void mf_hex(uint64_t h, char out[17]) {
    static const char d[] = "0123456789abcdef";
    for (int i = 15; i >= 0; i--) {
        out[i] = d[h & 15];
        h >>= 4;
    }
    out[16] = 0;
}
