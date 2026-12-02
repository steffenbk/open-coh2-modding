"""Entry of the frozen engine (packaging/coh2mod.spec): the same as `python -m coh2mod`."""
import sys

from coh2mod.cli import main

if __name__ == "__main__":
    sys.exit(main())
