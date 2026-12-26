"""Contextual request metadata and starter prompt builder for SmartLib AI."""

from modules.ai_assistant.ai_admin_assistant import build_admin_assistant_context
from modules.ai_assistant.ai_librarian import build_librarian_context
from modules.ai_assistant.ai_reading_companion import build_reading_companion_context
from modules.ai_assistant.ai_security import ADMIN_ROLES
from modules.ai_assistant.ai_study_assistant import build_study_assistant_context


SUGGESTED_QUESTIONS_BY_MODE = {
    "librarian": [
        "Suggest Python books for beginners.",
        "Which books are available on machine learning?",
        "Explain library borrowing rules and overdue fines.",
        "Recommend books similar to the ones I recently read.",
    ],
    "study": [
        "Explain this chapter in simple language.",
        "Summarize the key ideas from this section.",
        "Generate 3 practice MCQs with answers and explanations.",
        "Create concise revision notes for this E-Book.",
    ],
    "companion": [
        "Summarize my current reading progress and consistency.",
        "What book should I read next from the library?",
        "Create a realistic 7-day reading plan for me.",
        "Give me reflection questions for my current book.",
    ],
    "admin": [
        "How many books are currently issued and overdue?",
        "Which members have pending fines?",
        "Which book categories are most popular?",
        "Summarize current reservations and circulation activity.",
    ],
}


def get_suggested_questions(role, mode=None, ebook_id=None):
    """Return role-appropriate quick-start prompts without exposing restricted modes."""
    normalized_mode = (mode or "").strip().lower()
    if normalized_mode == "admin" and role not in ADMIN_ROLES:
        normalized_mode = "librarian"
    if not normalized_mode:
        if ebook_id:
            normalized_mode = "study"
        elif role in ADMIN_ROLES:
            normalized_mode = "admin"
        else:
            normalized_mode = "librarian"
    return list(SUGGESTED_QUESTIONS_BY_MODE.get(normalized_mode, SUGGESTED_QUESTIONS_BY_MODE["librarian"]))


def build_base_turn_context(user_id, user_role, mode, prompt, ebook_id=None, page_number=None):
    """Collect safe lightweight request context (expanded by Modules A-D in Phases 3-6)."""
    notes = [f"Authenticated Role: {user_role}", f"Active Assistant Mode: {mode}"]
    if ebook_id:
        notes.append(f"Selected E-Book Context ID: {ebook_id}")
    if page_number:
        notes.append(f"Reader Current Page: {page_number}")
    return {
        "context_text": "\n".join(notes),
        "citations": [],
    }


def build_turn_context(user_id, user_role, mode, prompt, ebook_id=None, page_number=None):
    """Dispatch context retrieval to the active SmartLib AI domain module cleanly."""
    if mode == "librarian":
        return build_librarian_context(
            user_id=user_id,
            user_role=user_role,
            prompt=prompt,
            ebook_id=ebook_id,
            page_number=page_number,
        )
    if mode == "study":
        return build_study_assistant_context(
            user_id=user_id,
            user_role=user_role,
            prompt=prompt,
            ebook_id=ebook_id,
            page_number=page_number,
        )
    if mode == "companion":
        return build_reading_companion_context(
            user_id=user_id,
            user_role=user_role,
            prompt=prompt,
            ebook_id=ebook_id,
            page_number=page_number,
        )
    if mode == "admin":
        return build_admin_assistant_context(
            user_id=user_id,
            user_role=user_role,
            prompt=prompt,
            ebook_id=ebook_id,
            page_number=page_number,
        )
    return build_base_turn_context(
        user_id=user_id,
        user_role=user_role,
        mode=mode,
        prompt=prompt,
        ebook_id=ebook_id,
        page_number=page_number,
    )
