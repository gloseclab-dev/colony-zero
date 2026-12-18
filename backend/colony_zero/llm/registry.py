"""Explicit provider registry and local model configuration."""

from __future__ import annotations

from dataclasses import dataclass

from colony_zero.llm.errors import CloudConsentRequired
from colony_zero.llm.gemini import GeminiProvider
from colony_zero.llm.providers import GroqProvider, LLMProvider, MockProvider, OllamaProvider
from colony_zero.settings import Settings


@dataclass(frozen=True)
class ProviderConfiguration:
    provider_id: str
    model: str
    local: bool
    requires_cloud_consent: bool
    enabled: bool


class ProviderRegistry:
    def __init__(self) -> None:
        self._providers: dict[str, LLMProvider] = {}
        self._configurations: dict[str, ProviderConfiguration] = {}

    def register(self, provider: LLMProvider, configuration: ProviderConfiguration) -> None:
        if configuration.provider_id != provider.provider_id or configuration.model != provider.model:
            raise ValueError("Provider configuration must match adapter identity and model")
        if provider.provider_id in self._providers:
            raise ValueError(f"Provider already registered: {provider.provider_id}")
        self._providers[provider.provider_id] = provider
        self._configurations[provider.provider_id] = configuration

    def get(self, provider_id: str, *, cloud_consent: bool = False) -> LLMProvider:
        try:
            configuration = self._configurations[provider_id]
            provider = self._providers[provider_id]
        except KeyError as exc:
            raise ValueError(f"Provider is not registered: {provider_id}") from exc
        if not configuration.enabled:
            raise ValueError(f"Provider is disabled: {provider_id}")
        if configuration.requires_cloud_consent and not cloud_consent:
            raise CloudConsentRequired("Explicit user consent is required for cloud inference")
        return provider

    def configurations(self) -> tuple[ProviderConfiguration, ...]:
        return tuple(self._configurations.values())


def build_provider_registry(settings: Settings, *, mock_responses: dict[str, dict] | None = None) -> ProviderRegistry:
    registry = ProviderRegistry()
    mock = MockProvider(mock_responses)
    registry.register(mock, ProviderConfiguration("mock", mock.model, True, False, True))
    ollama = OllamaProvider(
        settings.ollama_base_url, settings.ollama_model,
        settings.ollama_context_window, settings.llm_timeout_seconds,
        settings.ollama_keep_alive,
    )
    registry.register(ollama, ProviderConfiguration("ollama", ollama.model, True, False, True))
    groq = GroqProvider(
        settings.groq_model, settings.llm_timeout_seconds,
        response_mode=settings.groq_response_mode,
        reasoning_effort=settings.groq_reasoning_effort,
    )
    registry.register(groq, ProviderConfiguration("groq", groq.model, False, True, True))
    gemini = GeminiProvider(settings.gemini_model, settings.llm_timeout_seconds)
    registry.register(gemini, ProviderConfiguration("gemini", gemini.model, False, True, True))
    return registry


def build_llm_gateway(settings: Settings, *, mock_responses: dict[str, dict] | None = None,
                      provider_id: str | None = None):
    """Build a gateway. Cloud selection requires an explicit provider ID and call consent."""
    from colony_zero.llm.gateway import LLMGateway

    selected_provider = provider_id or {
        "mock": "mock",
        "ollama": "ollama",
        "groq": "groq",
        "gemini": "gemini",
    }[settings.mode]
    if selected_provider == "gemini" and not settings.gemini_cloud_consent:
        raise CloudConsentRequired("COLONY_GEMINI_CLOUD_CONSENT must be explicitly enabled")
    if settings.mode == "gemini" and settings.llm_local_only:
        raise ValueError("COLONY_LLM_LOCAL_ONLY must be false for explicit Gemini mode")
    return LLMGateway(
        build_provider_registry(settings, mock_responses=mock_responses), provider_id=selected_provider,
        timeout_seconds=settings.llm_timeout_seconds,
        request_budget=settings.llm_request_budget,
        token_budget=settings.llm_token_budget,
        max_output_tokens=settings.llm_max_output_tokens,
        max_json_retries=1 if selected_provider == "gemini" else 0,
        local_only=settings.llm_local_only,
    )
