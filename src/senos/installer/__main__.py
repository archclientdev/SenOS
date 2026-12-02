"""Allow ``python -m senos.installer``."""

import sys

from senos.installer.cli import main

sys.exit(main())
