Proxy
=====

.. tags:: applications

.. versionadded:: 0.5

The ``harp_apps.proxy`` application provides the core proxy features for HARP and includes the configuration logic for
endpoints (the mapping between local ports and remote urls, including how to handle them).

.. toctree::
    :hidden:
    :maxdepth: 1

    Events <events>
    Settings <settings>
    Internals </reference/apps/harp_apps.proxy>


Setup
:::::

The proxy application is enabled by default when using the ``harp-proxy server ...`` command. You can disable
it with the --disable proxy option, although this will most probably result in an useless system.


Configuration
:::::::::::::

Minimal example
---------------

.. literalinclude:: ./examples/full-shorthand.yml
    :language: yaml

.. note::

    The url provided can be either a base url like ``https://api1.example.com/`` or a full url like ``https://api1.example.com/foo/bar/``.


.. seealso::

    :doc:`📃 Proxy Configuration Reference <settings>`



Full example
------------

.. literalinclude:: ./examples/full.yml
    :language: yaml

.. seealso::

    :doc:`📃 Proxy Configuration Reference <settings>`

Custom Controller
-----------------
You can also provide a custom controller to handle the proxy logic. This is useful if you want to add custom logic to
the proxy.
A custom controller must be defined as a :class:`Service <harp.config.configurables.Service>`.

.. literalinclude:: ./examples/custom_controller.yml
    :language: yaml

Command line
::::::::::::

It is also possible to add endpoints using the command line. This is available for quick tests but should not be used as
a permanent solution.

.. code-block:: bash

    harp-proxy server --endpoint starwars=1234:https://swapi.dev/

.. warning::

    The current CLI syntax is hackish and limited, the syntax will most probably change in the future.

You can use multiple ``--endpoint ...`` arguments and the option is available for all server-like commands
(``harp-proxy server ...``, ...).

.. _proxy-client-tags:

Client tags
:::::::::::

.. versionchanged:: 0.13

    Client tags are bounded.

A request header starting with ``x-harp-`` is removed from the request and stored as a tag on the transaction:
``x-harp-team: billing`` tags the transaction ``team=billing``. Clients need no authentication to set them, so tags are
bounded, and a tag over a bound is dropped while the request is proxied as usual:

- 20 tags per transaction (``max_count``): the first ones in request header order are kept;
- names up to 64 characters (``max_name_length``), values up to 255 (``max_value_length``). Oversized tags are dropped
  first and do not count towards the 20. These are the widths of the storage columns: the bounds can be lowered but
  not raised, and a configuration above them is rejected at startup.

Dropped tags are logged at debug level with the transaction id, never their value.

.. code-block:: yaml

    proxy:
      tags:
        max_count: 20
        max_name_length: 64
        max_value_length: 255

Tagging stays open: any name is accepted. If HARP is exposed to untrusted callers, strip ``x-harp-*`` headers from the
requests you do not trust (at your load balancer or gateway), or lower these bounds, since every kept tag is stored.

.. _proxy-forwarding-headers:

Forwarding headers and trusted proxies
::::::::::::::::::::::::::::::::::::::

.. versionchanged:: 0.13

    The peer address is sent upstream, and inbound forwarding headers are stripped unless the peer is trusted.

HARP tells the upstream who is calling it. On every proxied request it appends the address of the peer it is talking to
to ``X-Forwarded-For`` and to ``Forwarded`` (RFC 7239, ``for=``; an IPv6 address is bracketed and quoted:
``for="[2001:db8::1]"``). This applies to the request sent upstream only, never to the request recorded in the
dashboard.

The ``X-Forwarded-For``, ``Forwarded`` and ``X-Real-IP`` headers a client sends are claims it chose freely, so by default
they are stripped before the request goes upstream, and the upstream only sees the real peer. If HARP runs behind a load
balancer or gateway of yours, list its addresses in ``trusted_proxies``: what a trusted peer sends is kept, and the peer
is appended after it, so the upstream sees the whole chain.

.. code-block:: yaml

    proxy:
      trusted_proxies:
        - 10.0.0.0/8
        - fd00::/8

``trusted_proxies`` is a list of CIDR ranges (a single address works too) and is empty by default. Only list proxies you
operate: anything in these ranges can set the client address your upstream sees, and the client each request body is
counted for (see :ref:`request body budget <proxy-request-body-budget>`).

An IPv4-mapped peer (``::ffff:127.0.0.1``, as a dual-stack listener sees IPv4 clients) is read as plain IPv4:
``127.0.0.0/8`` trusts it, and the upstream sees ``127.0.0.1``. The reverse no longer holds: a range written in mapped
form (``::ffff:10.0.0.0/104``, ``::ffff:0:0/96``) or ``::/0`` does not match IPv4 peers any more. Write the IPv4 form
instead.

.. _proxy-repeated-response-headers:

Repeated response headers
:::::::::::::::::::::::::

.. versionchanged:: 0.15.1

    A header the upstream sends on several lines reaches the client on as many lines.

A header the upstream sends on several lines reaches the client on each of them, in order within a name: two
``Set-Cookie`` lines stay two. The transaction records them all, and a response served from the
:doc:`http cache </apps/http_cache/index>` keeps them. The names are sent in lower case. The exceptions:

- The hop-by-hop headers (those ``Connection`` names included), ``Server`` and ``Date`` are not passed on.
- ``Content-Encoding`` follows :ref:`the content codings rules <proxy-content-codings>`, its lines joined into one.
- The headers HARP sets itself replace every line of the upstream's: ``X-Request-Id``, and with the http cache
  ``X-Cache`` and, on a hit, ``Age``.
- With the http cache, the fields named by ``Cache-Control: no-cache="..."`` or ``private="..."`` (the latter for a
  shared cache, the default) are dropped from a response the cache stores, on the miss that stores it too.
- With the http cache, an upstream header named ``x-harp-lines-*`` is dropped: HARP keeps that prefix for itself.

.. _proxy-content-codings:

Content codings
:::::::::::::::

.. versionchanged:: 0.15.1

    The upstream is only asked for codings HARP decodes, and a response in another coding keeps its
    ``Content-Encoding``.

HARP decodes ``gzip`` (``x-gzip`` included) and ``deflate`` response bodies: the client receives them decoded, without
``Content-Encoding``.

**What HARP asks for.** The ``Accept-Encoding`` sent upstream holds the codings the client accepts among those HARP
decodes, with the client's weights: ``br, gzip;q=0.5`` is sent as ``gzip;q=0.5``. A client accepting none of them
(``br`` alone, say) is sent as ``identity``. A client sending no ``Accept-Encoding`` accepts any coding, and is sent as
``gzip, deflate``. The dashboard records the request as the client sent it.

**What HARP does not decode.** An upstream may still answer in another coding (``br``, ``zstd``, ``compress``...). The
body and its ``Content-Encoding`` then reach the client unchanged, whether the response comes from the upstream or from
the :doc:`http cache </apps/http_cache/index>`. A list holding such a coding (``gzip, br``) is left whole. The
transaction records the body encoded, as sent.

.. _proxy-buffering-and-streaming:

Buffering and streaming
:::::::::::::::::::::::

.. versionchanged:: 0.12

    Response bodies are streamed to the client, and recorded up to a cap.

**Responses are streamed.** The proxy passes the upstream's response body on to the client as it arrives, whether the
upstream sent a ``Content-Length`` or a chunked body, with or without the http cache. The client gets the first bytes
as soon as the upstream sends them, not once the upstream has finished.

**What HARP records is capped.** The transaction keeps at most the first ``max_recorded_body_size`` bytes of a response
body, 1 MiB by default, and that is all of the body the proxy holds in memory. A longer body is still sent whole to
the client, and:

- the recorded body is cut at the cap, and the transaction carries the ``truncated-response-body``
  :doc:`marker </apps/storage/markers>`, which the dashboard shows on the response;
- the response is not stored in the :doc:`http cache </apps/http_cache/index>`, which would otherwise have to hold all
  of it.

The same cap applies to request bodies: a longer one is forwarded whole to the upstream, recorded cut at the cap, and
the transaction carries the ``truncated-request-body`` marker.

.. code-block:: yaml

    proxy:
      # a byte count, or a size with its unit: 512KiB, 1MiB, 10MB
      max_recorded_body_size: 4MiB

**The** ``Expect`` **header is not forwarded.** HARP answers ``Expect: 100-continue`` itself over HTTP/1.1, and reads the
whole request body before it sends the request upstream. The header stops there whatever its value, one set by a rule
included; the recorded request keeps the client's.

**An invalid header is refused.** A request whose header value holds a control character other than a tab
(``0x00`` to ``0x1F``, ``0x7F``), or whose header name is not a token (:rfc:`9110#section-5.6.2`, ``x(`` for instance),
is answered ``400``, naming the header, and never forwarded upstream. This applies to every header received, including
those HARP would not forward. Bytes above ``0x7F`` are accepted in a value. Some characters are refused by the server
itself: NUL, CR, LF, and VT and FF over HTTP/1.1, in a value, and most invalid names. Over HTTP/1.1 it answers a bare
``400`` that names no header; over HTTP/2 it closes the connection without an answer, which also cuts the other requests
in progress on it. No transaction is recorded then.

.. _proxy-client-read-timeout:

**A silent client is cut.** A client that stops sending in the middle of a request body is answered ``408`` and
disconnected after ``client_read_timeout`` seconds (30 by default), and its request is never forwarded upstream, so
stalled clients cannot hold every connection. Each silence is timed on its own: a client that keeps sending, however
slowly, at shorter intervals is not cut. The timeout concerns the request only: a response streaming for longer, to a
client that sends nothing meanwhile, is not cut. A client that keeps sending too slowly is handled below.

.. code-block:: yaml

    proxy:
      client_read_timeout: 30.0

**A slow upload is cut.** A client must send its request body at ``min_request_body_rate`` bytes per second on average
(1 KiB/s by default), once ``request_body_grace_period`` seconds (10 by default) have elapsed. A slower one, such as a
client sending a byte every few seconds, is answered ``408`` and disconnected, and its request is never forwarded
upstream. A client sending faster gets ahead of the rate by ``client_read_timeout`` seconds at most: a fast start does
not pay for a trickle afterwards. A normal slow upload above the rate completes, however long it takes. Set
``min_request_body_rate`` to ``0`` to disable the check. The silence timeout above does not catch such a client, since
it keeps sending.

.. code-block:: yaml

    proxy:
      min_request_body_rate: 1KiB
      request_body_grace_period: 10.0

.. _proxy-client-write-timeout:

**A client too slow to take a response is cut.** HARP sends a response in parts of 64 KiB at most. A client must take
each part within ``client_write_timeout`` seconds (30 by default), plus the time the part, the 96 KiB the server may hold
ahead of it and 1 MiB of the kernel's socket send buffer take at ``min_response_body_rate`` bytes per second (1 KiB/s by
default). A client that stops reading, or an HTTP/2 client that opens no flow control window, is cut after about 20
minutes with the defaults (1214 seconds), whatever the size of the response: the response ends there, and the
transaction is recorded with the ``client-disconnected`` marker. Over HTTP/1.1 the connection is reset at once: what
HARP and the kernel still held for the client is dropped and the socket released, without waiting for the client to
read again. Over HTTP/2 the stream is reset. These settings apply to every response HARP sends, the dashboard's static
files included.

**A client that reads nothing holds no connection for long.** When HARP closes a connection (the client asked for it,
or it stayed idle for hypercorn's keep-alive timeout of 5 seconds) while it still holds bytes the client did not take,
it gives the client as long as a part, without the part: ``client_write_timeout`` plus the time 1120 KiB take at
``min_response_body_rate``, about 19 minutes with the defaults (1150 seconds), ``client_write_timeout`` alone with
``min_response_body_rate`` set to ``0``. The connection is reset then. An HTTP/2
connection whose client reads nothing gets the same time to send the reset of a cut stream, then is reset.

A client still sending its request body after HARP has answered is disconnected after the keep-alive timeout (5
seconds), over HTTP/2 once its connection has no other request in progress. HTTP/2 priorities are ignored.

**A client reading in bursts can be cut.** The deadline of a part runs from the moment HARP hands it over. A client
limiting its own rate, such as ``curl --limit-rate``, takes what the kernel buffered for it (several MiB on Linux) in
one burst, then pauses until its average falls back to its limit. A pause longer than the deadline of a part cuts it:
such a client can be cut on a large body even when its average rate is above ``min_response_body_rate``, where 0.14.1
served it. Raise ``client_write_timeout`` above the longest pause of such clients, or lower ``min_response_body_rate``.

What a client reading slowly must keep up depends on the kernel. Linux grows the send buffer of a connection up to the
limit of ``net.ipv4.tcp_wmem`` (4 MiB by default) and wakes HARP only once more than the 1 MiB counted has drained from
it. Over HTTP/1.1, and over HTTP/2 for a client opening a large flow control window (browsers, curl and Go open windows
of several MiB), a client needs about 1.4 KiB/s with the defaults, and up to one and a half times
``min_response_body_rate`` with other settings. Only an HTTP/2 client keeping a small window (64 KiB, the protocol's
default) gets the whole response at ``min_response_body_rate``. Where ``tcp_wmem`` was raised, a client needs more:
lower ``min_response_body_rate`` there. Set ``min_response_body_rate`` to ``0`` to give each part
``client_write_timeout`` alone: over HTTP/1.1, a client then needs about 64 KiB/s with the default
``client_write_timeout`` and kernel limits.

``min_response_body_rate`` sets the deadline of each part, not a floor on the rate a client reads at: a client reading
slower is not always cut. An HTTP/2 client keeping a small window takes each part out of the kernel's buffer, so the
1 MiB counted for that buffer lets it read at about 54 bytes per second with the defaults without being cut. What a
slow client holds in memory stays bounded per connection either way.

.. code-block:: yaml

    proxy:
      client_write_timeout: 30.0
      min_response_body_rate: 1KiB

.. _proxy-max-request-body-size:

**An oversized request is refused.** A request body larger than ``max_request_body_size`` (32 MiB by default) is
answered ``413``, and its request is never forwarded upstream. A declared ``Content-Length`` above the cap is refused
before any of the body is read; a chunked body is refused as soon as it crosses the cap. An endpoint may set its own
cap, in place of the global one.

``unlimited`` removes the per-request cap: it is accepted globally and per endpoint, from YAML, ``--set`` and the
environment (``HARP_PROXY__MAX_REQUEST_BODY_SIZE=unlimited``), in any case. YAML ``null`` does the same for the global
cap; an endpoint's ``null`` (its default) keeps the global one, so an endpoint sets ``unlimited`` to lift a global cap.
The strings ``null``, ``None`` and ``""`` from the environment or ``--set`` are not YAML ``null``: they are refused.
Removing the cap does not unbound the bodies: a body is still bounded by half of ``request_body_budget``, and answered
``413`` above it. ``request_body_budget`` itself refuses ``unlimited``.

.. code-block:: yaml

    proxy:
      max_request_body_size: 100MiB
      request_body_budget: 512MiB
      endpoints:
        - name: uploads
          url: http://uploads:8080
          max_request_body_size: 200MiB

.. _proxy-request-body-budget:

.. versionadded:: 0.15

**Request bodies share a memory budget.** The proxy holds each request body in memory, about twice its size, until
its request is answered. ``request_body_budget`` (128 MiB by default) bounds the bytes all requests in flight hold
together, every endpoint included. A body is charged twice its size as its bytes arrive (never on what its
``Content-Length`` declares), and given back once its request is answered, whatever the outcome. A request whose body
does not fit in what is left is answered ``503`` with ``Retry-After`` and ``Connection: close`` and never forwarded
upstream: at once when its declared ``Content-Length`` does not fit, or as soon as its body crosses the budget. HARP
never queues it. A transaction recorded for such a request carries the ``over-budget-request-body`` marker. A body
whose two copies exceed the whole budget could never fit, even alone (possible only with the cap removed): it is
answered ``413`` with ``Connection: close`` and no ``Retry-After``, in the same two places.

The trade-off: under a burst of large uploads, some requests get ``503`` while others are in flight, even though each
body is under the cap. Clients that retry after ``Retry-After`` go through once the burst is over. Size the budget for
the uploads you expect at once, and keep it, plus the rest of HARP's memory, under the process's memory limit.

Twice the largest cap, global or per endpoint, must fit in the budget, or HARP refuses to start: a body at the cap
would otherwise never be accepted. Raise both together, as in the example above. A cap set to ``unlimited`` is not
checked: it is bounded by half of the budget, at runtime.

**One client holds a share of the budget.** The request bodies of one client may hold together at most
``request_body_budget_client_share`` percent of the budget (``25`` by default, up to ``100``), so one client sending
many bodies at once, or many HTTP/2 streams on one connection, cannot leave nothing for the others. A request that would
take its client over its share is answered ``503`` with ``Retry-After`` and ``Connection: close``, at once or as soon
as its body crosses the share, while other clients are still admitted. A client's only body in flight is never held to
its share, only to the cap and the budget: the share bounds a client's concurrent bodies, not the size of one. With
``max_request_body_size`` set to ``unlimited`` the share therefore protects no one: a single body may take the whole
budget (charged twice).

The client is the peer address. When the peer is in ``trusted_proxies``, the client is the nearest address in
``X-Forwarded-For`` that is not a trusted proxy (see :ref:`proxy-forwarding-headers`). All streams of one HTTP/2
connection count for the same client.

.. warning::

    Behind a load balancer or gateway that is not listed in ``trusted_proxies``, every request comes from the balancer's
    address: all clients count as one, and their share is that single client's. List the balancer's ranges in
    ``trusted_proxies`` for each client to get its own share, or set the share to ``100`` to rely on the budget alone.

.. code-block:: yaml

    proxy:
      request_body_budget_client_share: 10
      trusted_proxies:
        - 10.0.0.0/8

The transaction ends once the body has been sent, so its duration, and the :doc:`TPDEX </user/performances>`
computed from it, cover the whole exchange including the transfer to the client. When the client goes away before the
end of the body, HARP stops reading the upstream and releases its connection at once, and the transaction is recorded
with the body read until then and the ``client-disconnected`` marker. When
the upstream's connection breaks halfway through a body (a network error, a read timeout included: the upstream stalled and HARP gave up), the client's response has already started, so
it is cut short, and the transaction is recorded as the client saw it (status, headers and the body received) with the
``upstream-disconnected`` marker, as one warning line. The client notices the body is short: on HTTP/1.1 and
HTTP/1.0 the connection is reset at once, on HTTP/2 the stream is reset. Any other failure while reading the body (a
decoding error, for example) is recorded as an error, and logged with its traceback.

The cap applies to the body as the client receives it, for the recording and for the cache alike: a ``gzip`` or
``deflate`` upstream body is measured once decoded, one in another coding
(:ref:`left encoded <proxy-content-codings>`) as it is.

Still buffered:

- Request bodies are read in full before anything is sent upstream, and held in memory
  (`#1130 <https://github.com/msqd/harp/issues/1130>`_).
- Responses that stay open, such as server-sent events and long-polling, are not supported yet: the transaction lasts as
  long as the response, and the http client's read timeout cuts a stream that stays silent for longer
  (`#1129 <https://github.com/msqd/harp/issues/1129>`_).

Remote urls carrying credentials
--------------------------------

An endpoint url may carry credentials (``https://user:password@api.example.com/``). They are sent
upstream as ``Authorization: Basic``, never in the ``Host`` header, and left out of recorded urls and
logs. An ``Authorization`` header already on the request, from the client or a rule, wins: the url
credentials only apply when there is none.

Remote urls carrying a path
:::::::::::::::::::::::::::

An endpoint url may carry a path of its own, which is how you expose one subtree of an upstream
rather than the whole of it. The url acts as the base that an incoming request path is resolved
against, in the ordinary URL sense, so **end it with a slash if you mean it as a prefix**:

.. list-table::
    :header-rows: 1

    * - Endpoint url
      - Request
      - Forwarded to
    * - ``http://example.com``
      - ``/a/b``
      - ``http://example.com/a/b``
    * - ``http://example.com/api/v1/``
      - ``/a/b``
      - ``http://example.com/api/v1/a/b``
    * - ``http://example.com/api/v1``
      - ``/a/b``
      - ``http://example.com/api/a/b``

The last row is why the trailing slash matters: without it, the final segment is treated as a
resource rather than a directory and is replaced, exactly as a relative link on a web page would be.

Path guard
----------

A request may not leave the subtree the endpoint url points at. The proxy appends the request path to
that base path as received, byte for byte, and refuses anything an upstream or the http client could
resolve out of it. These requests get ``400 Bad Request`` and nothing is sent upstream:

- a path with a dot segment, ``.`` or ``..``, wherever it would resolve: ``/a/b/../c`` is refused as
  much as ``/../../admin``. A separator may be ``/``, ``\``, ``%2f`` or ``%5c``, and a dot ``.`` or
  ``%2e``, in any case and any mix, so ``/%2e%2e/admin``, ``/..%2fadmin`` and ``/a%2fb/../..`` are
  refused too;
- a path holding a space or control byte (``0x00`` to ``0x20``, ``0x7f``). HTTP/1.1 servers refuse them
  already, HTTP/2 lets them through. ``%20`` is fine;
- a path the proxy cannot parse, such as ``//[x/``.

Ordinary traffic is unaffected: browsers and HTTP clients resolve dot segments before sending, so
``curl http://harp/a/b/../c`` goes out as ``/a/c`` and is forwarded. Only a client sending the dot
segment as is (``curl --path-as-is``) gets the 400. Dots inside a segment are no dot segment:
``/.well-known/x``, ``/v1.2/x`` and ``/users/a%2eb`` are forwarded unchanged, like other encoded
characters (``/user%3A42``, ``/a%2fb``).

Shapes an upstream may reduce to a dot segment after its own normalisation are refused too, so none
of them relies on the upstream's behaviour:

- ``..;`` and ``.;`` segments (parameters dropped by Tomcat, Spring): ``/..;/..;/admin``,
  ``/%2e%2e;/admin``;
- double or deeper encoding: ``/%252e%252e/admin``;
- overlong UTF-8 dots: ``/%c0%ae%c0%ae/admin``;
- a dot segment followed by an encoded NUL: ``/%2e%2e%00/x``;
- Unicode look-alike dots (fullwidth ``．`` U+FF0E, sent as ``%EF%BC%8E``): ``/%EF%BC%8E%EF%BC%8E/x``.

Legitimate paths are forwarded unchanged: ``/a%2eb``, ``/%20``, ``/%C3%A9``, ``/page;jsessionid=abc``.

.. _proxy-query-string:

Query string
------------

A query string no rule wrote to reaches the upstream as received, byte for byte, so a signature computed over the URL
stays valid: ``?a=x,y&flag&b=%ff`` is forwarded as is. Rules and the dashboard read it decoded (``request.query``).

- Characters a URL cannot hold as they are get percent-encoded, the rest of the query untouched: spaces, control
  characters, ``"``, ``#``, ``<``, ``>`` and non-ASCII characters sent raw as valid UTF-8. Raw bytes that are not valid
  UTF-8 are answered ``400 Bad Request``.
- Once an ``on_request`` rule writes to ``request.query``, by assigning it or changing it in place, the whole query is
  encoded again from the decoded names and values the rule sees, even if the values did not change. A call which
  changes nothing, such as ``pop`` of a name the rule does not see or ``setdefault`` of one it does, is not a write.
- A lone trailing ``?`` is dropped: the server does not tell ``/path?`` from ``/path``.
- A query string in the endpoint url is not forwarded.

What a rule reads and what the upstream reads
:::::::::::::::::::::::::::::::::::::::::::::

While no rule writes to the query, a rule reads it decoded and the upstream receives it raw, so the two can differ:

- ``;``: a rule reads ``a=1;admin=1`` as one parameter, ``a``, where some upstreams read two;
- bytes that are not UTF-8 text once decoded: a rule reads ``%ff`` as the replacement character ``U+FFFD``;
- malformed escapes, such as ``%zz``: a rule reads them as is, an upstream may reject or decode them differently.

A rule that denies on, strips or defaults a query parameter should make the upstream read what it reads. Put this line
first, which forces the encoding:

.. code-block:: python

    request.query = request.query.copy()

See :doc:`the deny rule recipe </apps/rules/patterns>`.

``on_remote_request`` and ``on_remote_response`` patterns that match a query string see it as forwarded: as spelled by
the client while no rule wrote to it, apart from the characters encoded above. Do not deny on a query there.
