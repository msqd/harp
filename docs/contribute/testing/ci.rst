Continuous integration
======================

This guide explains how HARP's GitHub Actions CI/CD pipeline works and how to troubleshoot failures.

Overview
--------

HARP uses GitHub Actions for continuous integration. The CI pipeline is defined in ``.github/workflows/cicd.yml`` and runs automatically on:

* Every pull request (a new push to the pull request cancels its outdated run)
* Every push to ``main`` and to a version line (``X.Y``, e.g. ``0.13``)
* Semantic version tags (e.g., ``0.9.0``, ``0.9.0-rc1``)
* A nightly schedule (02:23 UTC) and manual dispatch

Pushes to other branches do not run CI until a pull request is opened. Runs on ``main``, version lines, tags, the schedule and manual dispatch are never cancelled.

The pipeline consists of multiple jobs that run in parallel to provide fast feedback.

Python versions
^^^^^^^^^^^^^^^

The jobs matrixed on Python run on 3.13 only for a pull request. ``main`` and version line pushes, tags, the nightly schedule and manual runs run 3.13, 3.14 and 3.15. The nightly run never pushes a Docker image.

CI jobs
-------

Test jobs
^^^^^^^^^

All test jobs run directly on the runner using ``uv`` (no Docker containers):

**test-backend-core**
  Tests the core ``harp/`` directory

  * Runs ``uv run pytest harp -n auto -m 'not subprocess'``
  * Uses parallel execution (``-n auto``)
  * Skips subprocess-marked tests (run by ``test-backend-subprocess``)
  * Python matrix (see above)

**test-backend-apps**
  Tests the ``harp_apps/`` directory

  * Runs ``uv run pytest harp_apps -n 1 -m 'not subprocess'``
  * Single worker (``-n 1``) due to testcontainers
  * Includes tests for dashboard, proxy, storage, etc.
  * Python matrix (see above)

**test-backend-e2e**
  Tests the ``tests/`` directory (end-to-end tests)

  * Runs ``uv run pytest tests -n 1 -m 'not subprocess'``
  * Single worker (``-n 1``)
  * Tests complete workflows
  * Python matrix (see above)

**test-backend-subprocess**
  Runs the tests that spawn real processes (``uv run harp-proxy``, ``uvx harp-proxy``, ``python -m harp``, ``harp create project``)

  * Runs ``uv run pytest -m subprocess -n auto -v``
  * Required by *All Checks Passed*
  * Python matrix (see above)

**test-frontend-unit**
  Runs frontend unit tests with Vitest

  * Uses pnpm and Node.js 24
  * Runs ``pnpm test:unit`` in ``harp_apps/dashboard/frontend``

**test-dashboard-next**
  Biome and type check, unit tests, and browser tests (chromium, against a build) of ``harp_apps/dashboard/next``

  * Required by *All Checks Passed*

**test-dashboard-next-visual**
  Compares a screenshot of each story of ``harp_apps/dashboard/next`` with its reference
  (``bin/runc_visualtests_next``)

  * Required by *All Checks Passed*
  * The screenshots that differ are in the ``dashboard-next-visual-diffs`` artifact (7 day retention)

Static checks job
^^^^^^^^^^^^^^^^^

**static-checks**
  One job, one named step per check, so a failure says which check failed. A failed step does not skip the others. Required by *All Checks Passed*.

  * Lockfile (``uv lock --check``), ``ruff check`` and ``ruff format --check``, ``pnpm lint``, ``zizmor`` (workflows)
  * ``pre-commit`` (see below), alert rules (``promtool``), generated types, API reference (``make reference``) are committed

Security jobs
^^^^^^^^^^^^^

**audits**
  One job, a named step per check, required by *All Checks Passed*: ``pip-audit`` on ``uv.lock``, ``pnpm audit`` on each ``pnpm-lock.yaml`` and the dependency review. The steps below describe each.

**Review dependency changes** (a step of *audits*)
  On pull requests, fails when the change adds a runtime dependency with a high or critical advisory (``actions/dependency-review-action``)

**pip-audit uv.lock** (a step of *audits*)
  Fails on any known advisory in ``uv.lock`` (``uv export`` then ``pip-audit``)

  * Reproduce: ``uv export --frozen --all-extras --all-groups --no-emit-project -o /tmp/req.txt && uvx pip-audit --disable-pip --no-deps -r /tmp/req.txt``

**pnpm audit pnpm-lock.yaml** (a step of *audits*)
  Fails on any high or critical advisory in ``pnpm-lock.yaml`` (``pnpm audit --audit-level high``). A second step does
  the same for ``harp_apps/dashboard/next``.

**pre-commit** (a step of *static-checks*)
  Runs every pre-commit hook on all files, secret detection (``detect-secrets``) included

  * Reproduce: ``uvx pre-commit run --all-files``
  * Hooks are pinned to commit SHAs in ``.pre-commit-config.yaml``, version in a trailing comment
  * Test fixtures and docs are excluded; other accepted findings are listed in ``.secrets.baseline``. For a false positive, run ``uvx detect-secrets scan --baseline .secrets.baseline`` and commit the result.

Documentation and UI jobs
^^^^^^^^^^^^^^^^^^^^^^^^^^

**builds**
  One job, a named step per build: the Python package (step ``Build Python package``), documentation, Storybook. The wheel and SBOM artifacts (``python-package-distributions``, ``python-package-sbom``) come from this job. The sections below describe each step.

**Build documentation** (a step of *builds*)
  Builds Sphinx documentation

  * Runs ``make docs``
  * Outputs to ``harp-doc`` artifact (30 day retention)
  * A failure fails *Builds*, hence the *All Checks Passed* gate, and skips *Test Python Package*, which needs *Builds*

**Build storybook** (a step of *builds*)
  Builds Ladle (Storybook) UI component explorer

  * Runs ``pnpm ui:build``
  * Outputs to ``harp-ui`` artifact (30 day retention)
  * A failure fails *Builds*, hence the *All Checks Passed* gate, and skips *Test Python Package*, which needs *Builds*

Build and release jobs
^^^^^^^^^^^^^^^^^^^^^^^

**Build Python package** (a step of *builds*)
  Builds the Python wheel

  * Runs ``make clean-dist wheel``
  * Bundles the assets of both dashboard frontends
  * Validates with twine
  * Uploads wheel artifact (7 day retention)

**test-python-package**
  Installs the built wheel on the Python matrix (see above) and runs it

  * Depends on the package build
  * On Python 3.13, opens both dashboards it serves in a browser, login included (``pnpm test:served`` in
    ``harp_apps/dashboard/next``)

**helm-chart**
  Checks the Helm chart (``misc/helm/charts/harp-proxy``)

  * ``helm lint --strict``, then renders the chart with its default values, once with the bundled PostgreSQL enabled
  * Scans the rendered manifests with Trivy (config scan): a high or critical misconfiguration fails the job
  * Scans the PostgreSQL image the chart deploys with Trivy, as the HARP image is: a fixable high or critical
    vulnerability fails the job. ``gosu`` and the snakeoil TLS key are skipped: the chart runs neither
  * ``tests/test_helm_chart.py`` renders the chart with the same pinned ``helm`` in the *test-backend-e2e* job.
    ``python bin/smoke_helm_chart.py --kind <context> <image>`` installs it with the bundled PostgreSQL on a kind
    cluster, by hand, not in CI
  * Packages the chart as a release does (``bin/package_helm_chart``, version ``0.0.0-ci``) and checks the default image
    tag follows the version, without pushing
  * ``helm`` comes from ``bin/install_helm``, pinned by version and checksum

**all-checks-passed**
  Consolidation job, the required status check ("All Checks Passed")

  * Depends on every other check, lockfile included, and fails unless each succeeded
  * Must pass before any releases

**build-docker-image-development**
  Builds Docker image for development branches

  * Only runs for non-tag runs, never on the nightly schedule
  * Installs the wheel built by CI, starts the image and fetches the proxy and dashboard ports (``bin/smoke_docker_image``) before any push
  * Starts the pod the Helm chart renders with its default values on that image, as Kubernetes would (its command, no
    init process, its config and security context), and fetches its probes and ports (``bin/smoke_helm_chart.py``):
    a chart command the image lacks fails the job
  * The pushed image is the one that was tested
  * Other branches build and test only, nothing is pushed
  * ``main`` pushes ``unstable`` to GHCR and Docker Hub
  * Version branches (e.g., ``0.9``) push ``<version>-git`` to GHCR and Docker Hub

**publish-to-testpypi**
  Publishes to Test PyPI

  * Only runs for release tags
  * Uses trusted publishing (OIDC)

**publish-to-pypi**
  Publishes to PyPI

  * Runs after TestPyPI succeeds
  * Uses trusted publishing (OIDC)

**build-docker-image-release**
  Builds, tests and pushes the Docker image of a release

  * Only runs for release tags
  * Same ``Dockerfile`` and CI wheel as the development image, smoke-tested (image and Helm chart pod) before it is pushed
  * Mainline releases (``X.Y.Z``) get multiple tags: ``X``, ``X.Y``, ``X.Y.Z``
  * Pre-releases (``X.Y.Z-rc1``) get exact tag only
  * ``0.9.x`` releases also tagged as ``:latest``

  A manual ``workflow_dispatch`` run builds and smoke-tests the development image without pushing (dry run).

**publish-helm-chart**
  Pushes the Helm chart of a release to ``oci://ghcr.io/msqd/charts``

  * Only runs for release tags, after *build-docker-image-release* pushed the image
  * Chart ``version`` and ``appVersion`` are the tag (``bin/package_helm_chart``): the chart pulls the image of its release
  * The only job that pushes a chart; its permissions are ``contents: read`` and ``packages: write``

**create-github-release**
  Creates GitHub release

  * Converts changelog RST to Markdown
  * Attaches wheel artifact
  * Marks pre-releases appropriately

How tests run in CI
--------------------

Test execution
^^^^^^^^^^^^^^

Tests run directly on the GitHub Actions runner using ``uv``:

.. code-block:: bash

    # Install uv
    uses: astral-sh/setup-uv@38f3f104447c67c051c4a08e39b64a148898af3a # v4.2.0

    # Create required directories
    mkdir -p harp_apps/dashboard/web

    # Install dependencies
    uv sync --locked

    # Run tests
    uv run pytest harp -n auto -m 'not subprocess'

This approach is simpler and faster than using Docker containers.

Testcontainers support
^^^^^^^^^^^^^^^^^^^^^^^

Tests that use testcontainers (for PostgreSQL, etc.) work automatically on GitHub Actions runners because:

* Docker is pre-installed on ubuntu-24.04 runners
* Tests have access to the Docker socket
* ``TESTCONTAINERS_RYUK_DISABLED=true`` is set for faster cleanup

Environment variables
^^^^^^^^^^^^^^^^^^^^^

Key environment variables set by the CI:

* ``CI``: Automatically set by GitHub Actions
* ``TESTCONTAINERS_RYUK_DISABLED``: Set to ``true`` for faster cleanup
* ``DOCKER_BUILDKIT``: Enables BuildKit for Docker builds

Test parallelization
^^^^^^^^^^^^^^^^^^^^

* **Core tests** (``harp/``): Run with ``-n auto`` for maximum parallelism
* **App tests** (``harp_apps/``): Run with ``-n 1`` due to testcontainers database conflicts
* **E2E tests** (``tests/``): Run with ``-n 1`` for stability

Frontend tests
^^^^^^^^^^^^^^

Frontend tests use pnpm and Node.js 24:

.. code-block:: bash

    cd harp_apps/dashboard/frontend
    pnpm install --ignore-workspace
    pnpm test:unit

Troubleshooting CI failures
----------------------------

Common issues
^^^^^^^^^^^^^

**Test failures with testcontainers**

If database tests fail, check:

* Docker service is running on the runner
* No port conflicts between parallel tests (use ``-n 1`` if needed)
* Testcontainers can access the Docker socket

**Frontend test failures**

If frontend tests fail:

* Check Node.js version matches (24)
* Ensure pnpm version matches (10)
* Verify ``harp_apps/dashboard/web`` directory exists

**Build failures**

If wheel build fails:

* Check that frontend assets are bundled correctly
* Verify version validation passes for tags
* Check twine validation output

Debugging locally
^^^^^^^^^^^^^^^^^

To reproduce CI failures locally:

.. code-block:: shell

    # 1. Ensure web directory exists
    mkdir -p harp_apps/dashboard/web

    # 2. Install dependencies (matches CI)
    uv sync --locked

    # 3. Run tests exactly as CI does
    uv run pytest harp -n auto -m 'not subprocess'
    uv run pytest harp_apps -n 1 -m 'not subprocess'
    uv run pytest tests -n 1 -m 'not subprocess'

    # 4. Frontend tests
    cd harp_apps/dashboard/frontend
    pnpm install --ignore-workspace
    pnpm test:unit

Running specific job tests
^^^^^^^^^^^^^^^^^^^^^^^^^^^

To simulate specific CI jobs:

.. code-block:: shell

    # test-backend-core
    uv run pytest harp -n auto -m 'not subprocess'

    # test-backend-apps
    uv run pytest harp_apps -n 1 -m 'not subprocess'

    # test-backend-e2e
    uv run pytest tests -n 1 -m 'not subprocess'

    # test-frontend-unit
    cd harp_apps/dashboard/frontend && pnpm test:unit

Checking CI logs
^^^^^^^^^^^^^^^^

Use GitHub CLI to view logs:

.. code-block:: shell

    # List recent runs
    gh run list --limit 10

    # View specific run
    gh run view <run-id>

    # View failed job logs
    gh run view <run-id> --log-failed

    # Watch a running build
    gh run watch <run-id>

CI/CD best practices
--------------------

For contributors
^^^^^^^^^^^^^^^^

1. **Run tests locally before pushing**

   .. code-block:: shell

       uv run pytest harp harp_apps tests -n auto -m 'not subprocess'

2. **Run the same commands as CI**

   Match the exact CI commands to catch failures early.

3. **Check CI logs immediately after pushing**

   Failed CI checks block merging, so fix issues quickly.

4. **Ensure ``harp_apps/dashboard/web`` exists**

   Create it with ``mkdir -p harp_apps/dashboard/web`` if missing.

For maintainers
^^^^^^^^^^^^^^^

1. **Keep CI fast**

   * Use parallelism for core tests (``-n auto``)
   * Run sequential tests in parallel jobs
   * Use GitHub Actions caching

2. **Make failures actionable**

   * CI output should clearly show what failed
   * Error messages should suggest fixes
   * Document common issues in this guide

3. **Version compatibility**

   * Pull requests test Python 3.13 only; main, version lines, tags and the nightly run test 3.13, 3.14 and 3.15
   * Each matrix job sets ``UV_PYTHON`` to its matrix version, so ``uv`` ignores the tracked ``.python-version``
   * Keep dependencies in sync with ``uv.lock``
   * Test wheel installation before release

CI configuration reference
---------------------------

Key files
^^^^^^^^^

* ``.github/workflows/cicd.yml``: Main CI/CD workflow
* ``Makefile``: Build and test automation
* ``Dockerfile``: Production image (installs the CI wheel; base pinned by digest)
* ``bin/smoke_docker_image``: Starts an image and fetches its ports
* ``bin/smoke_helm_chart.py``: Starts the pod the Helm chart renders on an image and fetches its probes and ports
* ``bin/install_helm``, ``bin/package_helm_chart``: Pinned ``helm`` binary, chart packaging for a version
* ``pyproject.toml``: Python dependencies and tool config
* ``uv.lock``: Locked Python dependencies
* ``harp_apps/dashboard/frontend/package.json``: Frontend dependencies
* ``bin/validate_version``: Version validation script for releases

GitHub Actions secrets and variables
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Required configuration:

* ``GITHUB_TOKEN``: Automatic, used for GHCR push and releases
* ``DOCKERHUB_USERNAME`` (variable): Docker Hub username
* ``DOCKERHUB_TOKEN`` (secret): Docker Hub token
* PyPI trusted publishing configured for ``harp-proxy`` package

Workflow triggers
^^^^^^^^^^^^^^^^^

.. code-block:: yaml

    on:
      push:
        branches: ['**']           # All branches
        tags:
          - '*.*.*'                # Semantic versions (0.9.0)
          - '*.*.*-*'              # Pre-releases (0.9.0-rc1)
      pull_request:                # All PRs

Release conditions
^^^^^^^^^^^^^^^^^^

Different jobs run based on push type:

**Development images** (``build-docker-image-development``):
  * All non-tag pushes
  * ``main`` pushes ``unstable`` to GHCR and Docker Hub
  * Version branches (e.g., ``0.9``) push ``<version>-git`` to GHCR and Docker Hub

**PyPI releases** (``publish-to-pypi``):
  * Only semver tags (``0.9.0``, ``0.9.0-rc1``, etc.)

**Release images** (``build-docker-image-release``):
  * Only after PyPI publish succeeds
  * Installs from PyPI, not local wheel

Supply chain
^^^^^^^^^^^^

* Every third-party action is pinned to a full commit SHA, with its version as a trailing comment. Never use a tag or a branch.
* Dependabot (``.github/dependabot.yml``) bumps ``uv``, ``npm``, ``github-actions`` and ``docker`` dependencies, including the pinned SHAs.
* A new release waits 3 days before being adopted: the Dependabot ``cooldown``, ``exclude-newer`` in ``pyproject.toml`` (uv) and ``minimum-release-age`` in ``harp_apps/dashboard/frontend/.npmrc`` and ``harp_apps/dashboard/next/.npmrc`` (pnpm). Keep them in sync. ``@msqd/lydia``, our component library, does not wait in ``next``.

Further reading
---------------

* :doc:`../makefile` - Complete Makefile reference
* `GitHub Actions documentation <https://docs.github.com/en/actions>`_
* `uv documentation <https://docs.astral.sh/uv/>`_
* `pytest documentation <https://docs.pytest.org/>`_
* `Testcontainers for Python <https://testcontainers-python.readthedocs.io/>`_
