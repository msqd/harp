#: Copies of a request body held in memory while it is read: the server's chunks, then their join.
REQUEST_BODY_COPIES = 2


class RequestBodyBudget:
    """Bytes of request bodies the process may hold in memory at once, shared by every endpoint.

    A charge is taken whole or not at all, and never waits. Neither method awaits, so on one event loop a charge cannot
    interleave with another.
    """

    def __init__(self, limit: int):
        self.limit = limit
        self.used = 0

    @property
    def free(self) -> int:
        return self.limit - self.used

    def charge(self, size: int) -> bool:
        """Take ``size`` bytes from the budget, or nothing and return false when fewer are free."""
        if size > self.free:
            return False
        self.used += size
        return True

    def release(self, size: int) -> None:
        """Give back ``size`` bytes charged before."""
        self.used -= size
