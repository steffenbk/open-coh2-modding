/* mod_fingerprint unit tests: FNV-1a 64 reference vectors, path normalisation, sort order. */
#include <stdio.h>
#include <string.h>

#include "../mod_fingerprint.h"

static int failures;
#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); failures++; } } while (0)

static uint64_t hash_str(const char *s) {
    mf_hash h;
    mf_init(&h);
    mf_update(&h, s, strlen(s));
    return h.h;
}

static uint64_t hash_mod(const char *p1, const char *d1, const char *p2, const char *d2) {
    mf_hash h;
    mf_init(&h);
    mf_add_path(&h, p1); mf_update(&h, d1, strlen(d1)); mf_end_file(&h);
    mf_add_path(&h, p2); mf_update(&h, d2, strlen(d2)); mf_end_file(&h);
    return h.h;
}

int main(void) {
    /* published FNV-1a 64 test vectors */
    CHECK(hash_str("") == 0xcbf29ce484222325ULL);
    CHECK(hash_str("a") == 0xaf63dc4c8601ec8cULL);
    CHECK(hash_str("foobar") == 0x85944171f73967e8ULL);

    /* path case and slash direction do not matter, content does */
    uint64_t a = hash_mod("mod.ini", "x=1", "Archives/A.sga", "data");
    CHECK(a == hash_mod("MOD.INI", "x=1", "archives\\a.sga", "data"));
    CHECK(a != hash_mod("mod.ini", "x=2", "Archives/A.sga", "data"));
    CHECK(a != hash_mod("mod.ini", "x=1", "Archives/A.sga", "datb"));
    /* moving bytes between files changes it (separators) */
    CHECK(hash_mod("a", "xy", "b", "z") != hash_mod("a", "x", "b", "yz"));

    char *paths[] = {"mod.ini", "Archives\\B.sga", "archives/a.sga", "Locale\\English\\x.ucs"};
    mf_sort_paths(paths, 4);
    CHECK(strcmp(paths[0], "archives/a.sga") == 0);
    CHECK(strcmp(paths[1], "Archives\\B.sga") == 0);
    CHECK(strcmp(paths[2], "Locale\\English\\x.ucs") == 0);
    CHECK(strcmp(paths[3], "mod.ini") == 0);

    char hex[17];
    mf_hex(0xaf63dc4c8601ec8cULL, hex);
    CHECK(strcmp(hex, "af63dc4c8601ec8c") == 0);

    printf(failures ? "test_fingerprint: %d FAILED\n" : "test_fingerprint: all passed\n", failures);
    return failures != 0;
}
