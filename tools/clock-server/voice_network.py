"""Recover outgoing voice connections when Windows runs out of dynamic ports."""

from secrets import randbelow
import socket


def connect_with_port_retry(connect, *args, **kwargs):
    try:
        return connect(*args, **kwargs)
    except OSError as error:
        if getattr(error, "winerror", None) != 10048 or kwargs.get("source_address") is not None:
            raise
    # These ports are outside the default Windows dynamic range. Binding is
    # exclusive, so try another port if another process already uses the first.
    for _ in range(3):
        try:
            return connect(*args, **{**kwargs, "source_address": ("0.0.0.0", 35000 + randbelow(12000))})
        except OSError as error:
            if getattr(error, "winerror", None) != 10048:
                raise
            last_error = error
    raise last_error


def connect_tcp(address, timeout, source_address):
    return connect_with_port_retry(socket.create_connection, address, timeout,
                                   source_address=source_address)
