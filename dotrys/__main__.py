"""Run with `uv run dotrys` or `python -m dotrys`."""

import argparse
import sys

import uvicorn

from . import __version__


def _run_worker(module: str) -> None:
    if module == "media_worker":
        from .media_worker import main as worker_main
    elif module == "catalog_worker":
        from .catalog_worker import main as worker_main
    else:
        raise SystemExit(f"Unknown internal worker: {module}")
    worker_main()


def main() -> None:
    if len(sys.argv) >= 3 and sys.argv[1] == "--worker":
        _run_worker(sys.argv[2])
        return
    parser = argparse.ArgumentParser(description="Dotrys — your downloads, under control")
    parser.add_argument("--host", default="127.0.0.1", choices=["127.0.0.1", "::1", "0.0.0.0"],
                        help="Bind address. 0.0.0.0 is for isolated containers only.")
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    if args.host == "0.0.0.0":
        print("WARNING: no remote-user authentication. Publish container ports to loopback only.")
    from .app import create_app
    uvicorn.run(create_app(), host=args.host, port=args.port, access_log=False, workers=1)


if __name__ == "__main__":
    main()
