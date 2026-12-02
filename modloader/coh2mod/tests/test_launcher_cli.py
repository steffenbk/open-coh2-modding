from coh2mod import cli


def test_no_command_opens_launcher(monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "_launcher", lambda args, out: seen.append(args.no_browser) or 0)
    assert cli.main([]) == 0 and seen == [False]


def test_launcher_command(monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "_launcher", lambda args, out: seen.append(args.no_browser) or 0)
    assert cli.main(["launcher", "--no-browser"]) == 0 and seen == [True]


def test_json_alone_opens_launcher(monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "_launcher", lambda args, out: seen.append(args.json) or 0)
    assert cli.main(["--json"]) == 0 and seen == [True]


def test_other_commands_unchanged():
    assert "editor" in cli.COMMANDS and "launcher" in cli.COMMANDS


def test_env_no_browser(monkeypatch):
    """COH2MOD_NO_BROWSER=1 acts like --no-browser (frozen test: the no-command exe must not open a browser)."""
    from coh2mod.launcher import api, server
    seen = []
    monkeypatch.setattr(server, "run", lambda la, open_browser, out: seen.append(open_browser))
    monkeypatch.setattr(api, "Launcher", lambda: None)
    monkeypatch.setenv("COH2MOD_NO_BROWSER", "1")
    assert cli.main([]) == 0
    monkeypatch.delenv("COH2MOD_NO_BROWSER")
    assert cli.main([]) == 0 and seen == [False, True]
