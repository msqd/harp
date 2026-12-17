import asyncio
from harp.views.json import dumps as _dumps_json
from rich.console import Console
from rich.pretty import Pretty
from rich.syntax import Syntax
from rich.tree import Tree

from harp.commandline.options.server import CommonServerOptions, _EnhancedParserCommand, _server_click_options
from harp.config import ConfigurationBuilder
from harp.config.asdict import asdict, mask_credentials, mask_header_pair, mask_secret_value
from harp.utils.commandline import click


def _format_item(key, value):
    """Format a ``key: value`` pair, hiding the value of a credential-like key."""
    return f"{key}: {_format_value(mask_secret_value(key, value, secure=True))}"


def _format_value(value):
    """Format a value for display, handling LazyServiceReference and ServiceProvider specially."""
    from rodi import InstanceProvider
    from harp.services.providers import ServiceProvider
    from harp.services.references import LazyServiceReference

    if isinstance(value, LazyServiceReference):
        return f"!ref {value.target}"
    if isinstance(value, ServiceProvider):
        # Show it as a dependency reference
        type_name = value._type.__name__ if hasattr(value._type, "__name__") else str(value._type)
        return f"→ {type_name}"
    if isinstance(value, InstanceProvider):
        # Show the type of the instance
        if hasattr(value, "instance"):
            instance_type = type(value.instance).__name__
            return f"→ {instance_type}"
        return "→ (instance)"
    if isinstance(value, dict):
        if not value:
            return "{}"
        items = ", ".join(_format_item(k, v) for k, v in value.items())
        return f"{{{items}}}"
    if isinstance(value, (list, tuple)):
        if not value:
            return "[]"
        items = ", ".join(_format_value(v) for v in mask_header_pair(value))
        return f"[{items}]"
    # Services are built from settings and urls, which carry credentials: whatever is printed goes through the same
    # masking as the configuration dump.
    if isinstance(value, str):
        return f'"{mask_credentials(value)}"'
    return mask_credentials(str(value))


def _choose_primary_key(keys):
    """Choose the best primary key from a list of keys, preferring human-friendly names."""
    string_keys = [k for k in keys if isinstance(k, str)]

    if not string_keys:
        return None

    # Prioritize by:
    # 1. Names with dots (namespace-like): http_client.proxy_transport, storage.engine
    # 2. Names with underscores: http_client, storage_settings
    # 3. Lowercase names over PascalCase
    # 4. Shorter names

    def key_priority(key):
        has_dot = "." in key
        has_underscore = "_" in key
        is_pascal_case = key[0].isupper() if key else False
        length = len(key)

        # Return tuple for sorting (lower is better)
        # Prioritize: has_dot (0 is best), has_underscore, is_pascal_case, length
        return (not has_dot, not has_underscore, is_pascal_case, length)

    return min(string_keys, key=key_priority)


def _print_services(console: Console, system_obj):
    """Print all configured services in a tree structure."""
    from collections import defaultdict
    from harp.services.providers import ServiceProvider

    # Get all services from the provider's _map
    services_map = system_obj.provider._map

    if not services_map:
        console.print("[yellow]No services configured.[/yellow]")
        return

    # Build a reverse map: provider ID -> list of all keys (for finding aliases)
    provider_to_keys = defaultdict(list)
    for key, provider in services_map.items():
        if isinstance(provider, ServiceProvider):
            provider_to_keys[id(provider)].append(key)

    # Create a main tree for services
    tree = Tree("🔧 [bright_white][bold]Configured Services[/bright_white][/bold]")

    # Collect unique services (one per provider) with their best primary key
    unique_services = []

    for all_keys in provider_to_keys.values():
        # Choose the best primary key for this provider
        primary_key = _choose_primary_key(all_keys)
        if not primary_key:
            continue

        # Get the provider from the map
        provider = services_map[primary_key]

        unique_services.append((primary_key, provider, all_keys))

    # Sort services by name for better readability
    sorted_services = sorted(unique_services, key=lambda x: x[0])

    for service_name, provider, all_keys in sorted_services:
        # Get service type
        service_type = provider._type
        type_str = f"{service_type.__module__}.{service_type.__name__}"

        # Get lifestyle
        lifestyle = provider._lifestyle.name if hasattr(provider._lifestyle, "name") else str(provider._lifestyle)

        # Get aliases (all other keys that point to this provider, excluding the primary key)
        aliases = [k for k in all_keys if isinstance(k, str) and k != service_name]

        # Create service entry
        service_tree = tree.add(f"[cyan]{service_name}[/cyan]")
        service_tree.add(f"Type: [green]{type_str}[/green]")
        service_tree.add(f"Lifestyle: [yellow]{lifestyle}[/yellow]")

        # Show aliases if any
        if aliases:
            aliases_str = ", ".join(f"[dim]{alias}[/dim]" for alias in sorted(aliases))
            service_tree.add(f"Aliases: {aliases_str}")

        # Show constructor if custom
        if provider._constructor:
            service_tree.add(f"Constructor: [dim]{provider._constructor}[/dim]")

        # Show keyword arguments (dependencies and configuration)
        if provider._kwargs:
            kwargs_tree = service_tree.add("[magenta]Arguments[/magenta]")
            for key, value in provider._kwargs.items():
                kwargs_tree.add(_format_item(key, value))

        # Show positional arguments if any
        if provider._args:
            args_tree = service_tree.add("[magenta]Positionals[/magenta]")
            for i, value in enumerate(provider._args):
                args_tree.add(f"[{i}]: {_format_value(value)}")

    console.print(tree)
    console.print(f"\n[dim]Total services: {len(unique_services)}[/dim]")


@click.group("system", short_help="System inspection commands.")
def system():
    """Inspect system configuration and services.

    These commands allow you to view the compiled configuration and registered services,
    which is useful for debugging and understanding how your HARP instance is set up.
    """
    pass


@system.command("config", cls=_EnhancedParserCommand, short_help="Prints the current configuration.")
@click.option("--raw", is_flag=True, help="Prints the raw configuration as a dictionary.")
@click.option("--json", is_flag=True, help="Prints the raw configuration as JSON.")
@click.option(
    "--unsecure",
    is_flag=True,
    help="Shows the secrets, which are masked by default.",
)
@_server_click_options
def config_subcommand(raw=False, json=False, unsecure=False, **kwargs):
    """Compiles and dumps the current configuration.

    Secret settings are masked in every output shape: notification webhook URLs, the Sentry DSN, probe headers and
    dashboard user passwords, whatever their value, and in any URL the passwords of every host, the token used as the
    username of an HTTP URL and the secret query parameters (key, api_key, token, password...). Pass --unsecure to see
    them. A secret typed as a free-form string elsewhere can not be recognized, so skim the output before pasting it
    into a public bug report.

    Example:

        $ harp-proxy system config --file ... --example ... --set ...

    """
    if raw and json:
        raise click.UsageError("Cannot use both --raw and --json.")

    system_obj = asyncio.run(
        ConfigurationBuilder.from_commandline_options(
            CommonServerOptions(**kwargs),
        ).abuild_system()
    )

    console = Console()

    # Whatever the shape, the configuration is dumped through asdict, which is what hides
    # credentials. `--unsecure` is the only way to see them, in every shape alike.
    config = asdict(system_obj.config, secure=not unsecure)

    if raw:
        console.print(Pretty(config))
    elif json:
        console.print(
            Syntax(
                _dumps_json(config, indent=2).decode(),
                "json",
                background_color="default",
            )
        )
    else:
        for k, v in config.items():
            tree = Tree(f"📦 [bright_white][bold]{k}[/bright_white][/bold]")
            tree.add(Pretty(v))
            console.print(tree)


@system.command("services", cls=_EnhancedParserCommand, short_help="Prints the configured services.")
@_server_click_options
def services_subcommand(**kwargs):
    """Prints all configured services with their dependencies and configuration.

    Example:

        $ harp-proxy system services --file config.yml

    """
    system_obj = asyncio.run(
        ConfigurationBuilder.from_commandline_options(
            CommonServerOptions(**kwargs),
        ).abuild_system()
    )

    console = Console()
    _print_services(console, system_obj)
