#!/usr/bin/env python3
"""deid-guard engine entry point. Standard library only, Python 3.8+."""
import os
import sys

# Keep this check in syntax every Python 3 parses: it runs before deidlib, which needs 3.8.
if sys.version_info < (3, 8):
    import json
    found = "Python %s at %s" % (".".join(str(n) for n in sys.version_info[:3]), sys.executable)
    sys.stdout.write(json.dumps({"error": "deid-guard needs Python 3.8 or later, and this is " + found}) + "\n")
    sys.exit(1)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from deidlib.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
