"""Public, credential-safe provider and gateway errors."""


class LLMError(RuntimeError):
    """Base for expected inference failures; messages never contain secrets."""


class ProviderUnavailable(LLMError):
    pass


class ProviderRequestRejected(LLMError):
    """Provider rejected request parameters/schema; safe diagnostic fields only."""


class ProviderAuthenticationError(LLMError):
    pass


class ProviderRateLimited(LLMError):
    pass


class ProviderTimeout(LLMError):
    pass


class InvalidProviderResponse(LLMError):
    """Invalid response with optional credential/content-safe diagnostic metadata."""

    def __init__(
        self,
        message: str,
        *,
        stage: str | None = None,
        reason_code: str | None = None,
        validation_fields: tuple[str, ...] = (),
        literal_mismatches: tuple[tuple[str, str, str], ...] = (),
        provider_status: str | None = None,
        provider_error_code: str | None = None,
        json_position: int | None = None,
        response_metadata: dict | None = None,
        usage: dict | None = None,
        attempts: tuple[dict, ...] = (),
    ) -> None:
        super().__init__(message)
        self.stage = stage
        self.reason_code = reason_code
        self.validation_fields = validation_fields
        self.literal_mismatches = literal_mismatches
        self.provider_status = provider_status
        self.provider_error_code = provider_error_code
        self.json_position = json_position
        self.response_metadata = response_metadata or {}
        self.usage = usage
        self.attempts = attempts


class RequestBudgetExceeded(LLMError):
    pass


class CloudConsentRequired(LLMError):
    pass
