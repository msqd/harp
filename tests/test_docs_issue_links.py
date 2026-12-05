"""Changelog pages render `#123` issue references as links to the GitHub issue."""

from docutils import nodes

from docs._extensions.issue_links import ISSUE_URL, split_issue_references


def test_text_without_reference_is_untouched():
    assert split_issue_references("Nothing here") == [nodes.Text("Nothing here")]


def test_reference_becomes_link():
    result = split_issue_references("Fixed it. (#889)")
    assert [type(n) for n in result] == [nodes.Text, nodes.reference, nodes.Text]
    assert result[0].astext() == "Fixed it. ("
    assert result[1].astext() == "#889"
    assert result[1]["refuri"] == ISSUE_URL.format(number="889")
    assert result[2].astext() == ")"


def test_several_references():
    result = split_issue_references("(#924, #925)")
    links = [n for n in result if isinstance(n, nodes.reference)]
    assert [n.astext() for n in links] == ["#924", "#925"]


def test_hash_inside_word_is_not_a_reference():
    assert all(not isinstance(n, nodes.reference) for n in split_issue_references("color#123 and a#1"))
