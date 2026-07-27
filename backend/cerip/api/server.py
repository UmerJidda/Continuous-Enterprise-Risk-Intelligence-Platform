"""
Development server entry point.

Run:
    python -m cerip.api.server
or:
    uvicorn cerip.api.server:app --reload --port 8000
"""

import uvicorn

from cerip.api.app import create_app

app = create_app()

if __name__ == "__main__":
    uvicorn.run("cerip.api.server:app", host="0.0.0.0", port=8000, reload=True)
