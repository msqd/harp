Captures and diagrams
=====================

The dashboard captures and the architecture diagrams are generated, so that they follow the product. Do not edit them
in a graphics tool.

.. code-block:: shell

    make docs-assets

This builds the dashboard frontend, then runs ``python -m docs._captures``, which renders the diagrams and takes the
captures. ``uv run python -m docs._captures diagrams`` or ``captures`` does only one of the two: ``captures`` alone
shows the frontend as last built (``make build-frontend``). Commit what changed.

It needs two tools that nothing else does, neither at runtime nor in CI:

* Graphviz, for the ``dot`` executable (``apt install graphviz``, ``brew install graphviz``),
* the Chromium of the frontend's Playwright:
  ``cd harp_apps/dashboard/frontend && pnpm exec playwright install chromium``.

Dashboard captures
------------------

A throwaway SQLite database is migrated and filled with the invented data of ``docs/_captures/seed.py``, a HARP serves
the real dashboard on it on loopback, and Playwright takes the screenshots into ``docs/user/images``. It listens on
ports 49701 and 49711 to 49713, and stops with an error if one of them is taken.

Your own HARP settings stay out of it: the ``HARP_*``, ``DEFAULT__HARP_*``, ``LOGGING*`` and ``DEBUG`` environment
variables are not passed on, and ``/etc/harp.yaml`` and ``/etc/harp.yml`` are not read. The rest of the environment
(``PATH``, ``PLAYWRIGHT_BROWSERS_PATH``, proxies) is kept. The captured instance does not check for updates.

The clock (server and browser), the data, the viewport and the theme are fixed: running it again on the same machine
gives the same files. What does change them, besides the dashboard itself:

* the version of HARP, shown in the header,
* the installed packages, listed by the dependencies capture: it follows the lockfile and the environment it runs in,
* the fonts and the Chromium of the machine.

To capture another page, add an entry to ``shots`` in ``docs/_captures/capture.mjs``. To change what the dashboard
shows, edit the seed: keep it invented (``example.com`` hosts, no real person, token or customer) and derived from
constants and the seeded random generator, never from the current time.

``tpdex.png`` is not one of these captures, it is maintained by hand.

Diagrams
--------

Diagrams are `Graphviz <https://graphviz.org/doc/info/lang.html>`_ sources in ``docs/images/diagrams/*.dot``. The docs
render them at build time:

.. code-block:: rst

    .. graphviz:: ../images/diagrams/how-it-works-overview.dot

Readers that cannot run Sphinx, such as GitHub and PyPI for the README, need a file: each source has its SVG next to
it. Commit both together. Another version of Graphviz may lay the same source out slightly differently.

Nothing refers to the four ``docs/images/HowItWorks-*.png`` figures any more. They stay: the PyPI pages of releases
already published load them from ``main``.

Class diagrams, such as those of :doc:`/core/events`, have no source file: ``inheritance-diagram`` derives them from
the code.

The reasons for these choices are in `ADR-0016
<https://github.com/msqd/harp/blob/main/docs/adr/0016-generated-captures-and-text-diagrams.md>`_.

Overview
::::::::

.. graphviz:: ../images/diagrams/how-it-works-overview.dot

Several applications
::::::::::::::::::::

.. graphviz:: ../images/diagrams/how-it-works-multiple-apps.dot

The service
:::::::::::

.. graphviz:: ../images/diagrams/how-it-works-service.dot

One proxy
:::::::::

.. graphviz:: ../images/diagrams/how-it-works-proxy.dot
