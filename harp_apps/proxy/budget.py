from typing import Hashable

#: Copies of a request body held in memory while it is read: the server's chunks, then their join.
REQUEST_BODY_COPIES = 2


class RequestBodyBudget:
    """Bytes of request bodies the process may hold in memory at once, shared by every endpoint.

    With a ``client_share``, the bodies of one client hold at most that many bytes together, so one client cannot take
    the whole budget. A client's only body in flight is never held to its share: the per-request cap bounds it, and a
    body larger than the share would otherwise never pass. A client is forgotten once it holds nothing.

    A charge is taken whole or not at all, and never waits. Neither method awaits, so on one event loop a charge cannot
    interleave with another.
    """

    def __init__(self, limit: int, *, client_share: int | None = None):
        self.limit = limit
        self.client_share = client_share
        self.used = 0
        self.clients: dict[Hashable, int] = {}

    @property
    def free(self) -> int:
        return self.limit - self.used

    def fits(self, size: int, *, client: Hashable | None = None, held: int = 0) -> bool:
        """Whether ``size`` more bytes fit in what is free, and in ``client``'s share unless the body being charged,
        which holds ``held`` bytes already, is the only one of its own in flight."""
        if size > self.free:
            return False
        if client is None or self.client_share is None:
            return True
        holds = self.clients.get(client, 0)
        return holds + size <= self.client_share or holds <= held

    def charge(self, size: int, *, client: Hashable | None = None, held: int = 0) -> bool:
        """Take ``size`` bytes from the budget, or nothing and return false when they do not fit (see :meth:`fits`)."""
        if not self.fits(size, client=client, held=held):
            return False
        if client is not None and self.client_share is not None:
            self.clients[client] = self.clients.get(client, 0) + size
        self.used += size
        return True

    def release(self, size: int, *, client: Hashable | None = None) -> None:
        """Give back ``size`` bytes charged before, for ``client`` when it was charged for one."""
        self.used -= size
        if client in self.clients:
            if (holds := self.clients[client] - size) > 0:
                self.clients[client] = holds
            else:
                del self.clients[client]
