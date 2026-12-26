"""The network guard. Importing this package makes any connection that
leaves the machine raise AssertionError. Tests use fixtures and a server
on 127.0.0.1."""
from __future__ import annotations

import socket

_LOCAL = {"127.0.0.1", "::1", "localhost"}
_real_connect = socket.socket.connect
_real_getaddrinfo = socket.getaddrinfo


def _host_of(address):
    if isinstance(address, (tuple, list)) and address:
        return address[0]
    return address


def _refuse(host):
    raise AssertionError("tests never touch the network (asked for %r)" % (host,))


def _guarded_connect(self, address):
    if self.family in (socket.AF_INET, socket.AF_INET6):
        host = _host_of(address)
        if host not in _LOCAL:
            _refuse(host)
    return _real_connect(self, address)


def _guarded_getaddrinfo(host, *args, **kwargs):
    if host not in _LOCAL:
        _refuse(host)
    return _real_getaddrinfo(host, *args, **kwargs)


socket.socket.connect = _guarded_connect
socket.getaddrinfo = _guarded_getaddrinfo


# The tests' own server speaks plain http on 127.0.0.1; production never accepts that.
from codexlibre import catalog as _catalog  # noqa: E402

_catalog.ALLOW_LOOPBACK_HTTP = True
