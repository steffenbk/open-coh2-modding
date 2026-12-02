import json
import os
import shutil
import subprocess

import pytest

from coh2mod.errors import RecipeError
from coh2mod.launcher import host, loaderini

TOML = (b"# head\n[Games]\nEnabled = ['coh2']\n\n[Games.age1]\nHosts = ['0.0.0.0']\n\n[Games.coh2]\n"
        b"# 127.0.0.2: stays clear of comrade\nHosts = ['127.0.0.2']\n\n[[Games.coh2.BattleServers]]\n"
        b"Region = 'local'\nIPv4 = 'auto'\n")


def test_hosts_set_only_coh2():
    out = host.set_hosts(TOML, "26.1.2.3")
    assert out == TOML.replace(b"Hosts = ['127.0.0.2']", b"Hosts = ['127.0.0.2', '26.1.2.3']")


def test_hosts_crlf_kept():
    crlf = TOML.replace(b"\n", b"\r\n")
    assert host.set_hosts(crlf, "26.1.2.3") == host.set_hosts(TOML, "26.1.2.3").replace(b"\n", b"\r\n")


def test_hosts_no_duplicate_and_replaces_old_choice():
    once = host.set_hosts(TOML, "26.1.2.3")
    assert host.set_hosts(once, "26.1.2.3") == once
    assert b"Hosts = ['127.0.0.2', '26.7.7.7']" in host.set_hosts(once, "26.7.7.7")


def test_hosts_trailing_comment():
    t = TOML.replace(b"Hosts = ['127.0.0.2']", b"Hosts = ['127.0.0.2']  # lan")
    assert b"Hosts = ['127.0.0.2', '26.1.2.3']  # lan" in host.set_hosts(t, "26.1.2.3")


def test_hosts_missing_coh2_section_is_error():
    with pytest.raises(ValueError, match="Games.coh2"):
        host.set_hosts(b"[Games]\n", "26.1.2.3")


def test_real_config_one_line_changes(tmp_path):
    """The real server config.toml (read-only source; Task 1 already added the LAN IP): only the Hosts line differs."""
    src = r"<repo>\third_party\ageLANServer-coh2-run\resources\config\config.toml"
    if not os.path.isfile(src):
        pytest.skip("server config not found")
    before = open(src, "rb").read()
    after = host.set_hosts(before, "26.9.8.7")
    diff = [(a, b) for a, b in zip(before.splitlines(True), after.splitlines(True)) if a != b]
    assert len(before.splitlines()) == len(after.splitlines()) and len(diff) == 1
    assert diff[0][1] == b"Hosts = ['127.0.0.2', '26.9.8.7']\r\n"


def test_apply_config_backup_once(tmp_path):
    cfg = tmp_path / "srv" / "resources" / "config"
    cfg.mkdir(parents=True)
    (cfg / "config.toml").write_bytes(TOML)
    r1 = host.apply_config(str(tmp_path / "srv"), "26.1.2.3", now="20261008-2300")
    r2 = host.apply_config(str(tmp_path / "srv"), "26.1.2.3", now="20261008-2301")
    r3 = host.apply_config(str(tmp_path / "srv"), "26.5.5.5", now="20261008-2302")
    assert r1 == {"changed": True, "backup": "config.toml.bak-20261008-2300"}
    assert r2 == {"changed": False, "backup": None} and r3["changed"] and r3["backup"] is None
    assert (cfg / "config.toml.bak-20261008-2300").read_bytes() == TOML
    assert len([f for f in os.listdir(cfg) if ".bak-" in f]) == 1


def test_ips_parses_powershell_json():
    fake = json.dumps([{"IPAddress": "192.168.1.5", "InterfaceAlias": "Ethernet"},
                       {"IPAddress": "26.10.20.30", "InterfaceAlias": "Radmin VPN"},
                       {"IPAddress": "127.0.0.1", "InterfaceAlias": "Loopback"},
                       {"IPAddress": "169.254.3.4", "InterfaceAlias": "WiFi"}])
    assert host.ips(run=lambda argv: fake) == [{"ip": "192.168.1.5", "adapter": "Ethernet"},
                                               {"ip": "26.10.20.30", "adapter": "Radmin VPN"}]
    one = json.dumps({"IPAddress": "26.1.1.1", "InterfaceAlias": "Radmin VPN"})   # one adapter: not a list
    assert host.ips(run=lambda argv: one) == [{"ip": "26.1.1.1", "adapter": "Radmin VPN"}]
    assert host.ips(run=lambda argv: "") == []


def test_ips_real_pc():
    rows = host.ips()
    assert all(r["ip"].count(".") == 3 and not r["ip"].startswith("127.") for r in rows)


def test_needs_restart():
    assert host.needs_restart(True, is_running=lambda exe: True)
    assert not host.needs_restart(False, is_running=lambda exe: True)
    assert not host.needs_restart(True, is_running=lambda exe: False)


def test_restart_kills_then_starts(tmp_path):
    seen = []
    host.restart_server("SRV", run=lambda argv, cwd, mini: seen.append(("run", argv, cwd, mini)),
                        kill=lambda: seen.append(("kill",)))
    assert seen == [("kill",), ("run", [os.path.join("SRV", "server.exe")], "SRV", True)]


def test_firewall_command_is_text_only():
    c = host.firewall_command()
    assert "New-NetFirewallRule" in c and "443" in c and "31979" in c and "30101-30103" in c


def test_start_sets_ini_then_plays(tmp_path):
    game = tmp_path / "g"
    (game / "ModLoader").mkdir(parents=True)
    (game / "ModLoader" / "modloader.ini").write_bytes(b"[network]\nserver = 26.1.1.1\n")
    seen = []
    host.start(str(game), "cheap", "S", "B", play_fn=lambda *a: seen.append(a))
    assert loaderini.get_server(str(game / "ModLoader" / "modloader.ini")) == "127.0.0.2"
    assert seen == [(str(game), "cheap", "S", "B")]


def test_friend_text():
    t = host.friend_text("26.1.2.3", {"id": "cheap", "version": "3", "fingerprint": "ab" * 8}, "ade926d6" + "0" * 56)
    assert "26.1.2.3" in t and "cheap 3" in t and "abababababababab" in t and "ade926d6" in t


def test_firewall_only_local_subnet():
    """Adversarial review: the rules must not open the ports to every network (cafe Wi-Fi): LocalSubnet only."""
    c = host.firewall_command()
    assert c.count("-RemoteAddress LocalSubnet") == 2


def test_ips_powershell_failure_is_user_error():
    """Adversarial review: PowerShell timeout / garbage output -> a plain message, not a launcher bug."""
    def timeout(argv):
        raise host.subprocess.TimeoutExpired(argv, 30)
    for run in (timeout, lambda argv: "Get-NetIPAddress : not found"):
        with pytest.raises(RecipeError, match="IP addresses"):
            host.ips(run=run)


def test_kill_server_only_kills_that_path(tmp_path):
    """Adversarial review: Restart server must kill only <server_dir>/server.exe, never another program's
    server.exe. Real processes: two copies of ping.exe named server.exe in two folders."""
    ping = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "PING.EXE")
    if not os.path.isfile(ping):
        pytest.skip("no ping.exe")
    procs = []
    for name in ("ours", "other"):
        (tmp_path / name).mkdir()
        shutil.copy(ping, tmp_path / name / "server.exe")
        procs.append(subprocess.Popen([str(tmp_path / name / "server.exe"), "-n", "60", "127.0.0.1"],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
    try:
        host.kill_server(str(tmp_path / "ours" / "server.exe"))
        assert procs[0].wait(timeout=10) is not None
        assert procs[1].poll() is None
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
                p.wait()
