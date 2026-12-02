#include "../net_redirect.h"

#include <stdio.h>

static int g_fail = 0, g_pass = 0;

static void expect(const char *host, nr_action want) {
    nr_action got = nr_decide(host);
    if (got == want) g_pass++;
    else { g_fail++; printf("FAIL nr_decide(\"%s\") = %d, want %d\n", host ? host : "(null)", got, want); }
}

int main(void) {
    expect("coh2-api.reliclink.com", NR_REDIRECT);
    expect("COH2-API.RELICLINK.COM", NR_REDIRECT);
    expect("coh2-api.reliclink.com.", NR_REDIRECT);

    expect("reliclink.com", NR_BLOCK);
    expect("www.reliclink.com", NR_BLOCK);
    expect("battleserver.reliclink.com", NR_BLOCK);
    expect("ingame.companyofheroes.com", NR_BLOCK);
    expect("cdn.relic.com", NR_BLOCK);
    expect("coh1-api.reliclink.com", NR_BLOCK);
    expect("garry.sgaas.net", NR_BLOCK);       /* seen in-game 2026-10-03 */

    expect("notreliclink.com", NR_PASS);        /* suffix but not a subdomain */
    expect("reliclink.com.evil.net", NR_PASS);
    expect("api.steampowered.com", NR_PASS);
    expect("127.0.0.1", NR_PASS);
    expect("", NR_PASS);
    expect(NULL, NR_PASS);

    printf("%d passed, %d failed\n", g_pass, g_fail);
    return g_fail ? 1 : 0;
}
