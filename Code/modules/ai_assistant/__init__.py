"""SmartLib AI modular package."""

from modules.ai_assistant.ai_context import (
    build_base_turn_context,
    build_turn_context,
    get_suggested_questions,
)
from modules.ai_assistant.ai_database_tools import (
    clear_user_ai_session,
    count_recent_ai_requests,
    create_ai_session,
    get_session_messages,
    get_user_ai_session,
    initialize_ai_database,
    list_user_ai_sessions,
    record_ai_usage,
    save_ai_feedback,
    save_ai_message,
)
from modules.ai_assistant.ai_prompts import build_system_prompt
from modules.ai_assistant.ai_admin_assistant import build_admin_assistant_context
from modules.ai_assistant.ai_librarian import build_librarian_context
from modules.ai_assistant.ai_reading_companion import build_reading_companion_context
from modules.ai_assistant.ai_study_assistant import build_study_assistant_context
from modules.ai_assistant.ai_security import (
    allowed_modes_for_role,
    authorize_assistant_mode,
    check_rate_limit,
    detect_prompt_injection,
    fence_untrusted_context,
    redact_sensitive_output,
    validate_user_prompt,
)
from modules.ai_assistant.ai_service import (
    BaseAIProvider,
    GeminiAIProvider,
    LocalGroundedFallbackProvider,
    OpenAICompatibleProvider,
    SmartLibAIService,
    get_ai_provider_status,
    resolve_ai_provider,
)

__all__ = [
    "BaseAIProvider",
    "GeminiAIProvider",
    "LocalGroundedFallbackProvider",
    "OpenAICompatibleProvider",
    "SmartLibAIService",
    "allowed_modes_for_role",
    "authorize_assistant_mode",
    "build_base_turn_context",
    "build_admin_assistant_context",
    "build_librarian_context",
    "build_reading_companion_context",
    "build_study_assistant_context",
    "build_system_prompt",
    "build_turn_context",
    "check_rate_limit",
    "clear_user_ai_session",
    "count_recent_ai_requests",
    "create_ai_session",
    "detect_prompt_injection",
    "fence_untrusted_context",
    "get_ai_provider_status",
    "get_session_messages",
    "get_suggested_questions",
    "get_user_ai_session",
    "initialize_ai_database",
    "list_user_ai_sessions",
    "record_ai_usage",
    "redact_sensitive_output",
    "resolve_ai_provider",
    "save_ai_feedback",
    "save_ai_message",
    "validate_user_prompt",
]
