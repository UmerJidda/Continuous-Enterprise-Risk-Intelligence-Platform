"""
Entry point for  python -m cerip  commands.

  python -m cerip discover gcp --project-id ...   # discovery CLI (Phase 1B)
  python -m cerip serve                           # web server  (Phase 1.5A)
"""

from __future__ import annotations

import sys


def main() -> int:
    args = sys.argv[1:]
    if args and args[0] == "serve":
        import uvicorn
        from cerip.api.app import create_app

        app = create_app()
        port = 8000
        for i, a in enumerate(args):
            if a in ("--port", "-p") and i + 1 < len(args):
                port = int(args[i + 1])
        uvicorn.run(app, host="0.0.0.0", port=port, reload=False)
        return 0

    from cerip.discovery.cli import main as discovery_main

    return discovery_main()


sys.exit(main())
