"""Allows ``python -m things_sync``."""

from __future__ import annotations

import sys

from things_sync.cli import main

if __name__ == "__main__":
    sys.exit(main())
