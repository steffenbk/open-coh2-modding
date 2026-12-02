/*
 * mod_fingerprint - one 64-bit value per installed mod, so a private server can refuse to put
 * players with different mod files into the same match (roadmap part 3).
 *
 * Fingerprint = FNV-1a 64 over, for every file in the mod folder (sorted by relative path,
 * case-insensitive, '/' and '\' equal): the lower-case relative path, a 0 byte, the file bytes,
 * a 0 byte. Pure C (no Windows calls) so it is unit tested outside the game; the loader feeds it.
 */
#ifndef MOD_FINGERPRINT_H
#define MOD_FINGERPRINT_H

#include <stddef.h>
#include <stdint.h>

#define MF_FNV_OFFSET 0xcbf29ce484222325ULL
#define MF_FNV_PRIME  0x00000100000001b3ULL

typedef struct { uint64_t h; } mf_hash;

void mf_init(mf_hash *s);
void mf_update(mf_hash *s, const void *data, size_t n);
/* path part: lower-cases and turns '/' into '\', then adds the 0 separator */
void mf_add_path(mf_hash *s, const char *rel_path);
void mf_end_file(mf_hash *s);
/* sort an array of relative paths in fingerprint order (case-insensitive, '/' == '\') */
void mf_sort_paths(char **paths, int n);
/* 16 lower-case hex digits + NUL */
void mf_hex(uint64_t h, char out[17]);

#endif
