/* module_preview - print the module the loader would generate for a mod.
 *
 *   module_preview.exe <game_dir> <mod_id>
 *
 * Runs the exact same merge as version.dll (module_merge.c), including the
 * file existence checks, and prints the result or the error.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "../module_merge.h"

static char g_game_dir[MAX_PATH];

static char *read_text(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    char *buf = (char *)malloc((size_t)n + 1);
    size_t got = fread(buf, 1, (size_t)n, f);
    buf[got] = '\0';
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

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: module_preview <game_dir> <mod_id>\n");
        return 2;
    }
    snprintf(g_game_dir, sizeof(g_game_dir), "%s%s", argv[1],
             argv[1][strlen(argv[1]) - 1] == '\\' ? "" : "\\");
    const char *id = argv[2];

    char path[MAX_PATH * 2], prefix[MAX_PATH], err[512] = "";
    snprintf(path, sizeof(path), "%sRelicCoH2.module", g_game_dir);
    char *stock_text = read_text(path);
    if (!stock_text) { fprintf(stderr, "cannot read %s\n", path); return 1; }
    snprintf(path, sizeof(path), "%sModLoader\\mods\\%s\\mod.ini", g_game_dir, id);
    char *mod_text = read_text(path);
    if (!mod_text) { fprintf(stderr, "cannot read %s\n", path); return 1; }

    mm_ini stock, mod;
    mm_modinfo info;
    mm_ini_init(&stock);
    mm_ini_init(&mod);
    if (mm_parse(stock_text, &stock, err, sizeof(err)) ||
        mm_parse(mod_text, &mod, err, sizeof(err)) ||
        mm_modinfo_read(&mod, &info, err, sizeof(err))) {
        fprintf(stderr, "error: %s\n", err);
        return 1;
    }
    if (_stricmp(info.id, id) != 0) {
        fprintf(stderr, "error: folder '%s' but mod.ini id = %s\n", id, info.id);
        return 1;
    }
    snprintf(prefix, sizeof(prefix), "ModLoader\\mods\\%s\\", id);
    mm_locale_job jobs[16];
    int n_jobs = 0;
    if (mm_take_locale(&stock, &mod, prefix, "ModLoader\\_generated\\Locale\\", path_exists, NULL,
                       jobs, 16, &n_jobs, err, sizeof(err)) ||
        mm_merge(&stock, &mod, prefix, path_exists, NULL, err, sizeof(err))) {
        fprintf(stderr, "error: %s\n", err);
        return 1;
    }
    char *out = mm_write(&stock, "preview");
    fputs(out, stdout);
    for (int k = 0; k < n_jobs; k++)
        printf(";; [%s] %s = *.ucs of %s + %s\n", jobs[k].section, jobs[k].gen_folder,
               jobs[k].stock_folder, jobs[k].mod_folder);
    return 0;
}
