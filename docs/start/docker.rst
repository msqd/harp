Docker & Docker Compose
=======================

A ready-to-use image is published on two registries, with the same tags:

- Docker Hub: `makersquad/harp-proxy <https://hub.docker.com/r/makersquad/harp-proxy>`_.
- GitHub Container Registry (GHCR): `ghcr.io/msqd/harp <https://github.com/msqd/harp/pkgs/container/harp>`_. Use it if
  you hit Docker Hub rate limits, or need to verify the image (see :ref:`docker-verify`).


Download the image
::::::::::::::::::

To download the latest stable version, use:

.. code-block:: shell

    docker image pull makersquad/harp-proxy

or, from GHCR:

.. code-block:: shell

    docker image pull ghcr.io/msqd/harp

Published tags, on both registries:

- ``X.Y.Z`` and ``X.Y`` for stable releases.
- ``X`` for the highest stable release of that major, and ``latest`` for the highest stable release overall: a patch
  release on an older line (e.g. ``0.11.1`` once ``0.12.0`` is out) does not move them.
- ``X.Y.Z-rcN`` (or any other pre-release suffix) for pre-releases, exact tag only.
- ``unstable`` for the latest commit of the ``main`` branch.
- ``X.Y-git`` for the latest commit of a version branch (e.g. ``0.11-git``).

The image runs as a non-root user (uid 1000). It has no init process: its entrypoint, ``harp-proxy``, runs as PID 1 and
stops cleanly on ``SIGTERM``, which is how the :doc:`Helm chart <helm>` runs it. The examples below add
``docker run --init``, a minimal init process that also reaps any orphaned child process.

The image installs the ``argon2``, ``postgresql`` and ``sentry`` extras, so ``dashboard.auth.algorithm: argon2`` and
PostgreSQL storage work out of the box. It has no pip and no package manager (no ``apt``, ``dpkg`` or ``perl``), and none of the mount, login and ``util-linux``
tools: they carry most of the base image's unfixed vulnerabilities and HARP never runs them. Anything else needs a derived
image that installs it in a builder stage and copies the result over. To debug a running container, see :ref:`docker-debug`.


Start a proxy
:::::::::::::

For a test run, you can:

.. code-block:: shell

    docker run --init -it --rm -p 4000-4100:4000-4100 makersquad/harp-proxy server

This will start the proxy using the default settings (in memory sqlite storage, for development only) and by default, the dashboard will be
available at http://localhost:4080.

.. _docker-dashboard-login:

The dashboard requires a login. Without ``dashboard.auth`` configured, HARP generates a password for the ``admin`` user at each start and
prints it once in the container logs:

.. code-block:: shell

    docker logs <container> 2>&1 | grep "Dashboard login"

The password changes every time the container starts. To choose your own users, add ``dashboard.auth`` to your
configuration file (see :doc:`/apps/dashboard/index`), for example with a hashed password:

.. code-block:: yaml

    dashboard:
      auth:
        type: basic
        algorithm: pbkdf2_sha256
        users:
          admin:
            password: "<hash>"

To serve the dashboard without any authentication, pass ``--set dashboard.auth.type=none``: HARP then logs a warning at every start,
as anyone reaching the port can read the proxied traffic.

Without configured endpoints, no traffic can be proxied yet.

Stop this container and run another with a remote endpoint setup:

.. code-block:: shell

    docker run --init -it --rm -p 4000-4100:4000-4100 makersquad/harp-proxy server --endpoint httpbin=4000:http://httpbin.org

This will start a container with an additional port that will proxy requests to `httpbin.org <http://httpbin.org>`_.

.. include:: _test_your_proxy.rst


Adding a configuration file
:::::::::::::::::::::::::::

If you want to add a simple configuration file, you can mount it in the default system location using docker.

First, create a configuration file (see :doc:`/operate/configure/index` for all configuration options):

.. code-block:: shell

    cat > harp.yaml <<EOF
    proxy:
      endpoints:
        - name: httpbin
          url: http://httpbin.org
          port: 4000
    EOF

Then run the container again, binding it to ``/etc/harp.yaml``:

.. code:: shell

    docker run --init -it --rm -p 4000-4100:4000-4100 --volume $(pwd)/harp.yaml:/etc/harp.yaml makersquad/harp-proxy server


.. _docker-host-service:

Reach a service running on the Docker host
::::::::::::::::::::::::::::::::::::::::::

Inside the container, ``localhost`` is the container itself, not your machine. An endpoint such as
``url: http://localhost:8000`` therefore fails with ``Service Unavailable (remote server unavailable)``, even though the
service runs fine on the host. Use one of the following, depending on your platform.

**Linux, with the host network.** The container shares the network of the host, so ``localhost`` is the host. Ports are
published by the host network: do not pass ``-p``.

.. code-block:: yaml

    proxy:
      endpoints:
        - name: local-api
          url: http://localhost:8000
          port: 4000

.. code-block:: shell

    docker run --init -it --rm --network host --volume $(pwd)/harp.yaml:/etc/harp.yaml makersquad/harp-proxy server

**Linux, with a bridge network.** Keep ``-p`` and map the name ``host.docker.internal`` to the host gateway with
``--add-host``:

.. code-block:: yaml

    proxy:
      endpoints:
        - name: local-api
          url: http://host.docker.internal:8000
          port: 4000

.. code-block:: shell

    docker run --init -it --rm -p 4000-4100:4000-4100 --add-host=host.docker.internal:host-gateway --volume $(pwd)/harp.yaml:/etc/harp.yaml makersquad/harp-proxy server

The service must listen on an address the bridge can reach (``0.0.0.0``, not only ``127.0.0.1``).

**Docker Desktop (macOS, Windows).** Containers run in a virtual machine, so ``--network host`` does not reach your
machine. Docker Desktop resolves ``host.docker.internal`` to the host out of the box, so the endpoint above works with the
usual ``-p`` and no ``--add-host``:

.. code-block:: shell

    docker run --init -it --rm -p 4000-4100:4000-4100 --volume $(pwd)/harp.yaml:/etc/harp.yaml makersquad/harp-proxy server


Use docker compose
::::::::::::::::::

To add HARP to your `docker-compose.yml` file, first create a configuration file (see :doc:`/operate/configure/index` for all options):

.. code-block:: shell

    cat > harp.yaml <<EOF
    proxy:
      endpoints:
        - name: httpbin
          url: http://httpbin.org
          port: 4000
    storage:
      url: sqlite+aiosqlite:////data/harp.db
    EOF

Then add the following to your `docker-compose.yml` file:

.. code-block:: yaml

    services:
      harp:
        image: makersquad/harp-proxy
        command: server
        init: true
        volumes:
          - "./harp.yaml:/etc/harp.yaml"
          - "./harp-data:/data"
        ports:
          - 4000-4100:4000-4100

SQLite suits this development setup. For production, use PostgreSQL: see :ref:`docker-compose-postgresql`.

This example setup will bind two volumes: one for the local configuration file and one holding the SQLite database
(``storage.url`` in ``harp.yaml``). Without ``storage.url``, storage is in memory and nothing is written to the volume.
Create the ``harp-data`` directory before starting the container, owned by uid 1000 (the user inside the container),
otherwise the database cannot be created:

.. code-block:: shell

    mkdir harp-data && sudo chown 1000:1000 harp-data

Or use a named volume instead of the bind mount: the image ships ``/data`` owned by uid 1000, and Docker copies that
ownership into a new named volume, so there is nothing to create or ``chown``:

.. code-block:: yaml

    services:
      harp:
        image: makersquad/harp-proxy
        command: server
        init: true
        volumes:
          - "./harp.yaml:/etc/harp.yaml"
          - "harp-data:/data"
        ports:
          - 4000-4100:4000-4100

    volumes:
      harp-data:

The same works with ``docker run --volume harp-data:/data``.

Once you're ready, just start your service set:

.. code-block:: shell

    docker compose up

You'll be able to find the same setup as we previously described using docker by itself, but with the added benefit of
having a configuration file instead of passing all settings on the command line.

.. _docker-compose-postgresql:

Use docker compose with PostgreSQL
::::::::::::::::::::::::::::::::::

This setup runs HARP next to the official ``postgres`` image (pinned by tag and digest), both with a named volume. It
mounts the ``harp.yaml`` of the previous section: ``storage.url`` comes from the ``HARP_STORAGE__URL`` environment
variable (see :doc:`/operate/configure/index`), built from the database password, and overrides the one in the file.

.. literalinclude:: compose-postgresql.yml
    :language: yaml

Put the password in a ``.env`` file next to ``docker-compose.yml``, which compose reads by itself. Keep it out of version
control and use letters, digits and ``-._~`` only, as the password goes into the storage url as is:

.. code-block:: shell

    umask 077 && echo "POSTGRES_PASSWORD=$(openssl rand -hex 16)" > .env

Then start the set:

.. code-block:: shell

    docker compose up -d

HARP starts once PostgreSQL accepts connections (``pg_isready``), applies its migrations (``storage.migrate`` is on by
default) and reports ``healthy``. Without ``HARP_VERSION`` in ``.env``, the image is ``latest``: set it (for example
``HARP_VERSION=0.15.0``) to pin a release. The database lives in the ``postgres-data`` volume, so the transactions stay
listed after ``docker compose restart harp``. ``docker compose down -v`` deletes the volumes and the data.

Before using it in production:

- Pin ``HARP_VERSION`` to a release, and update the ``postgres`` image deliberately: a new major version needs a dump and
  restore.
- Use a strong, unique password, kept in a secret store rather than a file next to the compose file.
- Back up the ``postgres-data`` volume (for example with ``pg_dump``): the file has no backup.
- Set resource limits (``deploy.resources.limits``) on both services.
- Configure ``dashboard.auth`` (see :ref:`dashboard login <docker-dashboard-login>`) and publish only the ports you need.

.. _docker-health-check:

Health check
::::::::::::

The image reports its health by fetching ``/healthz`` on the dashboard port, ``4080``, which is bound even when no
endpoint is configured. If you disable the dashboard (``--disable dashboard``), nothing listens on 4080 and the
container would be reported ``unhealthy``: override the check to probe an endpoint port instead (here ``4000``), for
example in ``docker-compose.yml``:

.. code-block:: yaml

    services:
      harp:
        command: server --disable dashboard
        healthcheck:
          test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:4000/healthz', timeout=3)"]

With ``docker run``, pass the same command through ``--health-cmd``.

.. _docker-verify:

Verify what you run
:::::::::::::::::::

The release workflow signs a build provenance attestation and an SBOM attestation for each release image on GHCR (not
Docker Hub) and for each wheel published on PyPI. Verify them with the `GitHub CLI <https://cli.github.com/>`_
(``gh attestation verify`` needs a ``gh auth login``). Replace ``0.14.1`` with the version you run.

The image on GHCR, by tag:

.. code-block:: shell

    gh attestation verify oci://ghcr.io/msqd/harp:0.14.1 --repo msqd/harp

On success, the command exits with status 0 and, in a terminal, prints:

.. code-block:: text

    Loaded digest sha256:c0cf66e220b1a5d7f0cbf66e537c71f69064bd7e9676bab1d789d207bdb239ed for oci://ghcr.io/msqd/harp:0.14.1
    Loaded 1 attestation from GitHub API

    The following policy criteria will be enforced:
    - Predicate type must match:................ https://slsa.dev/provenance/v1
    - Source Repository Owner URI must match:... https://github.com/msqd
    - Source Repository URI must match:......... https://github.com/msqd/harp
    - Subject Alternative Name must match regex: (?i)^https://github\.com/msqd/harp/
    - OIDC Issuer must match:................... https://token.actions.githubusercontent.com

    ✓ Verification succeeded!

    The following 1 attestation matched the policy criteria

    - Attestation #1
      - Build repo:..... msqd/harp
      - Build workflow:. .github/workflows/cicd.yml@refs/tags/0.14.1
      - Signer repo:.... msqd/harp
      - Signer workflow: .github/workflows/cicd.yml@refs/tags/0.14.1

The wheel, downloaded from PyPI:

.. code-block:: shell

    pip download harp-proxy==0.14.1 --no-deps
    gh attestation verify harp_proxy-0.14.1-py3-none-any.whl --repo msqd/harp

It prints the same report, with the digest of the wheel (``sha256:5a43dd94…`` for ``0.14.1``) and
``file://harp_proxy-0.14.1-py3-none-any.whl`` on the first line.

To check the SBOM attestation instead of the provenance, add ``--predicate-type https://cyclonedx.org/bom`` to either
command: the report is the same, with that predicate type.

.. note::

    Without a terminal (a script, a CI job), ``gh attestation verify`` prints nothing on success: rely on its exit
    status, which is not 0 when the verification fails.

PyPI also serves the wheel's provenance itself, at
``https://pypi.org/integrity/harp-proxy/<version>/<filename>/provenance``.

.. _docker-debug:

Debug a running container
:::::::::::::::::::::::::

With no package manager, a shell in the container cannot install ``curl``, ``strace`` or any other tool. ``docker exec``
still gives you ``bash``, ``python`` and coreutils. For more, attach a throwaway container carrying your tools to the
running one, sharing its process and network namespaces:

.. code-block:: shell

    docker run --rm -it --pid=container:<container> --network=container:<container> nicolaka/netshoot

On Kubernetes, an ephemeral debug container does the same:

.. code-block:: shell

    kubectl debug -it <pod> --image=nicolaka/netshoot --target=harp-proxy

.. include:: _next_steps.rst
