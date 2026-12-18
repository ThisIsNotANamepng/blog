#!/bin/sh
# Runs on the VPS from cron. Pulls the newest image from Docker Hub and, if it
# differs from what's running, replaces the containers. Nothing on GitHub needs
# access to the VPS.
#
# One image, two containers:
#   personal-website         gunicorn, the website, behind Caddy
#   personal-website-gemini  gemini_serve.py (Jetforce), the Gemini capsule, on 1965
#
# Install (rootful podman, so it all runs from root's crontab):
#   sudo mkdir -p /opt/personal-website
#   sudo cp update.sh /opt/personal-website/ && sudo chmod +x /opt/personal-website/update.sh
#   sudo systemctl enable --now podman-restart.service   # start the site after a reboot
#   sudo crontab -e
#   */10 * * * * flock -n /tmp/personal-website-update.lock /opt/personal-website/update.sh >> /root/personal-website-update.log 2>&1
#
# Gemini certificate, once. Gemini clients trust the first certificate they
# see and warn if it ever changes, so make one that lasts, keep it here outside
# the image (the image is public), and back it up. List every name in
# GEMINI_HOSTNAMES below in subjectAltName:
#   sudo mkdir -p /opt/personal-website/gemini-tls && cd /opt/personal-website/gemini-tls
#   sudo openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
#       -days 36500 -subj "/CN=hagen.rip" -addext "subjectAltName=DNS:hagen.rip" \
#       -keyout key.pem -out cert.pem
#   # The container runs as uid/gid 1965 (fixed in the Dockerfile), which must read them:
#   sudo chown 1965:1965 key.pem cert.pem && sudo chmod 400 key.pem && sudo chmod 444 cert.pem
#   sudo chmod 755 /opt/personal-website/gemini-tls
# Then open 1965/tcp in the VPS provider's firewall, if it has one.
set -eu

# Fully qualified: podman won't guess a registry for a short name without a TTY
IMAGE="docker.io/ilikecontainers/personal-website:latest"
NAME="personal-website"
GEMINI_NAME="personal-website-gemini"
# Names the capsule answers for, primary first; others get "53 proxy refused".
# Keep in step with the certificate's subjectAltName.
GEMINI_HOSTNAMES="hagen.rip"
GEMINI_TLS="/opt/personal-website/gemini-tls"

# The app listens on 5000 inside the container and reads /stats.txt at startup.
# Bound to localhost only: Caddy is the public entry point, and published
# container ports go around ufw.
run_web() {
    podman run -d \
        --name "$NAME" \
        --restart always \
        -p 127.0.0.1:5000:5000 \
        -v /stats.txt:/stats.txt:ro \
        "$IMAGE"
}

# Gemini has no proxy in front of it: Jetforce does its own TLS, so 1965 is
# published on every interface. Like any published port it goes around ufw.
run_gemini() {
    podman run -d \
        --name "$GEMINI_NAME" \
        --restart always \
        -p 1965:1965 \
        -v "$GEMINI_TLS:/tls:ro" \
        "$IMAGE" \
        /app/blog/.venv/bin/python gemini_serve.py \
            --host 0.0.0.0 --port 1965 \
            --hostnames "$GEMINI_HOSTNAMES" \
            --dir /app/blog/gemini \
            --cert /tls/cert.pem --key /tls/key.pem
}

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') $*"
}

# Replace container $1 using run function $2 unless it's already running the
# latest image. Empty "running" means missing or stopped, so those get fixed too.
deployed=0
ensure() {
    running=$(podman inspect -f '{{if .State.Running}}{{.Image}}{{end}}' "$1" 2>/dev/null || true)
    if [ "$latest" = "$running" ]; then
        return 0
    fi
    log "deploying $latest as $1"
    podman rm -f "$1" >/dev/null 2>&1 || true
    if ! "$2" >/dev/null; then
        log "starting $1 failed"
        return 1
    fi
    deployed=1
    # podman run -d succeeds even if the program dies at once (a bad key,
    # say), so give it a moment and look.
    sleep 5
    if [ "$(podman inspect -f '{{.State.Running}}' "$1" 2>/dev/null)" != "true" ]; then
        log "$1 exited right after starting:"
        podman logs --tail 20 "$1" 2>&1 | sed 's/^/    /'
        return 1
    fi
    log "deployed $1"
}

if ! podman pull -q "$IMAGE" >/dev/null; then
    log "pull failed, leaving the current containers running"
    exit 1
fi

latest=$(podman image inspect -f '{{.Id}}' "$IMAGE")

status=0
ensure "$NAME" run_web || status=1

if [ -r "$GEMINI_TLS/cert.pem" ] && [ -r "$GEMINI_TLS/key.pem" ]; then
    ensure "$GEMINI_NAME" run_gemini || status=1
else
    log "no certificate in $GEMINI_TLS, skipping the gemini capsule"
fi

# Drop the now-untagged previous image so the disk doesn't fill up
if [ "$deployed" = 1 ]; then
    podman image prune -f >/dev/null
fi
exit "$status"
