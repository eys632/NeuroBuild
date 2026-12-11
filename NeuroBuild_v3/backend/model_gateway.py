"""Local Ollama access and observable application request state."""

from __future__ import annotations

from collections.abc import Callable
from ipaddress import ip_address
import json
import os
from threading import Lock
from time import monotonic
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from pydantic import BaseModel, ValidationError


ROLES = {"design": "NEUROBUILD_DESIGN_MODEL", "review": "NEUROBUILD_REVIEW_MODEL"}


class ModelError(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ModelGateway:
    def __init__(self) -> None:
        self.lock = Lock()
        self.opener = build_opener(ProxyHandler({}), NoRedirect())
        self.active: dict[str, bool | None] = {}
        self.results: dict[str, dict[str, Any]] = {}

    def name(self, role: str) -> str | None:
        return os.getenv(ROLES[role], "").strip() or None

    def url(self) -> str:
        value = os.getenv("NEUROBUILD_OLLAMA_URL", "http://127.0.0.1:11434").strip()
        try:
            parsed = urlsplit(value)
            address = "127.0.0.1" if parsed.hostname == "localhost" else parsed.hostname
            if (
                parsed.scheme != "http"
                or address is None
                or not ip_address(address).is_loopback
                or parsed.username is not None
                or parsed.password is not None
                or parsed.path not in ("", "/")
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError
            host = f"[{address}]" if ":" in address else address
            return f"http://{host}:{parsed.port or 11434}"
        except ValueError:
            raise ModelError("Ollama 주소에는 로컬 루프백 HTTP 주소를 입력하세요.") from None

    def validate_configuration(self) -> None:
        self.url()
        missing = [variable for role, variable in ROLES.items() if not self.name(role)]
        if missing:
            raise ModelError(f"모델 환경 변수를 설정하세요 ({', '.join(missing)}).")

    def request(self, path: str, timeout: float, body: dict | None = None):
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = Request(self.url() + path, data=data, headers={"Content-Type": "application/json"})
        return self.opener.open(request, timeout=timeout)

    def inventory(self) -> tuple[tuple[set[str] | None, str | None], tuple[set[str] | None, str | None]]:
        return self.model_names("/api/tags"), self.model_names("/api/ps")

    def models(self, inventory) -> list[dict[str, Any]]:
        (installed, install_error), (resident, resident_error) = inventory
        statuses = []
        with self.lock:
            for role in ROLES:
                name = self.name(role)
                lookup = canonical_name(name) if name else None
                running = role in self.active
                last = self.results.get(role, {})
                error = "모델 미설정" if name is None else last.get("error") or install_error or resident_error
                available = lookup in installed if lookup and installed is not None else None
                if available is False and error is None:
                    error = "설치된 모델 목록에서 찾을 수 없습니다."
                statuses.append({
                    "role": role,
                    "name": name,
                    "available": available,
                    "resident": lookup in resident if lookup and resident is not None else None,
                    "inferring": self.active.get(role) if running else (False if name else None),
                    "request_state": "running" if running else "error" if error else "idle" if name else "unknown",
                    "recent_latency_ms": last.get("duration_ms"),
                    "tokens_per_second": last.get("tokens_per_second"),
                    "error": error,
                })
        return statuses

    def model_names(self, path: str) -> tuple[set[str] | None, str | None]:
        try:
            with self.request(path, 1.0) as response:
                results = json.load(response)["models"]
            return {canonical_name(model.get("model") or model["name"]) for model in results}, None
        except (ModelError, HTTPError, URLError, OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            return None, model_error(error)

    def generate(
        self, role: str, instruction: str, payload: dict[str, Any], schema: type[BaseModel],
        checkpoint: Callable[[], None],
    ) -> tuple[BaseModel, dict[str, Any]]:
        name = self.name(role)
        if name is None:
            raise ModelError(f"{ROLES[role]}에 모델을 설정하세요.")
        try:
            timeout = max(1.0, min(600.0, float(os.getenv("NEUROBUILD_MODEL_TIMEOUT", "120"))))
        except ValueError:
            raise ModelError("모델 대기 시간 설정이 올바르지 않습니다.") from None
        body = {
            "model": name,
            "messages": [
                {"role": "system", "content": instruction},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            "format": schema.model_json_schema(),
            "stream": True,
            "think": False,
            "keep_alive": 0,
            "options": {"temperature": 0, "num_predict": 2048},
        }
        started = monotonic()
        fragments = []
        length = 0
        terminal = None
        error_message = None
        tokens_per_second = None
        with self.lock:
            self.active[role] = None
        try:
            checkpoint()
            with self.request("/api/chat", timeout, body) as response:
                for raw in response:
                    checkpoint()
                    if monotonic() - started > timeout:
                        raise TimeoutError
                    if not raw.strip():
                        continue
                    chunk = json.loads(raw)
                    if "error" in chunk:
                        raise ModelError("Ollama가 모델 요청 오류를 반환했습니다.")
                    message = chunk.get("message", {})
                    content = message.get("content", "")
                    if not isinstance(content, str):
                        raise ModelError("모델 응답 형식이 올바르지 않습니다.")
                    if content:
                        length += len(content)
                        if length > 128_000:
                            raise ModelError("모델 응답이 허용된 크기를 초과했습니다.")
                        fragments.append(content)
                    if chunk.get("done") is True:
                        terminal = chunk
                        break
                    if content or message.get("thinking"):
                        with self.lock:
                            self.active[role] = True
            if terminal is None:
                raise ModelError("모델이 응답 완료를 보고하지 않았습니다.")
            if terminal.get("done_reason") == "length":
                raise ModelError("모델 응답이 토큰 한도에 도달했습니다.")
            count = terminal.get("eval_count")
            duration = terminal.get("eval_duration")
            if isinstance(count, int) and isinstance(duration, int) and duration > 0:
                tokens_per_second = round(count * 1_000_000_000 / duration, 2)
            validated = schema.model_validate_json("".join(fragments))
        except (ModelError, HTTPError, URLError, OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            error_message = model_error(error)
            raise ModelError(error_message) from None
        finally:
            metrics = {
                "duration_ms": round((monotonic() - started) * 1000),
                "tokens_per_second": tokens_per_second,
                "error": error_message,
            }
            with self.lock:
                self.active.pop(role, None)
                self.results[role] = metrics
        return validated, metrics


def canonical_name(name: str) -> str:
    return name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"


def model_error(error: Exception) -> str:
    if isinstance(error, ModelError):
        return str(error)
    if isinstance(error, HTTPError):
        return f"Ollama가 HTTP {error.code} 오류를 반환했습니다."
    if isinstance(error, TimeoutError) or (isinstance(error, URLError) and isinstance(error.reason, TimeoutError)):
        return "Ollama 응답 대기 시간이 초과됐습니다."
    if isinstance(error, (URLError, OSError)):
        return "로컬 Ollama에 연결할 수 없습니다."
    if isinstance(error, ValidationError):
        return "모델 결과가 업무 JSON 스키마를 통과하지 못했습니다."
    return "Ollama 응답 형식이 올바르지 않습니다."


gateway = ModelGateway()
