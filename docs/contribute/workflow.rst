Development workflow
====================

Detail behind the rules in ``CLAUDE.md``: refactoring, database migrations, frontend commands.

Refactoring
-----------

Refactoring is the third step of the red-green-refactor cycle: after reaching a green state and committing, assess
whether the code can be improved. Refactor only when there is clear value. If the code is already clean and
expresses intent well, move on to the next test.

Refactoring changes the internal structure of code without changing its external behavior: the public API stays
unchanged, all tests keep passing, the code becomes cleaner, more maintainable or more efficient.

When to refactor
~~~~~~~~~~~~~~~~

- After green, before the next test.
- When there is duplication (see "Understanding DRY" below).
- When names could be clearer: variables, functions or types that do not express intent.
- When the structure could be simpler: complex conditionals, deep nesting, long functions.
- When patterns emerge after several similar features and a useful abstraction becomes apparent.

Guidelines
~~~~~~~~~~

1. **Stop before refactoring.** Always ask the user before any refactoring, and suggest they commit the work first.
   This gives a safe point to return to.
2. **Abstract on semantic meaning.** Create abstractions only when code shares the same semantic meaning and purpose,
   not on structural similarity: duplicate code is far cheaper than the wrong abstraction. Ask: do these blocks
   represent the same concept or different concepts that look similar? If the business rules for one change, should
   the others change too? Would a reader understand why these things are grouped? Is the abstraction based on what
   the code is (structure) or what it means (semantics)? It is easier to create an abstraction later than to undo a
   bad one that couples unrelated concepts.
3. **Understanding DRY.** DRY is about not duplicating *knowledge* in the system, not about eliminating all code that
   looks similar.
4. **Maintain external APIs.** Refactoring must never break existing consumers of the code.
5. **Verify and commit.** After every refactoring, run all tests (they must pass without modification), run static
   analysis (linting, type checking), and commit the refactoring separately from feature changes.

Checklist
~~~~~~~~~

- The refactoring actually improves the code (if not, do not refactor).
- All tests still pass without modification.
- All static analysis tools pass (linting, type checking).
- No new public APIs were added (only internal ones).
- Code is more readable than before.
- Any duplication removed was duplication of knowledge, not just code.
- No speculative abstractions were created.
- The refactoring is committed separately from feature changes.

Database migrations
-------------------

Migrations are based on alembic, wrapped with custom logic.

.. code-block:: shell

    # Run migrations
    harp-proxy db:migrate up head

    # Create new migration
    harp-proxy db:create-migration "description"

    # Reset database
    harp-proxy db:reset

Generated types
---------------

``make types`` writes TypeScript types from the Python models, and *Static Checks* in CI fails when the committed files
are not what it generates. ``bin/generate_ts_types`` reads every module of an application (``tests``,
``node_modules``, ``docs``, ``migrations`` and dunder modules aside) and exits with an error naming the first one it
cannot import.

Each JSON answer of the dashboard API, the error body included, is a pydantic model in
``harp_apps/dashboard/controllers/models``, returned by its handler and typed under ``Apps.Dashboard``. When writing
one:

- derive it from ``_Response``: an undeclared key is then an error, not a key silently dropped, and the model stays out
  of the settings reference (``docs/apps/dashboard/schema.json``);
- declare the fields in the order they are sent;
- write ``T | None`` for a key that is sent as ``null``, and ``absent_when_none()`` for a key that is left out;
- type a number as ``Number`` (``int | float``), so that validation never turns ``0`` into ``0.0``.

``test_recorded_responses.py`` holds the JSON of every route: a change in its snapshots is a change of the API. Run
``make types`` and ``make reference`` after changing a model.

Frontend development
--------------------

The frontend lives in ``harp_apps/dashboard/frontend/`` and builds to ``harp_apps/dashboard/web/``. Always use pnpm,
never npm. The build also writes the ``.gz`` and ``.br`` files the dashboard serves to clients accepting them.

.. code-block:: shell

    cd harp_apps/dashboard/frontend

    # Run tests
    pnpm test:unit
    pnpm test:browser

    # Update snapshots
    pnpm test:unit:update
    pnpm test:ui:update

    # Component development
    pnpm ui:serve

The dashboard being rebuilt
~~~~~~~~~~~~~~~~~~~~~~~~~~~

``harp_apps/dashboard/next/`` is the dashboard being rebuilt on `lydia <https://github.com/msqd/lydia>`_ (React 19,
Vite, TypeScript, TanStack Query, react-router). It builds to ``harp_apps/dashboard/web_next/``, ships in the wheel and
is served under ``/next/``, beside the current frontend above, which only gets security and blocking fixes meanwhile. It
needs **Node.js 24** or later.

The build also writes the ``.gz`` and ``.br`` files, and ``licenses.txt``, the licences of the packages it bundles and
of the fonts it ships, with the address of lydia's source. It fails for a package without a licence file, or a font
without one (``OFL.txt``, ``LICENSE``) in its folder.

.. code-block:: shell

    cd harp_apps/dashboard/next

    pnpm install
    pnpm dev

    pnpm lint           # Biome and type check
    pnpm lint:fix       # Biome formatting and safe fixes
    pnpm test:unit
    pnpm exec playwright install chromium   # once
    pnpm test:browser
    uv run pnpm test:served     # against HARP itself, login included: needs both builds (make build-frontend)

    pnpm storybook      # stories, on port 6007

On the dashboard port, ``/next/`` is always the last build (``make build-frontend-next``), the development server of the
current frontend running or not: that server is only asked for the other paths. While it is on (``dashboard.devserver``),
``/next/`` is served without a content security policy, as ``/`` is. Without a build, ``/next/`` answers 404
and nothing else changes. To see a change at once, use ``pnpm dev``, which serves the application under ``/next/`` on its
own port, without the API.

Where code goes:

* ``src/routes.tsx``: the route table, every page shown in the shell;
* ``src/shell/``: what surrounds the pages (menu, user, version, help, warnings);
* ``src/errors/``: the error page, and the reporting of what it is shown for to Sentry;
* ``src/pages/``: one component per page, its stories (``*.stories.tsx``) and tests next to it;
* ``src/domain/``: per API domain, its query key factory and query options;
* ``src/api/``: ``fetchJson``, which every request goes through, and the ``QueryClient`` defaults;
* ``tests/browser/``: Playwright tests of the running application; ``tests/served/``: of what HARP serves;
  ``tests/visual/``: screenshots of the stories.

A new page is one entry of the route table and, for a view of the menu, its entry in ``src/shell/Shell.tsx``. In the
route, ``handle`` gives the shell the ``title`` and, for a view the current dashboard has too, its path there,
``currentDashboard`` (with the parameters of the route, such as ``/transactions/:id``), which the shell links to. A child
route with no ``handle`` keeps its parent's. The link carries the query string only through ``currentDashboardQuery``,
which keeps what that view reads under the same names. For the System page, the route:

.. code-block:: typescript

    { path: "system", element: <SystemPage />, handle: { title: "System", currentDashboard: "/system" } satisfies PageHandle }

and its menu entry, which leads to the current dashboard until then:

.. code-block:: typescript

    // before
    { name: "System", href: currentDashboardUrl("/system") },
    // after
    { name: "System", href: "/system", current: /^\/system(\/|$)/.test(pathname) },

A page which throws while it is drawn is replaced by the error page, the shell staying. A request which fails is not such
an error: the page shows it itself, from the ``error`` of its query. The route table is made by ``inShell``, which a test
or a story calls with pages of its own.

A link to a path (``/system``) is followed by the router, one to an absolute address
(``currentDashboardUrl("/system")``) by the browser.

Rules:

* **Styling is Tailwind 4 classes only**, composed with ``twMerge``. No CSS-in-JS, no CSS module, no stylesheet of our
  own beyond ``src/index.css``, which loads Tailwind and the lydia theme. Components come from ``@msqd/lydia``.
* **Biome** lints and formats; there is no ESLint nor Prettier here.
* API types are the ones ``make types`` generates, read from ``../frontend/types/``: never redeclare them. They are
  global namespaces (``Apps.Dashboard.*``, ``Apps.Proxy.*``...), used with no import.
* Unit tests run against the recorded answers of the API (below): a request nothing mocks fails the test.
* Only environment variables prefixed with ``VITE_`` reach the build.
* The state of a list is in its address: ``src/domain/listUrl.ts`` reads and writes that of the transactions,
  ``listFilters.ts`` the filters in it. What is known of the list, and since when (rows kept from another query, an error
  which holds until an answer), comes from ``useTransactionList`` in ``src/domain/transactions.ts``.

Accessibility and phone width
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

``pnpm test:browser`` opens every route of ``src/routes.tsx`` at 1280, 390 and 320 pixels wide, loaded, with the menu
open on a phone, with the development settings dialog open and with ``/api/system`` failing. It fails on a critical or
serious `axe <https://github.com/dequelabs/axe-core>`_ violation of WCAG 2.0, 2.1 or 2.2, levels A and AA, on a page
which scrolls sideways and, at 390 pixels, on a page whose title or first content is below the first screen. A passing
run is no proof of accessibility: keyboard use and what the tools cannot measure are still yours to test.

A route is opened when it shows something at its own address: one with nothing under it, or with an element of its own
and no index route. A layout with no path, or whose address an index route takes, is not.

A check starts once the page is ready (``tests/browser/harness/ready.ts``): its title there, no request on its way, a
failing one no longer retried, and nothing changing on screen. The page's clock is Playwright's, moved past the retries.

**A new page is covered with nothing to do.** ``tests/browser/pages.ts`` says what the route table cannot: an address
for a route with a parameter (the run fails until there is one), and the states of a page beyond those of the shell,
one line each:

.. code-block:: typescript

    "/transactions/:id": { example: "/transactions/…", states: [recordedAs("no body", ["transactions/detail", "skip-bodies"])] },

The id of an example is one the recorded answers know, or its page requests something nothing was recorded for: see the
``request.url`` of a case, such as ``/api/transactions/txSuccess000000000000000000`` in
``src/testing/fixtures/transactions/detail/success.ts``.

``recordedAs`` answers a route with one of its recorded cases (below). A state which takes an action of the reader is a
``State`` of ``tests/browser/harness/states.ts``, with an ``open`` function. The browser is answered what the unit tests
are, and a request nothing was recorded for fails the test.

A failure names the page, its state and the width, then the rule, the element, what to do and where to read about it:

.. code-block:: text

    /transactions (state: menu open, 390px): 1 accessibility violation(s)
      button-name (critical): Buttons must have discernible text
        element: .close  <button type="button" class="close">
        do: Fix any of the following: ...
        see: https://dequeuniversity.com/rules/axe/4.14/button-name?application=playwright

To see it, ``pnpm test:browser -g "/transactions \(state: menu open, 390px"``; add ``--headed`` to watch.

Fix a violation rather than except it. An exception, in ``tests/browser/pages.ts``, holds one rule on the elements
matching one CSS selector, with its reason, its issue and the page, state and width where it is checked to be there
still: once it is gone, the run fails until the exception is removed.

Recorded API answers
^^^^^^^^^^^^^^^^^^^^

``src/testing/fixtures/<domain>/<query>/<case>.ts`` holds what the API answered, one file per route and case, typed with
the generated types. They are recorded through the whole application, from the dataset of
``harp_apps/dashboard/tests/_recorded_dataset.py``. Never edit them: a test fails when they differ from what the API
answers. ``make fixtures`` (part of ``make types``) writes them again, and removes from ``fixtures/`` every file it did
not record.

The dataset is a dashboard signed in as ``jane``, with a list of two pages. Its special cases are named after what they
show (``transactions/detail/cached``, ``network-error``, ``long``, one or more per :doc:`marker </apps/storage/markers>`...)
and are on top of the list, before the ordinary traffic.

By default the msw handlers (``src/testing/handlers.ts``) answer the requests recorded on the dataset, and fail the test
on any other one: another id, query parameter (``page=1`` and ``timeRange=24h`` count as absent) or body, and the
failure says which requests were recorded. A few cases are never answered by default: ``empty``, ``internal-error``,
``shed-apart`` (the list of an instance under load), ``hostile`` (a transaction whose endpoint and tags try to break the
page) and the states of ``system/info`` (``anonymous``,
``never-checked``, ``up-to-date``, ``update-disabled``, ``patch-only``, ``release-only``, ``production``,
``sentry``), whose ``success`` has a newer version to offer. To have a route answer one of its cases, whatever the
parameters and the body:

.. code-block:: typescript

    server.use(answer("transactions/list", "empty")); // or "internal-error", "page-2"...

``hold("transactions/list")`` (``src/testing/hold.ts``) keeps the answers of a route back until the function it gives is
called, to test what a page shows meanwhile.

A test runs on a phone 390 px wide; ``atWidth(1280)`` (``src/testing/atWidth.ts``), before the page is rendered, makes it
a desk.

A new route needs its entry and its cases in ``harp_apps/dashboard/tests/test_recorded_fixtures.py``.

Stories have no msw: a page which asks the API is given ``beforeEach: recordedFetch``
(``src/testing/recordedFetch.ts``), which answers the recorded cases it lists.

Visual references
^^^^^^^^^^^^^^^^^

Each story has one reference screenshot in ``tests/visual/__screenshots__/``. They are taken and compared in the
Playwright Docker image, locally as in CI, so run them through the script, from the repository root:

.. code-block:: shell

    bin/runc_visualtests_next                       # compare
    bin/runc_visualtests_next test:visual:update    # regenerate, then review and commit the images

A missing reference fails the run, as does a reference or a unit snapshot nothing asks for anymore.
