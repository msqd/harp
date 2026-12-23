"""Keys HARP sets in the extensions of a request it sends upstream, for the http client and the layers above it."""

#: Request extension holding a dict of what the proxy knows of the request (``endpoint``, ``redaction``, ``markers``,
#: ``client_ip``, ``max_recorded_body_size``): the cache, the http client filter event, its debug log and the metrics
#: read it.
HARP_EXTENSION = "harp"

#: Request extension holding an async callable told about the request at the moment it leaves. The cache carries it
#: in the request metadata, under the same key.
ON_FORWARD_EXTENSION = "harp_on_forward"

#: Request extension holding the :class:`Delivery` of a request.
DELIVERY_EXTENSION = "harp_delivery"


class Delivery:
    """Whether HARP still holds a request: an error raised meanwhile cannot be its upstream's.

    Each layer of HARP's own takes the request on entry and lets go of it right before handing it over. Whatever sends
    it otherwise (an egress proxy, a custom transport) says nothing: the request is not held, and its errors count."""

    __slots__ = ("held",)

    def __init__(self):
        self.held = False
