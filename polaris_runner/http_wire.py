"""Raw HTTP/1.1 over a byte pipe.

The local backend reaches Ollama through ``docker compose exec``: it writes one whole
request to the process's stdin and reads one whole response from its stdout. This
module builds that request and parses that response. Parsing is delegated to the
standard library's ``http.client`` (status line, headers, Content-Length, chunked
bodies, trailers), with extra checks for the cases it lets through silently.
"""

from __future__ import annotations

import http.client
import io
import json
import re
from dataclasses import dataclass
from typing import Any, cast

_PATH = re.compile(r"/[A-Za-z0-9._~/-]*")
_HOST = re.compile(r"[A-Za-z0-9.-]+(?::\d{1,5})?")
_HEADER_END = (b"\r\n\r\n", b"\n\n")


class HttpWireError(ValueError):
    """The bytes are not one complete, well-formed HTTP response."""


@dataclass(frozen=True, slots=True)
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes


def build_json_post(path: str, host: str, payload: Any) -> bytes:  # noqa: ANN401 - any JSON value
    """One self-contained ``POST`` with a JSON body, as bytes ready for a pipe.

    ``Connection: close`` makes the server end the stream after its response, which is
    how the reader on the other side of the pipe knows the response is complete. The
    body is ASCII-only JSON, so no shell or code page between here and the socket can
    alter it.
    """
    if not _PATH.fullmatch(path):
        msg = "path must be an absolute ASCII URL path without spaces"
        raise ValueError(msg)
    if not _HOST.fullmatch(host):
        msg = "host must be a plain host name with an optional port"
        raise ValueError(msg)
    body = json.dumps(payload, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode(
        "ascii"
    )
    head = (
        f"POST {path} HTTP/1.1\r\n"
        f"Host: {host}\r\n"
        "Content-Type: application/json\r\n"
        "Accept: application/json\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n"
        "\r\n"
    )
    return head.encode("ascii") + body


class _Buffer(io.BytesIO):
    """A BytesIO that survives ``http.client`` closing it, so leftovers can be checked."""

    def close(self) -> None:
        pass


class _PipeSocket:
    def __init__(self, buffer: _Buffer) -> None:
        self._buffer = buffer

    def makefile(self, *_args: object, **_kwargs: object) -> _Buffer:
        return self._buffer


def parse_response(raw: bytes) -> HttpResponse:
    """Parse exactly one HTTP response. Raises HttpWireError if it is not complete."""
    if not isinstance(raw, (bytes, bytearray)):
        msg = "raw must be bytes"
        raise TypeError(msg)
    data = bytes(raw)
    if not any(marker in data for marker in _HEADER_END):
        msg = "no complete HTTP header block"
        raise HttpWireError(msg)
    buffer = _Buffer(data)
    # http.client only calls makefile() on its socket, so a pipe-backed stand-in is enough.
    response = http.client.HTTPResponse(cast("Any", _PipeSocket(buffer)), method="POST")
    try:
        response.begin()
        declared = response.getheader("content-length")
        if declared is not None and not declared.strip().isdigit():
            msg = "Content-Length is not a number"
            raise HttpWireError(msg)
        body = response.read()
    except (http.client.HTTPException, OSError, ValueError) as exc:
        if isinstance(exc, HttpWireError):
            raise
        msg = f"malformed or truncated HTTP response: {type(exc).__name__}"
        raise HttpWireError(msg) from exc
    if buffer.read(1):
        msg = "unexpected bytes after the HTTP response"
        raise HttpWireError(msg)
    headers = {name.lower(): value for name, value in response.getheaders()}
    return HttpResponse(status=response.status, headers=headers, body=body)
