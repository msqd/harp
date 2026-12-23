import httpx


def release_body(request: httpx.Request) -> None:
    """Drop the body of a request the upstream already has, so that it is not held in memory as long as the request
    object lives (the response keeps it, until its body is sent to the client). Read afterwards, the body is empty.

    The buffers are emptied in place: whoever else holds the request or its stream (the cache) lets go of the body
    too. A streamed body holds no buffer, and is left as it is."""
    if isinstance(request.stream, httpx.ByteStream):
        request.stream._stream = b""
    if hasattr(request, "_content"):
        request._content = b""
