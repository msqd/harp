Sources
=======

To install from sources, you'll need `git`, `uv` and `make` available.

.. note::
   **Python 3.13, 3.14 or 3.15 Required**

   HARP 0.9 to 0.13 require Python 3.13; HARP 0.14 supports Python 3.13, 3.14 and 3.15. UV will automatically manage the correct Python version, but ensure UV itself is installed on your system.

Sources are meant for development. Clone the repository, then follow :doc:`/contribute/setup`: it installs the
dependencies (backend, frontend, pre-commit hooks) and starts a development server with the dashboard on port 4080.

.. note::
   **Docker Required for Tests**

   Running the full test suite requires Docker, as tests use testcontainers to spawn database instances (PostgreSQL).

Development Workflow
::::::::::::::::::::

For detailed information on contributing, testing, and development workflow, see :doc:`/contribute/index`.

.. include:: _next_steps.rst
