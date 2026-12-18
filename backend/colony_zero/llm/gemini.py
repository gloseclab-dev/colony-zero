"""Google Gemini Developer API adapter, callable only through LLMGateway."""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import re

from colony_zero.llm.errors import (
    InvalidProviderResponse,
    ProviderAuthenticationError,
    ProviderRateLimited,
    ProviderRequestRejected,
    ProviderUnavailable,
)
from colony_zero.llm.models import (
    InferenceRequest,
    ProviderCapabilities,
    ProviderOutput,
    TokenUsage,
)

logger = logging.getLogger(__name__)
_MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}\Z")
_SAFE_DIAGNOSTIC_CODE = re.compile(r"[A-Za-z0-9_.-]{1,64}\Z")


class GeminiProvider:
    """Gemini JSON-schema generation with explicit credentials and bounded transport."""

    provider_id = "gemini"
    capabilities = ProviderCapabilities(
        structured_json=True,
        streaming=False,
        cancellation=True,
        local=False,
        usage_reporting=True,
        cost_reporting=False,
    )

    def __init__(self, model: str = "gemini-3.5-flash-lite", timeout_seconds: float = 60.0):
        if not _MODEL_ID.fullmatch(model):
            raise ValueError("Gemini model ID contains unsupported characters")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.model = model
        self.timeout_seconds = timeout_seconds

    async def infer(self, request: InferenceRequest, *, response_schema: dict) -> ProviderOutput:
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise ProviderUnavailable("GEMINI_API_KEY is not configured for this process")

        # Import lazily so mock/Ollama-only installs and imports don't require a
        # cloud SDK. The key is passed explicitly; GOOGLE_API_KEY is never read.
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:  # pragma: no cover - installation failure path
            raise ProviderUnavailable("Google Gen AI SDK is not installed") from exc

        client = None
        try:
            client = genai.Client(
                enterprise=False,
                api_key=api_key,
                http_options=types.HttpOptions(
                    api_version="v1",
                    timeout=int(self.timeout_seconds * 1000),
                    client_args={"trust_env": False},
                    async_client_args={"trust_env": False},
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )
            async_client = client.aio
            gemini_schema = normalize_gemini_schema(response_schema)
            response = await async_client.interactions.create(
                model=self.model,
                input=request.user_prompt,
                system_instruction=request.system_prompt,
                store=False,
                background=False,
                tools=[],
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": gemini_schema,
                },
                generation_config={
                    "max_output_tokens": request.max_output_tokens,
                    "tool_choice": "none",
                    "thinking_level": "minimal",
                },
            )
        except asyncio.CancelledError:
            raise
        except TimeoutError:
            raise
        except Exception as exc:
            self._raise_safe_provider_error(exc)
            raise AssertionError("unreachable")
        finally:
            if client is not None:
                try:
                    await client.aio.aclose()
                    client.close()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    # Cleanup diagnostics must not leak SDK internals or replace
                    # the original provider exception/result.
                    logger.warning("Gemini SDK client cleanup failed")

        status = _safe_status(getattr(response, "status", None))
        usage_metadata = getattr(response, "usage", None)
        usage = {
            "input_tokens": _nonnegative_int(getattr(usage_metadata, "total_input_tokens", None)),
            "output_tokens": _nonnegative_int(getattr(usage_metadata, "total_output_tokens", None)),
        }
        text, step_types = _extract_model_output_text(response)
        sdk_text = getattr(response, "output_text", None)
        finish_reason = _safe_finish_reason(response)
        output_chars = len(text) if isinstance(text, str) else 0
        response_metadata = {
            "response_status": status,
            "response_complete": status == "completed",
            "step_types": step_types,
            "output_chars": output_chars,
            "finish_reason_available": finish_reason is not None,
            "finish_reason": finish_reason,
        }
        if status != "completed":
            reason = "incomplete" if status == "incomplete" else status or "unknown_status"
            raise InvalidProviderResponse(
                "Gemini interaction did not complete successfully",
                stage="response_status", reason_code=reason,
                provider_status=status,
                provider_error_code=_safe_interaction_error_code(response),
                response_metadata=response_metadata,
                usage=usage,
            )
        if not isinstance(text, str) or not text.strip():
            raise InvalidProviderResponse(
                "Gemini response contained no text output",
                stage="response_extraction", reason_code="no_text_output",
                provider_status=status,
                provider_error_code=_safe_interaction_error_code(response),
                response_metadata=response_metadata,
                usage=usage,
            )
        if not isinstance(sdk_text, str) or sdk_text != text:
            raise InvalidProviderResponse(
                "Gemini SDK text helper did not match the completed model-output steps",
                stage="response_extraction", reason_code="output_text_mismatch",
                provider_status=status,
                response_metadata=response_metadata,
                usage=usage,
            )
        try:
            content = json.loads(text)
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            position = exc.pos if isinstance(exc, json.JSONDecodeError) else None
            raise InvalidProviderResponse(
                "Gemini response text was not valid JSON",
                stage="json_decoding", reason_code="malformed_json",
                json_position=position,
                provider_status=status,
                response_metadata={**response_metadata, "json_failure_kind": _json_failure_kind(exc)},
                usage=usage,
            ) from None
        token_usage = TokenUsage(
            input_tokens=usage["input_tokens"],
            output_tokens=usage["output_tokens"],
        )
        return ProviderOutput(
            content=content,
            provider_id=self.provider_id,
            model=self.model,
            usage=token_usage,
            response_status=status,
            response_complete=True,
            finish_reason=finish_reason,
            finish_reason_available=finish_reason is not None,
            output_chars=output_chars,
        )

    @staticmethod
    def _raise_safe_provider_error(exc: Exception) -> None:
        """Map SDK failures without preserving credential-bearing exception text."""
        try:
            from google.genai import errors
        except ImportError:  # pragma: no cover
            raise ProviderUnavailable("Gemini provider request failed") from None

        if not isinstance(exc, errors.APIError):
            # Keep timeout classification for HTTP libraries surfaced by the SDK.
            try:
                import httpx
                if isinstance(exc, httpx.TimeoutException):
                    raise ProviderUnavailable("Gemini request timed out") from None
                if isinstance(exc, httpx.HTTPError):
                    raise ProviderUnavailable("Gemini is unavailable") from None
            except ImportError:  # pragma: no cover
                pass
            raise ProviderUnavailable("Gemini provider request failed") from None

        status = getattr(exc, "code", None)
        logger.warning("Gemini provider request failed HTTP status=%s", status if isinstance(status, int) else "unknown")
        if status in {401, 403}:
            raise ProviderAuthenticationError(f"Gemini authentication/access rejected (HTTP {status})") from None
        if status == 429:
            raise ProviderRateLimited("Gemini rate limit reached (HTTP 429)") from None
        if isinstance(status, int) and 400 <= status < 500:
            raise ProviderRequestRejected(f"Gemini rejected request HTTP {status}") from None
        raise ProviderUnavailable(
            f"Gemini returned HTTP {status}" if isinstance(status, int) else "Gemini provider request failed"
        ) from None


def _nonnegative_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def normalize_gemini_schema(response_schema: dict) -> dict:
    """Copy the Pydantic schema and express const constraints as singleton enums.

    Google documents enum in its constrained JSON Schema subset. Pydantic emits
    ``const`` for Literal fields. The application schema is never mutated and
    still performs authoritative validation after inference. Nested definitions
    are normalized recursively while local references are retained and checked.
    """
    if not isinstance(response_schema, dict):
        raise ValueError("Gemini structured response schema must be an object")
    root = copy.deepcopy(response_schema)

    def resolve_local_ref(ref: str) -> object:
        if not ref.startswith("#/"):
            raise ValueError("Gemini schema references must be local JSON Pointers")
        current: object = root
        for segment in ref[2:].split("/"):
            key = segment.replace("~1", "/").replace("~0", "~")
            if not isinstance(current, dict) or key not in current:
                raise ValueError("Gemini schema contains an unresolved local reference")
            current = current[key]
        return current

    def normalize(node: object) -> object:
        if isinstance(node, list):
            return [normalize(item) for item in node]
        if not isinstance(node, dict):
            return node
        normalized = {key: normalize(value) for key, value in node.items()}
        ref = normalized.get("$ref")
        if ref is not None:
            if not isinstance(ref, str) or not isinstance(resolve_local_ref(ref), dict):
                raise ValueError("Gemini schema contains an invalid local reference")
        if "const" in normalized:
            const_value = normalized.pop("const")
            existing_enum = normalized.get("enum")
            if existing_enum is None:
                normalized["enum"] = [const_value]
            elif not isinstance(existing_enum, list) or const_value not in existing_enum:
                # Empty enum preserves the unsatisfiable source schema; never
                # broaden or repair a contradictory constraint.
                normalized["enum"] = []
            else:
                normalized["enum"] = [const_value]
        return normalized

    result = normalize(root)
    if not isinstance(result, dict):
        raise ValueError("Gemini structured response schema must remain an object")
    return result


def _safe_status(value: object) -> str | None:
    status = getattr(value, "value", value)
    if isinstance(status, str) and _SAFE_DIAGNOSTIC_CODE.fullmatch(status):
        return status.lower()
    return None


def _safe_interaction_error_code(response: object) -> str | None:
    errors = getattr(response, "errors", None)
    if not isinstance(errors, list) or not errors:
        return None
    code = getattr(errors[0], "code", None)
    if not isinstance(code, str):
        return None
    # Google may express an error code as a URI. Keep only the short terminal
    # identifier, and never inspect or expose the provider's human message.
    candidate = code.rsplit("/", 1)[-1]
    return candidate.lower() if _SAFE_DIAGNOSTIC_CODE.fullmatch(candidate) else None


def _step_type(step: object) -> str | None:
    value = getattr(step, "type", None)
    value = getattr(value, "value", value)
    return value.lower() if isinstance(value, str) and _SAFE_DIAGNOSTIC_CODE.fullmatch(value) else None


def _extract_model_output_text(response: object) -> tuple[str | None, list[str]]:
    """Extract only the trailing contiguous model_output text steps, matching SDK semantics."""
    steps = getattr(response, "steps", None)
    if not isinstance(steps, list):
        return None, []
    text_parts: list[str] = []
    collected = False
    types: list[str] = []
    for step in steps:
        step_name = _step_type(step)
        if step_name and step_name not in types:
            types.append(step_name)
    for step in reversed(steps):
        step_type = _step_type(step)
        if step_type == "user_input":
            break
        if step_type != "model_output":
            if collected:
                break
            continue
        content = getattr(step, "content", None)
        if not isinstance(content, list):
            if collected:
                break
            continue
        stop = False
        for item in reversed(content):
            item_type = _step_type(item)
            if item_type == "text":
                collected = True
                value = getattr(item, "text", None)
                text_parts.append(value if isinstance(value, str) else "")
            elif collected:
                stop = True
                break
        if stop:
            break
    return ("".join(reversed(text_parts)) if collected else None), types


def _safe_finish_reason(response: object) -> str | None:
    steps = getattr(response, "steps", None)
    if not isinstance(steps, list):
        return None
    for step in reversed(steps):
        if _step_type(step) != "model_output":
            continue
        for name in ("finish_reason", "finishReason", "stop_reason"):
            reason = getattr(step, name, None)
            reason = getattr(reason, "value", reason)
            if isinstance(reason, str) and _SAFE_DIAGNOSTIC_CODE.fullmatch(reason):
                return reason.lower()
        break
    return None


def _json_failure_kind(exc: Exception) -> str:
    message = getattr(exc, "msg", "")
    known = {
        "Expecting value": "expecting_value",
        "Expecting property name enclosed in double quotes": "expecting_property_name",
        "Unterminated string starting at": "unterminated_string",
        "Expecting ',' delimiter": "expecting_delimiter",
        "Invalid \\escape": "invalid_escape",
        "Extra data": "extra_data",
    }
    return known.get(message, "other")
