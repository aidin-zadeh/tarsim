"""Run the local Tarsim API during early prototype development."""

import uvicorn


def main() -> None:
    uvicorn.run("tarsim.api:app", host="127.0.0.1", port=8765, reload=False)


if __name__ == "__main__":
    main()
