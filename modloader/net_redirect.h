/*
 * net_redirect - decide where a modded game may connect.
 *
 * A modded game must never talk to Relic's live servers. While a mod is
 * active the loader hooks getaddrinfo (the game's libcurl 7.65.1 resolves
 * through it) and asks nr_decide() about every host name:
 *
 *   coh2-api.reliclink.com              -> REDIRECT to the private server
 *                                          (comrade, see CREDITS.md)
 *   *.reliclink.com, *.companyofheroes.com, *.relic.com,
 *   *.sgaas.net (SEGA telemetry)
 *                                       -> BLOCK (lookup fails)
 *   anything else (Steam, ...)          -> PASS
 *
 * Pure C, no Windows calls, unit tested in tests/test_net.c.
 */
#ifndef NET_REDIRECT_H
#define NET_REDIRECT_H

typedef enum { NR_PASS = 0, NR_REDIRECT = 1, NR_BLOCK = 2 } nr_action;

#define NR_API_HOST "coh2-api.reliclink.com"

nr_action nr_decide(const char *host);

#endif
