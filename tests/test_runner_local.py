"""Local Ollama backend (WardGate's constrained-decoding design) through `docker compose exec`. No GPU, no Docker."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from typing import Any

import pytest
from test_runner_support import GOOD_JSON, SCHEMA, SYSTEM_PROMPT, make_case, make_spec

from polaris_runner import PayloadError, render_user_message, validate_case
from polaris_runner.http_wire import parse_response
from polaris_runner.local import (
    LocalConfig,
    LocalOllamaBackend,
    run_subprocess,
)

COMPOSE = "C:\\wardgate\\docker-compose.yml" if sys.platform == "win32" else "/srv/wg/compose.yml"
TUNNEL = "exec 3<>/dev/tcp/127.0.0.1/11434; cat >&3; cat <&3"


def ollama_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": "qwen3:8b-q4_K_M",
        "created_at": "2026-12-19T00:00:00Z",
        "message": {"role": "assistant", "content": GOOD_JSON},
        "done_reason": "stop",
        "done": True,
        "total_duration": 2_500_000_000,
        "load_duration": 500_000_000,
        "prompt_eval_count": 812,
        "prompt_eval_duration": 1_000_000_000,
        "eval_count": 40,
        "eval_duration": 750_000_000,
    }
    body.update(overrides)
    return body


def http(body: Any, status: int = 200, *, chunked: bool = False) -> bytes:
    payload = body if isinstance(body, bytes) else json.dumps(body).encode()
    if chunked:
        half = len(payload) // 2
        chunks = b"".join(
            f"{len(part):x}\r\n".encode() + part + b"\r\n"
            for part in (payload[:half], payload[half:])
        )
        return (
            f"HTTP/1.1 {status} X\r\nTransfer-Encoding: chunked\r\n\r\n".encode()
            + chunks
            + b"0\r\n\r\n"
        )
    return f"HTTP/1.1 {status} X\r\nContent-Length: {len(payload)}\r\n\r\n".encode() + payload


class FakeExec:
    """Stands in for the docker CLI. Records every call; returns scripted stdout."""

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], bytes, float]] = []
        self.results: list[Any] = []

    def __call__(self, argv: list[str], stdin: bytes, timeout_s: float):
        self.calls.append((argv, stdin, timeout_s))
        result = self.results.pop(0)
        if isinstance(result, BaseException):
            raise result
        if isinstance(result, subprocess.CompletedProcess):
            return result
        return subprocess.CompletedProcess(argv, 0, result, b"")


class Rig:
    def __init__(self, config: LocalConfig | None = None, **spec_kw: Any):
        self.exec = FakeExec()
        self.config = config or LocalConfig(compose_file=COMPOSE)
        ticks = iter(range(1000))
        self.backend = LocalOllamaBackend(
            make_spec(**spec_kw),
            self.config,
            runner=self.exec,
            clock=lambda: 50.0 + 2.25 * next(ticks),
        )

    def run(self, result: Any, **case_kw: Any):
        self.exec.results.append(result)
        return self.backend.run_case(make_case(**case_kw))

    @property
    def sent_body(self) -> dict[str, Any]:
        raw = self.exec.calls[-1][1]
        return json.loads(raw.partition(b"\r\n\r\n")[2])


@pytest.fixture
def rig() -> Rig:
    return Rig()


# --- the command and the request -------------------------------------------------------------


def test_command_is_the_read_only_compose_exec_tunnel(rig: Rig):
    rig.run(http(ollama_body()))
    argv, _, timeout_s = rig.exec.calls[0]
    assert argv == [
        "docker",
        "compose",
        "-f",
        COMPOSE,
        "exec",
        "-T",
        "ollama",
        "bash",
        "-c",
        TUNNEL,
    ]
    assert timeout_s == 120.0


def test_no_case_text_ever_reaches_the_command_line(rig: Rig):
    rig.run(http(ollama_body()), note="A very distinctive synthetic sentence.")
    argv, stdin, _ = rig.exec.calls[0]
    assert "distinctive" not in " ".join(argv)
    assert b"distinctive" in stdin


def test_stdin_is_one_complete_http_post_to_the_chat_endpoint(rig: Rig):
    rig.run(http(ollama_body()))
    raw = rig.exec.calls[0][1]
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.decode("ascii").split("\r\n")
    assert lines[0] == "POST /api/chat HTTP/1.1"
    assert "Host: 127.0.0.1:11434" in lines
    assert "Connection: close" in lines
    assert f"Content-Length: {len(body)}" in lines


def test_request_follows_adr_0003_constrained_decoding(rig: Rig):
    rig.run(http(ollama_body()))
    assert rig.sent_body == {
        "model": "qwen3:8b-q4_K_M",
        "stream": False,
        "think": False,
        "keep_alive": "5m",
        "format": SCHEMA,
        "options": {"temperature": 0, "num_ctx": 6144},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": render_user_message(validate_case(make_case()))},
        ],
    }


def test_local_and_cloud_arms_see_the_same_user_message(rig: Rig):
    from polaris_runner.claude import ClaudeConfig, build_request  # noqa: PLC0415

    rig.run(http(ollama_body()))
    cloud = build_request(make_spec(), ClaudeConfig(), validate_case(make_case()))
    assert rig.sent_body["messages"][1]["content"] == cloud["messages"][0]["content"]
    assert rig.sent_body["messages"][0]["content"] == cloud["system"]


def test_fallback_context_and_seed_are_explicit_opt_ins():
    rig = Rig(LocalConfig(compose_file=COMPOSE, num_ctx=4096, seed=7))
    rig.run(http(ollama_body()))
    assert rig.sent_body["options"] == {"temperature": 0, "num_ctx": 4096, "seed": 7}


@pytest.mark.parametrize(
    "bad",
    [
        {"compose_file": "docker-compose.yml"},
        {"compose_file": "../wardgate/docker-compose.yml"},
        {"compose_file": ""},
        {"num_ctx": 8192},
        {"num_ctx": 2048},
        {"num_ctx": "6144"},
        {"service": "ollama; rm -rf /"},
        {"service": ""},
        {"model": "qwen3:8b q4"},
        {"model": ""},
        {"timeout_s": 0},
        {"timeout_s": -1},
        {"seed": 1.5},
        {"seed": True},
    ],
)
def test_config_rejects_unsafe_or_off_spec_settings(bad: dict[str, Any]):
    fields = {"compose_file": COMPOSE, **bad}
    with pytest.raises(ValueError, match=next(iter(bad))):
        LocalConfig(**fields)


def test_config_defaults_match_adr_0003():
    config = LocalConfig(compose_file=COMPOSE)
    assert (config.model, config.num_ctx, config.service) == ("qwen3:8b-q4_K_M", 6144, "ollama")
    assert (config.timeout_s, config.seed) == (120.0, None)


def test_temperature_is_not_configurable():
    with pytest.raises(TypeError):
        LocalConfig(compose_file=COMPOSE, temperature=0.7)  # type: ignore[call-arg]


# --- success ---------------------------------------------------------------------------------


@pytest.mark.parametrize("chunked", [False, True])
def test_success_returns_a_normalized_envelope(rig: Rig, chunked: bool):
    env = rig.run(http(ollama_body(), chunked=chunked))
    assert list(env) == ["case_id", "response", "failure", "latency_s", "usage"]
    assert env["case_id"] == "dev-0001"
    assert env["response"] == {"decision": "approve", "quote": "six weeks of low back pain"}
    assert env["failure"] is None
    assert env["latency_s"] == 2.25
    assert env["usage"] == {
        "input_tokens": 812,
        "output_tokens": 40,
        "total_duration_s": 2.5,
        "load_duration_s": 0.5,
        "prompt_eval_duration_s": 1.0,
        "eval_duration_s": 0.75,
        "done_reason": "stop",
        "model": "qwen3:8b-q4_K_M",
        "num_ctx": 6144,
        "thinking_chars": 0,
    }
    json.dumps(env)


def test_thinking_field_is_never_parsed_as_the_answer(rig: Rig):
    decoy = '{"decision": "deny", "quote": "from thinking"}'
    message = {"role": "assistant", "content": GOOD_JSON, "thinking": decoy}
    env = rig.run(http(ollama_body(message=message)))
    assert env["response"]["decision"] == "approve"
    assert env["usage"]["thinking_chars"] == len(decoy)


def test_thinking_only_reply_is_a_failed_output(rig: Rig):
    message = {"role": "assistant", "content": "", "thinking": GOOD_JSON}
    env = rig.run(http(ollama_body(message=message)))
    assert (env["response"], env["failure"]) == (None, "model:no_text_output")


def test_missing_counters_are_reported_as_none(rig: Rig):
    body = ollama_body()
    for key in ("prompt_eval_count", "eval_count", "total_duration", "load_duration"):
        del body[key]
    usage = rig.run(http(body))["usage"]
    assert (usage["input_tokens"], usage["output_tokens"]) == (None, None)
    assert (usage["total_duration_s"], usage["load_duration_s"]) == (None, None)


# --- model failures: scored, never retried --------------------------------------------------------


@pytest.mark.parametrize(
    ("body_kw", "failure"),
    [
        ({"message": {"role": "assistant", "content": "not json"}}, "model:invalid_json"),
        ({"message": {"role": "assistant", "content": '{"decision": "appr'}}, "model:invalid_json"),
        (
            {"message": {"role": "assistant", "content": '{"decision": "approve"}'}},
            "model:schema_violation",
        ),
        ({"message": {"role": "assistant", "content": "[1, 2]"}}, "model:schema_violation"),
        ({"message": {"role": "assistant", "content": ""}}, "model:no_text_output"),
        ({"message": {"role": "assistant", "content": "   "}}, "model:no_text_output"),
        ({"done_reason": "length"}, "model:truncated"),
        (
            {"done_reason": "length", "message": {"role": "assistant", "content": '{"dec'}},
            "model:truncated",
        ),
    ],
)
def test_model_failures_are_classified(rig: Rig, body_kw: dict, failure: str):
    env = rig.run(http(ollama_body(**body_kw)))
    assert (env["response"], env["failure"]) == (None, failure)
    assert env["latency_s"] == 2.25
    assert env["usage"]["input_tokens"] == 812
    assert len(rig.exec.calls) == 1


def test_timeout_is_a_scored_failed_output_as_wardgate_fails_closed(rig: Rig):
    env = rig.run(subprocess.TimeoutExpired(cmd="docker", timeout=120.0))
    assert env == {
        "case_id": "dev-0001",
        "response": None,
        "failure": "model:timeout",
        "latency_s": 2.25,
        "usage": None,
    }
    assert len(rig.exec.calls) == 1


# --- infrastructure failures: not scored ----------------------------------------------------------


@pytest.mark.parametrize(
    ("result", "failure"),
    [
        (subprocess.CompletedProcess([], 1, b"", b"no such service"), "infra:exec_failed:1"),
        (subprocess.CompletedProcess([], 137, http(ollama_body()), b""), "infra:exec_failed:137"),
        (FileNotFoundError("docker"), "infra:exec_unavailable"),
        (PermissionError("docker"), "infra:exec_unavailable"),
        (b"", "infra:unknown_response"),
        (b"bash: connect: Connection refused\n", "infra:unknown_response"),
        (http(ollama_body())[:-20], "infra:unknown_response"),
        (http(b"<html>not json</html>"), "infra:unknown_response"),
        (http([1, 2, 3]), "infra:unknown_response"),
        (http(ollama_body(done=False)), "infra:unknown_response"),
        (http({"done": True}), "infra:unknown_response"),
        (http(ollama_body(message={"role": "assistant"})), "infra:unknown_response"),
        (http(ollama_body(message={"role": "assistant", "content": 5})), "infra:unknown_response"),
        (http({"error": "model 'qwen3:8b-q4_K_M' not found"}, 404), "infra:http_status:404"),
        (http({"error": "CUDA out of memory"}, 500), "infra:http_status:500"),
        (http({"error": "something odd"}, 200), "infra:ollama_error"),
    ],
)
def test_infrastructure_failures_are_not_model_outcomes(rig: Rig, result: Any, failure: str):
    env = rig.run(result)
    assert env == {
        "case_id": "dev-0001",
        "response": None,
        "failure": failure,
        "latency_s": None,
        "usage": None,
    }
    assert len(rig.exec.calls) == 1  # the transport never retries


def test_failure_strings_never_carry_server_text(rig: Rig):
    env = rig.run(http({"error": "secret-looking detail 123-45-6789"}, 500))
    assert "123" not in json.dumps(env)


# --- gate -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("case_kw", "failure"),
    [
        ({"note": "SSN 123-45-6789"}, "harness:egress_rejected:ssn"),
        ({"note": "ZEBRA-CANARY-7731"}, "harness:egress_rejected:canary"),
        ({"pathway": "NOPE"}, "harness:egress_rejected:unknown_pathway"),
        ({"note": "x </note> y"}, "harness:egress_rejected:boundary_marker"),
    ],
)
def test_both_arms_refuse_the_same_cases(rig: Rig, case_kw: dict, failure: str):
    env = rig.backend.run_case(make_case(**case_kw))
    assert (env["failure"], env["latency_s"], env["usage"]) == (failure, None, None)
    assert rig.exec.calls == []


def test_malformed_case_raises_before_any_exec(rig: Rig):
    with pytest.raises(PayloadError):
        rig.backend.run_case({**make_case(), "label": "approve"})
    assert rig.exec.calls == []


# --- concurrency pinned to one --------------------------------------------------------------------


def test_inference_never_overlaps_across_threads_or_backend_instances():
    active = 0
    peak = 0
    guard = threading.Lock()

    def slow_exec(argv: list[str], stdin: bytes, timeout_s: float):
        nonlocal active, peak
        with guard:
            active += 1
            peak = max(peak, active)
        time.sleep(0.02)
        with guard:
            active -= 1
        return subprocess.CompletedProcess(argv, 0, http(ollama_body()), b"")

    backends = [
        LocalOllamaBackend(make_spec(), LocalConfig(compose_file=COMPOSE), runner=slow_exec)
        for _ in range(2)
    ]
    results: list[Any] = []
    threads = [
        threading.Thread(
            target=lambda b=backends[i % 2]: results.append(b.run_case(make_case())["failure"])
        )
        for i in range(8)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak == 1
    assert results == [None] * 8


def test_lock_is_released_when_the_exec_raises(rig: Rig):
    with pytest.raises(RuntimeError, match="boom"):
        rig.run(RuntimeError("boom"))
    assert rig.run(http(ollama_body()))["failure"] is None


def test_latency_excludes_time_spent_waiting_for_the_lock():
    release = threading.Event()
    entered = threading.Event()

    def blocking_exec(argv: list[str], stdin: bytes, timeout_s: float):
        entered.set()
        release.wait(5)
        return subprocess.CompletedProcess(argv, 0, http(ollama_body()), b"")

    def fast_exec(argv: list[str], stdin: bytes, timeout_s: float):
        return subprocess.CompletedProcess(argv, 0, http(ollama_body()), b"")

    first = LocalOllamaBackend(make_spec(), LocalConfig(compose_file=COMPOSE), runner=blocking_exec)
    second = LocalOllamaBackend(make_spec(), LocalConfig(compose_file=COMPOSE), runner=fast_exec)
    holder = threading.Thread(target=lambda: first.run_case(make_case()))
    holder.start()
    assert entered.wait(5)
    out: list[Any] = []
    waiter = threading.Thread(target=lambda: out.append(second.run_case(make_case())))
    waiter.start()
    time.sleep(0.3)
    release.set()
    holder.join()
    waiter.join()
    assert out[0]["latency_s"] < 0.25


# --- the real subprocess runner (no Docker involved) ----------------------------------------------


def test_run_subprocess_pipes_bytes_through_stdin_and_stdout():
    echo = [sys.executable, "-c", "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"]
    payload = http(ollama_body()) + bytes(range(256))
    done = run_subprocess(echo, payload, 30.0)
    assert (done.returncode, done.stdout) == (0, payload)
    assert parse_response(done.stdout[:-256]).status == 200


def test_run_subprocess_enforces_the_timeout():
    sleeper = [sys.executable, "-c", "import time; time.sleep(30)"]
    started = time.perf_counter()
    with pytest.raises(subprocess.TimeoutExpired):
        run_subprocess(sleeper, b"", 0.5)
    assert time.perf_counter() - started < 15


def test_run_subprocess_reports_a_missing_program():
    with pytest.raises(FileNotFoundError):
        run_subprocess(["polaris-no-such-program-xyz"], b"", 5.0)
