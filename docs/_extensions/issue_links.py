"""Turns `#123` issue references into links, in the changelog pages (past releases and generated ones alike)."""

import re

from docutils import nodes
from sphinx.transforms import SphinxTransform

ISSUE_URL = "https://github.com/msqd/harp/issues/{number}"
_REFERENCE = re.compile(r"(?<![\w&])#(\d+)\b")


def split_issue_references(text: str) -> list[nodes.Node]:
    """Splits `text` into text nodes and links to the referenced issues."""
    result: list[nodes.Node] = []
    position = 0
    for match in _REFERENCE.finditer(text):
        if match.start() > position:
            result.append(nodes.Text(text[position : match.start()]))
        result.append(nodes.reference(match.group(0), match.group(0), refuri=ISSUE_URL.format(number=match.group(1))))
        position = match.end()
    if position < len(text):
        result.append(nodes.Text(text[position:]))
    return result or [nodes.Text(text)]


class IssueLinks(SphinxTransform):
    default_priority = 800

    def apply(self, **kwargs):
        if not self.env.docname.startswith("changelogs/"):
            return
        for text in list(self.document.findall(nodes.Text)):
            parent = text.parent
            if isinstance(parent, (nodes.reference, nodes.literal, nodes.literal_block, nodes.title)):
                continue
            replacement = split_issue_references(text.astext())
            if len(replacement) > 1:
                parent.replace(text, replacement)


def setup(app):
    app.add_transform(IssueLinks)
    return {"version": "0.1", "parallel_read_safe": True, "parallel_write_safe": True}
