"""
Module 5 - Dynamic Port Manager

Responsible for:
- checking whether a preferred port is free
- scanning a configured range for the next available port
- keeping an in-memory registry of ports currently reserved by this
  process (guards against handing the same port to two deployments
  that are launching at the same moment, before the OS socket is bound)
"""
import socket
import threading

_lock = threading.Lock()
_reserved = set()


def is_port_free(port: int, host: str = "127.0.0.1") -> bool:
    """Return True if a TCP socket can bind to (host, port) right now."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
            return True
        except OSError:
            return False


def find_free_port(preferred_port: int, range_start: int, range_end: int):
    """
    Try the preferred port first. If it's busy, scan upward through the
    configured range for the next free one. Returns (port, was_preferred_busy).
    Raises RuntimeError if nothing in the range is available.
    """
    with _lock:
        if (
            range_start <= preferred_port <= range_end
            and preferred_port not in _reserved
            and is_port_free(preferred_port)):
            _reserved.add(preferred_port)
            return preferred_port, False

        for candidate in range(range_start, range_end + 1):
            if candidate in _reserved:
                continue
            if is_port_free(candidate):
                _reserved.add(candidate)
                return candidate, True

    raise RuntimeError("No free ports available in the configured range.")


def release_port(port: int):
    if not isinstance(port, int):
        return

    with _lock:
        _reserved.discard(port)
