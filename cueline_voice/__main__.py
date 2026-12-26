import sys
from pathlib import Path

if not __package__:  # started by path: -I keeps the program folder out of the import path
    # At the end: a file in the program folder must not replace a module of Python.
    sys.path.append(str(Path(__file__).resolve().parent.parent))

from cueline_voice.cli import main

if __name__ == "__main__":
    sys.exit(main())
