"""A provider that answers from a script, for tests and the walkthrough.

It understands nothing. It shows what this package does with an answer, never how
well a real model would give one.
"""

from __future__ import annotations

import copy
from typing import Any


class Fake:
    """``generate`` that gives the scripted answers in order.

    An answer that is an exception is raised. ``prompts`` keeps what was asked.
    """

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.prompts: list[dict[str, Any]] = []

    async def __call__(self, prompt: dict[str, Any]) -> Any:
        self.prompts.append(prompt)
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return copy.deepcopy(answer)
