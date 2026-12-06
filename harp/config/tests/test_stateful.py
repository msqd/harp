from harp.config import Configurable, Stateful


class FooSettings(Configurable):
    name: str = "foo"


class Foo(Stateful[FooSettings]):
    pass


def test_stateful_serializes_its_settings_in_json_mode():
    foo = Foo.from_settings_kwargs(name="bar")

    assert foo.model_dump(mode="json") == {"settings": {"name": "bar"}}


def test_stateful_serializes_bare_configurable_settings():
    assert Stateful[Configurable](settings=Configurable()).model_dump(mode="json") == {"settings": {}}
