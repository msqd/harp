Python Package
==============

This guide describes the complete process for releasing a new HARP version to PyPI.

.. danger::

    **This page tells you how to cut a release. It does not tell you whether you may.**

    A release is not tagged until the user has signed off on the product owner's recette. If nobody
    has told you that happened, stop here and ask, however green the tests are and however empty the
    pull-request queue is. Read :doc:`validation` first.

    This matters most if you picked the release up mid-flight, from a handover or a lost session,
    because nothing on this page would otherwise stop you. Publishing to PyPI cannot be undone.

.. note::

    The release process is fully automated via GitHub Actions. When you push a version tag,
    the workflow automatically builds, tests, and publishes the package.

Prerequisites
-------------

Before creating a release, ensure:

* You have push access to the GitHub repository
* All changes are merged to ``main``; for a patch release, backported to the version line ``X.Y``
  (see :doc:`../branching`)
* All CI tests are passing
* PyPI trusted publishing is configured (see `PyPI Trusted Publishing Guide <https://docs.pypi.org/trusted-publishers/>`_)

Quick Overview
--------------

The automated release workflow handles:

1. **Version validation** - Ensures ``pyproject.toml`` version matches the git tag
2. **Package building** - Builds wheel in isolated sandbox environment with frontend bundled
3. **Testing** - Tests installation on Python 3.13, 3.14 and 3.15
4. **Publishing** - Publishes to TestPyPI, then production PyPI
5. **Attestations** - Signs a build provenance and an SBOM attestation for the wheel, the sdist and the
   Docker image (``attestations: write`` and ``id-token: write`` on those jobs only), after scanning the
   image: a fixable high or critical vulnerability fails the job before anything is pushed
6. **GitHub Release** - Creates release with changelog, wheel artifacts and the SBOM; the notes say how
   to verify them with ``gh attestation verify``

Tag builds restore no cache: ``setup-uv`` and ``setup-node`` cache nothing, and the release image build
sets no BuildKit cache, so a dependency run once on a branch cannot reach a release.

The Docker image is built from the same wheel, and ships the versions pinned in ``uv.lock`` rather
than the newest in the wheel's ranges (see ``docs/adr/0010-docker-images-install-exactly-uv-lock.md``).
CI fails the image build if what is installed differs from ``uv.lock``. Releasing therefore ships
whatever ``uv.lock`` holds at the tag: refresh it first with ``uv lock`` (Dependabot does so routinely),
because a dependency fix that is not in the lock is not in the image.

Who does what, and when
-----------------------

.. important::

    **The version number and the release date are set by the release engineer, at cut time, and by
    nobody else.**

    Steps 2 to 5 below (the changelog date, the ``pyproject.toml`` version and the ``uv.lock``
    refresh) belong to the person cutting the release, at the moment they cut it. They are not
    preparatory work, and they do not belong in a feature branch or in a pull request that is
    waiting to merge.

    The reason is that both values are claims about when the release happened. A version bumped
    before the last pull request lands, or a date stamped a week before the tag, is wrong by the
    time anyone reads it, and the version validation step of the automated workflow will reject a
    ``pyproject.toml`` that has drifted from the tag.

    While a release is being prepared, the version stays at its pre-release value
    (``X.Y.Z-alphaN``, ``X.Y.Z-rcN``) and the changelog header stays ``Version X.Y.Z
    (unreleased)``. Contributors preparing changes for the release add changelog *entries*, never
    the version or the date.

Step-by-Step Release Process
-----------------------------

Steps 1 to 5 are the release engineer's, performed at cut time and in one sitting. If you are not
cutting the release right now, stop here: see `Who does what, and when`_ above.

1. Does this release carry a database migration?
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Answer this before touching the changelog, because the answer changes what the changelog has to say.

List the migration revisions added since the previous release:

.. code-block:: bash

    # Replace 0.9.1 with the tag of the previous release
    git diff --name-only 0.9.1..HEAD -- harp_apps/storage/migrations/versions/

**No output means no migration**, and there is nothing more to do in this step. Any output names the
revisions this release introduces.

If the release does carry one:

* **Read the revision** and work out what it does to existing data. A column that widens is not the
  same risk as a column that narrows, a type that changes, or a constraint that is added.
* **Check that the changelog says so**, in *Important Changes*, and that it says which backends are
  affected. HARP applies migrations itself on startup when ``storage.migrate`` is enabled, which is
  the default, so an operator on the default path has nothing to run. The manual
  ``harp-proxy db:migrate up head`` step is for operators who set ``storage.migrate: false``, and
  that is the case any warning about breakage should be attached to. See
  :doc:`/apps/storage/index` for the behaviour.
* **Say whether the previous version still runs against the new schema.** If it does not, a rollback
  is not just a matter of reinstalling the old wheel, and the changelog is where somebody finds that
  out before they need it rather than after.

.. note::

    Do not write this step's findings as a description of the current migration. The next release's
    migration will be a different one. Answer the question again each time.

Steps 2 to 5 happen on a release branch, because ``main`` and the version lines only accept pull
requests:

.. code-block:: bash

    # X.Y.0 and pre-releases: from main. Patch release X.Y.Z: from the version line X.Y.
    git fetch origin
    git switch -c release/0.11.0 origin/main

2. Prepare the Changelog
~~~~~~~~~~~~~~~~~~~~~~~~~

Contributors add a fragment to ``changelog.d/`` with each pull request. What you do with them depends
on the kind of release.

**Final release** ``X.Y.Z``: build the fragments into the version's changelog file, then remove them:

.. code-block:: bash

    # For version 0.9.0
    uv run towncrier build --draft --version 0.9.0 --date 2025-01-15 > docs/changelogs/0.9.0.rst
    git rm changelog.d/*.*.rst

The file starts with the title ``Version 0.9.0 (2025-01-15)`` and an ``=`` underline at least as
long. The ``Version `` prefix is part of the convention. Add ``0.9.0`` to ``docs/changelogs/index.rst``.

**Pre-release** ``X.Y.Z-alphaN``, ``-betaN``, ``-rcN``: do nothing here. A pre-release does not consume
the fragments, they must all still be there for the final ``X.Y.Z``. The release job renders the
GitHub release notes from the fragments present at the tag, as ``towncrier build --draft`` does.
Preview them with:

.. code-block:: bash

    uv run towncrier build --draft --version 0.11.0 --date $(date +%F)

.. warning::

    Nothing in the build will tell you if you get this wrong. A malformed title or a short underline
    is not reported by ``make docs``, so check the rendered page yourself.

``changelog.d/README.rst`` stays in place for the next cycle. Skip the commit below for a pre-release.

See :doc:`changelog` for complete changelog management workflow.

Commit the changelog updates:

.. code-block:: bash

    git add docs/changelogs/
    git commit -m "docs: prepare changelog for 0.9.0"

3. Set the Version Number
~~~~~~~~~~~~~~~~~~~~~~~~~~

Define the version as an environment variable to avoid typos:

.. code-block:: bash

    export VERSION=0.9.0

For pre-releases, use appropriate suffixes:

.. code-block:: bash

    export VERSION=0.9.1-rc1    # Release candidate
    export VERSION=1.0.0-beta1  # Beta release
    export VERSION=1.0.0-alpha1 # Alpha release

4. Update pyproject.toml
~~~~~~~~~~~~~~~~~~~~~~~~~

Update the version in ``pyproject.toml`` and verify:

.. code-block:: bash

    sed -i.bak "s/^version = .*/version = \"$VERSION\"/" pyproject.toml && rm pyproject.toml.bak
    uv lock
    grep "^version" pyproject.toml

5. Commit the Version Change
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. code-block:: bash

    git add pyproject.toml uv.lock
    git commit -m "chore: bump version to $VERSION"

Push the branch and open the release pull request against the branch it came from (``main``, or
``X.Y`` for a patch release). Its body is the version's changelog section converted to GitHub
Markdown; raw ReST renders as plain text with ``:::::`` underlines. Merge it once *All Checks
Passed* is green.

.. code-block:: bash

    git push origin HEAD:release/$VERSION
    pandoc --wrap=none --shift-heading-level-by=1 -f rst -t gfm -o body.md <section>
    gh pr create --base main --head release/$VERSION --title "Release $VERSION" --body-file body.md

**A fix taken into the release** after the changelog is built goes through the release branch:

1. Retarget its pull request to ``release/$VERSION`` and merge it there.
2. Move its fragment into ``docs/changelogs/$VERSION.rst`` and ``git rm`` it from ``changelog.d/``;
   otherwise it lands on the next version's notes.
3. Close its issue by hand once the release pull request is merged: ``Closes #N`` only fires on a
   merge into the default branch.

6. Create an Annotated Git Tag
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. danger::

    **Last stop. Has the user signed off?**

    Pushing this tag publishes to PyPI, and PyPI does not allow a version number to be reused. The
    sign-off is the user's, on the product owner's recette, and it is not something you can infer
    from green CI or an empty queue. If you cannot point to it having happened, do not tag. See
    :doc:`validation`.

.. code-block:: bash

    # Tag the merged release commit: origin/main, or origin/X.Y for a patch release.
    git fetch origin
    git tag -a $VERSION origin/main -m "Release $VERSION"

.. important::

    Always use the ``-a`` flag to create an **annotated tag**, not a lightweight tag.
    The release workflow requires annotated tags.

7. Push the Tag
~~~~~~~~~~~~~~~~

.. code-block:: bash

    git push origin $VERSION

.. note::

    Check that the tagged commit carries the release version (``git show $VERSION:pyproject.toml |
    grep ^version``) before pushing: the workflow rejects a mismatch.

.. note::

    A repository ruleset restricts tag creation: only an administrator's push passes, and git prints
    ``Bypassed rule violations for refs/tags/X.Y.Z: Cannot create ref due to creations being
    restricted``. That message is expected.

8. Monitor the Release Workflow
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Once the tag is pushed, GitHub Actions automatically runs the release workflow:

.. code-block:: text

    1. Validates that pyproject.toml version matches tag
       └─ Fails if versions don't match (see Troubleshooting)

    2. Builds wheel in sandbox environment
       ├─ Installs dependencies
       ├─ Builds React frontend
       ├─ Bundles static assets
       └─ Creates wheel with twine validation

    3. Tests the built wheel
       └─ Python 3.13, 3.14 and 3.15

    4. Publishes to TestPyPI
       └─ For validation before production

    5. Publishes to PyPI
       └─ Production release

    6. Creates GitHub Release
       ├─ Converts changelog (RST → Markdown): the fragments for a pre-release,
       │  docs/changelogs/X.Y.Z.rst for a final release
       ├─ Attaches wheel artifacts
       └─ Marks as pre-release if applicable

Watch the workflow progress:

.. code-block:: bash

    # Using GitHub CLI
    gh run list --limit 5
    gh run watch  # Watch the latest run

Or visit: ``https://github.com/msqd/harp/actions``

The workflow typically takes 10-15 minutes to complete.

.. important::

    **Publish to PyPI waits for a human approval.** The job runs in the ``pypi`` GitHub environment,
    which requires a review from a maintainer listed on it (``hartym``). Until someone approves it,
    the run shows the job as *waiting* and nothing reaches PyPI; the GitHub release job runs after
    it.

    Ask for that approval as soon as *Publish to TestPyPI* is green. Do not approve it yourself, even
    when GitHub offers you the button: the sign-off covers the cut, not this approval, and a version
    published to PyPI cannot be withdrawn.

    The approval is given on the run page: *Review deployments*, ``pypi``, *Approve and deploy*. The
    Docker release image, the attestations and the GitHub release follow once PyPI is published.

9. Verify the Release
~~~~~~~~~~~~~~~~~~~~~~

Once the workflow completes successfully:

**Check PyPI:**

.. code-block:: bash

    # View on PyPI
    open https://pypi.org/project/harp-proxy/

On that page, check that the README renders: headings, links and tables as formatted text rather than Markdown
source, and no broken image. ``twine check`` passing does not prove it, as it does not render a Markdown
description.

**Check GitHub Release:**

.. code-block:: bash

    # View releases
    open https://github.com/msqd/harp/releases

    # The latest release is the highest stable version, whatever the publication order
    gh api repos/msqd/harp/releases/latest --jq .tag_name

**Check the Docker image labels:**

The release job already fails if the built image lacks an OCI label (``bin/docker_labels.py``); check what
was published: ``version`` is the tag and ``revision`` the commit the tag points at.

.. code-block:: bash

    docker pull makersquad/harp-proxy:$VERSION
    docker image inspect makersquad/harp-proxy:$VERSION \
      --format '{{ index .Config.Labels "org.opencontainers.image.version" }} {{ index .Config.Labels "org.opencontainers.image.revision" }}'
    git rev-parse $VERSION^{commit}

The first line must read ``$VERSION`` followed by the commit the last command prints.

**Update the Docker Hub page:**

The Docker Hub page of ``makersquad/harp-proxy`` is not synced: paste it by hand when it changed since the
previous release (``git diff <previous tag> -- misc/docker``). In the repository settings of the page on
Docker Hub, paste ``misc/docker/dockerhub-short-description.txt`` as the short description (at most 100
characters) and ``misc/docker/README.dockerhub.md`` as the README. Check that the page renders, and that
every tag and fact in the README still matches the image just published.

**Test Installation:**

.. code-block:: bash

    # Test directly from PyPI without installing (recommended)
    uvx harp-proxy@$VERSION version

    # Run commands to verify functionality
    uvx harp-proxy@$VERSION --help

    # Download the wheel file without installing
    # Direct download from PyPI using JSON API (no pip required)
    curl -L $(curl -s https://pypi.org/pypi/harp-proxy/$VERSION/json | \
      python3 -c "import sys, json; print([u['url'] for u in json.load(sys.stdin)['urls'] if u['packagetype']=='bdist_wheel'][0])") \
      -o harp_proxy-$VERSION-py3-none-any.whl
    # Or with jq (if installed)
    curl -L $(curl -s https://pypi.org/pypi/harp-proxy/$VERSION/json | \
      jq -r '.urls[] | select(.packagetype=="bdist_wheel") | .url') \
      -o harp_proxy-$VERSION-py3-none-any.whl

    # For persistent installation in a project
    uv pip install harp-proxy==$VERSION

10. Open the Version Line and the Next Version
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

**After an** ``X.Y.0`` **release only.** Create the version line on the tag; it is protected like
``main``. It serves ``/en/X.Y/`` on Read the Docs and receives the backports of patch releases (see
:doc:`../branching`).

.. code-block:: bash

    git push origin 0.11.0^{commit}:refs/heads/0.11

The *Protected branches* repository ruleset (pattern ``0.*``, see :doc:`../branching`) already applies to
the new branch: there is no classic branch protection to set up, and
``gh api repos/msqd/harp/branches/0.11/protection`` answers 404. Check that the ruleset applies:

.. code-block:: bash

    gh api repos/msqd/harp/rules/branches/0.11 --jq '[.[]|.type]|unique'

It lists ``deletion``, ``non_fast_forward``, ``pull_request`` and ``required_status_checks``.

Check that ``https://docs.harp-project.net/en/X.Y/`` answers once Read the Docs has built the new
branch; activate the version on Read the Docs if it does not. The dashboard's Help link opens it.

Rebuild the active version lines on Read the Docs (``latest``, ``stable``, the new ``X.Y`` and the previous
one): each title carries its role (``stable``, ``oldstable``), which changes with this release.

Then open the next version on ``main``, through a pull request: ``pyproject.toml`` moves to
``X.Y+1.0.dev0`` (``uv lock`` again) and ``changelog.d/`` holds no fragment but its ``README.rst``.
Builds from ``main`` then report a development version.

**After a patch release.** Bring its changelog file to ``main`` through a pull request, so the
documentation of the next version lists it. The same pull request deletes the
``changelog.d/`` fragments the patch shipped, so the next minor release notes only list what is new
since.

Version Naming Conventions
---------------------------

Follow semantic versioning:

**Stable Releases**
  ``X.Y.Z`` (e.g., ``0.9.0``, ``1.0.0``, ``2.1.3``)

  Use for production-ready releases.

**Release Candidates**
  ``X.Y.Z-rcN`` (e.g., ``0.9.1-rc1``, ``0.9.1-rc2``)

  Use for testing before final release. The workflow automatically marks these as pre-releases.

**Beta Releases**
  ``X.Y.Z-betaN`` (e.g., ``1.0.0-beta1``)

  Use for feature-complete but not fully tested releases.

**Alpha Releases**
  ``X.Y.Z-alphaN`` (e.g., ``1.0.0-alpha1``)

  Use for early testing releases with incomplete features.

Troubleshooting
---------------

Version Mismatch Error
~~~~~~~~~~~~~~~~~~~~~~

If the workflow fails with:

.. code-block:: text

    ❌ Version mismatch!
    Expected (from git tag): 0.9.0
    Actual (from pyproject.toml): 0.9-dev

**Solution:**

1. Delete the tag locally and remotely:

   .. code-block:: bash

      git tag -d $VERSION
      git push origin :refs/tags/$VERSION

2. Fix the version in ``pyproject.toml``

3. Repeat from step 4 (Update pyproject.toml)

Workflow Build Failures
~~~~~~~~~~~~~~~~~~~~~~~~

If the build fails:

1. **Check the workflow logs** for specific errors
2. **Fix the issue** in your code
3. **Delete the failed tag** (see above)
4. **Re-run** the release process

Test Failures
~~~~~~~~~~~~~

If tests fail on specific Python versions:

1. **Review test logs** to identify the issue
2. **Fix the code** to support all Python versions
3. **Re-release** with a new tag

PyPI Publishing Failures
~~~~~~~~~~~~~~~~~~~~~~~~~

The workflow uses PyPI's trusted publishing (OIDC), which requires no manual credentials.

If publishing fails:

1. **Verify trusted publisher configuration** on PyPI:

   * Go to https://pypi.org/manage/account/publishing/ (PyPI) and https://test.pypi.org/manage/account/publishing/
     (TestPyPI)
   * Ensure ``harp-proxy`` has a trusted publisher on each index, pinning:

     ==========  =========  ==========  ===============  ===========
     Index       Owner      Repository  Workflow         Environment
     ==========  =========  ==========  ===============  ===========
     PyPI        ``msqd``   ``harp``    ``cicd.yml``     ``pypi``
     TestPyPI    ``msqd``   ``harp``    ``cicd.yml``     ``testpypi``
     ==========  =========  ==========  ===============  ===========

2. See the `PyPI Trusted Publishing Guide <https://docs.pypi.org/trusted-publishers/>`_ for setup instructions

Emergency Rollback
~~~~~~~~~~~~~~~~~~

If a release has critical issues:

.. warning::

    **Never delete a PyPI release.** PyPI does not allow re-uploading the same version number.

Instead:

1. **Release a new patch version** with the fix:

   .. code-block:: bash

      export VERSION=0.9.1  # Increment version
      # Follow normal release process

2. **Optionally yank the problematic version** on PyPI:

   * Go to https://pypi.org/project/harp-proxy/
   * Select the problematic version
   * Click "Options" → "Yank release"
   * Provide reason: *"Critical bug, use version X.Y.Z instead"*

   Yanking prevents new installations but doesn't break existing ones.

3. **Update documentation** to warn users about the problematic version

Manual Testing (Before Release)
--------------------------------

To test the build process locally before creating a release:

Build the Wheel
~~~~~~~~~~~~~~~

.. code-block:: bash

    make clean-dist wheel

This command:

* Builds in an isolated sandbox environment
* Compiles and bundles both dashboard frontends (needs Node.js 24)
* Creates the wheel package
* Validates with ``twine check``

The wheel is created in ``dist/``.

Test the Wheel
~~~~~~~~~~~~~~

Test the built wheel in a fresh container:

.. code-block:: bash

    bin/runc_wheel dist/*.whl

This starts a container with the wheel installed. Test it:

.. code-block:: bash

    harp-proxy server --endpoint httpbin=4000:http://httpbin.org/

Manual Upload (Emergency Only)
-------------------------------

If the automated workflow is completely broken and you need to release urgently:

.. code-block:: bash

    twine upload dist/*

.. warning::

    This requires PyPI credentials configured locally and should be avoided.
    Always prefer fixing the automated workflow instead.

Best Practices
--------------

* **Test thoroughly before releasing** - Run the full test suite locally
* **Use release candidates for major versions** - Create ``X.Y.Z-rc1`` before ``X.Y.Z``
* **Keep the changelog updated** - Add a fragment per PR/feature (see :doc:`changelog`)
* **Document breaking changes clearly** - Use "Important Changes" section
* **Release often** - Small, frequent releases are better than large, infrequent ones
* **Monitor after release** - Watch for issues reported after release

See Also
--------

* :doc:`changelog` - Changelog management workflow
* :doc:`chores` - Pre-release housekeeping tasks
* :doc:`../ci` - CI/CD pipeline documentation
* `PyPI Trusted Publishing Guide <https://docs.pypi.org/trusted-publishers/>`_ - PyPI setup reference
