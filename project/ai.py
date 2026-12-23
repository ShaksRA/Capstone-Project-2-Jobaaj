"""The AI feature: classify a record's note and draft a reply for the front desk.

Two modes:
  * STAND-IN (default): a clearly labelled keyword rule set. No model, no key, no cost.
  * LIVE: used only if the ANTHROPIC_API_KEY environment variable is set. The key is
    read from the environment and is never written to any file.

Privacy rule: only the note text is ever sent to a model. The customer label and the
private code never leave the app.
"""
import json
import os
import urllib.request

CATEGORIES = ["complaint", "cancel", "reschedule", "receipt", "price_list", "opening_hours", "other"]

# Order matters: the first category that matches wins (urgent things first).
RULES = [
    ("complaint", ["complain", "unhappy", "wait", "slow", "rude"]),
    ("cancel", ["cancel", "stop coming", "quit"]),
    ("reschedule", ["move", "reschedule", "another day", "change the appointment"]),
    ("receipt", ["receipt", "invoice"]),
    ("price_list", ["price", "cost", "fee", "how much"]),
    ("opening_hours", ["opening hours", "opening", "hours", "open on", "close"]),
]

LABELS = {
    "complaint": "Complaint",
    "cancel": "Cancellation",
    "reschedule": "Reschedule",
    "receipt": "Receipt request",
    "price_list": "Price list request",
    "opening_hours": "Opening hours question",
    "other": "Other",
}

REPLIES = {
    "complaint": "Thank you for telling us, and sorry about the wait. We are looking into it and will follow up personally.",
    "cancel": "We are sorry to see you go. Your booking will be cancelled; just let us know if you would like to come back.",
    "reschedule": "No problem. Please tell us two or three times that suit you and we will move your appointment.",
    "receipt": "Of course. We will email your receipt today.",
    "price_list": "Happy to help. Our current price list is attached.",
    "opening_hours": "Our opening hours are listed on our website, and we are happy to confirm a time for you.",
    "other": "Thanks for your message. A member of the team will get back to you shortly.",
}

MODEL = "claude-haiku-5-5"
SYSTEM = (
    "You help a small business front desk. Given one customer note, reply with JSON only: "
    '{"category": one of ' + json.dumps(CATEGORIES) + ', "summary": "<=15 words", '
    '"draft_reply": "<=30 words, polite"}. If unsure, use "other".'
)


def classify(note: str) -> str:
    text = note.lower()
    for cat, words in RULES:
        if any(w in text for w in words):
            return cat
    return "other"


def _standin(note: str) -> dict:
    cat = classify(note)
    return {
        "category": cat,
        "label": LABELS[cat],
        "summary": f"{LABELS[cat]}: {note.strip()}",
        "draft_reply": REPLIES[cat],
        "source": "stand-in",
    }


def _live(note: str, key: str) -> dict:
    body = json.dumps({
        "model": MODEL, "max_tokens": 200, "system": SYSTEM,
        "messages": [{"role": "user", "content": note}],
    }).encode()
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=body, method="POST",
        headers={"content-type": "application/json", "x-api-key": key,
                 "anthropic-version": "2023-06-01"})
    with urllib.request.urlopen(req, timeout=15) as r:
        out = json.loads(r.read())
    data = json.loads("".join(b.get("text", "") for b in out["content"]))
    cat = data["category"] if data["category"] in CATEGORIES else "other"
    return {"category": cat, "label": LABELS[cat], "summary": str(data["summary"])[:200],
            "draft_reply": str(data["draft_reply"])[:400], "source": "claude"}


def assist(note: str) -> dict:
    """Return category, summary and draft reply for one note (note text only)."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        try:
            return _live(note, key)
        except Exception:
            pass  # fall back to the stand-in rather than break the screen
    return _standin(note)
