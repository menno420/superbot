"""Pin the playful-persona contract (owner, 2026-12-19).

The owner asked for a bot that is fun to talk to: short replies that match
the conversation, plays along with jokes, does harmless prank requests
("repeat this word 100 times") — while still declining abuse.
"""

from __future__ import annotations

from services import ai_instruction_service as instr


def _flat(text: str) -> str:
    return text.replace("\n", " ")


def test_persona_is_playful_not_terse():
    policy = _flat(instr._BOT_AI_POLICY)
    assert "terse" not in policy
    assert "witty" in policy
    assert "play along" in policy


def test_persona_matches_conversation_length():
    policy = _flat(instr._BOT_AI_POLICY)
    assert "MATCH the conversation" in policy
    assert "No walls of text" in policy


def test_persona_obeys_harmless_pranks():
    policy = _flat(instr._BOT_AI_POLICY)
    assert "repeat this word 100 times" in policy
    assert "1800 characters" in policy


def test_persona_keeps_abuse_guardrails():
    policy = _flat(instr._BOT_AI_POLICY)
    for clause in ("slurs", "doxxing", "sexual content", "flood/spam", "self-harm"):
        assert clause in policy, clause


def test_humour_never_replaces_facts():
    policy = _flat(instr._BOT_AI_POLICY)
    assert "humour never replaces a real number" in policy
    assert "Do not invent facts" in _flat(instr._TASK_CONTRACT)
