"""Raw HTTP/1.1 request building and response parsing for the compose-exec transport."""

from __future__ import annotations

import json

import pytest

from polaris_runner.http_wire import HttpWireError, build_json_post, parse_response

HOST = "127.0.0.1:11434"


def response(head: str, body: bytes = b"") -> bytes:
    return head.replace("\n", "\r\n").encode("ascii") + body


# --- building the request ------------------------------------------------------------------


def test_request_is_a_complete_http_1_1_post_that_asks_the_server_to_close():
    raw = build_json_post("/api/chat", HOST, {"model": "m", "stream": False})
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.decode("ascii").split("\r\n")
    assert lines[0] == "POST /api/chat HTTP/1.1"
    headers = dict(line.split(": ", 1) for line in lines[1:])
    assert headers == {
        "Host": HOST,
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Content-Length": str(len(body)),
        "Connection": "close",
    }
    assert json.loads(body) == {"model": "m", "stream": False}


def test_request_body_is_pure_ascii_and_round_trips_unicode():
    payload = {"note": "naïve — 37.2 °C\nline two", "emoji": "\U0001f9ea"}
    raw = build_json_post("/api/chat", HOST, payload)
    raw.decode("ascii")  # must not raise: safe through any pipe or code page
    body = raw.partition(b"\r\n\r\n")[2]
    assert json.loads(body) == payload
    assert b"\n" not in body


def test_content_length_counts_bytes():
    raw = build_json_post("/api/chat", HOST, {"k": "é" * 10})
    head, _, body = raw.partition(b"\r\n\r\n")
    assert f"Content-Length: {len(body)}".encode() in head


@pytest.mark.parametrize(
    ("path", "host"),
    [
        ("/api/chat\r\nX-Evil: 1", HOST),
        ("/api/chat HTTP/1.1", HOST),
        ("api/chat", HOST),
        ("/api/chät", HOST),
        ("/api/chat", "127.0.0.1:11434\r\nX-Evil: 1"),
        ("/api/chat", "host with space"),
        ("/api/chat", ""),
    ],
)
def test_request_line_and_host_cannot_be_used_for_header_injection(path: str, host: str):
    with pytest.raises(ValueError, match=r"path|host"):
        build_json_post(path, host, {})


def test_unserializable_payload_is_refused():
    with pytest.raises(TypeError):
        build_json_post("/api/chat", HOST, {"x": object()})


# --- parsing the response ------------------------------------------------------------------


def test_content_length_response():
    raw = response(
        "HTTP/1.1 200 OK\nContent-Type: application/json\nContent-Length: 11\n\n", b'{"ok":true}'
    )
    parsed = parse_response(raw)
    assert (parsed.status, parsed.body) == (200, b'{"ok":true}')
    assert parsed.headers["content-type"] == "application/json"


def test_chunked_response_with_extensions_and_trailers():
    body = b'5\r\n{"ok"\r\n6;ext=1\r\n:true}\r\n0\r\nX-Trailer: t\r\n\r\n'
    raw = response("HTTP/1.1 200 OK\nTransfer-Encoding: chunked\n\n", body)
    assert parse_response(raw).body == b'{"ok":true}'


def test_response_without_length_is_read_to_the_end():
    raw = response("HTTP/1.1 200 OK\nConnection: close\n\n", b'{"ok":true}')
    assert parse_response(raw).body == b'{"ok":true}'


def test_http_1_0_response_is_read_to_the_end():
    raw = response("HTTP/1.0 200 OK\nContent-Type: application/json\n\n", b"{}")
    assert parse_response(raw).body == b"{}"


def test_header_names_are_case_insensitive():
    raw = response("HTTP/1.1 200 OK\ncOnTeNt-LeNgTh: 2\nX-Request-Id: abc\n\n", b"{}")
    parsed = parse_response(raw)
    assert parsed.body == b"{}"
    assert parsed.headers["x-request-id"] == "abc"


def test_interim_100_continue_is_skipped():
    raw = response("HTTP/1.1 100 Continue\n\nHTTP/1.1 200 OK\nContent-Length: 2\n\n", b"{}")
    assert (parse_response(raw).status, parse_response(raw).body) == (200, b"{}")


@pytest.mark.parametrize("status", [400, 404, 500, 503])
def test_error_statuses_are_returned_not_raised(status: int):
    raw = response(f"HTTP/1.1 {status} Nope\nContent-Length: 17\n\n", b'{"error":"nope!"}')
    parsed = parse_response(raw)
    assert (parsed.status, parsed.body) == (status, b'{"error":"nope!"}')


def test_binary_body_bytes_survive():
    payload = bytes(range(256))
    raw = response(f"HTTP/1.1 200 OK\nContent-Length: {len(payload)}\n\n", payload)
    assert parse_response(raw).body == payload


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"\r\n",
        b"not http at all",
        b"bash: connect: Connection refused\n",
        b"HTTP/1.1 200 OK",  # no header terminator
        b"HTTP/1.1 abc OK\r\n\r\n",
        b"HTTP/9.9 200 OK\r\n\r\n",
        response("HTTP/1.1 200 OK\nContent-Length: 50\n\n", b'{"cut": "short"'),
        response("HTTP/1.1 200 OK\nContent-Length: nope\n\n", b"{}"),
        response("HTTP/1.1 200 OK\nTransfer-Encoding: chunked\n\n", b'5\r\n{"ok"\r\n'),
        response("HTTP/1.1 200 OK\nTransfer-Encoding: chunked\n\n", b"zz\r\nabc\r\n0\r\n\r\n"),
        response("HTTP/1.1 200 OK\nTransfer-Encoding: chunked\n\n", b"5\r\nab"),
        response("HTTP/1.1 200 OK\nContent-Length: 2\n\n", b"{}HTTP/1.1 200 OK\r\n\r\n"),
        response("HTTP/1.1 200 OK\nContent-Length: 2\n\n", b"{}trailing"),
        response("HTTP/1.1 100 Continue\n\n"),
        b"HTTP/1.1 200 OK\r\n" + b"X-Long: " + b"a" * 70_000 + b"\r\n\r\n",
        b"HTTP/1.1 200 OK\r\n" + b"".join(b"X-%d: v\r\n" % i for i in range(150)) + b"\r\n",
    ],
)
def test_malformed_or_truncated_responses_raise(raw: bytes):
    with pytest.raises(HttpWireError):
        parse_response(raw)


def test_non_bytes_input_is_refused():
    with pytest.raises(TypeError):
        parse_response("HTTP/1.1 200 OK\r\n\r\n")  # type: ignore[arg-type]
