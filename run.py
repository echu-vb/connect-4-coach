"""Windows-friendly launcher for the Connect 4 Coach local web app."""

from __future__ import annotations

import uvicorn


def main() -> None:
    print("Connect 4 Coach running at http://127.0.0.1:8000")
    uvicorn.run("backend.api:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
