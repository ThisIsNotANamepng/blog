"""Build the Gemini capsule, serve it with Jetforce, and crawl it.

    python gemini_check.py

Run it from a venv that has requirments.txt installed (Jetforce included).
It builds into a temporary directory, starts gemini_serve.py over TLS with a
throwaway self-signed certificate (the way deploy/update.sh runs it, just on
localhost), then follows every link inside the capsule from the index and
fails if any page is missing, isn't gemtext, or is never linked to. It also
checks a second hostname is served and an unknown one refused, and scans the
gemtext for markdown that didn't convert.
"""

import os
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.parse
from urllib.parse import unquote, urljoin, urlsplit

# urljoin only resolves relative links for schemes it knows about.
urllib.parse.uses_relative.append("gemini")
urllib.parse.uses_netloc.append("gemini")

HOST = "localhost"
# Stands in for the capsule's other domains.
ALIAS = "alias.localhost"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_cert(directory):
    cert = os.path.join(directory, "cert.pem")
    key = os.path.join(directory, "key.pem")
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
         "-days", "1", "-nodes", "-subj", f"/CN={HOST}",
         "-keyout", key, "-out", cert],
        check=True, capture_output=True,
    )
    return cert, key


def fetch(port, url):
    """One Gemini request. Returns (status, meta, body)."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # TOFU: any certificate is fine here
    with socket.create_connection(("127.0.0.1", port), timeout=10) as raw:
        with ctx.wrap_socket(raw, server_hostname=HOST) as s:
            s.sendall((url + "\r\n").encode("utf-8"))
            data = b""
            while chunk := s.recv(65536):
                data += chunk
    header, _, body = data.partition(b"\r\n")
    status, _, meta = header.decode("utf-8").partition(" ")
    return status, meta, body.decode("utf-8", "replace")


def wait_for(port, proc):
    for _ in range(100):
        if proc.poll() is not None:
            raise SystemExit("jetforce exited before it started listening")
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            return
        except OSError:
            time.sleep(0.1)
    raise SystemExit("jetforce never started listening")


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "gemini")
        subprocess.run([sys.executable, "gemini_build.py", out], cwd=here, check=True)
        cert, key = make_cert(tmp)
        port = free_port()
        proc = subprocess.Popen(
            [sys.executable, "gemini_serve.py", "--host", "127.0.0.1", "--port", str(port),
             "--hostnames", f"{HOST},{ALIAS}", "--dir", out, "--cert", cert, "--key", key],
            cwd=here, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            wait_for(port, proc)
            problems = crawl(port, out)
            problems += check_hostnames(port)
            problems += lint(out)
        finally:
            proc.terminate()
            proc.wait()

    for p in problems:
        print("FAIL", p)
    if problems:
        raise SystemExit(1)
    print("gemini: every page served and linked")


def crawl(port, out):
    base = f"gemini://{HOST}:{port}/"
    seen, queue, problems = set(), [base], []
    while queue:
        url = queue.pop()
        path = unquote(urlsplit(url).path) or "/"
        if path in seen:
            continue
        seen.add(path)
        status, meta, body = fetch(port, url)
        if status != "20" or not meta.startswith("text/gemini"):
            problems.append(f"{path}: {status} {meta}")
            continue
        for line in body.split("\n"):
            if not line.startswith("=>"):
                continue
            target = line[2:].strip().split(maxsplit=1)[0]
            absolute = urljoin(url, target)
            parts = urlsplit(absolute)
            if parts.scheme == "gemini" and parts.hostname == HOST:
                queue.append(absolute)

    # Every published article should have become a page.
    here = os.path.dirname(os.path.abspath(__file__))
    for f in os.listdir(os.path.join(here, "articles")):
        if f.endswith(".md") and not os.path.isfile(os.path.join(out, "articles", f[:-3] + ".gmi")):
            problems.append(f"articles/{f}: no gemtext page was generated")

    # Every generated page should be reachable from the index.
    for root, _, files in os.walk(out):
        for f in files:
            rel = "/" + os.path.relpath(os.path.join(root, f), out)
            if rel == "/index.gmi":
                continue
            if rel not in seen:
                problems.append(f"{rel}: nothing links to it")
    return problems


def check_hostnames(port):
    problems = []
    status, meta, _ = fetch(port, f"gemini://{ALIAS}:{port}/")
    if status != "20":
        problems.append(f"second hostname {ALIAS}: {status} {meta}")
    status, meta, _ = fetch(port, f"gemini://unknown.example:{port}/")
    if status != "53":
        problems.append(f"unknown hostname should be refused with 53, got {status} {meta}")
    return problems


# Signs that markdown or site links survived the conversion.
LEFTOVERS = [
    (re.compile(r"\]\("), "unconverted markdown link"),
    (re.compile(r"^=> /(?!articles/|tag/|pseudo_resume\.gmi|\s|$)"), "site link not rewritten"),
    (re.compile(r"^\s+[*-] "), "indented list item"),
    (re.compile(r"^####"), "heading deeper than ###"),
]


def lint(out):
    problems = []
    for root, _, files in os.walk(out):
        for f in files:
            path = os.path.join(root, f)
            rel = "/" + os.path.relpath(path, out)
            in_pre = False
            with open(path, encoding="utf-8") as fh:
                for n, line in enumerate(fh, 1):
                    if line.startswith("```"):
                        in_pre = not in_pre
                        continue
                    if in_pre:
                        continue
                    for pattern, what in LEFTOVERS:
                        if pattern.search(line):
                            problems.append(f"{rel}:{n}: {what}: {line.strip()[:80]}")
    return problems


if __name__ == "__main__":
    main()
