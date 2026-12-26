import time
from base64 import b64encode
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address
from typing import Any, Awaitable, Callable, Dict, Optional, Sequence
from urllib.parse import unquote, urlparse

from httpx import AsyncClient, Request, Response
from multidict import CIMultiDict

from harp import __parsed_version__
from harp.http import HttpRequest
from harp.http.decompression import narrow_accept_encoding
from harp.http.utils import hop_by_hop_names
from harp.models import Transaction
from harp.utils.bytes import HEADER_ENCODING, header_bytes
from harp_apps.http_client.bodies import release_body
from harp_apps.http_client.extensions import DELIVERY_EXTENSION, HARP_EXTENSION, ON_FORWARD_EXTENSION, Delivery

from .constants import UnexpectedUpgradeResponse


def strip_credentials(url: str) -> str:
    """The url without its ``user:password@`` part, safe to log and record."""
    parsed_url = urlparse(url)
    return parsed_url._replace(netloc=parsed_url.netloc.rpartition("@")[2]).geturl()


def metric_url(url: str) -> str:
    """The url as a metric label: scheme, host, port and path only, without credentials, query or fragment."""
    return urlparse(strip_credentials(url))._replace(params="", query="", fragment="").geturl()


FORWARDING_HEADERS = ("x-forwarded-for", "forwarded", "x-real-ip")


def _parse_address(value: str | None) -> IPv4Address | IPv6Address | None:
    try:
        address = ip_address(value.strip()) if value else None
    except ValueError:
        return None
    # An IPv4-mapped IPv6 address (dual-stack sockets, some proxies) is the IPv4 one: same trust, same client.
    return address.ipv4_mapped or address if address and address.version == 6 else address


def _is_trusted(
    address: IPv4Address | IPv6Address | None, trusted_proxies: Sequence[IPv4Network | IPv6Network]
) -> bool:
    return address is not None and any(address in network for network in trusted_proxies)


def client_address(
    peer: str | None, headers: CIMultiDict, trusted_proxies: Sequence[IPv4Network | IPv6Network]
) -> str | None:
    """
    Who the client is: the peer, unless it is in ``trusted_proxies``. Then the ``X-Forwarded-For`` hops are read from
    the nearest, each trusted one passing to the next: the first untrusted hop is the client. A hop that is not an
    address ends the walk at the last trusted one, which is held to account rather than a value anyone could write.
    """
    client = peer
    hops = [hop for value in headers.getall("x-forwarded-for", []) for hop in value.split(",")]
    while _is_trusted(_parse_address(client), trusted_proxies) and hops:
        hop = _parse_address(hops.pop())
        if hop is None:
            break
        client = str(hop)
    return client


def forwarding_headers(
    headers: list[tuple[str, str]], peer: str | None, trusted_proxies: Sequence[IPv4Network | IPv6Network]
) -> list[tuple[str, str]]:
    """
    The outgoing headers with the forwarding ones (``X-Forwarded-For``, ``Forwarded``, ``X-Real-IP``) made safe to
    trust: the peer's own values are dropped unless it is in ``trusted_proxies``, then the peer address is appended to
    ``X-Forwarded-For`` and ``Forwarded``. An unknown peer is untrusted and appended nowhere.
    """
    address = _parse_address(peer)
    trusted = _is_trusted(address, trusted_proxies)

    kept = [(name, value) for name, value in headers if name.lower() not in FORWARDING_HEADERS]
    inherited = {
        header: [value for name, value in headers if name.lower() == header and value.strip()]
        for header in FORWARDING_HEADERS
    }
    if trusted:
        kept += [("x-real-ip", value) for value in inherited["x-real-ip"]]
    if address is None:
        return kept

    previous = lambda header: inherited[header] if trusted else []  # noqa: E731
    forwarded_for = f'"[{address}]"' if address.version == 6 else str(address)
    kept.append(("x-forwarded-for", ", ".join([*previous("x-forwarded-for"), str(address)])))
    kept.append(("forwarded", ", ".join([*previous("forwarded"), f"for={forwarded_for}"])))
    return kept


class HttpClientProxyAdapter:
    user_agent: Optional[str] = None
    """User agent to use when proxying requests (will default to harp/<version>)."""

    def __init__(
        self,
        http_client: AsyncClient,
        *,
        extensions: Optional[Dict[str, Any]] = None,
        trusted_proxies: Sequence[IPv4Network | IPv6Network] = (),
    ):
        self.http_client = http_client
        self.trusted_proxies = tuple(trusted_proxies)
        self.user_agent = self.user_agent or self._get_default_user_agent()
        self.extensions = extensions or {}

    async def send(
        self,
        request: HttpRequest,
        url: str,
        *,
        transaction: Optional[Transaction] = None,
        on_forward: Optional[Callable[[Request], Awaitable[None]]] = None,
    ) -> Response:
        """
        Send the HTTP request using the provided URL.

        :param request: The HttpRequest object to be sent.
        :param url: The URL to which the request is sent.
        :param transaction: The transaction the request belongs to, whose redaction and markers the cache applies.
        :param on_forward: Called with the upstream request at the moment it leaves, below the cache and after the
            ``on_remote_request`` filters (see ``AsyncFilterableTransport``): never for a request answered before.
        :return: The HTTP response received, its body not read yet: the caller reads it, then closes it.
        """
        delivery = request.extensions.get(DELIVERY_EXTENSION, Delivery())
        delivery.held = True
        request = self._build_request(request, url, transaction=transaction, on_forward=on_forward)
        request.extensions[DELIVERY_EXTENSION] = delivery
        delivery.held = False
        try:
            response = await self.http_client.send(request, stream=True)
        finally:
            # The upstream has the body, or never will: the response, sent to the client at its pace, must not keep it.
            release_body(request)
        response.headers.encoding = HEADER_ENCODING  # obs-text must read back as the bytes it was

        # HARP never forwards a client's Upgrade, so an origin has nothing to switch to: relaying a 101 would leave the
        # client on a connection HARP does not speak the next protocol on.
        if response.status_code == 101:
            await response.aclose()
            raise UnexpectedUpgradeResponse()

        # Add cache debugging headers if caching is being used
        if response.extensions.get("hishel_from_cache"):
            response.headers["X-Cache"] = "HIT"
            # Add Age header for cached responses
            created_at = response.extensions.get("hishel_created_at")
            if created_at is not None:
                age = int(time.time() - created_at)
                response.headers["Age"] = str(age)
        elif "hishel_from_cache" in response.extensions:
            # hishel is present but response is not from cache
            response.headers["X-Cache"] = "MISS"

        return response

    def _get_default_user_agent(self) -> str:
        """
        Get the default user agent string.

        :return: The default user agent string.
        """
        try:
            return f"harp/{__parsed_version__.major}.{__parsed_version__.minor}"
        except AttributeError:
            return "harp"

    def _get_updated_headers(self, request: HttpRequest, *, url: str) -> list:
        """
        Update the headers for the request.

        :param request: The HttpRequest object.
        :param url: The URL to which the request is sent.
        :return: A list of updated headers.
        """
        parsed_url = urlparse(url)
        # Work on a copy: the inbound request keeps what the client sent, for everything running after the adapter.
        outgoing = request.headers.copy()
        outgoing["host"] = parsed_url.netloc.rpartition("@")[2]
        if self.user_agent:
            outgoing["user-agent"] = self.user_agent
        outgoing["accept-encoding"] = narrow_accept_encoding(outgoing.getall("accept-encoding", []))
        dropped = hop_by_hop_names(outgoing)
        headers = [(name, value) for name, value in outgoing.items() if name.lower() not in dropped]
        # Endpoint credentials are a fallback: any Authorization already on the request wins. Added to the
        # outgoing list only, so they never land on the recorded request.
        if parsed_url.username is not None and "authorization" not in request.headers:
            credentials = f"{unquote(parsed_url.username)}:{unquote(parsed_url.password or '')}"
            headers.append(("authorization", "Basic " + b64encode(credentials.encode()).decode()))
        return forwarding_headers(headers, request.client_ipaddr, self.trusted_proxies)

    @staticmethod
    def _transaction_extensions(transaction: Optional[Transaction]) -> Dict[str, Any]:
        """What the cache, which sits below the transaction, needs from it: read when the request is sent, after the
        rules ran."""
        if transaction is None:
            return {}
        return {"redaction": transaction.redaction, "markers": frozenset(transaction.markers)}

    def _build_request(
        self,
        request: HttpRequest,
        url: str,
        *,
        transaction: Optional[Transaction] = None,
        on_forward: Optional[Callable[[Request], Awaitable[None]]] = None,
    ) -> Request:
        """
        Build the HTTP request.

        :param request: The HttpRequest object.
        :param url: The URL to which the request is sent.
        :return: The built HTTP request.
        """
        headers = self._get_updated_headers(request, url=url)

        # Credentials travel in the Authorization header built above. Left in the url, httpx would override
        # that header with its own and the url would be recorded with the secret.
        remote_request = self.http_client.build_request(
            request.method,
            strip_credentials(url),
            headers=[(header_bytes(name), header_bytes(value)) for name, value in headers],
            content=request.body,
            extensions={
                HARP_EXTENSION: {
                    **self.extensions,
                    **self._transaction_extensions(transaction),
                    # The peer HARP is talking to, never a forwarded header: the cache's PURGE allow-list reads it.
                    "client_ip": request.client_ipaddr,
                },
                **({ON_FORWARD_EXTENSION: on_forward} if on_forward else {}),
            },
        )

        request.extensions["remote_method"] = remote_request.method
        request.extensions["remote_url"] = str(remote_request.url)
        return remote_request
