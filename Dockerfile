# Pinned by digest, bumped by Dependabot (docker ecosystem). Keep the tag next to the digest.
# The image runs Python 3.14, one minor below the newest supported one (3.15, see requires-python): CI tests 3.13, 3.14 and 3.15, and `.python-version` pins 3.13 for
# development. Move the image to 3.15 once its base is available and vetted.
FROM python:3.14-slim@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76 AS builder

# dist/ holds the CI wheel and constraints.txt, the runtime lock exported by `bin/check_docker_lock.py export`:
# the image installs the versions CI tested, not the newest in the wheel's ranges.
COPY dist/*.whl dist/constraints.txt /tmp/wheels/

RUN pip install --no-cache-dir --prefix=/install -c /tmp/wheels/constraints.txt "harp-proxy[argon2,postgresql,sentry] @ file://$(ls /tmp/wheels/*.whl)"


FROM python:3.14-slim@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76

WORKDIR /app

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

# Strip what HARP never runs: the package manager, the util-linux family and login (mount, su, uuidgen...), perl, the
# terminal and login libraries. They carry most of the image's unfixed vulnerabilities and nothing executes them. Python
# modules and coreutils tools (who, users, pinky) linking a stripped library go with it. Kept: libc, OpenSSL, libsqlite3-0 (Python's sqlite3, the default storage), coreutils
# and the shell, with the libraries they link (bin/check_docker_stripped fails on any unresolved one).
# The package list lives in /var/lib/dpkg/status so scanners still see what ships, but dpkg itself goes, last.
RUN set -eux; \
    rm -f /usr/local/lib/python3.14/lib-dynload/_uuid.*.so /usr/local/lib/python3.14/lib-dynload/_curses*.so /usr/local/lib/python3.14/lib-dynload/_tkinter.*.so; \
    rm -f /usr/bin/pinky /usr/bin/users /usr/bin/who; \
    dpkg --purge --force-all \
        apt libapt-pkg7.0 sqv debian-archive-keyring debconf adduser passwd login login.defs \
        util-linux mount bsdutils sysvinit-utils hostname \
        libmount1 libblkid1 libsmartcols1 liblastlog2-2 libuuid1 \
        libsystemd0 libudev1 ncurses-bin ncurses-base libncursesw6 \
        libpam-runtime libpam-modules libpam-modules-bin libpam0g libaudit1 libaudit-common libsemanage2 libsemanage-common libsepol2 libcap-ng0 libseccomp2 \
        perl-base; \
    dpkg --purge --force-all dpkg; \
    rm -rf /var/lib/apt /var/cache/apt /etc/apt /var/cache/debconf /var/log/apt /var/log/dpkg.log /var/log/alternatives.log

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
