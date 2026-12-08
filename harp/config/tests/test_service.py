from harp.config import LazyService, Service


def test_validation_leaves_the_source_mapping_untouched():
    source = {"type": "foo.Bar", "retries": 3, "arguments": {"timeout": 10}}

    first = Service.model_validate(source)
    second = Service.model_validate(source)

    assert source == {"type": "foo.Bar", "retries": 3, "arguments": {"timeout": 10}}
    assert first.arguments == second.arguments == {"timeout": 10, "retries": 3}


def test_service_serializes_arguments_inline():
    service = Service.model_validate({"type": "foo.Bar", "retries": 3, "arguments": {"timeout": 10}})

    assert service.model_dump(mode="json") == {"type": "foo.Bar", "timeout": 10, "retries": 3}


def test_lazy_service_serializes():
    assert LazyService(type="foo.Bar").model_dump(mode="json") == {"type": "foo.Bar"}
