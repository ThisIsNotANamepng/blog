FROM docker.io/alpine:latest

# Install dependencies
RUN apk update
RUN apk add python3

# Create user and switch. Fixed ids: the gemini container reads its TLS key
# from the host, which has to be owned by this uid (see deploy/update.sh).
RUN addgroup -S -g 1965 appgroup && adduser -S -u 1965 appuser -G appgroup
WORKDIR /app/blog
RUN chown appuser:appgroup /app/blog
USER appuser

# Alpine's system Python is externally managed (PEP 668), so pip can't
# install into it. A venv sidesteps that and needs no py-pip/ensurepip.
RUN python3 -m venv /app/blog/.venv

# Requirements first so code/article edits don't redo the pip install
COPY --chown=appuser:appgroup requirments.txt .
RUN /app/blog/.venv/bin/pip install -r requirments.txt

# Build from the local checkout (articles included). See .dockerignore.
COPY --chown=appuser:appgroup . .

# The Gemini capsule is static gemtext generated from the same sources. The
# gemini container (deploy/update.sh) serves it with Jetforce on 1965.
RUN /app/blog/.venv/bin/python gemini_build.py /app/blog/gemini

# There's no .git in the image, so main.py reads the commit hash from here.
# Pass it with: --build-arg GIT_COMMIT=$(git rev-parse --short HEAD)
ARG GIT_COMMIT
ENV GIT_COMMIT=$GIT_COMMIT

EXPOSE 5000 1965

CMD ["/app/blog/.venv/bin/python", "-m", "gunicorn", "--bind", "0.0.0.0:5000", "--workers", "3", "--access-logfile", "-", "main:app"]
