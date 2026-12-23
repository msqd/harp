"""Keys HARP sets in the extensions of a request it sends upstream, for the http client and the layers above it."""

#: Request extension holding a dict of what the proxy knows of the request (``endpoint``, ``redaction``, ``markers``,
#: ``client_ip``, ``max_recorded_body_size``): the cache, the http client filter event, its debug log and the metrics
#: read it.
HARP_EXTENSION = "harp"

#: Request extension holding an async callable told about the request at the moment it leaves. The cache carries it
#: in the request metadata, under the same key.
ON_FORWARD_EXTENSION = "harp_on_forward"
