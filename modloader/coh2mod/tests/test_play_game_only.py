from coh2mod import play


def test_game_only_starts_no_servers():
    seen = []
    argv = play.game_only("G", "cheap", run=lambda a, cwd, mini: seen.append((a, cwd, mini)), steam="steam.exe")
    assert seen == [(["steam.exe", "-applaunch", "231430", "-usemod", "cheap", "-window"], "G", False)]
    assert argv == seen[0][0]
