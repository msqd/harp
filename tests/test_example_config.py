from harp.config.example import render_example_config


def test_example_config_header_names_the_product_harp():
    header = render_example_config().splitlines()[1]

    assert header == "# HARP configuration"


def test_example_config_does_not_name_the_product_harp_proxy():
    assert "harp proxy" not in render_example_config().lower()
