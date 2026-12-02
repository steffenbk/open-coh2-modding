/*
 * CoH2 Mod Loader - version.dll proxy
 * ===================================
 * Launch:  RelicCoH2.exe -usemod <id>
 *
 * With -usemod, loads ModLoader\mods\<id>\mod.ini, merges it into the stock
 * RelicCoH2.module (module_merge.c) and makes the game read the merged copy
 * from ModLoader\_generated\. Without -usemod nothing is hooked or patched.
 *
 * Hooks / patches (RelicCoH2.exe build with PE timestamp 0x62A8E808, the last
 * build ever shipped; any other exe is refused):
 *    ini file loader   - swap RelicCoH2.module for the merged copy
 *    archive open      - mark OUR unsigned archives as Workshop
 *                                    signed (key 8); every other archive keeps
 *                                    its real signer so Workshop packs in
 *                                    Documents still load as "unsigned"
 *   mounted-archive list (data only, no code change)
 *                - the game re-verifies one mounted archive's RSA signature
 *                  every few seconds
 *                  and exits on "Archive is corrupt!". We leave that
 *                  code untouched (an earlier jz->jmp patch was
 *                  followed by silent quits; not fully proven). Instead a thread removes OUR archives
 *                  from the list it walks (+40, then +288/296),
 *                  528-byte entries = archive pointer + wchar path[260].
 *
 *   ws2_32!getaddrinfo                - modded games log in to the private
 *                                    server (comrade) and can't reach Relic's
 *                                    live servers (net_redirect.c)
 *
 * "-usemod" instead of "-mod": the engine reads -mod itself and an earlier
 * attempt with it crashed.
 *
 * WorldBuilder_CoH_2.exe -usemod <id> (preview, PE timestamp 0x62A8EAD5): same
 * merge and archive handling, at WB's addresses (see WB_RVA_*); no network,
 * fingerprint or UI icon hooks. Log ModLoader\modloader_wb.log.
 */
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <wincrypt.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "MinHook.h"
#include "module_merge.h"
#include "net_redirect.h"
#include "mod_fingerprint.h"

#define LOADER_VERSION "0.1.0"

#define EXPECT_TIMESTAMP   0x62A8E808u
#define EXPECT_SIZEOFIMAGE 0x3537000u

#define RVA_INI_LOAD       0xD00680
#define RVA_ARCHIVE_OPEN   0x9407E0
#define RVA_INTEGRITY_JZ   0x4BDC14

#define SIGNER_UNSIGNED    (-1)
#define SIGNER_BAD         (-2)
#define SIGNER_WORKSHOP    8

static const BYTE INTEGRITY_ORIG[6]  = { 0x0F, 0x84, 0xF6, 0x00, 0x00, 0x00 }; /* jz  +0xF6 */
#define RVA_MOD_GLOBAL     0x2DC79E8

/* WorldBuilder_CoH_2.exe: same engine build. Functions found by matching the
   first 64 bytes of the game function (rel32/RIP disp wildcarded), 1 hit each. */
#define WB_TIMESTAMP          0x62A8EAD5u
#define WB_SIZEOFIMAGE        0x23B4000u
#define WB_RVA_ARCHIVE_OPEN   0x547940
#define WB_RVA_MOD_INIT       0xA453B0
#define WB_RVA_MOD_GLOBAL     0x1F2FC10
#define WB_RVA_INI_LOAD       0x7F1BB0

static int       g_is_wb;
static uintptr_t g_rva_mod_global = RVA_MOD_GLOBAL;
#define MOUNTS_BEGIN_OFS   288
#define MOUNTS_END_OFS     296
#define MOUNT_ENTRY_SIZE   528

/* ------------------------------------------------------------------ */
/* State                                                               */
/* ------------------------------------------------------------------ */

static char    g_game_dir[MAX_PATH];        /* ends with '\' */
static char    g_mod_id[64];
static int     g_mod_active;
static char    g_mod_prefix[MAX_PATH];      /* "ModLoader\mods\<id>\" */
static wchar_t g_generated_w[MAX_PATH];     /* absolute path of merged module */
static int     g_generated;                 /* 1 once merged module written */
static CRITICAL_SECTION g_lock;
static FILE   *g_log;
static CRITICAL_SECTION g_log_lock;
static BYTE   *g_exe;
static char    g_server[256] = "127.0.0.1"; /* private server, ModLoader\modloader.ini */
/* [debug] switches in modloader.ini, for bisecting problems. */
static int     g_no_archive_hook, g_no_net_hook;

/* ------------------------------------------------------------------ */
/* Logging and fatal errors                                            */
/* ------------------------------------------------------------------ */

static void log_msg(const char *fmt, ...) {
    if (!g_log) return;
    EnterCriticalSection(&g_log_lock);   /* network hooks log from other threads */
    SYSTEMTIME t;
    GetLocalTime(&t);
    fprintf(g_log, "%02d:%02d:%02d.%03d ", t.wHour, t.wMinute, t.wSecond, t.wMilliseconds);
    va_list ap;
    va_start(ap, fmt);
    vfprintf(g_log, fmt, ap);
    va_end(ap);
    fputc('\n', g_log);
    fflush(g_log);
    LeaveCriticalSection(&g_log_lock);
}

/* Only call from a game thread, never from DllMain (MessageBox + loader lock). */
static void fatal(const char *fmt, ...) {
    char msg[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(msg, sizeof(msg), fmt, ap);
    va_end(ap);
    log_msg("[FATAL] %s", msg);
    char box[1200];
    snprintf(box, sizeof(box), "%s\n\nThe game will now close. Details: ModLoader\\modloader.log", msg);
    MessageBoxA(NULL, box, "CoH2 Mod Loader", MB_OK | MB_ICONERROR | MB_TOPMOST);
    ExitProcess(1);
}

static DWORD WINAPI fatal_thread(LPVOID msg) {
    fatal("%s", (const char *)msg);
    return 0;
}

/* ------------------------------------------------------------------ */
/* version.dll proxy - forward all exports to the real system DLL      */
/* ------------------------------------------------------------------ */

static HMODULE g_real;
typedef void *proc_ptr;
static proc_ptr p_GetFileVersionInfoA, p_GetFileVersionInfoW, p_GetFileVersionInfoSizeA,
                p_GetFileVersionInfoSizeW, p_VerQueryValueA, p_VerQueryValueW,
                p_GetFileVersionInfoExA, p_GetFileVersionInfoExW, p_GetFileVersionInfoSizeExA,
                p_GetFileVersionInfoSizeExW, p_VerFindFileA, p_VerFindFileW,
                p_VerInstallFileA, p_VerInstallFileW, p_VerLanguageNameA, p_VerLanguageNameW;

static BOOL load_real_version(void) {
    char path[MAX_PATH];
    GetSystemDirectoryA(path, MAX_PATH);
    strcat_s(path, MAX_PATH, "\\version.dll");
    g_real = LoadLibraryA(path);
    if (!g_real) return FALSE;
#define R(n) p_##n = (void *)GetProcAddress(g_real, #n)
    R(GetFileVersionInfoA); R(GetFileVersionInfoW); R(GetFileVersionInfoSizeA);
    R(GetFileVersionInfoSizeW); R(VerQueryValueA); R(VerQueryValueW);
    R(GetFileVersionInfoExA); R(GetFileVersionInfoExW); R(GetFileVersionInfoSizeExA);
    R(GetFileVersionInfoSizeExW); R(VerFindFileA); R(VerFindFileW);
    R(VerInstallFileA); R(VerInstallFileW); R(VerLanguageNameA); R(VerLanguageNameW);
#undef R
    return TRUE;
}

typedef DWORD (WINAPI *t_sizeA)(LPCSTR, LPDWORD);
typedef DWORD (WINAPI *t_sizeW)(LPCWSTR, LPDWORD);
typedef BOOL  (WINAPI *t_infoA)(LPCSTR, DWORD, DWORD, LPVOID);
typedef BOOL  (WINAPI *t_infoW)(LPCWSTR, DWORD, DWORD, LPVOID);
typedef BOOL  (WINAPI *t_queryA)(LPCVOID, LPCSTR, LPVOID *, PUINT);
typedef BOOL  (WINAPI *t_queryW)(LPCVOID, LPCWSTR, LPVOID *, PUINT);
typedef DWORD (WINAPI *t_sizeExA)(DWORD, LPCSTR, LPDWORD);
typedef DWORD (WINAPI *t_sizeExW)(DWORD, LPCWSTR, LPDWORD);
typedef BOOL  (WINAPI *t_infoExA)(DWORD, LPCSTR, DWORD, DWORD, LPVOID);
typedef BOOL  (WINAPI *t_infoExW)(DWORD, LPCWSTR, DWORD, DWORD, LPVOID);
typedef DWORD (WINAPI *t_findA)(DWORD, LPCSTR, LPCSTR, LPCSTR, LPSTR, PUINT, LPSTR, PUINT);
typedef DWORD (WINAPI *t_findW)(DWORD, LPCWSTR, LPCWSTR, LPCWSTR, LPWSTR, PUINT, LPWSTR, PUINT);
typedef DWORD (WINAPI *t_instA)(DWORD, LPCSTR, LPCSTR, LPCSTR, LPCSTR, LPCSTR, LPSTR, PUINT);
typedef DWORD (WINAPI *t_instW)(DWORD, LPCWSTR, LPCWSTR, LPCWSTR, LPCWSTR, LPCWSTR, LPWSTR, PUINT);
typedef DWORD (WINAPI *t_langA)(DWORD, LPSTR, DWORD);
typedef DWORD (WINAPI *t_langW)(DWORD, LPWSTR, DWORD);

DWORD WINAPI Hook_GetFileVersionInfoSizeA(LPCSTR f, LPDWORD h) { return ((t_sizeA)p_GetFileVersionInfoSizeA)(f, h); }
DWORD WINAPI Hook_GetFileVersionInfoSizeW(LPCWSTR f, LPDWORD h) { return ((t_sizeW)p_GetFileVersionInfoSizeW)(f, h); }
BOOL  WINAPI Hook_GetFileVersionInfoA(LPCSTR f, DWORD h, DWORD n, LPVOID d) { return ((t_infoA)p_GetFileVersionInfoA)(f, h, n, d); }
BOOL  WINAPI Hook_GetFileVersionInfoW(LPCWSTR f, DWORD h, DWORD n, LPVOID d) { return ((t_infoW)p_GetFileVersionInfoW)(f, h, n, d); }
BOOL  WINAPI Hook_VerQueryValueA(LPCVOID b, LPCSTR s, LPVOID *p, PUINT l) { return ((t_queryA)p_VerQueryValueA)(b, s, p, l); }
BOOL  WINAPI Hook_VerQueryValueW(LPCVOID b, LPCWSTR s, LPVOID *p, PUINT l) { return ((t_queryW)p_VerQueryValueW)(b, s, p, l); }
DWORD WINAPI Hook_GetFileVersionInfoSizeExA(DWORD fl, LPCSTR f, LPDWORD h) { return ((t_sizeExA)p_GetFileVersionInfoSizeExA)(fl, f, h); }
DWORD WINAPI Hook_GetFileVersionInfoSizeExW(DWORD fl, LPCWSTR f, LPDWORD h) { return ((t_sizeExW)p_GetFileVersionInfoSizeExW)(fl, f, h); }
BOOL  WINAPI Hook_GetFileVersionInfoExA(DWORD fl, LPCSTR f, DWORD h, DWORD n, LPVOID d) { return ((t_infoExA)p_GetFileVersionInfoExA)(fl, f, h, n, d); }
BOOL  WINAPI Hook_GetFileVersionInfoExW(DWORD fl, LPCWSTR f, DWORD h, DWORD n, LPVOID d) { return ((t_infoExW)p_GetFileVersionInfoExW)(fl, f, h, n, d); }
DWORD WINAPI Hook_VerFindFileA(DWORD fl, LPCSTR f, LPCSTR w, LPCSTR a, LPSTR c, PUINT cl, LPSTR d, PUINT dl) { return ((t_findA)p_VerFindFileA)(fl, f, w, a, c, cl, d, dl); }
DWORD WINAPI Hook_VerFindFileW(DWORD fl, LPCWSTR f, LPCWSTR w, LPCWSTR a, LPWSTR c, PUINT cl, LPWSTR d, PUINT dl) { return ((t_findW)p_VerFindFileW)(fl, f, w, a, c, cl, d, dl); }
DWORD WINAPI Hook_VerInstallFileA(DWORD fl, LPCSTR s, LPCSTR d, LPCSTR sd, LPCSTR dd, LPCSTR cd, LPSTR t, PUINT tl) { return ((t_instA)p_VerInstallFileA)(fl, s, d, sd, dd, cd, t, tl); }
DWORD WINAPI Hook_VerInstallFileW(DWORD fl, LPCWSTR s, LPCWSTR d, LPCWSTR sd, LPCWSTR dd, LPCWSTR cd, LPWSTR t, PUINT tl) { return ((t_instW)p_VerInstallFileW)(fl, s, d, sd, dd, cd, t, tl); }
DWORD WINAPI Hook_VerLanguageNameA(DWORD l, LPSTR b, DWORD n) { return ((t_langA)p_VerLanguageNameA)(l, b, n); }
DWORD WINAPI Hook_VerLanguageNameW(DWORD l, LPWSTR b, DWORD n) { return ((t_langW)p_VerLanguageNameW)(l, b, n); }

/* ------------------------------------------------------------------ */
/* Command line                                                        */
/* ------------------------------------------------------------------ */

/* Finds "-usemod <id>" (or /usemod, optional quotes). Returns 1 if found. */
static int parse_usemod(const char *cmd, char *id, size_t idsz) {
    const char *p = cmd;
    while ((p = strstr(p, "usemod")) != NULL) {
        int at_flag = p > cmd && (p[-1] == '-' || p[-1] == '/') &&
                      (p - 1 == cmd || p[-2] == ' ' || p[-2] == '\t' || p[-2] == '"');
        const char *q = p + 6;
        if (at_flag && (*q == ' ' || *q == '\t')) {
            while (*q == ' ' || *q == '\t') q++;
            int quoted = (*q == '"');
            if (quoted) q++;
            size_t i = 0;
            while (*q && i + 1 < idsz && (quoted ? *q != '"' : (*q != ' ' && *q != '\t')))
                id[i++] = *q++;
            id[i] = '\0';
            return i > 0;
        }
        p += 6;
    }
    return 0;
}

/* ------------------------------------------------------------------ */
/* Merged module generation                                            */
/* ------------------------------------------------------------------ */

static char *read_text(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    char *buf = (char *)malloc((size_t)n + 1);
    if (buf) {
        size_t got = fread(buf, 1, (size_t)n, f);
        buf[got] = '\0';
    }
    fclose(f);
    return buf;
}

static int path_exists(const char *rel, const char *kind, void *ctx) {
    char full[MAX_PATH * 2];
    snprintf(full, sizeof(full), "%s%s%s", g_game_dir, rel, strcmp(kind, "archive") == 0 ? ".sga" : "");
    DWORD a = GetFileAttributesA(full);
    if (a == INVALID_FILE_ATTRIBUTES) return 0;
    int is_dir = (a & FILE_ATTRIBUTE_DIRECTORY) != 0;
    return strcmp(kind, "folder") == 0 ? is_dir : !is_dir;
}

/* ------------------------------------------------------------------ */
/* Language text (.ucs)                                                */
/* ------------------------------------------------------------------ */

#define GEN_LOCALE_ROOT "ModLoader\\_generated\\Locale\\"
#define MAX_LOCALE_JOBS 16
#define MAX_UCS_FILES   32

typedef struct {
    char name[MAX_PATH];
    long long lo, hi;    /* smallest and largest string id in the file */
    int  from_mod;
} ucs_file;

/* UTF-16LE, one "id<TAB>text" per line. Returns the number of ids, -1 if unreadable. */
static int ucs_range(const char *path, long long *lo, long long *hi) {
    FILE *f = fopen(path, "rb");
    if (!f) return -1;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    unsigned short *w = (unsigned short *)malloc((size_t)n + 2);
    if (!w) { fclose(f); return -1; }
    size_t got = fread(w, 1, (size_t)n, f);
    fclose(f);
    size_t len = got / 2, i = (len && w[0] == 0xFEFF) ? 1 : 0;
    int count = 0;
    *lo = 0; *hi = -1;
    while (i < len) {
        long long id = 0;
        int digits = 0;
        while (i < len && w[i] >= '0' && w[i] <= '9') { id = id * 10 + (w[i] - '0'); i++; digits++; }
        if (digits && i < len && w[i] == '\t') {
            if (!count || id < *lo) *lo = id;
            if (!count || id > *hi) *hi = id;
            count++;
        }
        while (i < len && w[i] != '\n') i++;
        i++;
    }
    free(w);
    return count;
}

static void make_dirs(const char *full) {
    char tmp[MAX_PATH * 2];
    snprintf(tmp, sizeof(tmp), "%s", full);
    for (char *c = tmp + 3; *c; c++) {
        if (*c == '\\') { *c = '\0'; CreateDirectoryA(tmp, NULL); *c = '\\'; }
    }
    CreateDirectoryA(tmp, NULL);
}

/* Adds every *.ucs in rel_folder to gen (hard link for stock, so no 10 MB copy). */
static int collect_ucs(const char *rel_folder, const char *gen, int from_mod, ucs_file *files, int nfiles) {
    char pattern[MAX_PATH * 2], src[MAX_PATH * 2], dst[MAX_PATH * 2];
    snprintf(pattern, sizeof(pattern), "%s%s\\*.ucs", g_game_dir, rel_folder);
    WIN32_FIND_DATAA fd;
    HANDLE h = FindFirstFileA(pattern, &fd);
    if (h == INVALID_HANDLE_VALUE) return nfiles;
    do {
        if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) continue;
        for (int k = 0; k < nfiles; k++)
            if (_stricmp(files[k].name, fd.cFileName) == 0)
                fatal("Mod '%s': language file %s has the same name as a game file.\n"
                      "Rename it (e.g. %s.<lang>.ucs).", g_mod_id, fd.cFileName, g_mod_id);
        if (nfiles >= MAX_UCS_FILES) fatal("Mod '%s': too many .ucs files in %s", g_mod_id, rel_folder);
        ucs_file *u = &files[nfiles];
        snprintf(u->name, sizeof(u->name), "%s", fd.cFileName);
        u->from_mod = from_mod;
        snprintf(src, sizeof(src), "%s%s\\%s", g_game_dir, rel_folder, fd.cFileName);
        snprintf(dst, sizeof(dst), "%s\\%s", gen, fd.cFileName);
        if (ucs_range(src, &u->lo, &u->hi) < 0) fatal("Cannot read %s", src);
        if (!(from_mod ? 0 : CreateHardLinkA(dst, src, NULL)) && !CopyFileA(src, dst, FALSE))
            fatal("Cannot copy %s\nto %s", src, dst);
        nfiles++;
    } while (FindNextFileA(h, &fd));
    FindClose(h);
    return nfiles;
}

static void build_locale_folder(const mm_locale_job *j) {
    char gen[MAX_PATH * 2], pattern[MAX_PATH * 2], old[MAX_PATH * 2];
    snprintf(gen, sizeof(gen), "%s%s", g_game_dir, j->gen_folder);
    make_dirs(gen);
    /* Clear the last launch's files (deleting a hard link leaves the game file alone). */
    snprintf(pattern, sizeof(pattern), "%s\\*.ucs", gen);
    WIN32_FIND_DATAA fd;
    HANDLE h = FindFirstFileA(pattern, &fd);
    if (h != INVALID_HANDLE_VALUE) {
        do {
            snprintf(old, sizeof(old), "%s\\%s", gen, fd.cFileName);
            DeleteFileA(old);
        } while (FindNextFileA(h, &fd));
        FindClose(h);
    }

    ucs_file files[MAX_UCS_FILES];
    int n = collect_ucs(j->stock_folder, gen, 0, files, 0);
    int n_stock = n;
    n = collect_ucs(j->mod_folder, gen, 1, files, n);
    /* The engine skips a .ucs whose id range overlaps an already loaded one
       ("file range [%d-%d] collision"), leaving $ids on screen. */
    for (int a = n_stock; a < n; a++) {
        for (int b = 0; b < a; b++) {
            if (files[a].lo <= files[b].hi && files[b].lo <= files[a].hi)
                fatal("Mod '%s': %s uses string ids %lld-%lld, which overlap %s (%lld-%lld).\n"
                      "Mod text must use ids above every game id (use 20000000 and up).",
                      g_mod_id, files[a].name, files[a].lo, files[a].hi,
                      files[b].name, files[b].lo, files[b].hi);
        }
        log_msg("[MOD] [%s] text %s ids %lld-%lld", j->section, files[a].name, files[a].lo, files[a].hi);
    }
    log_msg("[MOD] [%s] folder %s: %d game + %d mod .ucs files", j->section, j->gen_folder, n_stock, n - n_stock);
}

/* ------------------------------------------------------------------ */
/* Mod icons (UI)                                                      */
/* ------------------------------------------------------------------ */

/* The UI (COH2UI.gfx, com.relic.controls.URLLoader) resolves an icon name
   "ModIcons_<domain>_<rest>" as a class inside the SWFs registered for <domain>
   via URLLoader.addLinkageDomain. The exe registers domains
   (std::string domain, int, std::vector<std::string> urls), keeps them in a
   map and replays them each time the UI movie is created.
   We register one domain per mod: the mod id without '_'. */
#define RVA_ADD_ICON_DOMAIN 0xEDB8E0
#define RVA_ICON_DOMAIN_MAP 0x2DC79D0
#define RVA_SF_OPEN_FILE    0xEDEAA0   /* SFFileOpener::OpenFile(this, const char *url) */
#define MAX_ICON_SWFS       8

typedef struct {                 /* MSVC x64 std::string */
    union { char buf[16]; char *ptr; } u;
    size_t size, cap;
} msvc_string;
typedef struct { msvc_string *begin, *end, *cap; } msvc_string_vector;

static char g_icon_domain[64];
static char g_icon_urls[MAX_ICON_SWFS][MAX_PATH];
static int  g_n_icon_urls;

static void msvc_string_view(msvc_string *s, char *text) {
    size_t n = strlen(text);
    memset(s, 0, sizeof(*s));
    s->size = n;
    if (n < 16) { memcpy(s->u.buf, text, n + 1); s->cap = 15; }
    else        { s->u.ptr = text; s->cap = n; }   /* the engine copies, never frees ours */
}

/* Called while building the module: validate the mod.ini icons list. */
static void prepare_mod_icons(const char *list) {
    size_t d = 0;
    for (const char *c = g_mod_id; *c && d + 1 < sizeof(g_icon_domain); c++)
        if (*c != '_') g_icon_domain[d++] = *c;
    g_icon_domain[d] = '\0';
    char buf[512];
    snprintf(buf, sizeof(buf), "%s", list);
    for (char *tok = strtok(buf, ","); tok; tok = strtok(NULL, ",")) {
        while (*tok == ' ' || *tok == '\t') tok++;
        size_t n = strlen(tok);
        while (n && (tok[n - 1] == ' ' || tok[n - 1] == '\t')) tok[--n] = '\0';
        if (!n) continue;
        if (tok[0] == '\\' || tok[0] == '/' || strchr(tok, ':') || strstr(tok, ".."))
            fatal("Mod '%s': icons = %s must be a path inside the mod folder.", g_mod_id, tok);
        if (g_n_icon_urls >= MAX_ICON_SWFS) fatal("Mod '%s': more than %d icon files.", g_mod_id, MAX_ICON_SWFS);
        /* The UI opens these through the game file system, which only reads
           mounted aliases: a plain "ModLoader\..." path fails (measured
           2026-10-03), so icon SWFs live in a mod data archive. */
        snprintf(g_icon_urls[g_n_icon_urls], MAX_PATH, "DATA:%s", tok);
        log_msg("[ICONS] %s -> class names ModIcons_%s_*", g_icon_urls[g_n_icon_urls], g_icon_domain);
        g_n_icon_urls++;
    }
}

/* Called on the game thread after the mod system is up (h_mod_init). */
static void register_mod_icons(void) {
    static int done;
    if (done || !g_n_icon_urls) return;
    done = 1;
    if (!*(void **)(g_exe + RVA_ICON_DOMAIN_MAP)) {
        log_msg("[ICONS] icon domain map not created yet - icons NOT registered");
        return;
    }
    msvc_string domain, urls[MAX_ICON_SWFS];
    msvc_string_view(&domain, g_icon_domain);
    for (int i = 0; i < g_n_icon_urls; i++) msvc_string_view(&urls[i], g_icon_urls[i]);
    msvc_string_vector v = { urls, urls + g_n_icon_urls, urls + g_n_icon_urls };
    typedef void (__fastcall *t_add_domain)(msvc_string *, int, msvc_string_vector *);
    ((t_add_domain)(g_exe + RVA_ADD_ICON_DOMAIN))(&domain, 0, &v);
    log_msg("[ICONS] registered domain '%s' with %d file(s)", g_icon_domain, g_n_icon_urls);
}

/* Scaleform hands Loader URLs to the game's file layer here (it tries <name>.gfx
   first, then the URL as given). Logs every mod-icon open, so a wrong icons path
   shows up in modloader.log. */
typedef __int64 (__fastcall *t_sf_open)(__int64 self, const char *url);
static t_sf_open o_sf_open;

static const char *find_i(const char *s, const char *needle) {
    size_t n = strlen(needle);
    for (; *s; s++)
        if (_strnicmp(s, needle, n) == 0) return s;
    return NULL;
}

static __int64 __fastcall h_sf_open(__int64 self, const char *url) {
    __int64 file = o_sf_open(self, url);
    if (url && find_i(url, "modicons"))
        log_msg("[ICONS] UI opens '%s': %s", url, file ? "ok" : "not found");
    return file;
}

/* Builds ModLoader\_generated\RelicCoH2.module. Calls fatal() on any error. */
static void generate_module(void) {
    char path[MAX_PATH * 2], err[512] = "";
    mm_ini stock, mod;
    mm_modinfo info;

    snprintf(path, sizeof(path), "%sRelicCoH2.module", g_game_dir);
    char *stock_text = read_text(path);
    if (!stock_text) fatal("Cannot read the stock module:\n%s", path);

    snprintf(path, sizeof(path), "%sModLoader\\mods\\%s\\mod.ini", g_game_dir, g_mod_id);
    char *mod_text = read_text(path);
    if (!mod_text) fatal("Mod '%s' is not installed.\nExpected file:\n%s", g_mod_id, path);

    if (mm_ini_init(&stock) || mm_ini_init(&mod)) fatal("Out of memory");
    if (mm_parse(stock_text, &stock, err, sizeof(err))) fatal("Stock RelicCoH2.module: %s", err);
    if (mm_parse(mod_text, &mod, err, sizeof(err))) fatal("Mod '%s' mod.ini: %s", g_mod_id, err);
    if (mm_modinfo_read(&mod, &info, err, sizeof(err))) fatal("Mod '%s' mod.ini: %s", g_mod_id, err);
    if (_stricmp(info.id, g_mod_id) != 0)
        fatal("Mod folder '%s' has id = %s in its mod.ini. The folder name and id must match.", g_mod_id, info.id);

    log_msg("[MOD] %s (id %s) version %s by %s", info.name[0] ? info.name : info.id, info.id,
            info.version[0] ? info.version : "?", info.author[0] ? info.author : "?");
    if (!g_is_wb) prepare_mod_icons(info.icons);

    mm_locale_job jobs[MAX_LOCALE_JOBS];
    int n_jobs = 0;
    if (mm_take_locale(&stock, &mod, g_mod_prefix, GEN_LOCALE_ROOT, path_exists, NULL,
                       jobs, MAX_LOCALE_JOBS, &n_jobs, err, sizeof(err)))
        fatal("Mod '%s' cannot be loaded:\n%s", g_mod_id, err);
    if (mm_merge(&stock, &mod, g_mod_prefix, path_exists, NULL, err, sizeof(err)))
        fatal("Mod '%s' cannot be loaded:\n%s", g_mod_id, err);
    for (int k = 0; k < n_jobs; k++)
        build_locale_folder(&jobs[k]);

    char header[512];
    snprintf(header, sizeof(header),
             "GENERATED by CoH2 Mod Loader %s - do not edit, rebuilt at every launch.\n"
             "Source: RelicCoH2.module + ModLoader\\mods\\%s\\mod.ini", LOADER_VERSION, info.id);
    char *out = mm_write(&stock, header);
    if (!out) fatal("Out of memory");

    snprintf(path, sizeof(path), "%sModLoader\\_generated", g_game_dir);
    CreateDirectoryA(path, NULL);
    strcat_s(path, sizeof(path), "\\RelicCoH2.module");
    FILE *f = fopen(path, "wb");
    if (!f) fatal("Cannot write %s", path);
    fwrite(out, 1, strlen(out), f);
    fclose(f);
    /* Relative on purpose: the engine's file layer treats "G:" as a path alias
       and fails on absolute paths. The stock module name is relative too. */
    wcscpy_s(g_generated_w, MAX_PATH, L"ModLoader\\_generated\\RelicCoH2.module");
    log_msg("[MOD] merged module written: %s", path);

    free(out);
    free(stock_text);
    free(mod_text);
    mm_ini_free(&stock);
    mm_ini_free(&mod);
}

/* ------------------------------------------------------------------ */
/* Same-mods check (roadmap part 3): fingerprint of the mod folder,    */
/* reported to the private server, which refuses mismatched joins.     */
/* ------------------------------------------------------------------ */

#define FP_PORT        "31979"
#define FP_MAX_FILES   4096
static char g_fp_hex[17];

static void collect_files(const char *root, const char *rel, char **out, int *n) {
    char pattern[MAX_PATH * 2];
    WIN32_FIND_DATAA fd;
    snprintf(pattern, sizeof(pattern), "%s%s*", root, rel);
    HANDLE h = FindFirstFileA(pattern, &fd);
    if (h == INVALID_HANDLE_VALUE) return;
    do {
        if (!strcmp(fd.cFileName, ".") || !strcmp(fd.cFileName, "..")) continue;
        char sub[MAX_PATH * 2];
        snprintf(sub, sizeof(sub), "%s%s", rel, fd.cFileName);
        if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) {
            strcat_s(sub, sizeof(sub), "\\");
            collect_files(root, sub, out, n);
        } else if (*n < FP_MAX_FILES) {
            out[(*n)++] = _strdup(sub);
        }
    } while (FindNextFileA(h, &fd));
    FindClose(h);
}

static void compute_fingerprint(void) {
    char root[MAX_PATH * 2], full[MAX_PATH * 3];
    snprintf(root, sizeof(root), "%s%s", g_game_dir, g_mod_prefix);
    char **files = calloc(FP_MAX_FILES, sizeof(char *));
    int n = 0;
    if (!files) fatal("Out of memory");
    collect_files(root, "", files, &n);
    if (n >= FP_MAX_FILES) fatal("Mod '%s' has more than %d files.", g_mod_id, FP_MAX_FILES);
    mf_sort_paths(files, n);
    mf_hash h;
    mf_init(&h);
    static unsigned char buf[1 << 16];
    long long total = 0;
    for (int i = 0; i < n; i++) {
        mf_add_path(&h, files[i]);
        snprintf(full, sizeof(full), "%s%s", root, files[i]);
        FILE *f = fopen(full, "rb");
        if (!f) fatal("Cannot read mod file:\n%s", full);
        size_t got;
        while ((got = fread(buf, 1, sizeof(buf), f)) > 0) {
            mf_update(&h, buf, got);
            total += (long long)got;
        }
        fclose(f);
        mf_end_file(&h);
        free(files[i]);
    }
    free(files);
    mf_hex(h.h, g_fp_hex);
    log_msg("[FP] mod fingerprint %s (%d files, %lld bytes)", g_fp_hex, n, total);
}

static int post_fingerprint(void) {
    struct addrinfo hints = {0}, *res = NULL;
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    if (getaddrinfo(g_server, FP_PORT, &hints, &res) != 0 || !res) return 0;
    SOCKET s = socket(res->ai_family, res->ai_socktype, res->ai_protocol);
    int ok = 0;
    if (s != INVALID_SOCKET && connect(s, res->ai_addr, (int)res->ai_addrlen) == 0) {
        char body[160], req[512], resp[128] = "";
        snprintf(body, sizeof(body), "mod=%s&fp=%s", g_mod_id, g_fp_hex);
        snprintf(req, sizeof(req),
                 "POST /modloader/fingerprint HTTP/1.0\r\nHost: %s\r\n"
                 "Content-Type: application/x-www-form-urlencoded\r\nContent-Length: %u\r\n\r\n%s",
                 g_server, (unsigned)strlen(body), body);
        if (send(s, req, (int)strlen(req), 0) > 0 && recv(s, resp, sizeof(resp) - 1, 0) > 0)
            ok = strstr(resp, " 200") != NULL;
    }
    if (s != INVALID_SOCKET) closesocket(s);
    freeaddrinfo(res);
    return ok;
}

static DWORD WINAPI fingerprint_thread(LPVOID unused) {
    WSADATA wsa;
    WSAStartup(MAKEWORD(2, 2), &wsa);
    for (int attempt = 1; attempt <= 60; attempt++) {     /* server may start after the game */
        if (post_fingerprint()) {
            log_msg("[FP] reported to %s:%s (attempt %d)", g_server, FP_PORT, attempt);
            return 0;
        }
        Sleep(2000);
    }
    log_msg("[FP] could not report to %s:%s - the server will refuse this player's joins", g_server, FP_PORT);
    return 0;
}

/* ------------------------------------------------------------------ */
/* Hooks                                                               */
/* ------------------------------------------------------------------ */

typedef __int64 (__fastcall *t_ini_load)(__int64 ini, const wchar_t *path);
static t_ini_load o_ini_load;

static int ends_with_wi(const wchar_t *s, const wchar_t *suffix) {
    size_t n = wcslen(s), m = wcslen(suffix);
    return n >= m && _wcsicmp(s + n - m, suffix) == 0;
}

static __int64 __fastcall h_ini_load(__int64 ini, const wchar_t *path) {
    if (path && ends_with_wi(path, L"RelicCoH2.module") && !wcsstr(path, L"_generated")) {
        EnterCriticalSection(&g_lock);
        if (!g_generated) {
            generate_module();
            if (!g_is_wb) {   /* WorldBuilder: no server, nothing to report */
                compute_fingerprint();
                CreateThread(NULL, 0, fingerprint_thread, NULL, 0, NULL);
            }
            g_generated = 1;
        }
        LeaveCriticalSection(&g_lock);
        log_msg("[MOD] module read redirected: %S -> %S", path, g_generated_w);
        __int64 ok = o_ini_load(ini, g_generated_w);
        if (!(ok & 0xFF)) fatal("The game could not read the merged module:\n%S", g_generated_w);
        return ok;
    }
    return o_ini_load(ini, path);
}

typedef char (__fastcall *t_archive_open)(__int64 archive, __int64 stream);
static t_archive_open o_archive_open;

static int is_our_archive(const char *name) {
    char low[MAX_PATH];
    size_t i = 0;
    for (; name[i] && i + 1 < sizeof(low); i++)
        low[i] = (char)((name[i] >= 'A' && name[i] <= 'Z') ? name[i] + 32 : name[i]);
    low[i] = '\0';
    return strstr(low, "modloader\\mods\\") != NULL;
}

/* [debug] trace_sig = 1: log every call to the archive signature validator
   with its caller, to see what the periodic archive check calls. */
#define RVA_SIG_VALIDATE 0xB069E0
typedef __int64 (__fastcall *t_sig_validate)(__int64, unsigned char *, __int64, int);
static t_sig_validate o_sig_validate;
static int g_trace_sig;

static __int64 __fastcall h_sig_validate(__int64 ctx, unsigned char *sig, __int64 data, int size) {
    __int64 r = o_sig_validate(ctx, sig, data, size);
    int blank = 1;
    for (int i = 0; i < 256 && sig; i++)
        if (sig[i]) { blank = 0; break; }
    log_msg("[SIGTRACE] sig=%p blank=%d size=%d -> %lld (caller exe+0x%llx)", (void *)sig, blank, size, r,
            (unsigned long long)((BYTE *)__builtin_return_address(0) - g_exe));
    return r;
}

/* Archive objects of OUR mod archives, recorded when they open. */
#define MAX_OUR_ARCHIVES 64
static __int64 g_our_archives[MAX_OUR_ARCHIVES];
static LONG    g_n_our_archives;

static void remember_our_archive(__int64 archive) {
    LONG i = InterlockedIncrement(&g_n_our_archives) - 1;
    if (i < MAX_OUR_ARCHIVES) g_our_archives[i] = archive;
}

static int is_our_archive_object(__int64 archive) {
    LONG n = g_n_our_archives < MAX_OUR_ARCHIVES ? g_n_our_archives : MAX_OUR_ARCHIVES;
    for (LONG i = 0; i < n; i++)
        if (g_our_archives[i] == archive) return 1;
    return 0;
}

static int readable(const void *p, size_t n) {
    MEMORY_BASIC_INFORMATION mbi;
    if (!p || !VirtualQuery(p, &mbi, sizeof(mbi))) return 0;
    if (mbi.State != MEM_COMMIT || (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD))) return 0;
    return (const BYTE *)p + n <= (const BYTE *)mbi.BaseAddress + mbi.RegionSize;
}

/* Removes our archives from the mounted-archive list the periodic check walks.
   Swap-with-last erase; the removed entry is simply forgotten (our archive is not
   closed at exit, which is harmless). Runs ONCE, on the game thread, right after
   the mod init function has mounted everything - never concurrently
   with mounting (a polling thread raced the mount and crashed the game, 2026-10-03). */
static void hide_from_periodic_check(void) {
    int hidden = 0;
    do {   /* single pass; break = list not ready */
        __int64 *modp = (__int64 *)(g_exe + g_rva_mod_global);
        __int64 mod = *modp;
        if (!mod || !readable((void *)(mod + 40), 8)) break;
        __int64 mounts = *(__int64 *)(mod + 40);
        if (!mounts || !readable((void *)(mounts + MOUNTS_BEGIN_OFS), 16)) break;
        BYTE **pbegin = (BYTE **)(mounts + MOUNTS_BEGIN_OFS);
        BYTE **pend   = (BYTE **)(mounts + MOUNTS_END_OFS);
        BYTE *b = *pbegin, *e = *pend;
        if (!b || e <= b || (e - b) % MOUNT_ENTRY_SIZE || (e - b) / MOUNT_ENTRY_SIZE > 4096) break;
        if (!readable(b, (size_t)(e - b))) break;
        for (BYTE *p = b; p < e; p += MOUNT_ENTRY_SIZE) {
            if (!is_our_archive_object(*(__int64 *)p)) continue;
            BYTE *last = e - MOUNT_ENTRY_SIZE;
            log_msg("[SIG] hidden from the periodic archive check: %S", (const wchar_t *)(p + 8));
            if (p != last) memcpy(p, last, MOUNT_ENTRY_SIZE);
            *pend = last;
            e = last;
            p -= MOUNT_ENTRY_SIZE;
            hidden++;
        }
    } while (0);
    if (g_n_our_archives > hidden)
        log_msg("[SIG] WARNING: only %d of %ld mod archive(s) hidden; expect 'Archive is corrupt!'",
                hidden, g_n_our_archives);
    else if (hidden)
        log_msg("[SIG] all %d mod archive(s) hidden from the periodic check", hidden);
}

/* [debug] trace_combat = 1: log CombatExtInfo objects (created / destroyed / post-load
   checked) to find why a unit carrying conscript_soldier_mp's combat_ext crashes
   (the post-load check walks kill_actions at +64/+72). */
#define RVA_COMBAT_FACTORY  0x122D160
#define RVA_COMBAT_DTOR     0x122D100
#define RVA_COMBAT_POSTLOAD 0x122C790
static int g_trace_combat;
typedef __int64 *(__fastcall *t_combat_factory)(__int64 *, __int64, __int64);
typedef char *(__fastcall *t_combat_dtor)(char *, char);
typedef char (__fastcall *t_combat_postload)(__int64);
static t_combat_factory o_combat_factory;
static t_combat_dtor o_combat_dtor;
static t_combat_postload o_combat_postload;

#define MAX_FREED 8192
static __int64 g_freed[MAX_FREED];
static LONG g_nfreed;

/* MSVC std::string at p: inline buffer when capacity < 16, else heap pointer. */
static const char *msvc_str(__int64 p) {
    if (!p || !readable((void *)p, 32)) return "?";
    unsigned __int64 cap = *(unsigned __int64 *)(p + 24);
    const char *s = cap >= 16 ? *(const char **)p : (const char *)p;
    return readable(s, 1) ? s : "?";
}

static __int64 *__fastcall h_combat_factory(__int64 *out, __int64 reader, __int64 owner) {
    __int64 *r = o_combat_factory(out, reader, owner);
    __int64 obj = *out;
    __int64 b = *(__int64 *)(obj + 64), e = *(__int64 *)(obj + 72);
    __int64 a0 = (b && e > b && readable((void *)b, 8)) ? *(__int64 *)b : 0;
    log_msg("[COMBAT] create %p owner %p '%s' kill_actions=[%p,%p) first_action %p vt %p", (void *)obj,
            (void *)owner, msvc_str(owner + 40), (void *)b, (void *)e, (void *)a0,
            (a0 && readable((void *)a0, 8)) ? *(void **)a0 : NULL);
    return r;
}

static char *__fastcall h_combat_dtor(char *obj, char flags) {
    log_msg("[COMBAT] destroy %p (flags %d)", obj, flags);
    LONG i = InterlockedIncrement(&g_nfreed) - 1;
    if (i < MAX_FREED) g_freed[i] = (__int64)obj;
    return o_combat_dtor(obj, flags);
}

static char __fastcall h_combat_postload(__int64 obj) {
    int freed = 0;
    LONG n = g_nfreed < MAX_FREED ? g_nfreed : MAX_FREED;
    for (LONG i = 0; i < n; i++)
        if (g_freed[i] == obj) { freed = 1; break; }
    __int64 owner = *(__int64 *)(obj + 8);
    __int64 b = *(__int64 *)(obj + 64), e = *(__int64 *)(obj + 72);
    __int64 a0 = (b && e > b && readable((void *)b, 8)) ? *(__int64 *)b : 0;
    log_msg("[COMBAT] postload %p owner %p '%s' kill_actions=[%p,%p) first_action %p vt %p%s", (void *)obj,
            (void *)owner, msvc_str(owner + 40), (void *)b, (void *)e, (void *)a0,
            (a0 && readable((void *)a0, 8)) ? *(void **)a0 : NULL, freed ? "  <-- ALREADY DESTROYED" : "");
    return o_combat_postload(obj);
}

#define RVA_MOD_INIT 0xEE79E0
typedef char (__fastcall *t_mod_init)(__int64, __int64, __int64, char);
static t_mod_init o_mod_init;

static char __fastcall h_mod_init(__int64 a1, __int64 name, __int64 a3, char a4) {
    char ok = o_mod_init(a1, name, a3, a4);
    if (ok) {
        hide_from_periodic_check();
        if (!g_is_wb) register_mod_icons();
    }
    return ok;
}

static char __fastcall h_archive_open(__int64 archive, __int64 stream) {
    char ok = o_archive_open(archive, stream);
    if (ok) {
        int *signer = (int *)archive;
        const char *raw = (const char *)(stream + 12);   /* inline name */
        char name[MAX_PATH];
        size_t n = 0;
        while (n + 1 < sizeof(name) && raw[n]) { name[n] = raw[n]; n++; }
        name[n] = '\0';
        if ((*signer == SIGNER_UNSIGNED || *signer == SIGNER_BAD) && is_our_archive(name)) {
            log_msg("[SIG] %s: signer %d -> %d (mod archive)", name, *signer, SIGNER_WORKSHOP);
            *signer = SIGNER_WORKSHOP;
            remember_our_archive(archive);
        }
    }
    return ok;
}

/* ------------------------------------------------------------------ */
/* Setup                                                               */
/* ------------------------------------------------------------------ */

static const char *check_exe(void) {
    IMAGE_DOS_HEADER *dos = (IMAGE_DOS_HEADER *)g_exe;
    IMAGE_NT_HEADERS64 *nt = (IMAGE_NT_HEADERS64 *)(g_exe + dos->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != EXPECT_TIMESTAMP || nt->OptionalHeader.SizeOfImage != EXPECT_SIZEOFIMAGE)
        return "This RelicCoH2.exe is not the build the mod loader was made for.";
    if (memcmp(g_exe + RVA_INTEGRITY_JZ, INTEGRITY_ORIG, sizeof(INTEGRITY_ORIG)) != 0)
        return "RelicCoH2.exe has been modified (integrity check bytes differ). Restore the original exe.";
    return NULL;
}

/* ------------------------------------------------------------------ */
/* Network: private server only                                        */
/* ------------------------------------------------------------------ */

typedef INT (WSAAPI *t_getaddrinfo)(PCSTR, PCSTR, const ADDRINFOA *, PADDRINFOA *);
static t_getaddrinfo o_getaddrinfo;

#define MAX_SEEN_HOSTS 64
static char g_seen[MAX_SEEN_HOSTS][128];
static int  g_nseen;

/* Log each distinct host once, so the log shows everything the game contacts. */
static int first_sighting(const char *host) {
    int first = 0;
    EnterCriticalSection(&g_log_lock);
    int i = 0;
    for (; i < g_nseen; i++)
        if (_stricmp(g_seen[i], host) == 0) break;
    if (i == g_nseen && g_nseen < MAX_SEEN_HOSTS) {
        snprintf(g_seen[g_nseen++], sizeof(g_seen[0]), "%s", host);
        first = 1;
    }
    LeaveCriticalSection(&g_log_lock);
    return first;
}

static INT WSAAPI h_getaddrinfo(PCSTR node, PCSTR service, const ADDRINFOA *hints, PADDRINFOA *res) {
    if (node) {
        nr_action a = nr_decide(node);
        int first = first_sighting(node);
        if (a == NR_REDIRECT) {
            if (first) log_msg("[NET] %s -> %s (private server)", node, g_server);
            return o_getaddrinfo(g_server, service, hints, res);
        }
        if (a == NR_BLOCK) {
            if (first) log_msg("[NET] %s blocked (Relic/SEGA live service)", node);
            if (res) *res = NULL;
            WSASetLastError(WSAHOST_NOT_FOUND);
            return WSAHOST_NOT_FOUND;
        }
        if (first) log_msg("[NET] %s allowed", node);
    }
    return o_getaddrinfo(node, service, hints, res);
}

/* ModLoader\modloader.ini:  [network]  server = <ip or host of comrade> */
static void read_loader_config(void) {
    char path[MAX_PATH * 2], err[256] = "";
    snprintf(path, sizeof(path), "%sModLoader\\modloader.ini", g_game_dir);
    FILE *f = fopen(path, "rb");
    if (!f) {
        log_msg("[INIT] no ModLoader\\modloader.ini, private server = %s", g_server);
        return;
    }
    char text[8192];
    size_t n = fread(text, 1, sizeof(text) - 1, f);
    text[n] = '\0';
    fclose(f);

    mm_ini ini;
    if (mm_ini_init(&ini) == 0) {
        if (mm_parse(text, &ini, err, sizeof(err)) == 0) {
            mm_section *s = mm_find_section(&ini, "network");
            const char *v = s ? mm_get(s, "server") : NULL;
            if (v && *v) snprintf(g_server, sizeof(g_server), "%s", v);
            mm_section *d = mm_find_section(&ini, "debug");
            if (d) {
                g_no_archive_hook   = (v = mm_get(d, "no_archive_hook"))   && atoi(v);
                g_no_net_hook       = (v = mm_get(d, "no_net_hook"))       && atoi(v);
                g_trace_sig         = (v = mm_get(d, "trace_sig"))         && atoi(v);
                g_trace_combat      = (v = mm_get(d, "trace_combat"))      && atoi(v);
                log_msg("[INIT] debug: no_archive_hook=%d no_net_hook=%d trace_sig=%d trace_combat=%d",
                        g_no_archive_hook, g_no_net_hook, g_trace_sig, g_trace_combat);
            }
        } else {
            log_msg("[INIT] modloader.ini: %s (using defaults)", err);
        }
        mm_ini_free(&ini);
    }
    log_msg("[INIT] private server = %s", g_server);
}

/* ------------------------------------------------------------------ */
/* Trust the private server's certificate inside this game only        */
/* ------------------------------------------------------------------ */

/* The game's OpenSSL copies the CURRENT_USER "Root" store into its trust list
   (CertOpenStore(SYSTEM, ..., 0x18000, "Root")). While a mod is
   active we hand it a collection of the real Root store plus the PEM files in
   ModLoader\trusted\, so the server certificate is trusted by this process only
   and nothing is ever installed into Windows. */

typedef HCERTSTORE (WINAPI *t_CertOpenStore)(LPCSTR, DWORD, HCRYPTPROV_LEGACY, DWORD, const void *);
static t_CertOpenStore o_CertOpenStore;
static HCERTSTORE g_trusted;        /* memory store, NULL if no trusted certs */
static int        g_ntrusted;

static void load_trusted_certs(void) {
    char pattern[MAX_PATH * 2];
    snprintf(pattern, sizeof(pattern), "%sModLoader\\trusted\\*.pem", g_game_dir);
    WIN32_FIND_DATAA fd;
    HANDLE h = FindFirstFileA(pattern, &fd);
    if (h == INVALID_HANDLE_VALUE) {
        log_msg("[TRUST] no certificates in ModLoader\\trusted\\");
        return;
    }
    g_trusted = CertOpenStore(CERT_STORE_PROV_MEMORY, 0, 0, 0, NULL);
    do {
        char path[MAX_PATH * 2];
        snprintf(path, sizeof(path), "%sModLoader\\trusted\\%s", g_game_dir, fd.cFileName);
        FILE *f = fopen(path, "rb");
        if (!f) continue;
        char pem[16384];
        size_t n = fread(pem, 1, sizeof(pem) - 1, f);
        fclose(f);
        pem[n] = '\0';
        BYTE der[8192];
        DWORD derlen = sizeof(der);
        if (!CryptStringToBinaryA(pem, 0, CRYPT_STRING_BASE64HEADER, der, &derlen, NULL, NULL)) {
            log_msg("[TRUST] %s: not a PEM certificate", fd.cFileName);
            continue;
        }
        if (CertAddEncodedCertificateToStore(g_trusted, X509_ASN_ENCODING, der, derlen,
                                             CERT_STORE_ADD_REPLACE_EXISTING, NULL)) {
            g_ntrusted++;
            log_msg("[TRUST] %s trusted (this game process only)", fd.cFileName);
        } else {
            log_msg("[TRUST] %s: could not be parsed", fd.cFileName);
        }
    } while (FindNextFileA(h, &fd));
    FindClose(h);
    if (!g_ntrusted) {
        CertCloseStore(g_trusted, 0);
        g_trusted = NULL;
    }
}

static HCERTSTORE WINAPI h_CertOpenStore(LPCSTR prov, DWORD enc, HCRYPTPROV_LEGACY hp, DWORD flags, const void *para) {
    HCERTSTORE real = o_CertOpenStore(prov, enc, hp, flags, para);
    if (!real || !g_trusted || !para) return real;
    int root = (prov == CERT_STORE_PROV_SYSTEM_A && _stricmp((const char *)para, "Root") == 0) ||
               (prov == CERT_STORE_PROV_SYSTEM_W && _wcsicmp((const wchar_t *)para, L"Root") == 0);
    if (!root) return real;
    HCERTSTORE coll = o_CertOpenStore(CERT_STORE_PROV_COLLECTION, 0, 0, 0, NULL);
    if (!coll) return real;
    CertAddStoreToCollection(coll, real, 0, 0);
    CertAddStoreToCollection(coll, g_trusted, 0, 0);
    CertCloseStore(real, 0);   /* the collection keeps its own reference */
    static LONG logged;
    if (InterlockedExchange(&logged, 1) == 0)
        log_msg("[TRUST] Root store opened: %d private-server certificate(s) added", g_ntrusted);
    return coll;
}

static const char *install(void) {
    if (MH_Initialize() != MH_OK) return "MinHook init failed";
    /* The exe imports ws2_32 and crypt32, so these only take a reference. */
    if (!LoadLibraryA("ws2_32.dll")) return "ws2_32.dll not loaded";
    if (!LoadLibraryA("crypt32.dll")) return "crypt32.dll not loaded";
    load_trusted_certs();
    if (g_trusted &&
        MH_CreateHookApi(L"crypt32", "CertOpenStore", (LPVOID)h_CertOpenStore, (LPVOID *)&o_CertOpenStore) != MH_OK)
        return "hook CertOpenStore failed";
    if (!g_no_net_hook &&
        MH_CreateHookApi(L"ws2_32", "getaddrinfo", (LPVOID)h_getaddrinfo, (LPVOID *)&o_getaddrinfo) != MH_OK)
        return "hook getaddrinfo failed";
    if (MH_CreateHook(g_exe + RVA_INI_LOAD, (LPVOID)h_ini_load, (LPVOID *)&o_ini_load) != MH_OK)
        return "hook ini loader failed";
    if (!g_no_archive_hook &&
        MH_CreateHook(g_exe + RVA_ARCHIVE_OPEN, (LPVOID)h_archive_open, (LPVOID *)&o_archive_open) != MH_OK)
        return "hook archive open failed";
    if (MH_CreateHook(g_exe + RVA_SF_OPEN_FILE, (LPVOID)h_sf_open, (LPVOID *)&o_sf_open) != MH_OK)
        return "hook UI file opener failed";
    if (g_trace_combat &&
        (MH_CreateHook(g_exe + RVA_COMBAT_FACTORY, (LPVOID)h_combat_factory, (LPVOID *)&o_combat_factory) != MH_OK ||
         MH_CreateHook(g_exe + RVA_COMBAT_DTOR, (LPVOID)h_combat_dtor, (LPVOID *)&o_combat_dtor) != MH_OK ||
         MH_CreateHook(g_exe + RVA_COMBAT_POSTLOAD, (LPVOID)h_combat_postload, (LPVOID *)&o_combat_postload) != MH_OK))
        return "hook combat trace failed";
    if (g_trace_sig &&
        MH_CreateHook(g_exe + RVA_SIG_VALIDATE, (LPVOID)h_sig_validate, (LPVOID *)&o_sig_validate) != MH_OK)
        return "hook signature validator failed";
    if (MH_EnableHook(MH_ALL_HOOKS) != MH_OK) return "enable hooks failed";
    if (!g_no_archive_hook &&
        (MH_CreateHook(g_exe + RVA_MOD_INIT, (LPVOID)h_mod_init, (LPVOID *)&o_mod_init) != MH_OK ||
         MH_EnableHook(g_exe + RVA_MOD_INIT) != MH_OK))
        return "hook mod init failed";
    return NULL;
}

/* WorldBuilder preview (-usemod <id>): same merged module as the game (ini loader
   hook), and our unsigned archives let through (else WB stops with "Archive ... is
   corrupt!", probe 2a 2026-10-04). No network, fingerprint or UI icon hooks here. */
static const char *install_wb(void) {
    IMAGE_DOS_HEADER *dos = (IMAGE_DOS_HEADER *)g_exe;
    IMAGE_NT_HEADERS64 *nt = (IMAGE_NT_HEADERS64 *)(g_exe + dos->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != WB_TIMESTAMP || nt->OptionalHeader.SizeOfImage != WB_SIZEOFIMAGE)
        return "This WorldBuilder_CoH_2.exe is not the build the mod loader was made for.";
    g_rva_mod_global = WB_RVA_MOD_GLOBAL;
    if (MH_Initialize() != MH_OK) return "MinHook init failed";
    if (MH_CreateHook(g_exe + WB_RVA_INI_LOAD, (LPVOID)h_ini_load, (LPVOID *)&o_ini_load) != MH_OK ||
        MH_CreateHook(g_exe + WB_RVA_ARCHIVE_OPEN, (LPVOID)h_archive_open, (LPVOID *)&o_archive_open) != MH_OK ||
        MH_CreateHook(g_exe + WB_RVA_MOD_INIT, (LPVOID)h_mod_init, (LPVOID *)&o_mod_init) != MH_OK)
        return "hook failed";
    if (MH_EnableHook(MH_ALL_HOOKS) != MH_OK) return "enable hooks failed";
    return NULL;
}

static void open_log(const char *name) {
    char path[MAX_PATH * 2];
    snprintf(path, sizeof(path), "%sModLoader", g_game_dir);
    CreateDirectoryA(path, NULL);
    strcat_s(path, sizeof(path), "\\");
    strcat_s(path, sizeof(path), name);
    g_log = fopen(path, "w");
}

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved) {
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(inst);
        if (!load_real_version()) return FALSE;

        g_exe = (BYTE *)GetModuleHandleA(NULL);
        GetModuleFileNameA(NULL, g_game_dir, MAX_PATH);
        char *slash = strrchr(g_game_dir, '\\');
        if (slash) slash[1] = '\0';

        /* Only act inside the game exe (WorldBuilder etc. also load version.dll). */
        char exe_path[MAX_PATH];
        GetModuleFileNameA(NULL, exe_path, MAX_PATH);
        const char *exe_name = strrchr(exe_path, '\\');
        exe_name = exe_name ? exe_name + 1 : exe_path;
        if (_stricmp(exe_name, "WorldBuilder_CoH_2.exe") == 0) {
            if (!parse_usemod(GetCommandLineA(), g_mod_id, sizeof(g_mod_id)))
                return TRUE;   /* stock WB: touch nothing, no log */
            g_is_wb = g_mod_active = 1;
            InitializeCriticalSection(&g_lock);
            InitializeCriticalSection(&g_log_lock);
            open_log("modloader_wb.log");
            log_msg("CoH2 Mod Loader %s (WorldBuilder)", LOADER_VERSION);
            log_msg("[INIT] command line: %s", GetCommandLineA());
            log_msg("[INIT] -usemod %s", g_mod_id);
            snprintf(g_mod_prefix, sizeof(g_mod_prefix), "ModLoader\\mods\\%s\\", g_mod_id);
            read_loader_config();
            const char *problem = install_wb();
            if (problem) {
                static char wmsg[512];
                snprintf(wmsg, sizeof(wmsg), "%s\nMod '%s' was NOT loaded.", problem, g_mod_id);
                log_msg("[INIT] %s", problem);
                CreateThread(NULL, 0, fatal_thread, wmsg, 0, NULL);
                return TRUE;
            }
            log_msg("[INIT] WorldBuilder hooks installed");
            return TRUE;
        }
        if (_stricmp(exe_name, "RelicCoH2.exe") != 0) return TRUE;

        g_mod_active = parse_usemod(GetCommandLineA(), g_mod_id, sizeof(g_mod_id));
        if (!g_mod_active) return TRUE;   /* stock game: touch nothing, no log */

        InitializeCriticalSection(&g_lock);
        InitializeCriticalSection(&g_log_lock);
        open_log("modloader.log");
        log_msg("CoH2 Mod Loader %s", LOADER_VERSION);
        log_msg("[INIT] game dir: %s", g_game_dir);
        log_msg("[INIT] command line: %s", GetCommandLineA());
        log_msg("[INIT] -usemod %s", g_mod_id);
        snprintf(g_mod_prefix, sizeof(g_mod_prefix), "ModLoader\\mods\\%s\\", g_mod_id);
        read_loader_config();

        const char *problem = check_exe();
        if (!problem) problem = install();
        if (problem) {
            static char msg[512];
            snprintf(msg, sizeof(msg), "%s\nMod '%s' was NOT loaded.", problem, g_mod_id);
            log_msg("[INIT] %s", problem);
            /* No MessageBox inside DllMain: show it from a fresh thread. */
            CreateThread(NULL, 0, fatal_thread, msg, 0, NULL);
            return TRUE;
        }
        log_msg("[INIT] hooks installed, Relic live servers blocked");
    } else if (reason == DLL_PROCESS_DETACH) {
        if (g_log) { log_msg("[EXIT] process detach"); fclose(g_log); }
    }
    return TRUE;
}
