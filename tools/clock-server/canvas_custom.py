"""Restricted file lookup for integration into the private LAN Canvas server.

The caller must only invoke this for request paths. Return None for a missing
or invalid resource; the original Canvas server's static whitelist stays intact.
"""
import os
import re
import stat
from pathlib import Path

_PATH = re.compile(r'^/(user-[0-9a-f]{24})\.json$')
_LIMIT = 22000


def read_custom(request_path, root='/canvas/custom'):
    match = _PATH.fullmatch(request_path)
    directory = Path(root)
    if not match or directory.is_symlink() or not directory.is_dir():
        return None
    path = directory / (match.group(1) + '.json')
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
        with os.fdopen(fd, 'rb') as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                return None
            body = file.read(_LIMIT + 1)
        return body if len(body) <= _LIMIT else None
    except (OSError, ValueError):
        return None
