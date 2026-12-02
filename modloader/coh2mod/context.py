"""State shared by the parts during one build."""
from .errors import RecipeError
from .stock import parse_rgd


class Context:
    def __init__(self, project, fs, bps, lock):
        self.project, self.fs, self.bps, self.lock = project, fs, bps, lock
        self.attrib = {}
        self.made = {}
        self.data = {"common": {}, "art_high": {}, "art_low": {}, "sound_high": {}, "sound_low": {}}
        self.ucs = {}
        self.icons = {}
        self.errors = []
        self.warnings = []            # (recipe, msg): built anyway, shown in the build report and Check mod
        self.report = []
        self.cache = {}
        self.server_items = []        # [commander.*] server item ids: {"id", "name", "copy_of"} (2e)

    def find(self, ref):
        """Rel path of a blueprint this mod made (by key) or of a stock one (LookupError)."""
        hit = self.made.get(ref.lower())
        return hit if hit else self.bps.find(ref)

    def load(self, rel):
        """A fresh copy: this mod's current version of rel if it has one, else stock."""
        if rel in self.attrib:
            return parse_rgd(self.attrib[rel].to_bytes())
        return self.bps.load(rel)

    def rgd(self, recipe):
        return self.attrib[self.made[recipe.key.lower()]]

    def warn(self, recipe, msg):
        self.warnings.append((recipe, msg))
        self.report.insert(0, f"WARNING {recipe.key}: {msg}")

    def error(self, recipe, msg, needle=None):
        line = recipe.line_of(needle) if needle is not None else recipe.line
        self.errors.append(RecipeError(msg, recipe.file, line))
