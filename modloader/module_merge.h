/*
 * module_merge - build a game .module from the stock module plus one mod.ini
 *
 * Pure C, no Windows calls, so it can be unit tested outside the game.
 *
 * Merge rules (see docs/superpowers/specs/2026-10-03-coh2-mod-loader-design.md):
 *   - [mod] section in mod.ini is metadata only (id, name, version, author,
 *     icons = icon SWFs for the UI, handled by the loader, not the module).
 *   - Every other mod.ini section is matched to the stock section of the same
 *     name (case-insensitive). Missing sections are appended as new sections.
 *   - "archive" / "archive.NN" entries from the mod go AFTER the stock
 *     archives, then everything is renumbered archive.01, archive.02, ...
 *     For the same file path the LATER archive wins (measured in-game
 *     2026-10-03 with the overrideprobe test mod); new paths load either way.
 *   - "folder" is only allowed where the stock section has no folder (the
 *     engine reads a single folder key per section).
 *   - Any other key overrides the stock value.
 *   - Mod paths must be relative with no "..", and get mod_prefix prepended.
 */
#ifndef MODULE_MERGE_H
#define MODULE_MERGE_H

#include <stddef.h>

#define MM_MAX_SECTIONS 128
#define MM_MAX_KEYS     64
#define MM_NAME_LEN     128
#define MM_KEY_LEN      64
#define MM_VAL_LEN      260

typedef struct {
    char key[MM_KEY_LEN];
    char val[MM_VAL_LEN];
} mm_kv;

typedef struct {
    char  name[MM_NAME_LEN];
    mm_kv kv[MM_MAX_KEYS];
    int   nkv;
} mm_section;

typedef struct {
    mm_section *sec;     /* heap array of MM_MAX_SECTIONS */
    int         nsec;
} mm_ini;

typedef struct {
    char id[64];
    char name[128];
    char version[64];
    char author[128];
    char icons[512];     /* comma-separated .swf paths inside the mod folder, may be empty */
} mm_modinfo;

/* Return nonzero if the path (already prefixed, relative to game dir) exists.
   kind is "archive" (caller appends .sga) or "folder". */
typedef int (*mm_exists_fn)(const char *path, const char *kind, void *ctx);

int  mm_ini_init(mm_ini *ini);
void mm_ini_free(mm_ini *ini);

/* Parse ini text. Returns 0 on success, -1 on error (err filled). */
int mm_parse(const char *text, mm_ini *out, char *err, size_t errsz);

/* Read [mod] metadata. Returns 0 on success, -1 if id missing. */
int mm_modinfo_read(const mm_ini *mod, mm_modinfo *info, char *err, size_t errsz);

/* Merge mod into stock in place. mod_prefix e.g. "ModLoader\\mods\\mymod\\".
   exists may be NULL to skip existence checks. Returns 0 or -1 (err filled). */
int mm_merge(mm_ini *stock, const mm_ini *mod, const char *mod_prefix,
             mm_exists_fn exists, void *ctx, char *err, size_t errsz);

/* Language text (.ucs). The engine mounts only the single folder of a
   [locale:X] section - archives there are ignored
   (archives are off for "locale") - and loads every *.ucs in it.
   So mod text needs a merged folder: stock + mod files.

   Run BEFORE mm_merge. For each mod [locale:X] with a folder whose stock
   section also has one: removes the mod's folder key, sets the stock folder
   to gen_root + X and records a job. Stock languages the mod has no section
   for get the mod's English folder (if any), but only when that stock folder
   exists (exists callback; NULL = assume it does). The caller then fills each
   gen_folder with the .ucs files of stock_folder and mod_folder. */
typedef struct {
    char section[MM_NAME_LEN];
    char stock_folder[MM_VAL_LEN];
    char mod_folder[MM_VAL_LEN];
    char gen_folder[MM_VAL_LEN];
} mm_locale_job;

int mm_take_locale(mm_ini *stock, mm_ini *mod, const char *mod_prefix, const char *gen_root,
                   mm_exists_fn exists, void *ctx, mm_locale_job *jobs, int max_jobs, int *n_jobs,
                   char *err, size_t errsz);

/* Serialise to newly malloc'd text with CRLF line endings. The engine's ini
   reader only splits lines at CRLF. Caller frees. */
char *mm_write(const mm_ini *ini, const char *header_comment);

/* Lookup helpers (NULL if missing). */
mm_section *mm_find_section(const mm_ini *ini, const char *name);
const char *mm_get(const mm_section *s, const char *key);

#endif
