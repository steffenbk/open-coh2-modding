"""Build the CoH2 Mod Loader (version.dll) and its tests with MinGW gcc.

    python build.py          build version.dll
    python build.py test     build and run the module_merge unit tests
    python build.py deploy   build, then copy version.dll into the game folder
"""
import os
import shutil
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
GCC = r"C:\msys64\mingw64\bin\gcc.exe"
AR = r"C:\msys64\mingw64\bin\ar.exe"
GAME_DIR = r"G:\SteamLibrary\steamapps\common\Company of Heroes 2"
MINHOOK = os.path.join(BASE, "..", "dll_hook", "minhook-1.3.3")
OUT = os.path.join(BASE, "build")

ENV = os.environ.copy()
ENV["PATH"] = r"C:\msys64\mingw64\bin;C:\msys64\usr\bin;" + ENV.get("PATH", "")

# -Wno-format-truncation: gcc false positives on fixed-size 2D buffers in module_merge.c
CFLAGS = ["-O2", "-m64", "-Wall", "-Wextra", "-Wno-unused-parameter", "-Wno-format-truncation"]


def run(desc, cmd, cwd=BASE):
    print(desc)
    r = subprocess.run(cmd, capture_output=True, text=True, env=ENV, cwd=cwd)
    if r.stdout.strip():
        print(r.stdout.rstrip())
    if r.stderr.strip():
        print(r.stderr.rstrip())
    if r.returncode != 0:
        sys.exit(r.returncode)


def build_minhook():
    lib = os.path.join(OUT, "libMinHook.x64.a")
    if os.path.exists(lib):
        return lib
    src = os.path.join(MINHOOK, "src")
    objs = []
    for rel in ["buffer.c", "hook.c", "trampoline.c", os.path.join("hde", "hde64.c")]:
        obj = os.path.join(OUT, os.path.splitext(os.path.basename(rel))[0] + ".o")
        run(f"  CC minhook/{rel}", [GCC, "-O2", "-m64", "-c", os.path.join(src, rel),
                                    "-I" + src, "-I" + os.path.join(MINHOOK, "include"), "-o", obj])
        objs.append(obj)
    run("  AR libMinHook.x64.a", [AR, "rcs", lib] + objs)
    return lib


def build_dll():
    lib = build_minhook()
    dll = os.path.join(OUT, "version.dll")
    run("  LD version.dll", [GCC] + CFLAGS + ["-shared", "-static-libgcc",
        "-I" + os.path.join(MINHOOK, "include"),
        "modloader.c", "module_merge.c", "net_redirect.c", "mod_fingerprint.c", "version.def", lib,
        "-o", dll, "-lkernel32", "-luser32", "-lws2_32", "-lcrypt32"])
    print(f"  -> {dll} ({os.path.getsize(dll):,} bytes)")
    return dll


def build_tests():
    exe = os.path.join(OUT, "test_merge.exe")
    run("  CC test_merge.exe", [GCC] + CFLAGS + ["tests/test_merge.c", "module_merge.c", "-o", exe])
    run("  RUN test_merge.exe", [exe, "tests/fixtures/stock_RelicCoH2.module"])
    net = os.path.join(OUT, "test_net.exe")
    run("  CC test_net.exe", [GCC] + CFLAGS + ["tests/test_net.c", "net_redirect.c", "-o", net])
    run("  RUN test_net.exe", [net])
    fp = os.path.join(OUT, "test_fingerprint.exe")
    run("  CC test_fingerprint.exe", [GCC] + CFLAGS + ["tests/test_fingerprint.c", "mod_fingerprint.c", "-o", fp])
    run("  RUN test_fingerprint.exe", [fp])
    # art tools (Python): reads the stock art archives, ~20 s
    run("  RUN test_relic_chunky.py", [sys.executable, "tests/test_relic_chunky.py", GAME_DIR])
    run("  CC module_preview.exe", [GCC] + CFLAGS + ["tools/module_preview.c", "module_merge.c",
                                                      "-o", os.path.join(OUT, "module_preview.exe")])


def deploy(dll):
    target = os.path.join(GAME_DIR, "version.dll")
    if os.path.exists(target) and not os.path.exists(target + ".old_hook"):
        shutil.copy2(target, target + ".old_hook")
        print(f"  backed up old version.dll -> version.dll.old_hook")
    shutil.copy2(dll, target)
    os.makedirs(os.path.join(GAME_DIR, "ModLoader", "mods"), exist_ok=True)
    ini = os.path.join(GAME_DIR, "ModLoader", "modloader.ini")
    if not os.path.exists(ini):   # never overwrite the player's settings
        shutil.copy2(os.path.join(BASE, "dist", "modloader.ini"), ini)
        print(f"  created {ini}")
    print(f"  deployed {target}")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    if cmd == "test":
        build_tests()
    elif cmd == "deploy":
        build_tests()
        deploy(build_dll())
    else:
        build_dll()
