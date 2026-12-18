"""Serve the Gemini capsule (built by gemini_build.py) with Jetforce.

    python gemini_serve.py --hostnames hagen.rip,jackhagen.org \\
        --cert /tls/cert.pem --key /tls/key.pem [--dir gemini] [--host 0.0.0.0] [--port 1965]

Jetforce's own `jetforce` command answers for exactly one hostname and refuses
the rest (status 53); this answers for every name in --hostnames. It also
refuses to start without the certificate, where `jetforce` would quietly make
a throwaway one: Gemini clients pin the first certificate they see, so a new
one on every restart would warn every returning visitor.
"""

import argparse
import os
import sys

from jetforce import GeminiServer, StaticDirectoryApplication
from jetforce.app.base import RoutePattern


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--hostnames", required=True,
                        help="comma-separated names to answer for; the first is the primary")
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--dir", default="gemini")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=1965)
    args = parser.parse_args()

    hostnames = [h.strip().lower() for h in args.hostnames.split(",") if h.strip()]
    if not hostnames:
        sys.exit("gemini_serve: --hostnames is empty")
    for path in (args.cert, args.key):
        if not os.access(path, os.R_OK):
            sys.exit(f"gemini_serve: can't read {path}")

    app = StaticDirectoryApplication(root_directory=args.dir, default_lang="en")
    # The default route only matches the server's own hostname; add the rest.
    for name in hostnames[1:]:
        app.routes.append((RoutePattern(hostname=name), app.serve_static_file))

    GeminiServer(
        app,
        host=args.host,
        port=args.port,
        hostname=hostnames[0],
        certfile=args.cert,
        keyfile=args.key,
    ).run()


if __name__ == "__main__":
    main()
