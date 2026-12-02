#include "module_merge.h"

#include <ctype.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void set_err(char *err, size_t errsz, const char *fmt, ...) {
    if (!err || !errsz) return;
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(err, errsz, fmt, ap);
    va_end(ap);
}

static int ieq(const char *a, const char *b) {
    for (; *a && *b; a++, b++)
        if (tolower((unsigned char)*a) != tolower((unsigned char)*b)) return 0;
    return *a == *b;
}

static int istarts(const char *s, const char *prefix) {
    for (; *prefix; s++, prefix++)
        if (tolower((unsigned char)*s) != tolower((unsigned char)*prefix)) return 0;
    return 1;
}

static void trim_copy(char *dst, size_t dstsz, const char *b, const char *e) {
    while (b < e && isspace((unsigned char)*b)) b++;
    while (e > b && isspace((unsigned char)e[-1])) e--;
    size_t n = (size_t)(e - b);
    if (n >= dstsz) n = dstsz - 1;
    memcpy(dst, b, n);
    dst[n] = '\0';
}

int mm_ini_init(mm_ini *ini) {
    ini->sec = (mm_section *)calloc(MM_MAX_SECTIONS, sizeof(mm_section));
    ini->nsec = 0;
    return ini->sec ? 0 : -1;
}

void mm_ini_free(mm_ini *ini) {
    free(ini->sec);
    ini->sec = NULL;
    ini->nsec = 0;
}

mm_section *mm_find_section(const mm_ini *ini, const char *name) {
    for (int i = 0; i < ini->nsec; i++)
        if (ieq(ini->sec[i].name, name)) return &ini->sec[i];
    return NULL;
}

const char *mm_get(const mm_section *s, const char *key) {
    for (int i = 0; i < s->nkv; i++)
        if (ieq(s->kv[i].key, key)) return s->kv[i].val;
    return NULL;
}

static mm_section *add_section(mm_ini *ini, const char *name) {
    if (ini->nsec >= MM_MAX_SECTIONS) return NULL;
    mm_section *s = &ini->sec[ini->nsec++];
    memset(s, 0, sizeof(*s));
    snprintf(s->name, sizeof(s->name), "%s", name);
    return s;
}

static int add_kv(mm_section *s, const char *key, const char *val) {
    if (s->nkv >= MM_MAX_KEYS) return -1;
    snprintf(s->kv[s->nkv].key, MM_KEY_LEN, "%s", key);
    snprintf(s->kv[s->nkv].val, MM_VAL_LEN, "%s", val);
    s->nkv++;
    return 0;
}

static void set_kv(mm_section *s, const char *key, const char *val) {
    for (int i = 0; i < s->nkv; i++) {
        if (ieq(s->kv[i].key, key)) {
            snprintf(s->kv[i].val, MM_VAL_LEN, "%s", val);
            return;
        }
    }
    add_kv(s, key, val);
}

int mm_parse(const char *text, mm_ini *out, char *err, size_t errsz) {
    mm_section *cur = NULL;
    int line_no = 0;
    const char *p = text;

    /* Skip UTF-8 BOM. */
    if ((unsigned char)p[0] == 0xEF && (unsigned char)p[1] == 0xBB && (unsigned char)p[2] == 0xBF)
        p += 3;

    while (*p) {
        const char *eol = p;
        while (*eol && *eol != '\n') eol++;
        const char *end = eol;
        if (end > p && end[-1] == '\r') end--;
        line_no++;

        char line[1024];
        trim_copy(line, sizeof(line), p, end);

        if (line[0] == '\0' || line[0] == ';' || line[0] == '#') {
            /* blank or comment */
        } else if (line[0] == '[') {
            char *close = strchr(line, ']');
            if (!close) {
                set_err(err, errsz, "line %d: section header missing ']'", line_no);
                return -1;
            }
            char name[MM_NAME_LEN];
            trim_copy(name, sizeof(name), line + 1, close);
            if (!name[0]) {
                set_err(err, errsz, "line %d: empty section name", line_no);
                return -1;
            }
            cur = mm_find_section(out, name);
            if (!cur) cur = add_section(out, name);
            if (!cur) {
                set_err(err, errsz, "line %d: too many sections", line_no);
                return -1;
            }
        } else {
            char *eq = strchr(line, '=');
            if (!eq) {
                set_err(err, errsz, "line %d: expected 'key = value'", line_no);
                return -1;
            }
            if (!cur) {
                set_err(err, errsz, "line %d: key outside of a [section]", line_no);
                return -1;
            }
            char key[MM_KEY_LEN], val[MM_VAL_LEN];
            trim_copy(key, sizeof(key), line, eq);
            trim_copy(val, sizeof(val), eq + 1, line + strlen(line));
            /* Strip trailing ";; comment" from value. */
            char *sc = strstr(val, ";;");
            if (sc) {
                *sc = '\0';
                trim_copy(val, sizeof(val), val, val + strlen(val));
            }
            if (!key[0]) {
                set_err(err, errsz, "line %d: empty key", line_no);
                return -1;
            }
            if (add_kv(cur, key, val) != 0) {
                set_err(err, errsz, "line %d: too many keys in [%s]", line_no, cur->name);
                return -1;
            }
        }
        p = *eol ? eol + 1 : eol;
    }
    return 0;
}

int mm_modinfo_read(const mm_ini *mod, mm_modinfo *info, char *err, size_t errsz) {
    memset(info, 0, sizeof(*info));
    mm_section *s = mm_find_section(mod, "mod");
    if (!s) {
        set_err(err, errsz, "mod.ini has no [mod] section");
        return -1;
    }
    const char *v;
    if ((v = mm_get(s, "id")))      snprintf(info->id, sizeof(info->id), "%s", v);
    if ((v = mm_get(s, "name")))    snprintf(info->name, sizeof(info->name), "%s", v);
    if ((v = mm_get(s, "version"))) snprintf(info->version, sizeof(info->version), "%s", v);
    if ((v = mm_get(s, "author")))  snprintf(info->author, sizeof(info->author), "%s", v);
    if ((v = mm_get(s, "icons")))   snprintf(info->icons, sizeof(info->icons), "%s", v);
    if (!info->id[0]) {
        set_err(err, errsz, "[mod] section has no id");
        return -1;
    }
    for (const char *c = info->id; *c; c++) {
        if (!(isalnum((unsigned char)*c) || *c == '_' || *c == '-')) {
            set_err(err, errsz, "mod id '%s' may only use letters, digits, _ and -", info->id);
            return -1;
        }
    }
    return 0;
}

/* Relative, no drive, no leading slash, no ".." segment. Converts / to \. */
static int clean_mod_path(const char *in, char *out, size_t outsz) {
    if (!in[0]) return -1;
    if (in[0] == '\\' || in[0] == '/' || strchr(in, ':')) return -1;
    snprintf(out, outsz, "%s", in);
    for (char *c = out; *c; c++)
        if (*c == '/') *c = '\\';
    const char *seg = out;
    for (;;) {
        const char *next = strchr(seg, '\\');
        size_t len = next ? (size_t)(next - seg) : strlen(seg);
        if (len == 2 && seg[0] == '.' && seg[1] == '.') return -1;
        if (!next) break;
        seg = next + 1;
    }
    return 0;
}

static int is_archive_key(const char *key) {
    return ieq(key, "archive") || istarts(key, "archive.");
}

/* Stock archive.NN number, or 0 if the key is not of that form. */
static int archive_number(const char *key) {
    if (!istarts(key, "archive.")) return 0;
    return atoi(key + 8);
}

int mm_merge(mm_ini *stock, const mm_ini *mod, const char *mod_prefix,
             mm_exists_fn exists, void *ctx, char *err, size_t errsz) {
    for (int si = 0; si < mod->nsec; si++) {
        const mm_section *ms = &mod->sec[si];
        if (ieq(ms->name, "mod")) continue;
        if (ieq(ms->name, "global")) {
            set_err(err, errsz, "[global] cannot be changed by a mod");
            return -1;
        }

        mm_section *ts = mm_find_section(stock, ms->name);
        if (!ts) ts = add_section(stock, ms->name);
        if (!ts) {
            set_err(err, errsz, "too many sections when adding [%s]", ms->name);
            return -1;
        }

        char new_archives[MM_MAX_KEYS][MM_VAL_LEN];
        int  n_new = 0;

        for (int k = 0; k < ms->nkv; k++) {
            const mm_kv *kv = &ms->kv[k];
            char clean[MM_VAL_LEN], full[MM_VAL_LEN];

            if (is_archive_key(kv->key) || ieq(kv->key, "folder")) {
                if (clean_mod_path(kv->val, clean, sizeof(clean)) != 0) {
                    set_err(err, errsz, "[%s] %s = '%s': path must be relative to the mod folder "
                            "(no drive letter, no leading \\, no ..)", ms->name, kv->key, kv->val);
                    return -1;
                }
                int n = snprintf(full, sizeof(full), "%s%s", mod_prefix, clean);
                if (n < 0 || (size_t)n >= sizeof(full)) {
                    set_err(err, errsz, "[%s] path too long: %s", ms->name, kv->val);
                    return -1;
                }
            }

            if (is_archive_key(kv->key)) {
                if (n_new >= MM_MAX_KEYS) {
                    set_err(err, errsz, "[%s] too many archives", ms->name);
                    return -1;
                }
                if (exists && !exists(full, "archive", ctx)) {
                    set_err(err, errsz, "[%s] archive not found: %s.sga", ms->name, full);
                    return -1;
                }
                snprintf(new_archives[n_new++], MM_VAL_LEN, "%s", full);
            } else if (ieq(kv->key, "folder")) {
                const char *have = mm_get(ts, "folder");
                if (have) {
                    set_err(err, errsz, "[%s] already has folder = %s in the stock module; "
                            "a mod can only add a folder to a section without one", ms->name, have);
                    return -1;
                }
                if (exists && !exists(full, "folder", ctx)) {
                    set_err(err, errsz, "[%s] folder not found: %s", ms->name, full);
                    return -1;
                }
                add_kv(ts, "folder", full);
            } else {
                set_kv(ts, kv->key, kv->val);
            }
        }

        if (n_new == 0) continue;

        /* Collect stock archives in numeric order, then rebuild the list. */
        char old_archives[MM_MAX_KEYS][MM_VAL_LEN];
        int  old_num[MM_MAX_KEYS];
        int  n_old = 0;
        mm_section rebuilt;
        memset(&rebuilt, 0, sizeof(rebuilt));
        snprintf(rebuilt.name, sizeof(rebuilt.name), "%s", ts->name);

        for (int k = 0; k < ts->nkv; k++) {
            int num = archive_number(ts->kv[k].key);
            if (num > 0) {
                int pos = n_old;
                while (pos > 0 && old_num[pos - 1] > num) {
                    old_num[pos] = old_num[pos - 1];
                    memcpy(old_archives[pos], old_archives[pos - 1], MM_VAL_LEN);
                    pos--;
                }
                old_num[pos] = num;
                snprintf(old_archives[pos], MM_VAL_LEN, "%s", ts->kv[k].val);
                n_old++;
            } else {
                add_kv(&rebuilt, ts->kv[k].key, ts->kv[k].val);
            }
        }

        if (n_new + n_old > 99) {
            set_err(err, errsz, "[%s] more than 99 archives", ts->name);
            return -1;
        }
        /* Stock first, mod after. Measured 2026-10-03 (overrideprobe test mod):
           with the mod archive as archive.01, a same-path .rgd in the stock
           archive.02 won; new paths from the mod archive were still loaded. */
        int idx = 1;
        char key[MM_KEY_LEN];
        for (int k = 0; k < n_old; k++, idx++) {
            snprintf(key, sizeof(key), "archive.%02d", idx);
            if (add_kv(&rebuilt, key, old_archives[k]) != 0) goto too_many;
        }
        for (int k = 0; k < n_new; k++, idx++) {
            snprintf(key, sizeof(key), "archive.%02d", idx);
            if (add_kv(&rebuilt, key, new_archives[k]) != 0) goto too_many;
        }
        *ts = rebuilt;
        continue;
    too_many:
        set_err(err, errsz, "[%s] too many keys after merge", ts->name);
        return -1;
    }
    return 0;
}

static void remove_kv(mm_section *s, const char *key) {
    for (int i = 0; i < s->nkv; i++) {
        if (ieq(s->kv[i].key, key)) {
            memmove(&s->kv[i], &s->kv[i + 1], (size_t)(s->nkv - i - 1) * sizeof(mm_kv));
            s->nkv--;
            return;
        }
    }
}

int mm_take_locale(mm_ini *stock, mm_ini *mod, const char *mod_prefix, const char *gen_root,
                   mm_exists_fn exists, void *ctx, mm_locale_job *jobs, int max_jobs, int *n_jobs,
                   char *err, size_t errsz) {
    *n_jobs = 0;
    /* 1. Take the folder key out of every mod [locale:X] whose stock section has a folder. */
    char english[MM_VAL_LEN] = "";
    for (int si = 0; si < mod->nsec; si++) {
        mm_section *ms = &mod->sec[si];
        if (!istarts(ms->name, "locale:")) continue;
        const char *val = mm_get(ms, "folder");
        mm_section *ts = mm_find_section(stock, ms->name);
        if (!val || !ts || !mm_get(ts, "folder")) continue;
        char clean[MM_VAL_LEN], full[MM_VAL_LEN];
        if (clean_mod_path(val, clean, sizeof(clean)) != 0) {
            set_err(err, errsz, "[%s] folder = '%s': path must be relative to the mod folder "
                    "(no drive letter, no leading \\, no ..)", ms->name, val);
            return -1;
        }
        int n = snprintf(full, sizeof(full), "%s%s", mod_prefix, clean);
        if (n < 0 || (size_t)n >= sizeof(full)) {
            set_err(err, errsz, "[%s] path too long: %s", ms->name, val);
            return -1;
        }
        if (exists && !exists(full, "folder", ctx)) {
            set_err(err, errsz, "[%s] folder not found: %s", ms->name, full);
            return -1;
        }
        if (*n_jobs >= max_jobs) {
            set_err(err, errsz, "too many [locale:...] sections");
            return -1;
        }
        mm_locale_job *j = &jobs[(*n_jobs)++];
        memset(j, 0, sizeof(*j));
        snprintf(j->section, sizeof(j->section), "%s", ms->name);
        snprintf(j->mod_folder, sizeof(j->mod_folder), "%s", full);
        if (ieq(ms->name, "locale:English")) snprintf(english, sizeof(english), "%s", full);
        remove_kv(ms, "folder");
    }
    if (*n_jobs == 0) return 0;

    /* 2. Languages the mod has no text for fall back to its English text. */
    for (int si = 0; si < stock->nsec; si++) {
        mm_section *ts = &stock->sec[si];
        if (!english[0] || !istarts(ts->name, "locale:") || ieq(ts->name, "locale:preview")) continue;
        const char *sf = mm_get(ts, "folder");
        /* A language not installed must stay missing: the engine then falls
           back to [locale:English], which is merged. A folder with only the
           mod's file would stop that fallback and lose all game text. */
        if (!sf || (exists && !exists(sf, "folder", ctx))) continue;
        int have = 0;
        for (int k = 0; k < *n_jobs; k++)
            if (ieq(jobs[k].section, ts->name)) have = 1;
        if (have) continue;
        if (*n_jobs >= max_jobs) {
            set_err(err, errsz, "too many [locale:...] sections");
            return -1;
        }
        mm_locale_job *j = &jobs[(*n_jobs)++];
        memset(j, 0, sizeof(*j));
        snprintf(j->section, sizeof(j->section), "%s", ts->name);
        snprintf(j->mod_folder, sizeof(j->mod_folder), "%s", english);
    }

    /* 3. Point each stock section at its generated folder. */
    for (int k = 0; k < *n_jobs; k++) {
        mm_locale_job *j = &jobs[k];
        mm_section *ts = mm_find_section(stock, j->section);
        snprintf(j->stock_folder, sizeof(j->stock_folder), "%s", mm_get(ts, "folder"));
        int n = snprintf(j->gen_folder, sizeof(j->gen_folder), "%s%s", gen_root, j->section + 7);
        if (n < 0 || (size_t)n >= sizeof(j->gen_folder)) {
            set_err(err, errsz, "[%s] generated path too long", j->section);
            return -1;
        }
        set_kv(ts, "folder", j->gen_folder);
    }
    return 0;
}

char *mm_write(const mm_ini *ini, const char *header_comment) {
    size_t cap = 4096;
    for (int i = 0; i < ini->nsec; i++)
        cap += MM_NAME_LEN + 8 + (size_t)ini->sec[i].nkv * (MM_KEY_LEN + MM_VAL_LEN + 8);
    if (header_comment) cap += strlen(header_comment) * 2 + 16;

    char *buf = (char *)malloc(cap);
    if (!buf) return NULL;
    size_t len = 0;

    if (header_comment) {
        const char *p = header_comment;
        while (*p) {
            const char *nl = strchr(p, '\n');
            size_t n = nl ? (size_t)(nl - p) : strlen(p);
            len += (size_t)snprintf(buf + len, cap - len, ";; %.*s\r\n", (int)n, p);
            p += n;
            if (*p == '\n') p++;
        }
        len += (size_t)snprintf(buf + len, cap - len, "\r\n");
    }
    for (int i = 0; i < ini->nsec; i++) {
        const mm_section *s = &ini->sec[i];
        len += (size_t)snprintf(buf + len, cap - len, "[%s]\r\n", s->name);
        for (int k = 0; k < s->nkv; k++)
            len += (size_t)snprintf(buf + len, cap - len, "%s = %s\r\n", s->kv[k].key, s->kv[k].val);
        len += (size_t)snprintf(buf + len, cap - len, "\r\n");
    }
    return buf;
}
