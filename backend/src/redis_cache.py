"""Minimal Redis RESP client for the shared fact cache.

Uses only the standard library so the same code runs under uvicorn and inside
Cloudflare Python Workers, where socket calls are bridged to connect().
"""

import gzip
import json
import socket
from typing import Any

from . import settings


class RedisUnavailable(RuntimeError):
    pass


def configured() -> bool:
    return bool(
        settings.REDIS_HOST and settings.REDIS_PORT and settings.REDIS_PASSWORD
    )


def _encode(*parts: Any) -> bytes:
    out = f"*{len(parts)}\r\n".encode()
    for part in parts:
        if isinstance(part, str):
            part = part.encode()
        elif not isinstance(part, bytes):
            part = str(part).encode()
        out += b"$%d\r\n" % len(part) + part + b"\r\n"
    return out


class _Reader:
    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.buf = b""

    def _fill(self) -> None:
        data = self.sock.recv(65536)
        if not data:
            raise RedisUnavailable("Redis closed the connection")
        self.buf += data

    def line(self) -> bytes:
        while b"\r\n" not in self.buf:
            self._fill()
        line, self.buf = self.buf.split(b"\r\n", 1)
        return line

    def read(self, size: int) -> bytes:
        while len(self.buf) < size + 2:
            self._fill()
        data, self.buf = self.buf[:size], self.buf[size:]
        self.buf = self.buf[2:]
        return data


def _parse(reader: _Reader) -> Any:
    line = reader.line()
    prefix, rest = line[:1], line[1:]
    if prefix == b"+":
        return rest.decode()
    if prefix == b"-":
        raise RedisUnavailable(rest.decode())
    if prefix == b":":
        return int(rest)
    if prefix == b"$":
        size = int(rest)
        if size == -1:
            return None
        return reader.read(size)
    if prefix == b"*":
        count = int(rest)
        if count == -1:
            return None
        return [_parse(reader) for _ in range(count)]
    raise RedisUnavailable(f"unexpected RESP prefix {prefix!r}")


def _connect() -> tuple[socket.socket, _Reader]:
    if not configured():
        raise RedisUnavailable("Redis is not configured")
    sock = socket.create_connection(
        (settings.REDIS_HOST, settings.REDIS_PORT),
        timeout=settings.REDIS_TIMEOUT_SECONDS,
    )
    reader = _Reader(sock)
    command = ("AUTH", settings.REDIS_USER, settings.REDIS_PASSWORD)
    if not settings.REDIS_USER:
        command = ("AUTH", settings.REDIS_PASSWORD)
    _send(sock, reader, *command)
    return sock, reader


def _send(sock: socket.socket, reader: _Reader, *parts: Any) -> Any:
    sock.sendall(_encode(*parts))
    return _parse(reader)


def ping() -> bool:
    sock, reader = _connect()
    try:
        return _send(sock, reader, "PING") == "PONG"
    finally:
        sock.close()


def get(key: str) -> bytes | None:
    sock, reader = _connect()
    try:
        return _send(sock, reader, "GET", key)
    finally:
        sock.close()


def mget(keys: list[str]) -> list[bytes | None]:
    if not keys:
        return []
    sock, reader = _connect()
    try:
        return _send(sock, reader, "MGET", *keys)
    finally:
        sock.close()


def set(key: str, value: bytes, ttl: int | None = None) -> None:
    sock, reader = _connect()
    try:
        if ttl is None:
            _send(sock, reader, "SET", key, value)
        else:
            _send(sock, reader, "SET", key, value, "EX", ttl)
    finally:
        sock.close()


def delete(*keys: str) -> None:
    if not keys:
        return
    sock, reader = _connect()
    try:
        _send(sock, reader, "DEL", *keys)
    finally:
        sock.close()


def sadd(key: str, member: str) -> None:
    sock, reader = _connect()
    try:
        _send(sock, reader, "SADD", key, member)
    finally:
        sock.close()


def srem(key: str, *members: str) -> None:
    if not members:
        return
    sock, reader = _connect()
    try:
        _send(sock, reader, "SREM", key, *members)
    finally:
        sock.close()


def smembers(key: str) -> list[str]:
    sock, reader = _connect()
    try:
        members = _send(sock, reader, "SMEMBERS", key)
    finally:
        sock.close()
    return [m.decode() if isinstance(m, bytes) else str(m) for m in members or []]


def get_json(key: str) -> Any:
    raw = get(key)
    if raw is None:
        return None
    return json.loads(gzip.decompress(raw))


def set_json(key: str, value: Any, ttl: int | None = None) -> None:
    payload = gzip.compress(json.dumps(value, separators=(",", ":")).encode())
    set(key, payload, ttl)


def decode_json_pages(blobs: list[bytes | None]) -> list[list[dict]]:
    pages: list[list[dict]] = []
    for blob in blobs:
        if blob is None:
            raise RedisUnavailable("missing cache page")
        pages.append(json.loads(gzip.decompress(blob)))
    return pages
