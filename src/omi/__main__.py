"""Allow the installed package to run as ``python -m omi``."""

from omi.cli import main

raise SystemExit(main())
