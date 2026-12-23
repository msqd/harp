from .base import AbstractChoicesFacet


class TransactionRemoteFacet(AbstractChoicesFacet):
    """Filters on the remote that served the transaction. Not in the sidebar: it only narrows the list."""

    name = "remote"
    choices = None

    def _requested(self, query):
        # A url may hold a comma: values are matched whole, not comma split.
        return query.getall(self.name, [])
