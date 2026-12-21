Helm
====

The release workflow publishes the Helm chart: nothing is packaged or pushed by hand.

On a release tag, once the Docker image of the release is pushed, the *publish-helm-chart* job of
``.github/workflows/cicd.yml``:

1. installs ``helm``, pinned by version and checksum (``bin/install_helm``);
2. packages ``misc/helm/charts/harp-proxy`` with the tag as chart ``version`` and ``appVersion``
   (``bin/package_helm_chart``), so the chart pulls the image of its release;
3. pushes it to ``oci://ghcr.io/msqd/charts`` (``ghcr.io/msqd/charts/harp-proxy:<version>``);
4. pushes a build provenance attestation of the pushed chart digest to the same registry
   (``actions/attest-build-provenance``). Anyone can check it:

   .. code-block:: bash

       gh attestation verify oci://ghcr.io/msqd/charts/harp-proxy:<version> -R msqd/harp

The same packaging runs earlier, in the *helm-chart* job that gates the release, with the tag as version: a stable
tag (``X.Y.Z``) whose ``docs/changelogs/X.Y.Z.rst`` is missing fails there, before anything is published, as the
chart's changes come from that file. Write the changelog before tagging. A pre-release tag (``X.Y.Z-rc1``, ``-beta1``,
``-alpha1``) needs none: its chart carries no changes.

Before that, every pull request lints, renders, scans and packages the chart without pushing it, and starts the pod it
renders on the candidate image (see :doc:`/contribute/testing/ci`).

The ``version`` and ``appVersion`` of ``Chart.yaml`` in the repository are placeholders: do not bump them.

After the first publication
:::::::::::::::::::::::::::

A new GHCR package is private. After the first release tag pushes the chart, a maintainer:

1. sets the ``ghcr.io/msqd/charts/harp-proxy`` package public, in the package settings of the ``msqd`` organization
   on GitHub (web interface only);
2. points the Artifact Hub listing (``misc/helm/charts/artifacthub-repo.yml``) at
   ``oci://ghcr.io/msqd/charts/harp-proxy``.

Both are done once.
