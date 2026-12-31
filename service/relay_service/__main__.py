"""Module entry point: serve, or run the live workload."""

from __future__ import annotations

import sys

from relay_service.http_service import serve
from relay_service.workload import main as workload_main


def main(argv: list[str] | None = None) -> int:
    """Dispatch on the first argument: serve or workload."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "workload":
        return workload_main()
    serve()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
