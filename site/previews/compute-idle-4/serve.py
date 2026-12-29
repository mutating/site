"""Serve the isolated Hugo build to local browser previews and Playwright."""

import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Preview(ThreadingHTTPServer):
    # Each browser opens multiple parallel connections for styles, scripts and the grid.
    request_queue_size = 128


if __name__ == "__main__":
    directory = Path(sys.argv[1]).resolve(strict=True)
    if not (directory / "idle" / "index.html").is_file():
        sys.exit("Build the idle preview before starting the local server.")
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 18376
    handler = partial(SimpleHTTPRequestHandler, directory=str(directory))
    with Preview(("127.0.0.1", port), handler) as server:
        server.serve_forever()
