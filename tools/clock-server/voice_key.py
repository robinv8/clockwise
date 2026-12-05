"""Windows per-user encrypted storage for the voice bridge API key."""
import ctypes
import os
from ctypes import wintypes
from pathlib import Path


class DataBlob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def protect(data, decrypt=False):
    crypt = ctypes.WinDLL("Crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("Kernel32", use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [ctypes.POINTER(DataBlob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                         ctypes.POINTER(DataBlob)]
    function.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    raw = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source = DataBlob(len(data), raw)
    result = DataBlob()
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel.LocalFree(result.data)


def key_path(filename):
    return Path(os.environ["LOCALAPPDATA"]) / "Clockwise" / filename


def load(filename="deepseek-key.dpapi"):
    if os.name != "nt":
        return ""
    path = key_path(filename)
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return ""
    return protect(data, decrypt=True).decode("utf-8")


def save(api_key, filename="deepseek-key.dpapi"):
    if os.name != "nt":
        return
    path = key_path(filename)
    encrypted = protect(api_key.encode("utf-8"))
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(encrypted)
    temporary.replace(path)
