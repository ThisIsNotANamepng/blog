#!/bin/sh
# Build the image and check the Gemini container serves the capsule.
# Run from the repo root on a machine with podman:  sh deploy/test-gemini.sh
# Works with rootless or rootful podman. Cleans up after itself.
set -eu

IMAGE="localhost/pw:test"
NAME="gem-test"
PORT=1965

# Rootless podman maps uid 1965 into a user namespace; rootful uses it as is.
if [ "$(id -u)" = 0 ]; then as_ns=""; else as_ns="podman unshare"; fi

tls=$(mktemp -d)
cleanup() {
    podman rm -f "$NAME" >/dev/null 2>&1 || true
    $as_ns rm -rf "$tls"
}
trap cleanup EXIT

podman build -t "$IMAGE" .

openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
    -keyout "$tls/key.pem" -out "$tls/cert.pem" 2>/dev/null
$as_ns chown -R 1965:1965 "$tls"

podman run -d --name "$NAME" -p "$PORT:1965" -v "$tls:/tls:ro" "$IMAGE" \
    /app/blog/.venv/bin/python gemini_serve.py --hostnames localhost \
    --dir /app/blog/gemini --cert /tls/cert.pem --key /tls/key.pem >/dev/null
sleep 3

reply=$(printf 'gemini://localhost/\r\n' \
    | openssl s_client -quiet -connect "localhost:$PORT" -servername localhost 2>/dev/null \
    | head -3 || true)

echo "$reply"
case "$reply" in
    "20 text/gemini"*) echo "PASS: the gemini container serves the capsule" ;;
    *) echo "FAIL: unexpected reply; container logs:"; podman logs "$NAME"; exit 1 ;;
esac
