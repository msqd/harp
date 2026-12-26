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
