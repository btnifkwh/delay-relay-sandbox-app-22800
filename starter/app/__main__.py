"""Module entry point delegating to the workload command."""

from app.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
