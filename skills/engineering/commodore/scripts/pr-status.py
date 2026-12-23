#!/usr/bin/env python3
"""usage: pr-status.py [--watch] <PR URL>... (a line per PR: URL first, `failing:` and `pending:` check names)"""

import sys

# A code no contract uses, so no test passes against the stub.
NOT_WRITTEN = 70

if __name__ == "__main__":
    sys.exit(NOT_WRITTEN)
