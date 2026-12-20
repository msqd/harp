# Pinned by digest, bumped by Dependabot (docker ecosystem). Keep the tag next to the digest.
# The image runs Python 3.14, one minor below the newest supported one (3.15, see requires-python): CI tests 3.13, 3.14 and 3.15, and `.python-version` pins 3.13 for
# development. Move the image to 3.15 once its base is available and vetted.
FROM python:3.14-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 AS builder

# dist/ holds the CI wheel and constraints.txt, the runtime lock exported by `bin/check_docker_lock.py export`:
# the image installs the versions CI tested, not the newest in the wheel's ranges.
COPY dist/*.whl dist/constraints.txt /tmp/wheels/

RUN pip install --no-cache-dir --prefix=/install -c /tmp/wheels/constraints.txt "harp-proxy[argon2,postgresql,sentry] @ file://$(ls /tmp/wheels/*.whl)"


FROM python:3.14-slim@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604

WORKDIR /app

# zlib1g, libzstd1 and OpenSSL are fixed in Debian (CVE-2026-76844, CVE-2026-85091, CVE-2026-124851; OpenSSL CVE-2026-107494, CVE-2026-124709)
# but not yet in the python:3.14-slim base. Drop this step once the pinned base ships zlib1g >= 1:1.3.dfsg+really1.3.1-1+deb13u1,
# libzstd1 >= 1.5.7+dfsg-1+deb13u1 and libssl3t64 >= 3.5.10-1~deb13u1 (Trivy scan passes without it).
# Same for glibc (CVE-2026-136270) and shadow (CVE-2026-150246): drop libc-bin and libc6 once the base ships >= 2.41-12+deb13u6,
# login.defs and passwd once it ships >= 1:4.17.5-0+deb13u1.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends --only-upgrade zlib1g libzstd1 libssl3t64 openssl openssl-provider-legacy libc-bin libc6 login.defs passwd \
    && rm -rf /var/lib/apt/lists/*

# The runtime image installs nothing: no package manager left behind.
RUN pip uninstall --yes pip setuptools wheel 2>/dev/null; \
    rm -f /usr/local/bin/pip /usr/local/bin/pip3 /usr/local/bin/pip3.* ; \
    ! python -m pip --version

COPY --from=builder /install /usr/local

# Create non-root user and set up shell aliases. /data is owned by it, so a named volume mounted there is writable.
RUN useradd -m -u 1000 harp && \
    mkdir /data && chown -R harp:harp /app /data && \
    echo 'alias l="ls -lsah"' >> /home/harp/.bashrc && \
    echo 'alias cdproject="cd /app"' >> /home/harp/.bashrc && \
    echo 'alias cdharp="cd \$(python -c \"import harp; print(harp.__path__[0])\")"' >> /home/harp/.bashrc && \
    echo 'alias cdapps="cd \$(python -c \"import harp_apps; print(harp_apps.__path__[0])\")"' >> /home/harp/.bashrc

USER harp

# Tells the update check which install hint to give.
ENV HARP_DISTRIBUTION=docker

# Machine-readable logs: one JSON object per line.
ENV LOGGING_FORMAT=json

EXPOSE 4000-4999

# /healthz answers on every bound port: the dashboard port is the one bound without any endpoint configured.
# Override the check when the dashboard is disabled (docs/start/docker.rst).
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:4080/healthz', timeout=3)"]

# No init process in the image: harp-proxy runs as PID 1 and stops on SIGTERM (the Helm chart runs it so).
# `docker run --init` adds one.
ENTRYPOINT ["harp-proxy"]
CMD ["--help"]
