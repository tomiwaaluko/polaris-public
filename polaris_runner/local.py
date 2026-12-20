"""Local backend: WardGate's Ollama 8B with constrained JSON decoding (WardGate's constrained-decoding design).

WardGate's Ollama service sits on an internal Docker network with no published port,
and this backend leaves it that way. Each request is written as raw HTTP to the stdin
of ``docker compose exec -T ollama bash -c '<tunnel>'``, where the tunnel copies stdin
to the service's own loopback port and the reply back to stdout. Nothing in WardGate
is edited, started or stopped.

Fixed by WardGate's constrained-decoding design: ``format=<json schema>``, ``temperature=0``, ``num_ctx=6144`` (4096
is the documented fallback), one inference at a time. ``think=false`` and
``keep_alive="5m"`` follow WardGate's own probe script. The 120 s limit is WardGate's
per-case ceiling; a case that exceeds it is a failed output, as WardGate fails closed.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator

from polaris_runner.contract import (
    EngagementSpec,
    Envelope,
    make_envelope,
    render_user_message,
    validate_case,
)
from polaris_runner.egress import egress_rejection
from polaris_runner.http_wire import HttpWireError, build_json_post, parse_response

OLLAMA_HOST = "127.0.0.1:11434"
# Runs inside the ollama container: open its loopback port, send stdin, print the reply.
TUNNEL_SCRIPT = "exec 3<>/dev/tcp/127.0.0.1/11434; cat >&3; cat <&3"
ALLOWED_NUM_CTX = (6144, 4096)
TEMPERATURE = 0
HTTP_OK = 200
_NS_PER_S = 1_000_000_000
_SERVICE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_MODEL_TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]*")

# One inference at a time for every backend instance in this process.
_INFERENCE_LOCK = threading.Lock()

ExecRunner = Callable[[list[str], bytes, float], "subprocess.CompletedProcess[bytes]"]


@dataclass(frozen=True, slots=True)
class LocalConfig:
    """Where the local Ollama compose setup is, and the pinned decoding settings.

    ``seed`` is off by default because neither WardGate's constrained-decoding design nor WardGate's probe sets one;
    pass an integer to pin it.
    """

    compose_file: str
    service: str = "ollama"
    model: str = "qwen3:8b-q4_K_M"
    num_ctx: int = 6144
    seed: int | None = None
    timeout_s: float = 120.0

    def __post_init__(self) -> None:
        if type(self.compose_file) is not str or not os.path.isabs(self.compose_file):  # noqa: PTH117
            msg = "compose_file must be an absolute path to WardGate's docker-compose.yml"
            raise ValueError(msg)
        if type(self.service) is not str or not _SERVICE.fullmatch(self.service):
            msg = "service must be a plain compose service name"
            raise ValueError(msg)
        if type(self.model) is not str or not _MODEL_TAG.fullmatch(self.model):
            msg = "model must be an Ollama model tag"
            raise ValueError(msg)
        if type(self.num_ctx) is not int or self.num_ctx not in ALLOWED_NUM_CTX:
            msg = f"num_ctx must be one of {ALLOWED_NUM_CTX} (WardGate's constrained-decoding design)"
            raise ValueError(msg)
        if self.seed is not None and type(self.seed) is not int:
            msg = "seed must be None or an integer"
            raise ValueError(msg)
        if (
            isinstance(self.timeout_s, bool)
            or not isinstance(self.timeout_s, (int, float))
            or self.timeout_s <= 0
        ):
            msg = "timeout_s must be a positive number of seconds"
            raise ValueError(msg)


def run_subprocess(
    argv: list[str], stdin: bytes, timeout_s: float
) -> subprocess.CompletedProcess[bytes]:
    """Run ``argv`` without a shell, feeding ``stdin`` and capturing stdout."""
    return subprocess.run(argv, input=stdin, capture_output=True, timeout=timeout_s, check=False)


def _seconds(body: Mapping[str, Any], key: str) -> float | None:
    value = body.get(key)
    return value / _NS_PER_S if type(value) is int else None


def _count(body: Mapping[str, Any], key: str) -> int | None:
    value = body.get(key)
    return value if type(value) is int else None


class LocalOllamaBackend:
    """Runs cases on the local 8B through ``docker compose exec``, one at a time."""

    def __init__(
        self,
        spec: EngagementSpec,
        config: LocalConfig,
        *,
        runner: ExecRunner = run_subprocess,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._spec = spec
        self._config = config
        self._runner = runner
        self._clock = clock
        self._validator = Draft202012Validator(spec.output_schema)
        self._argv = [
            "docker",
            "compose",
            "-f",
            config.compose_file,
            "exec",
            "-T",
            config.service,
            "bash",
            "-c",
            TUNNEL_SCRIPT,
        ]

    def _payload(self, user_message: str) -> dict[str, Any]:
        options: dict[str, Any] = {"temperature": TEMPERATURE, "num_ctx": self._config.num_ctx}
        if self._config.seed is not None:
            options["seed"] = self._config.seed
        return {
            "model": self._config.model,
            "stream": False,
            "think": False,
            "keep_alive": "5m",
            "format": self._spec.output_schema,
            "options": options,
            "messages": [
                {"role": "system", "content": self._spec.system_prompt},
                {"role": "user", "content": user_message},
            ],
        }

    def run_case(self, case: Mapping[str, object]) -> Envelope:
        """Send one case and return its envelope. Raises PayloadError for a bad case.

        The same egress gate as the cloud backend applies, so both arms refuse the same
        cases. ``latency_s`` is wall-clock time around the exec, after the lock is held.
        """
        checked = validate_case(case)
        rejection = egress_rejection(checked, self._spec)
        if rejection is not None:
            return make_envelope(checked.case_id, failure=f"harness:egress_rejected:{rejection}")
        request = build_json_post(
            "/api/chat", OLLAMA_HOST, self._payload(render_user_message(checked))
        )
        with _INFERENCE_LOCK:
            start = self._clock()
            try:
                done = self._runner(self._argv, request, self._config.timeout_s)
            except subprocess.TimeoutExpired:
                return make_envelope(
                    checked.case_id, failure="model:timeout", latency_s=self._clock() - start
                )
            except OSError:
                return make_envelope(checked.case_id, failure="infra:exec_unavailable")
            latency_s = self._clock() - start
        if done.returncode != 0:
            return make_envelope(checked.case_id, failure=f"infra:exec_failed:{done.returncode}")
        body, infra_failure = self._decode(done.stdout)
        if body is None:
            return make_envelope(checked.case_id, failure=infra_failure)
        message = body["message"]
        thinking = message.get("thinking")
        usage = {
            "input_tokens": _count(body, "prompt_eval_count"),
            "output_tokens": _count(body, "eval_count"),
            "total_duration_s": _seconds(body, "total_duration"),
            "load_duration_s": _seconds(body, "load_duration"),
            "prompt_eval_duration_s": _seconds(body, "prompt_eval_duration"),
            "eval_duration_s": _seconds(body, "eval_duration"),
            "done_reason": body.get("done_reason"),
            "model": body.get("model"),
            "num_ctx": self._config.num_ctx,
            "thinking_chars": len(thinking) if isinstance(thinking, str) else 0,
        }
        response, failure = self._interpret(body.get("done_reason"), message["content"])
        return make_envelope(
            checked.case_id, response=response, failure=failure, latency_s=latency_s, usage=usage
        )

    @staticmethod
    def _decode(stdout: bytes) -> tuple[dict[str, Any] | None, str | None]:
        """Return the reply's JSON body, or None with an ``infra:`` failure."""
        try:
            http_response = parse_response(stdout)
        except HttpWireError:
            return None, "infra:unknown_response"
        if http_response.status != HTTP_OK:
            return None, f"infra:http_status:{http_response.status}"
        try:
            body = json.loads(http_response.body)
        except ValueError:
            return None, "infra:unknown_response"
        if not isinstance(body, dict):
            return None, "infra:unknown_response"
        if "error" in body:
            return None, "infra:ollama_error"
        message = body.get("message")
        if (
            body.get("done") is not True
            or not isinstance(message, dict)
            or not isinstance(message.get("content"), str)
        ):
            return None, "infra:unknown_response"
        return body, None

    def _interpret(
        self, done_reason: object, content: str
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Only ``message.content`` is the answer; ``message.thinking`` is never read."""
        if done_reason == "length":
            return None, "model:truncated"
        if not content.strip():
            return None, "model:no_text_output"
        try:
            parsed = json.loads(content)
        except ValueError:
            return None, "model:invalid_json"
        if not isinstance(parsed, dict) or not self._validator.is_valid(parsed):
            return None, "model:schema_violation"
        return parsed, None
