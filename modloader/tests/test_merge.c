/* Unit tests for module_merge. Run from the modloader directory:
 *   build.py test
 */
#include "../module_merge.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int g_fail = 0, g_pass = 0;

#define CHECK(cond, ...) do { \
    if (cond) { g_pass++; } \
    else { g_fail++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } \
} while (0)

#define PREFIX "ModLoader\\mods\\testmod\\"

static char *read_file(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    char *buf = (char *)malloc((size_t)n + 1);
    fread(buf, 1, (size_t)n, f);
    buf[n] = '\0';
    fclose(f);
    return buf;
}

static char *g_stock_text;

static void load_stock(mm_ini *ini) {
    char err[256] = "";
    mm_ini_init(ini);
    int rc = mm_parse(g_stock_text, ini, err, sizeof(err));
    if (rc != 0) { printf("stock parse failed: %s\n", err); exit(2); }
}

static void parse_mod(const char *text, mm_ini *ini) {
    char err[256] = "";
    mm_ini_init(ini);
    int rc = mm_parse(text, ini, err, sizeof(err));
    if (rc != 0) { printf("mod parse failed: %s\n", err); exit(2); }
}

/* Merge a mod text into a fresh stock; returns rc, leaves result in *out. */
static int merge_text(const char *modtext, mm_ini *out, char *err, size_t errsz) {
    mm_ini mod;
    load_stock(out);
    parse_mod(modtext, &mod);
    int rc = mm_merge(out, &mod, PREFIX, NULL, NULL, err, errsz);
    mm_ini_free(&mod);
    return rc;
}

static int always_missing(const char *path, const char *kind, void *ctx) {
    (void)path; (void)kind; (void)ctx;
    return 0;
}

static void test_stock_roundtrip(void) {
    mm_ini a, b;
    char err[256] = "";
    load_stock(&a);
    CHECK(a.nsec > 30, "stock should have many sections, got %d", a.nsec);
    mm_section *attrib = mm_find_section(&a, "attrib:common");
    CHECK(attrib != NULL, "stock has [attrib:common]");
    CHECK(attrib && strcmp(mm_get(attrib, "archive.01"), "CoH2\\Archives\\AttribArchive") == 0,
          "stock attrib archive.01");
    CHECK(attrib && strcmp(mm_get(attrib, "required"), "2") == 0, "stock attrib required = 2");

    char *text = mm_write(&a, "header");
    mm_ini_init(&b);
    CHECK(mm_parse(text, &b, err, sizeof(err)) == 0, "reparse written stock: %s", err);
    CHECK(a.nsec == b.nsec, "section count survives roundtrip %d vs %d", a.nsec, b.nsec);
    int same = 1;
    for (int i = 0; i < a.nsec && i < b.nsec; i++) {
        if (strcmp(a.sec[i].name, b.sec[i].name) || a.sec[i].nkv != b.sec[i].nkv) { same = 0; break; }
        for (int k = 0; k < a.sec[i].nkv; k++)
            if (strcmp(a.sec[i].kv[k].key, b.sec[i].kv[k].key) || strcmp(a.sec[i].kv[k].val, b.sec[i].kv[k].val))
                same = 0;
    }
    CHECK(same, "every section/key/value survives roundtrip");
    free(text);
    mm_ini_free(&a);
    mm_ini_free(&b);
}

/* The engine's ini reader only splits lines at "\r\n"; a file
   with bare "\n" parses as one giant comment and the module fails to load. */
static void test_output_is_crlf(void) {
    mm_ini a;
    load_stock(&a);
    char *text = mm_write(&a, "line one\nline two");
    int bare_lf = 0, crlf = 0;
    for (char *c = text; *c; c++) {
        if (*c == '\n') {
            if (c > text && c[-1] == '\r') crlf++;
            else bare_lf++;
        }
    }
    CHECK(bare_lf == 0, "no bare LF in output, found %d", bare_lf);
    CHECK(crlf > 100, "output uses CRLF, found %d", crlf);
    free(text);
    mm_ini_free(&a);
}

static void test_null_mod_changes_nothing(void) {
    mm_ini stock, merged;
    char err[256] = "";
    load_stock(&stock);
    int rc = merge_text("[mod]\nid = testmod\n", &merged, err, sizeof(err));
    CHECK(rc == 0, "null mod merges: %s", err);
    char *a = mm_write(&stock, NULL), *b = mm_write(&merged, NULL);
    CHECK(strcmp(a, b) == 0, "null mod output identical to stock");
    free(a); free(b);
    mm_ini_free(&stock); mm_ini_free(&merged);
}

/* In-game measurement 2026-10-03 (overrideprobe): for the same file path the
   LATER archive in a section wins, so mod archives must go after stock ones. */
static void test_attrib_archive_goes_last(void) {
    mm_ini m;
    char err[256] = "";
    int rc = merge_text("[mod]\nid = testmod\n[attrib:common]\narchive = Archives/MyAttrib\n", &m, err, sizeof(err));
    CHECK(rc == 0, "attrib mod merges: %s", err);
    mm_section *s = mm_find_section(&m, "attrib:common");
    CHECK(strcmp(mm_get(s, "archive.01"), "CoH2\\Archives\\AttribArchive") == 0, "stock archive stays .01, got %s", mm_get(s, "archive.01"));
    CHECK(strcmp(mm_get(s, "archive.02"), PREFIX "Archives\\MyAttrib") == 0, "mod archive is .02 (wins)");
    CHECK(mm_get(s, "archive.03") == NULL, "no third archive");
    CHECK(strcmp(mm_get(s, "required"), "2") == 0, "required kept");
    mm_ini_free(&m);
}

static void test_data_renumbering(void) {
    mm_ini m;
    char err[256] = "";
    int rc = merge_text("[mod]\nid = testmod\n[data:common:01]\narchive = A\narchive = B\n", &m, err, sizeof(err));
    CHECK(rc == 0, "data mod merges: %s", err);
    mm_section *s = mm_find_section(&m, "data:common:01");
    CHECK(strcmp(mm_get(s, "archive.01"), "CoH2\\Archives\\Data") == 0, "stock .01 unchanged");
    CHECK(strcmp(mm_get(s, "archive.12"), "CoH2\\Archives\\ArtBritish") == 0, "stock .12 unchanged");
    CHECK(strcmp(mm_get(s, "archive.13"), PREFIX "A") == 0, "A after stock, got %s",
          mm_get(s, "archive.13") ? mm_get(s, "archive.13") : "(null)");
    CHECK(strcmp(mm_get(s, "archive.14"), PREFIX "B") == 0, "B last (wins over A)");
    CHECK(strcmp(mm_get(s, "folder"), "CoH2\\Data") == 0, "folder kept");
    mm_ini_free(&m);
}

static void test_folder_rules(void) {
    mm_ini m;
    char err[256] = "";
    int rc = merge_text("[mod]\nid = testmod\n[attrib:common]\nfolder = DataAttrib\n", &m, err, sizeof(err));
    CHECK(rc == 0, "folder allowed in attrib:common: %s", err);
    CHECK(strcmp(mm_get(mm_find_section(&m, "attrib:common"), "folder"), PREFIX "DataAttrib") == 0, "folder prefixed");
    mm_ini_free(&m);

    err[0] = '\0';
    rc = merge_text("[mod]\nid = testmod\n[data:common:01]\nfolder = Data\n", &m, err, sizeof(err));
    CHECK(rc != 0, "second folder in data:common:01 rejected");
    CHECK(strstr(err, "already has folder") != NULL, "error explains folder clash: %s", err);
    mm_ini_free(&m);
}

static void test_bad_paths(void) {
    const char *bad[] = { "..\\x", "a\\..\\..\\x", "C:\\x", "\\x", "/x", "" };
    for (size_t i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) {
        mm_ini m;
        char err[256] = "", text[256];
        snprintf(text, sizeof(text), "[mod]\nid = testmod\n[attrib:common]\narchive = %s\n", bad[i]);
        int rc = merge_text(text, &m, err, sizeof(err));
        CHECK(rc != 0, "bad path '%s' rejected", bad[i]);
        mm_ini_free(&m);
    }
}

static void test_new_section_appended(void) {
    mm_ini m;
    char err[256] = "";
    int rc = merge_text("[mod]\nid = testmod\n[data:mymod:01]\nrequired = 1\narchive = X\n", &m, err, sizeof(err));
    CHECK(rc == 0, "new section merges: %s", err);
    mm_section *s = mm_find_section(&m, "data:mymod:01");
    CHECK(s != NULL, "new section exists");
    CHECK(s == &m.sec[m.nsec - 1], "new section is last");
    CHECK(s && strcmp(mm_get(s, "archive.01"), PREFIX "X") == 0, "archive in new section");
    CHECK(s && strcmp(mm_get(s, "required"), "1") == 0, "required in new section");
    mm_ini_free(&m);
}

static void test_global_rejected(void) {
    mm_ini m;
    char err[256] = "";
    int rc = merge_text("[mod]\nid = testmod\n[global]\nScenarioPackFolder = x\n", &m, err, sizeof(err));
    CHECK(rc != 0, "[global] change rejected");
    mm_ini_free(&m);
}

static void test_missing_file_rejected(void) {
    mm_ini stock, mod;
    char err[256] = "";
    load_stock(&stock);
    parse_mod("[mod]\nid = testmod\n[attrib:common]\narchive = Nope\n", &mod);
    int rc = mm_merge(&stock, &mod, PREFIX, always_missing, NULL, err, sizeof(err));
    CHECK(rc != 0, "missing archive rejected");
    CHECK(strstr(err, "Nope.sga") != NULL, "error names the file: %s", err);
    mm_ini_free(&stock); mm_ini_free(&mod);
}

static void test_modinfo(void) {
    mm_ini mod;
    mm_modinfo info;
    char err[256] = "";
    parse_mod("[mod]\nid = my_mod-2\nname = My Mod\nversion = 1.0\nauthor = me\n", &mod);
    CHECK(mm_modinfo_read(&mod, &info, err, sizeof(err)) == 0, "modinfo ok: %s", err);
    CHECK(strcmp(info.id, "my_mod-2") == 0 && strcmp(info.name, "My Mod") == 0, "modinfo fields");
    mm_ini_free(&mod);

    parse_mod("[mod]\nname = x\n", &mod);
    CHECK(mm_modinfo_read(&mod, &info, err, sizeof(err)) != 0, "missing id rejected");
    mm_ini_free(&mod);

    parse_mod("[mod]\nid = bad id\n", &mod);
    CHECK(mm_modinfo_read(&mod, &info, err, sizeof(err)) != 0, "id with space rejected");
    mm_ini_free(&mod);

    parse_mod("[attrib:common]\narchive = x\n", &mod);
    CHECK(mm_modinfo_read(&mod, &info, err, sizeof(err)) != 0, "no [mod] section rejected");
    mm_ini_free(&mod);
}

static void test_parse_errors(void) {
    mm_ini ini;
    char err[256] = "";
    mm_ini_init(&ini);
    CHECK(mm_parse("[broken\n", &ini, err, sizeof(err)) != 0, "unclosed header rejected");
    mm_ini_free(&ini);
    mm_ini_init(&ini);
    CHECK(mm_parse("key = value\n", &ini, err, sizeof(err)) != 0, "key before section rejected");
    mm_ini_free(&ini);
    mm_ini_init(&ini);
    CHECK(mm_parse("[a]\r\nk = v ;; note\r\n", &ini, err, sizeof(err)) == 0, "CRLF + trailing comment ok: %s", err);
    CHECK(strcmp(mm_get(&ini.sec[0], "k"), "v") == 0, "trailing comment stripped");
    mm_ini_free(&ini);
}

static int only_english_installed(const char *path, const char *kind, void *ctx) {
    (void)kind; (void)ctx;
    return strcmp(path, "CoH2\\Locale\\English") == 0 || strncmp(path, PREFIX, strlen(PREFIX)) == 0;
}

static void test_locale(void) {
    char err[256] = "";
    mm_ini stock, mod;
    mm_locale_job jobs[16];
    int n = -1;

    /* Mod English text: stock folder replaced by the generated one, mod key removed. */
    load_stock(&stock);
    parse_mod("[mod]\nid = testmod\n[locale:English]\nfolder = Locale\\English\n", &mod);
    int rc = mm_take_locale(&stock, &mod, PREFIX, "ModLoader\\_generated\\Locale\\",
                            only_english_installed, NULL, jobs, 16, &n, err, sizeof(err));
    CHECK(rc == 0, "take_locale rc %d (%s)", rc, err);
    CHECK(n == 1, "one job expected (only English installed), got %d", n);
    CHECK(n >= 1 && strcmp(jobs[0].section, "locale:English") == 0, "job section %s", jobs[0].section);
    CHECK(n >= 1 && strcmp(jobs[0].stock_folder, "CoH2\\Locale\\English") == 0, "stock %s", jobs[0].stock_folder);
    CHECK(n >= 1 && strcmp(jobs[0].mod_folder, PREFIX "Locale\\English") == 0, "mod %s", jobs[0].mod_folder);
    CHECK(n >= 1 && strcmp(jobs[0].gen_folder, "ModLoader\\_generated\\Locale\\English") == 0, "gen %s", jobs[0].gen_folder);
    const char *f = mm_get(mm_find_section(&stock, "locale:English"), "folder");
    CHECK(f && strcmp(f, "ModLoader\\_generated\\Locale\\English") == 0, "stock folder now %s", f ? f : "(none)");
    CHECK(mm_get(mm_find_section(&mod, "locale:English"), "folder") == NULL, "mod folder key not removed");
    rc = mm_merge(&stock, &mod, PREFIX, NULL, NULL, err, sizeof(err));
    CHECK(rc == 0, "merge after take_locale rc %d (%s)", rc, err);
    f = mm_get(mm_find_section(&stock, "locale:French"), "folder");
    CHECK(f && strcmp(f, "CoH2\\Locale\\French") == 0, "French untouched, got %s", f ? f : "(none)");
    mm_ini_free(&stock);
    mm_ini_free(&mod);

    /* Every installed language gets the mod's English text; preview never does. */
    load_stock(&stock);
    parse_mod("[mod]\nid = testmod\n[locale:English]\nfolder = Locale\\English\n", &mod);
    rc = mm_take_locale(&stock, &mod, PREFIX, "G\\", NULL, NULL, jobs, 16, &n, err, sizeof(err));
    CHECK(rc == 0 && n == 8, "8 language jobs expected, rc %d n %d", rc, n);
    int preview = 0;
    for (int k = 0; k < n; k++) {
        if (strcmp(jobs[k].section, "locale:preview") == 0) preview = 1;
        CHECK(strcmp(jobs[k].mod_folder, PREFIX "Locale\\English") == 0, "%s mod %s", jobs[k].section, jobs[k].mod_folder);
    }
    CHECK(!preview, "locale:preview must not be merged");
    mm_ini_free(&stock);
    mm_ini_free(&mod);

    /* No locale section: nothing happens. */
    load_stock(&stock);
    parse_mod("[mod]\nid = testmod\n", &mod);
    rc = mm_take_locale(&stock, &mod, PREFIX, "G\\", NULL, NULL, jobs, 16, &n, err, sizeof(err));
    CHECK(rc == 0 && n == 0, "no jobs expected, rc %d n %d", rc, n);
    mm_ini_free(&stock);
    mm_ini_free(&mod);

    /* Bad path and missing folder rejected. */
    load_stock(&stock);
    parse_mod("[mod]\nid = testmod\n[locale:English]\nfolder = ..\\other\n", &mod);
    rc = mm_take_locale(&stock, &mod, PREFIX, "G\\", NULL, NULL, jobs, 16, &n, err, sizeof(err));
    CHECK(rc != 0, "'..' locale path accepted");
    mm_ini_free(&stock);
    mm_ini_free(&mod);
    load_stock(&stock);
    parse_mod("[mod]\nid = testmod\n[locale:English]\nfolder = Locale\\English\n", &mod);
    rc = mm_take_locale(&stock, &mod, PREFIX, "G\\", always_missing, NULL, jobs, 16, &n, err, sizeof(err));
    CHECK(rc != 0 && strstr(err, "not found"), "missing locale folder accepted (%s)", err);
    mm_ini_free(&stock);
    mm_ini_free(&mod);
}

int main(int argc, char **argv) {
    const char *stock_path = argc > 1 ? argv[1] : "tests/fixtures/stock_RelicCoH2.module";
    g_stock_text = read_file(stock_path);
    if (!g_stock_text) { printf("cannot read %s\n", stock_path); return 2; }

    test_stock_roundtrip();
    test_output_is_crlf();
    test_null_mod_changes_nothing();
    test_attrib_archive_goes_last();
    test_data_renumbering();
    test_folder_rules();
    test_bad_paths();
    test_new_section_appended();
    test_global_rejected();
    test_missing_file_rejected();
    test_modinfo();
    test_parse_errors();
    test_locale();

    printf("%d passed, %d failed\n", g_pass, g_fail);
    free(g_stock_text);
    return g_fail ? 1 : 0;
}
