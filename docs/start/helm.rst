Helm & Kubernetes
=================

Each release publishes the ``harp-proxy`` chart to the ``oci://ghcr.io/msqd/charts`` registry. The chart version is
the HARP version, and the chart pulls the :doc:`Docker image <docker>` of that version by default.

Install or upgrade
::::::::::::::::::

.. parsed-literal::

    helm upgrade --install my-proxy oci://ghcr.io/msqd/charts/harp-proxy --version |chart_version|

This installs (or upgrades) HARP |chart_version|. Without ``--version``, helm takes the latest published chart. The «my-proxy»
string is the name of the release: choose any name you want.

Container
:::::::::

The pod runs the image entrypoint, ``harp-proxy server``, reading the chart's ConfigMap at ``/etc/harp.yaml``. The image
has no init process: ``harp-proxy`` runs as PID 1 and stops cleanly on ``SIGTERM``, so Kubernetes needs none.

By default the pod runs as the image's unprivileged user (uid and gid 1000), with a read-only root filesystem, no
privilege escalation and every capability dropped; an ``emptyDir`` is mounted at ``/tmp``. Override
``podSecurityContext`` and ``securityContext`` in your values to change it.


Services
::::::::

The dashboard gets a ``<release>-harp-proxy-dashboard`` service (port 4080, ``service.port``). Services are also defined
for each of the endpoints configured in your values. If you define a ``foobar`` endpoint, you will get an internal
``<release>-harp-proxy-foobar`` service in your cluster (or the name you set in the endpoint's ``serviceName``), on port
80, that your applications can use as the proxied endpoint. After an install, the chart notes give the ``kubectl
port-forward`` commands for each of them, and ``helm test <release>`` checks the dashboard service answers.


Ingress
:::::::

You can enable the dashboard ingress by setting ``ingress.enabled`` to ``true`` in your values.

The dashboard requires a login. Without ``dashboard.auth`` in ``harp.settings``, HARP generates a password for the
``admin`` user at each pod start and prints it once in the pod logs (``kubectl logs <pod> | grep "Dashboard login"``),
so it changes whenever the pod restarts. To choose your own users, set ``dashboard.auth`` through ``harp.settings``
(see :doc:`/apps/dashboard/index`). Settings are rendered into the chart's ConfigMap, which is readable by anyone who can read
ConfigMaps in the namespace: use password hashes (``pbkdf2_sha256``), never plain passwords. ``dashboard.auth.type: none``
serves the dashboard unauthenticated and logs a warning at every start: do not use it with a public ingress.


Database
::::::::

The chart has an optional PostgreSQL dependency that can be used to spawn a database for the proxy. You can enable it by
setting ``postgresql.enabled`` to ``true`` in your values, and eventually settings for the related chart.

See `the bitnami/postgresql chart documentation <https://github.com/bitnami/containers/tree/main/bitnami/postgresql>`_.


Values
::::::

.. literalinclude:: ../../misc/helm/charts/harp-proxy/values.yaml
    :language: yaml
