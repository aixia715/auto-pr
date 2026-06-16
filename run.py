#!/usr/bin/env python3
import sys
from auto_pr.orchestrator import run

if __name__ == "__main__":
    dry_run = "--dry-run" in sys.argv[1:]
    run(dry_run=dry_run)
