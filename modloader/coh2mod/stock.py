"""Read the game's stock files straight from its archives (no extracted copy needed)."""
import difflib
import json
import ntpath
import os
import re

from . import _deps  # noqa: F401
import rgd_parser
from sga_extract import read_header, read_data_header, build_file_paths, extract_file

# Data groups of the stock RelicCoH2.module (build 4.0.24336.0, read 2026-10-04), in module
# order; for the same path a later archive wins.
GROUP_ARCHIVES = {
    "attrib": ["AttribArchive"],
    "common": ["ArtArmies", "ArtEnvironment", "ArtGermanEF", "ArtSovietEF", "ArtAEF", "ArtAEFSkins",
               "ArtWestGerman", "ArtBritish"],
    "art_high": ["ArtHigh", "ArtHighXP1", "ArtHighXP2"],
    "art_low": ["ArtLow", "ArtLowXP1", "ArtLowXP2"],
    # the whole [data:common:01] in module order (art\fx and sound\*.bsc live in Data/Sound*)
    "data": ["Data", "Sound", "SoundXP1", "ArtArmies", "ArtEnvironment", "ArtGermanEF", "ArtSovietEF", "ArtAEF",
             "ArtAEFSkins", "ArtWestGerman", "SoundXP2", "ArtBritish"],
    "sound_high": ["SoundHigh", "SoundHighXP1", "SoundHighXP2"],
    "sound_low": ["SoundLow", "SoundLowXP1", "SoundLowXP2"],
}


def suggest(word, names):
    close = difflib.get_close_matches(word.lower(), [n.lower() for n in names], n=3, cutoff=0.6)
    return f" - did you mean {', '.join(close)}?" if close else ""


def kind_of(rel):
    """'attrib\\sbps\\races\\...' -> 'sbps'."""
    return rel.split("\\")[1].lower()


def parse_rgd(data):
    if not data:   # 484 stock .rgd files are empty (name-only entries), 2026-10-04
        rgd = rgd_parser.RgdFile()
        rgd.hash_table = rgd_parser.get_default_table()
        rgd.root = rgd_parser.RgdEntry(type_id=rgd_parser.DT_TABLE, value=[], name="GameData")
        return rgd
    return rgd_parser.RgdFile.parse(data)


def game_build(game_dir):
    """File version of RelicCoH2.exe, e.g. '4.0.24336.0' (Windows version resource)."""
    import ctypes
    from ctypes import wintypes
    path = os.path.join(game_dir, "RelicCoH2.exe")
    ver = ctypes.windll.version
    size = ver.GetFileVersionInfoSizeW(path, None)
    if not size:
        raise OSError(f"{path}: no version information")
    buf = ctypes.create_string_buffer(size)
    ver.GetFileVersionInfoW(path, 0, size, buf)
    p, n = ctypes.c_void_p(), wintypes.UINT()
    if not ver.VerQueryValueW(buf, "\\", ctypes.byref(p), ctypes.byref(n)):
        raise OSError(f"{path}: no fixed version information")
    info = ctypes.cast(p, ctypes.POINTER(ctypes.c_uint32 * 13)).contents   # VS_FIXEDFILEINFO
    ms, ls = info[2], info[3]
    return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"


_CACHE_NAME = re.compile(r"(.+-\d+(?:\.\d+)*)-v(\d+)\.json")   # '<kind>-<game build>-v<N>.json'


def write_cache(path, obj):
    """Write a stock-scan cache file atomically (beside it, then swap in: a cancelled scan never leaves a
    half file), then delete the other -v<N> copies of the same kind and game build - they are dead."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f)
    os.replace(tmp, path)
    folder, name = os.path.split(path)
    m = _CACHE_NAME.fullmatch(name)
    if not m:
        return
    for other in os.listdir(folder or "."):
        o = _CACHE_NAME.fullmatch(other)
        if o and o.group(1) == m.group(1) and other != name:
            try:
                os.remove(os.path.join(folder, other))
            except OSError:
                pass   # in use by another process: left for the next write


class StockFS:
    def __init__(self, game_dir):
        self.archive_dir = os.path.join(game_dir, "CoH2", "Archives")
        if not os.path.isdir(self.archive_dir):
            raise FileNotFoundError(f"{self.archive_dir}: no CoH2\\Archives folder")
        self._index = {}
        self._data_offset = {}

    def _path(self, archive):
        return os.path.join(self.archive_dir, archive + ".sga")

    def index(self, archive):
        """{lower-case rel path: (rel path, file entry)} of one archive (read once)."""
        if archive not in self._index:
            with open(self._path(archive), "rb") as f:
                hdr = read_header(f)
                parsed = read_data_header(f, hdr)
            self._data_offset[archive] = hdr["data_offset"]
            self._index[archive] = {rel.lower(): (rel, entry)
                                    for rel, entry in zip(build_file_paths(parsed), parsed["files"])}
        return self._index[archive]

    def read(self, archive, rel):
        hit = self.index(archive).get(rel.lower())
        if hit is None:
            raise KeyError(f"{archive}.sga has no {rel}")
        with open(self._path(archive), "rb") as f:
            return extract_file(f, hit[1], self._data_offset[archive])

    def read_group(self, group, rel):
        for archive in reversed(GROUP_ARCHIVES[group]):
            if rel.lower() in self.index(archive):
                return self.read(archive, rel)
        raise KeyError(f"no {rel} in the {group} archives")

    def has(self, group, rel):
        return any(rel.lower() in self.index(a) for a in GROUP_ARCHIVES[group])

    def names(self, group, folder):
        """{rel: archive} of the files directly in folder (any case); a later archive wins."""
        folder = folder.lower().rstrip("\\")
        found = {}
        for archive in GROUP_ARCHIVES[group]:
            for low, (rel, _) in self.index(archive).items():
                if ntpath.dirname(low) == folder:
                    found[low] = (rel, archive)
        return dict(found.values())


class Blueprints:
    """Stock blueprints (attrib\\<type>\\...\\<name>.rgd), found by name or path."""

    def __init__(self, fs):
        self.fs = fs
        self.by_name = {}
        for low, (rel, _) in fs.index("AttribArchive").items():
            if low.endswith(".rgd"):
                self.by_name.setdefault(ntpath.basename(low)[:-4], []).append(rel)

    def find(self, ref):
        """Rel path of a stock blueprint, given as a bare name ('conscript_squad_mp') or a path
        under attrib ('sbps/races/soviet/soldiers/conscript_squad/conscript_squad_mp')."""
        r = ref.replace("/", "\\").strip("\\").lower()
        if r.endswith(".rgd"):
            r = r[:-4]
        if "\\" in r:
            if not r.startswith("attrib\\"):
                r = "attrib\\" + r
            hit = self.fs.index("AttribArchive").get(r + ".rgd")
            if hit:
                return hit[0]
            raise LookupError(f"no stock blueprint '{ref}'" + suggest(ntpath.basename(r), self.by_name))
        hits = self.by_name.get(r, [])
        if len(hits) == 1:
            return hits[0]
        if not hits:
            raise LookupError(f"no stock blueprint '{ref}'" + suggest(r, self.by_name))
        raise LookupError(f"'{ref}' names {len(hits)} stock blueprints ({', '.join(hits)}); use the path form")

    def exists(self, kind, name):
        return any(kind_of(rel) == kind for rel in self.by_name.get(name.lower(), []))

    def load(self, rel):
        return parse_rgd(self.fs.read("AttribArchive", rel))
