"""<game>\\ModLoader\\modloader.ini: change only [network] server, keep every other byte (CRLF or LF)."""
import os
import re

FRESH = (";; CoH2 Mod Loader settings. Only used when the game starts with -usemod <id>.\r\n\r\n[network]\r\n"
         ";; Address of the private server modded games log in to (the launcher sets it on Host / Join).\r\n"
         "server = 127.0.0.1\r\n\r\n[debug]\r\nno_archive_hook = 0\r\nno_net_hook = 0\r\ntrace_sig = 0\r\n"
         "trace_combat = 0\r\n")
_SECTION = re.compile(rb"^\s*\[([^\]]*)\]")
_SERVER = re.compile(rb"^(\s*server\s*=\s*)([^\r\n]*)")


def get_server(path):
    section = None
    with open(path, "rb") as f:
        for line in f.read().splitlines():
            m = _SECTION.match(line)
            if m:
                section = m.group(1).strip().lower()
            elif section == b"network" and _SERVER.match(line):
                return _SERVER.match(line).group(2).decode("utf-8").strip()
    return None


def set_server(path, value):
    """Point the loader at a server: replace (or add) [network] server; a missing file is made from FRESH."""
    if not os.path.isfile(path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "wb") as f:
            f.write(FRESH.encode())
    with open(path, "rb") as f:
        data = f.read()
    nl = b"\r\n" if b"\r\n" in data else b"\n"
    lines, section, done, net_at = data.splitlines(keepends=True), None, False, None
    for i, line in enumerate(lines):
        m = _SECTION.match(line)
        if m:
            section = m.group(1).strip().lower()
            if section == b"network" and net_at is None:
                net_at = i
        elif section == b"network" and not done and _SERVER.match(line):
            end = line[len(line.rstrip(b"\r\n")):]
            lines[i] = _SERVER.match(line).group(1) + value.encode() + end
            done = True
    if not done:
        if lines and not lines[-1].endswith(b"\n"):
            lines[-1] += nl
        new = b"server = " + value.encode() + nl
        if net_at is None:
            lines += [b"[network]" + nl, new]
        else:
            lines.insert(net_at + 1, new)
    with open(path, "wb") as f:
        f.write(b"".join(lines))
