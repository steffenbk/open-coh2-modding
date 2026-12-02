class RecipeError(Exception):
    """A problem in a mod project. Names the file and line when known."""

    def __init__(self, msg, file=None, line=None):
        super().__init__(msg)
        self.msg, self.file, self.line = msg, file, line

    def __str__(self):
        if self.file and self.line:
            return f"{self.file}:{self.line}: {self.msg}"
        if self.file:
            return f"{self.file}: {self.msg}"
        return self.msg


class BuildFailed(Exception):
    """All problems found in one build; nothing was written."""

    def __init__(self, errors):
        super().__init__(f"{len(errors)} error(s)")
        self.errors = list(errors)


class CheckFailed(Exception):
    """The model check found errors; nothing was written. issues: checks.Issue list."""

    def __init__(self, issues):
        self.issues = list(issues)
        super().__init__(f"{sum(i.level == 'error' for i in self.issues)} error(s)")
