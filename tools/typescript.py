import glob
import importlib
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from harp.views.json import serialize
from pydantic.json_schema import models_json_schema

from harp import ROOT_DIR, get_logger
from harp.config import Stateful

logger = get_logger(__name__)

#: Directories of an application whose modules are not imported: tests, the frontend dependencies, the documentation
#: examples (not importable) and the database migrations (``env.py`` only imports under alembic).
SKIPPED_DIRECTORIES = frozenset({"tests", "node_modules", "docs", "migrations"})

JSON2TS = os.path.join(ROOT_DIR, "harp_apps/dashboard/frontend/node_modules/.bin/json2ts")
PRETTIER = os.path.join(ROOT_DIR, "harp_apps/dashboard/frontend/node_modules/.bin/prettier")


def remove_titles_for_non_objects(schema: dict):
    if "$defs" in schema:
        for name in schema["$defs"]:
            if "properties" in schema["$defs"][name]:
                for prop in schema["$defs"][name]["properties"]:
                    if schema["$defs"][name]["properties"][prop].get("type") != "object":
                        schema["$defs"][name]["properties"][prop].pop("title", None)
    return schema


def _parametrization_origin(obj):
    return (getattr(obj, "__pydantic_generic_metadata__", None) or {}).get("origin")


def _home_module(model):
    """
    The module a model belongs to. pydantic <2.13 names a parametrized generic (``BaseLiveness[IgnoreLivenessSettings]``)
    after the module defining the generic, 2.13+ after the module parametrizing it: it is attributed to its origin's
    module, so the output does not depend on the installed version.
    """
    return (_parametrization_origin(model) or model).__module__


def settings_models(models):
    """The models that belong to the settings reference: all of them but the API responses."""
    return [model for model in models if not getattr(model, "__response_model__", False)]


def generate_schema(models, type="serialization"):
    models = sorted(models, key=lambda model: (_home_module(model), model.__qualname__))
    refs, schema = models_json_schema([(model, type) for model in models], title="__ROOT__")
    schema["anyOf"] = [ref for ref in refs.values()]
    schema = remove_titles_for_non_objects(schema)
    return schema


def _run(argv, *, input=None):
    return subprocess.run(argv, input=input, cwd=ROOT_DIR, check=True, capture_output=True, text=True).stdout


@contextmanager
def generate_typescript_and_jsonschema(schema, *, namespace, reference_schema=None):
    """Writes ``schema`` as TypeScript, and ``reference_schema`` (default: the same) as a JSON schema."""
    with (
        NamedTemporaryFile("wb+", delete_on_close=False) as infile,
        NamedTemporaryFile(delete_on_close=False) as outfile,
        NamedTemporaryFile(delete_on_close=False) as schema_outfile,
    ):
        infile.write(serialize(schema))
        infile.close()

        types = _run([JSON2TS, infile.name])
        types = _run(["sed", f"/export type __ROOT__ =/i \\\ndeclare namespace {namespace} {{\n"], input=types)
        types = _run(["sed", "s/\\(export type __ROOT__ = \\)/\\1\\n/"], input=types)
        types = _run(["sed", "/export type __ROOT__/,/;/d"], input=types)
        types = _run(["sed", "$ a \\\n }"], input=types)
        Path(outfile.name).write_text(_run([PRETTIER, "--parser", "typescript"], input=types))

        reference = serialize(schema if reference_schema is None else reference_schema).decode()
        Path(schema_outfile.name).write_text(_run([PRETTIER, "--parser", "json"], input=reference))
        yield outfile.name, schema_outfile.name


def collect_models(application_name):
    """
    Collects the models of an application, in the same order whatever the installed pydantic. Raises ``ImportError``,
    naming the module, when one cannot be imported: its models would otherwise silently disappear.

    A parametrization is attributed to its origin's module (see ``_home_module``), so the set and the order do not
    depend on the pydantic version. Parametrizations of ``Stateful`` are plumbing of the base classes (never collected
    before 2.13, where they started to live in the parametrizing module): they are left out.
    """
    by_module = {}
    for file in sorted(glob.glob(f"harp_apps/{application_name}/**/*.py", root_dir=ROOT_DIR, recursive=True)):
        mod_path, _ = os.path.splitext(file)
        mod_path = mod_path.split(os.sep)
        if mod_path[-1] == "__init__":
            mod_path = mod_path[:-1]
        if SKIPPED_DIRECTORIES.intersection(mod_path) or (
            mod_path[-1].startswith("__") and mod_path[-1].endswith("__")
        ):
            continue
        mod_fullpath = ".".join(mod_path)
        try:
            module = importlib.import_module(mod_fullpath)
        except (Exception, SystemExit) as e:  # an exit would end the run without a file, maybe as a success
            raise ImportError(f"Cannot import {mod_fullpath}: {type(e).__name__}: {e}", name=mod_fullpath) from e
        by_module.setdefault(mod_fullpath, {})
        for name in dir(module):
            # ignore private
            if name.startswith("_"):
                continue

            obj = getattr(module, name)

            # ignore non-type
            if not isinstance(obj, type):
                logger.debug("skip", object=f"{mod_fullpath}.{name}", reason="not a type")
                continue

            if not hasattr(obj, "model_json_schema"):
                logger.debug("skip", object=f"{mod_fullpath}.{name}", reason="no json schema generator")
                continue

            origin = _parametrization_origin(obj)
            if origin is Stateful:
                logger.debug("skip", object=f"{mod_fullpath}.{name}", reason="Stateful parametrization")
                continue

            # ignore non local (a parametrization is local to the module of its generic)
            owner = _home_module(obj)
            if owner != mod_fullpath and not (origin and obj.__module__ == mod_fullpath):
                logger.debug("skip", object=f"{mod_fullpath}.{name}", reason="non local")
                continue

            by_module.setdefault(owner, {}).setdefault(obj.__name__, obj)

    return [model for models in by_module.values() for _, model in sorted(models.items())]
