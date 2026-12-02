"""Keeps autodoc from documenting each parametrized pydantic generic (`Stateful[ProxySettings]`) as a module member.

Pydantic registers every specialization in the namespace of the module defining the generic, so once the applications
are imported, `:members:` documents the generic once per specialization.
"""


def skip_parametrized_generic(app, what, name, obj, skip, options):
    if isinstance(obj, type) and "[" in name:
        return True
    return None


def setup(app):
    app.connect("autodoc-skip-member", skip_parametrized_generic)
    return {"version": "0.1", "parallel_read_safe": True, "parallel_write_safe": True}
