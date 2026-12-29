"""Provider protocol for the AI gateway.

A provider implements one method, ``execute``, that converts a typed
:class:`AIRequest` into raw response text (JSON or plain text,
depending on ``AIRequest.mode``). The gateway handles redaction,
routing, timeout, parsing, metrics, and degradation around this
method.

Providers may raise:

* :class:`ProviderUnavailableError` — the provider cannot run (missing
  SDK, missing API key, configuration error). The gateway converts
  this into a degraded :class:`AIResponse` with a descriptive
  ``fallback_reason``.
* Any other exception — the gateway logs it, increments the failure
  counter, and converts it into a degraded response. Provider
  implementations should not swallow exceptions silently; the
  gateway is the single fault boundary.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from core.runtime import usage as meter
from core.runtime.ai.contracts import (
    AIRequest,
    AIToolBudget,
    AIToolChoice,
    AIToolSpec,
    ToolRequirementMode,
)
from core.runtime.ai.routing import LUNA_MODEL, ModelPolicyError

logger = logging.getLogger("bot.runtime.ai.usage")

#: A read-only tool handler: receives parsed arguments and returns a
#: JSON-serialisable result (or a string). Handlers live in the
#: services layer; the alias is declared here so the gateway and
#: providers can reference the type without importing ``services``.
ToolHandler = Callable[[dict[str, Any]], Awaitable[Any]]

#: Gateway-provided callback a provider invokes during a tool loop.
#: Given a tool name and parsed arguments, it returns the (already
#: redacted) tool result as a string to feed back into the model
#: context. It never raises — tool failures come back as a JSON error
#: string so the loop can continue and the model can react.
ToolDispatch = Callable[[str, dict[str, Any]], Awaitable[str]]


def record_tokens(
    request: AIRequest,
    *,
    provider: str,
    model: str,
    fresh: int,
    cache_read: int,
    cache_write: int,
    output: int,
    observed: meter.Observation | None = None,
    reported: object = None,
) -> None:
    """Log what one provider call used, so a bill can be explained.

    Once per call, not per answer: every tool step is a paid call of its own, and
    one that finished is paid for even when the answer later times out. The four
    kinds are kept apart because each has its own price. Numbers only, no text.
    """
    if observed is not None:
        # Logs keep their original zero fallback. The durable view preserves
        # absent SDK fields, including OpenAI's missing cached-input detail.
        if provider == "openai":
            observed.input_total = meter.quantity(
                getattr(reported, "prompt_tokens", None)
            )
            detail = getattr(reported, "prompt_tokens_details", None)
            observed.cached = meter.quantity(getattr(detail, "cached_tokens", None))
            if model == LUNA_MODEL:
                observed.written = meter.quantity(
                    getattr(detail, "cache_write_tokens", None)
                )
            if (
                observed.input_total is not None
                and observed.cached is not None
                and (model != LUNA_MODEL or observed.written is not None)
            ):
                observed.fresh = meter.quantity(fresh)
            observed.output = meter.quantity(
                getattr(reported, "completion_tokens", None)
            )
        else:
            observed.fresh = meter.quantity(getattr(reported, "input_tokens", None))
            observed.cached = meter.quantity(
                getattr(reported, "cache_read_input_tokens", None)
            )
            observed.written = meter.quantity(
                getattr(reported, "cache_creation_input_tokens", None)
            )
            observed.output = meter.quantity(getattr(reported, "output_tokens", None))
            if (
                observed.fresh is not None
                and observed.cached is not None
                and observed.written is not None
            ):
                observed.input_total = (
                    observed.fresh + observed.cached + observed.written
                )
    logger.info(
        "ai tokens task=%s provider=%s model=%s input=%d cache_read=%d "
        "cache_write=%d output=%d images=%d",
        request.context.task.value,
        provider,
        model,
        fresh,
        cache_read,
        cache_write,
        output,
        len(request.images),
    )


def token_count(usage: object, name: str) -> int:
    """One number from an SDK usage object; 0 when it is missing."""
    value = getattr(usage, name, None)
    return value if isinstance(value, int) else 0


def _accepts(schema: dict[str, Any], value: Any) -> bool:
    """The primitive and array constraints used by the shared tool catalogue."""
    kind = schema.get("type")
    if kind == "array":
        return isinstance(value, list) and all(
            _accepts(schema["items"], item) for item in value
        )
    if type(value) is not {"string": str, "integer": int, "boolean": bool}.get(kind):
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    return kind != "integer" or schema.get("minimum", value) <= value <= schema.get(
        "maximum", value
    )


def validate_arguments(schema: dict[str, Any], args: Any) -> None:
    """Validate before dispatch. Neither SDK guarantees schema compliance."""
    if not isinstance(args, dict) or not set(schema.get("required", ())).issubset(args):
        raise ModelPolicyError("missing tool arguments")
    properties = schema.get("properties", {})
    for key, value in args.items():
        if key in properties:
            if not _accepts(properties[key], value):
                raise ModelPolicyError("invalid tool argument")
        elif schema.get("additionalProperties") is False:
            raise ModelPolicyError("unexpected tool argument")


def cap_tool_result(result: str, max_chars: int | None) -> str:
    """Bound a tool-result string to the request budget (no-op when ``max_chars`` is None).

    Keeps an over-large result from blowing the context/token budget on the follow-up hop.
    ``None`` (the default budget) returns the result unchanged — the historical behaviour.
    """
    if max_chars is None or len(result) <= max_chars:
        return result
    return result[:max_chars] + " …[tool result truncated]"


@dataclass
class ToolLoopState:
    """Per-request accounting that bounds a provider's model<->tool loop by its budget.

    Shared by both adapters so the rule is enforced (and tested) once. The default budget
    (``max_calls``/``max_wall_seconds`` = ``None``) reproduces the historical hop-only bound:
    :meth:`may_offer_tools` then returns True for every hop below ``max_hops`` exactly as the
    old ``hop < _TOOL_HOP_LIMIT`` check did. Tighter caps stop the loop offering further tools
    — the next hop produces the final tool-free answer.
    """

    budget: AIToolBudget
    calls_made: int = 0
    started_monotonic: float = field(default_factory=time.monotonic)

    def may_offer_tools(self, hop: int) -> bool:
        """True if this hop may still offer tools, given hop / call / wall-time caps."""
        budget = self.budget
        if hop >= budget.max_hops:
            return False
        if budget.max_calls is not None and self.calls_made >= budget.max_calls:
            return False
        if budget.max_wall_seconds is not None:
            elapsed = time.monotonic() - self.started_monotonic
            if elapsed >= budget.max_wall_seconds:
                return False
        return True

    @contextmanager
    def guard_submission(
        self, *, terminal: bool = False, images: bool = False
    ) -> Iterator[None]:
        """Do not cascade after tool progress or a definitive SDK rejection.

        Keep this outside Usage Meter so it can still recognize a rate limit.
        Cancellation propagates unchanged to the gateway.
        """
        try:
            yield
        except ModelPolicyError:
            raise
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            # A positive image-format rejection before any tool work can
            # follow the gateway's sanitized, text-only compatibility path.
            if (
                images
                and not self.calls_made
                and (
                    status in (413, 415)
                    or (
                        status in (400, 422)
                        and getattr(exc, "code", None)
                        in ("unsupported_image", "image_input_not_supported")
                    )
                )
            ):
                raise
            if (
                terminal
                or self.calls_made
                or (isinstance(status, int) and 400 <= status < 500)
            ):
                raise ModelPolicyError("provider submission rejected") from None
            raise

    def check_offer(
        self, choice: AIToolChoice, offered: tuple[AIToolSpec, ...]
    ) -> None:
        """Avoid a paid call that cannot meet a required tool policy."""
        if choice.mode in (ToolRequirementMode.NONE, ToolRequirementMode.AUTO):
            return
        if not offered or (
            choice.mode is ToolRequirementMode.REQUIRED_TOOL
            and choice.tool_name not in {spec.name for spec in offered}
        ):
            raise ModelPolicyError("required tool unavailable")

    def check_choice(self, hop: int, choice: AIToolChoice, names: list[str]) -> None:
        """Require the requested grounding before accepting or dispatching a turn."""
        if hop or choice.mode in (ToolRequirementMode.NONE, ToolRequirementMode.AUTO):
            return
        if not names or (
            choice.mode is ToolRequirementMode.REQUIRED_TOOL
            and (not choice.tool_name or names != [choice.tool_name])
        ):
            raise ModelPolicyError("required tool missing or ambiguous")

    def check_batch(self, hop: int, size: int) -> None:
        """A model can request multiple calls at once or outlive the offer."""
        limit = self.budget.max_calls
        if not self.may_offer_tools(hop) or (
            limit is not None and self.calls_made + size > limit
        ):
            raise ModelPolicyError("tool budget exhausted")

    def note_for_next_hop(self, hop: int, *, wrote_text: bool) -> str:
        """What the model has to know before it writes on, or ``""``.

        Only the last message reaches the member. A price written next to a tool call
        was lost ("On other difficulties: ..."), and a model that did not know its
        calls were used up stopped at "Let me push it to max:" (2026-12-23).
        """
        notes = []
        if wrote_text:
            notes.append(
                "The member cannot see what you wrote before this result. Put the "
                "complete answer in your final message.",
            )
        if not self.may_offer_tools(hop + 1):
            notes.append(
                "No more tool calls are possible. Answer now from the results you "
                "have; do not announce another step.",
            )
        return "".join(f"\n[note: {note}]" for note in notes)

    def record_call(self, hop: int | None = None) -> None:
        """Recheck the deadline after previous dispatches in the same batch."""
        if hop is not None:
            self.check_batch(hop, 1)
        self.calls_made += 1


class ProviderUnavailableError(RuntimeError):
    """Raised when a provider cannot execute the request.

    Typical causes: missing SDK package, missing API key,
    configuration mismatch. The gateway converts this into a
    degraded :class:`AIResponse` rather than propagating it.
    """


@runtime_checkable
class Provider(Protocol):
    """Provider adapter contract.

    Implementations live under ``core/runtime/ai/providers/`` and are
    the only modules permitted to import external LLM SDKs.
    """

    name: str

    async def execute(
        self,
        request: AIRequest,
        *,
        model: str,
        dispatch: ToolDispatch | None = None,
    ) -> str:
        """Run the provider call and return the raw text response.

        Args:
            request: The typed :class:`AIRequest` (already redacted by
                the gateway before this is called).
            model: The provider-specific model identifier resolved by
                :mod:`core.runtime.ai.routing`.
            dispatch: Optional tool-dispatch callback. When provided
                *and* ``request.tools`` is non-empty, the provider may
                offer those tools to the model and run a bounded
                tool-call loop, invoking ``dispatch`` for each call.
                When ``None`` (the default), the provider behaves
                exactly as the no-tools path. Providers that do not
                support tools ignore this argument.

        Returns:
            The raw assistant text. For ``AIResponseMode.JSON`` the
            text is expected to be a JSON document; the gateway
            parses it. For ``AIResponseMode.TEXT`` the text is
            returned as-is on the :attr:`AIResponse.text` field.

        Raises:
            ProviderUnavailableError: if the provider cannot serve this
                request (no API key, missing SDK).
            Exception: any other failure is caught by the gateway.
        """
        ...
