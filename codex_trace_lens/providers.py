from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


JsonObject = dict[str, Any]


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    display_name: str
    base_url: str
    wire_api: str
    default_model: str
    env_key: str
    env_file_key: str
    codex_native: bool


PROVIDER_REGISTRY: dict[str, ProviderSpec] = {
    "deepseek": ProviderSpec(
        name="deepseek",
        display_name="DeepSeek",
        base_url="https://api.deepseek.com",
        wire_api="chat_completions",
        default_model="deepseek-chat",
        env_key="DEEPSEEK_API_KEY",
        env_file_key="DEEPSEEK_API_KEY_FILE",
        codex_native=False,
    ),
    "openai": ProviderSpec(
        name="openai",
        display_name="OpenAI API",
        base_url="https://api.openai.com/v1",
        wire_api="responses",
        default_model="gpt-5.5",
        env_key="OPENAI_API_KEY",
        env_file_key="OPENAI_API_KEY_FILE",
        codex_native=True,
    ),
}
DEFAULT_PROVIDERS = PROVIDER_REGISTRY


class ProviderError(RuntimeError):
    pass


def local_config_path(home: Path) -> Path:
    return home / "providers.local.json"


def write_local_config(
    home: Path,
    *,
    deepseek_key_file: Path | None = None,
    openai_key_file: Path | None = None,
    provider_key_files: dict[str, Path] | None = None,
) -> Path:
    config_path = local_config_path(home)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    existing = read_local_config(home)
    providers = dict(existing.get("providers") or {})
    write_provider_key_files(providers, provider_key_files or {})
    if deepseek_key_file is not None:
        providers.setdefault("deepseek", {})
        providers["deepseek"]["api_key_file"] = str(deepseek_key_file.resolve())
    if openai_key_file is not None:
        providers.setdefault("openai", {})
        providers["openai"]["api_key_file"] = str(openai_key_file.resolve())
    payload = {"version": 1, "providers": providers}
    config_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return config_path


def write_provider_key_files(providers: dict, provider_key_files: dict[str, Path]) -> None:
    for name, key_file in provider_key_files.items():
        provider_name = normalize_provider_name(name)
        if not provider_name:
            raise ProviderError("provider name cannot be empty")
        providers.setdefault(provider_name, {})
        providers[provider_name]["api_key_file"] = str(key_file.resolve())


def read_local_config(home: Path) -> JsonObject:
    config_path = local_config_path(home)
    if not config_path.is_file():
        return {}
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ProviderError(f"invalid provider config: {config_path}") from exc
    return data if isinstance(data, dict) else {}


def provider_names(home: Path | None = None) -> list[str]:
    names = set(PROVIDER_REGISTRY)
    if home is not None:
        local_providers = read_local_config(home).get("providers") or {}
        if isinstance(local_providers, dict):
            names.update(str(name) for name in local_providers)
    return sorted(names)


def provider_summary(home: Path) -> list[JsonObject]:
    return [redacted_provider_config(resolve_provider(name, home)) for name in provider_names(home)]


def resolve_provider(name: str, home: Path) -> JsonObject:
    provider_name = normalize_provider_name(name)
    local_providers = read_local_config(home).get("providers") or {}
    local = (local_providers.get(provider_name) if isinstance(local_providers, dict) else {}) or {}
    if not isinstance(local, dict):
        local = {}
    if provider_name not in PROVIDER_REGISTRY and not local:
        raise ProviderError(f"unknown provider: {name}")
    spec = PROVIDER_REGISTRY.get(
        provider_name,
        ProviderSpec(
            name=provider_name,
            display_name=str(local.get("display_name") or provider_name),
            base_url=str(local.get("base_url") or ""),
            wire_api=str(local.get("wire_api") or ""),
            default_model=str(local.get("default_model") or ""),
            env_key=str(local.get("env_key") or f"{provider_name.upper().replace('-', '_')}_API_KEY"),
            env_file_key=str(local.get("env_file_key") or f"{provider_name.upper().replace('-', '_')}_API_KEY_FILE"),
            codex_native=bool(local.get("codex_native")),
        ),
    )
    return {
        "name": spec.name,
        "display_name": spec.display_name,
        "base_url": str(local.get("base_url") or spec.base_url).rstrip("/"),
        "wire_api": str(local.get("wire_api") or spec.wire_api),
        "default_model": str(local.get("default_model") or spec.default_model),
        "env_key": spec.env_key,
        "env_file_key": spec.env_file_key,
        "api_key_file": str(local.get("api_key_file") or ""),
        "codex_native": bool(spec.codex_native),
    }


def normalize_provider_name(name: str) -> str:
    return str(name or "").strip().lower().replace("_", "-")


def redacted_provider_config(provider: JsonObject) -> JsonObject:
    redacted = {key: value for key, value in provider.items() if key not in {"api_key"}}
    if redacted.get("api_key_file"):
        redacted["api_key_file_name"] = Path(str(redacted["api_key_file"])).name
        redacted["api_key_file"] = "[configured]"
    redacted["has_env_key"] = bool(os.environ.get(str(provider.get("env_key") or "")))
    redacted["has_env_key_file"] = bool(os.environ.get(str(provider.get("env_file_key") or "")))
    redacted["has_local_key_file"] = bool(provider.get("api_key_file") and Path(str(provider["api_key_file"])).is_file())
    return redacted


def load_api_key(provider: JsonObject) -> tuple[str, str]:
    env_key = str(provider.get("env_key") or "")
    env_value = os.environ.get(env_key)
    if env_value:
        return env_value.strip(), f"env:{env_key}"
    env_file_key = str(provider.get("env_file_key") or "")
    env_file = os.environ.get(env_file_key)
    if env_file:
        return read_key_file(Path(env_file)), f"env-file:{env_file_key}"
    local_file = str(provider.get("api_key_file") or "")
    if local_file:
        return read_key_file(Path(local_file)), "local-key-file"
    raise ProviderError(f"missing API key for {provider.get('name')}: set {env_key}, {env_file_key}, or local config")


def read_key_file(path: Path) -> str:
    if not path.is_file():
        raise ProviderError(f"API key file does not exist: {path}")
    key = path.read_text(encoding="utf-8").strip()
    if not key:
        raise ProviderError(f"API key file is empty: {path}")
    return key


def probe_provider(name: str, home: Path) -> JsonObject:
    provider = resolve_provider(name, home)
    result = redacted_provider_config(provider)
    result["status"] = "unknown"
    missing = missing_provider_fields(provider, ["base_url"])
    if missing:
        result["status"] = "config_error"
        result["config_error"] = f"missing provider fields: {', '.join(missing)}"
        return result
    try:
        key, source = load_api_key(provider)
    except ProviderError as exc:
        result["status"] = "missing_auth"
        result["auth"] = str(exc)
        return result
    result["auth"] = source
    models = request_json("GET", f"{provider['base_url']}/models", key)
    result["models_status"] = models["status"]
    result["models_ok"] = 200 <= int(models["status"]) < 300
    result["codex_native_status"] = "compatible" if provider.get("codex_native") else "external-runner"
    result["status"] = "ok" if result["models_ok"] else "error"
    return result


def call_provider(name: str, home: Path, prompt: str, model: str | None = None, max_output_tokens: int = 256) -> JsonObject:
    provider = resolve_provider(name, home)
    missing = missing_provider_fields(provider, ["base_url", "wire_api", "default_model"])
    if missing:
        raise ProviderError(f"provider {name} missing config fields: {', '.join(missing)}")
    key, source = load_api_key(provider)
    selected_model = model or str(provider["default_model"])
    adapter = WIRE_API_ADAPTERS.get(str(provider["wire_api"]))
    if adapter is None:
        raise ProviderError(f"unsupported wire_api for {name}: {provider['wire_api']}")
    return adapter(provider, selected_model, source, key, prompt, max_output_tokens)


def call_chat_completions(provider: JsonObject, model: str, auth_source: str, api_key: str, prompt: str, max_output_tokens: int) -> JsonObject:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_output_tokens,
    }
    response = request_json("POST", f"{provider['base_url']}/chat/completions", api_key, payload)
    return normalize_chat_response(provider, model, auth_source, response)


def call_responses(provider: JsonObject, model: str, auth_source: str, api_key: str, prompt: str, max_output_tokens: int) -> JsonObject:
    payload = {"model": model, "input": prompt, "max_output_tokens": max(16, max_output_tokens)}
    response = request_json("POST", f"{provider['base_url']}/responses", api_key, payload)
    return normalize_responses_response(provider, model, auth_source, response)


WIRE_API_ADAPTERS = {
    "chat_completions": call_chat_completions,
    "responses": call_responses,
}


def missing_provider_fields(provider: JsonObject, fields: list[str]) -> list[str]:
    return [field for field in fields if not str(provider.get(field) or "").strip()]


def request_json(method: str, url: str, api_key: str, payload: JsonObject | None = None) -> JsonObject:
    data = None
    headers = {"Authorization": f"Bearer {api_key}"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(url, data=data, method=method, headers=headers)
    try:
        with urlopen(request, timeout=60) as response:
            body = response.read().decode("utf-8", errors="replace")
            parsed = json.loads(body) if body else {}
            return {"status": int(response.status), "body": parsed}
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        parsed: Any
        try:
            parsed = json.loads(body) if body else {}
        except json.JSONDecodeError:
            parsed = {"message": body[:240]}
        return {"status": int(exc.code), "body": parsed}
    except URLError as exc:
        return {"status": 0, "body": {"error": {"message": str(exc.reason)}}}


def normalize_chat_response(provider: JsonObject, model: str, auth_source: str, response: JsonObject) -> JsonObject:
    body = response.get("body") if isinstance(response.get("body"), dict) else {}
    text = ""
    choices = body.get("choices")
    if isinstance(choices, list) and choices:
        message = (choices[0] or {}).get("message") if isinstance(choices[0], dict) else {}
        if isinstance(message, dict):
            text = str(message.get("content") or "")
    result = {
        "provider": provider["name"],
        "model": model,
        "wire_api": provider["wire_api"],
        "status": response["status"],
        "auth": auth_source,
        "usage": body.get("usage") if isinstance(body.get("usage"), dict) else {},
        "output_text": text,
    }
    if not (200 <= int(response["status"]) < 300):
        result["error"] = response_error(body)
    return result


def normalize_responses_response(provider: JsonObject, model: str, auth_source: str, response: JsonObject) -> JsonObject:
    body = response.get("body") if isinstance(response.get("body"), dict) else {}
    text = str(body.get("output_text") or "")
    if not text:
        text = extract_responses_text(body)
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
    result = {
        "provider": provider["name"],
        "model": model,
        "wire_api": provider["wire_api"],
        "status": response["status"],
        "auth": auth_source,
        "usage": usage,
        "output_text": text,
    }
    if not (200 <= int(response["status"]) < 300):
        result["error"] = response_error(body)
    return result


def extract_responses_text(body: JsonObject) -> str:
    fragments: list[str] = []
    output = body.get("output")
    if not isinstance(output, list):
        return ""
    for item in output:
        if not isinstance(item, dict):
            continue
        content = item.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if isinstance(part, dict) and part.get("text"):
                fragments.append(str(part["text"]))
    return "\n".join(fragments)


def response_error(body: JsonObject) -> JsonObject:
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        return {
            "type": str(error.get("type") or ""),
            "code": str(error.get("code") or ""),
            "message": str(error.get("message") or "")[:400],
        }
    if error:
        return {"message": str(error)[:400]}
    message = body.get("message") if isinstance(body, dict) else ""
    return {"message": str(message or "")[:400]}
