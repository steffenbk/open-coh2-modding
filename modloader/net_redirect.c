#include "net_redirect.h"

#include <ctype.h>
#include <string.h>

/* sgaas.net: SEGA event telemetry (https://garry.sgaas.net:443/event in the exe). */
static const char *BLOCKED_DOMAINS[] = { "reliclink.com", "companyofheroes.com", "relic.com", "sgaas.net" };

static int ieq(const char *a, const char *b) {
    for (; *a && *b; a++, b++)
        if (tolower((unsigned char)*a) != tolower((unsigned char)*b)) return 0;
    return *a == *b;
}

/* host == domain, or host ends with "." + domain. A trailing dot on host
   (fully qualified form) is ignored. */
static int in_domain(const char *host, const char *domain) {
    size_t h = strlen(host), d = strlen(domain);
    if (h && host[h - 1] == '.') h--;
    if (h < d) return 0;
    const char *tail = host + (h - d);
    for (size_t i = 0; i < d; i++)
        if (tolower((unsigned char)tail[i]) != tolower((unsigned char)domain[i])) return 0;
    return h == d || tail[-1] == '.';
}

nr_action nr_decide(const char *host) {
    if (!host || !*host) return NR_PASS;
    char clean[256];
    size_t n = strlen(host);
    if (n >= sizeof(clean)) n = sizeof(clean) - 1;
    memcpy(clean, host, n);
    clean[n] = '\0';
    if (n && clean[n - 1] == '.') clean[n - 1] = '\0';

    if (ieq(clean, NR_API_HOST)) return NR_REDIRECT;
    for (size_t i = 0; i < sizeof(BLOCKED_DOMAINS) / sizeof(BLOCKED_DOMAINS[0]); i++)
        if (in_domain(clean, BLOCKED_DOMAINS[i])) return NR_BLOCK;
    return NR_PASS;
}
