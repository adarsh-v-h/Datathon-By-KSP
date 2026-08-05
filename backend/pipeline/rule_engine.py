"""
Lightweight rule engine — intercepts trivial messages before LLM.
Returns an instant response or None (pass-through to the pipeline).
"""
import re

# Pattern → response pairs. Checked in order, first match wins.
_RULES = [
    # Greetings
    (r"^(hi+|hello+|hey+|good\s*(morning|afternoon|evening)|namaste)[!.,?\s]*$",
     "Hello! I'm your crime intelligence assistant. Ask me about cases, accused persons, crime trends, or anything from the KSP database."),

    # Thanks
    (r"^(thanks?|thank\s*you|thx|cheers|great|perfect|ok\s*thanks)[!.,?\s]*$",
     "You're welcome. Let me know if you need anything else."),

    # Help / capabilities
    (r"^(help|what\s*can\s*you\s*do|capabilities|features)[!.,?\s]*$",
     "I can help you with:\n• Query crime records (FIRs, accused, victims)\n• Crime trend analytics and patterns\n• Modus operandi clusters\n• Case timelines and summaries\n• Finding similar cases\n• Voice input in English and Kannada\n\nJust ask a question in natural language."),

    # Who are you
    (r"^(who\s*are\s*you|what\s*are\s*you)[!.,?\s]*$",
     "I'm the KSP Crime Intelligence Assistant — a natural language interface to the Karnataka State Police crime database."),

    # Bye
    (r"^(bye|goodbye|see\s*you|quit|exit)[!.,?\s]*$",
     "Goodbye! Stay safe."),
]

_COMPILED_RULES = [(re.compile(pattern, re.IGNORECASE), response) for pattern, response in _RULES]

_UNSUPPORTED_SCRIPT_PATTERN = re.compile(
    r"[\u0900-\u0C7F\u0D00-\u0D7F\u0400-\u04FF\u0600-\u06FF\u0370-\u03FF\u4E00-\u9FFF\u3040-\u309F\u30A0-\u30FF\uAC00-\uD7AF]"
)

_KANNADA_SCRIPT_PATTERN = re.compile(r"[\u0C80-\u0CFF]")


# CONTRACT
# takes:  text (str) — input text string to detect language script
# returns: (str) — "kn" if Kannada script (\u0C80-\u0CFF) is present, else "en"
# raises:  nothing
def detect_language(text: str) -> str:
    """
    Detect language script automatically from the text string.
    Returns "kn" if Kannada characters (\u0C80-\u0CFF) are present, else "en".
    """
    if text and _KANNADA_SCRIPT_PATTERN.search(text):
        return "kn"
    return "en"


# CONTRACT
# takes:  question (str) — the user's raw message to check against rules
# returns: (str | None) — instant response if matched, None to pass through to LLM pipeline
# raises:  nothing
def try_rule_response(question: str) -> str | None:
    """
    Check the question against the rule engine.
    Returns a response string if matched, None if the question should
    proceed to the full LLM pipeline.
    """
    stripped = question.strip()
    if not stripped:
        return None

    if _UNSUPPORTED_SCRIPT_PATTERN.search(stripped):
        return "Sorry, I can only understand Kannada or English. Please type your prompt in Kannada or English."

    for pattern, response in _COMPILED_RULES:
        if pattern.search(stripped):
            return response
    return None
