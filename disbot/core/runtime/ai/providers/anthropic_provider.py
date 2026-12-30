"""Anthropic (Claude) provider adapter.

The Claude twin of :mod:`core.runtime.ai.providers.openai_provider`. Like
that module, this is one of the only two production modules permitted to
import a provider SDK directly — the invariant test
``tests/unit/invariants/test_ai_btd6_boundaries.py::test_provider_sdk_imports_only_in_providers``
fails if any other production module imports ``anthropic``. All consumers
route through :class:`core.runtime.ai.gateway.AIGateway`.

Maps the provider-neutral :class:`AIRequest` onto the Anthropic Messages
API:

* ``system_prompt`` → a ``system`` block carrying ``cache_control`` so the
  stable prefix is prompt-cached (cheap/fast on repeat calls).
* ``payload`` → a single JSON user message (mirrors the OpenAI adapter).
* ``tools`` + ``dispatch`` → a bounded ``tool_use`` / ``tool_result`` loop,
  the same read-only tool contract the OpenAI adapter implements.
* ``AIResponseMode.JSON`` + ``response_schema`` → ``output_config.format``
  (structured outputs). The gateway parses the returned JSON.

Haiku 5.5 uses the evaluated disabled-thinking baseline. Other models
retain their provider defaults.
"""

from __future__ import annotations

import base64
import json
import logging
import os
from typing import Any

from core.runtime import usage as meter
from core.runtime.ai.contracts import (
    AIRequest,
    AIResponseMode,
    AITask,
    AIToolChoice,
    AIToolSpec,
    ToolRequirementMode,
)
from core.runtime.ai.providers.base import (
    ProviderUnavailableError,
    ToolDispatch,
    ToolLoopState,
    cap_tool_result,
    record_tokens,
    token_count,
    validate_arguments,
)
from core.runtime.ai.routing import SONNET_MODEL, ModelPolicyError

logger = logging.getLogger("bot.runtime.ai.anthropic_provider")

# Historical hop limit, kept as documentation + the default ``AIToolBudget.max_hops``
# (mirrors the OpenAI adapter). The live bound is now ``request.tool_budget.max_hops``.
_TOOL_HOP_LIMIT = 4

# Anthropic's Messages API requires ``max_tokens``. Fall back to this when
# the request does not set one.
_DEFAULT_MAX_TOKENS = 1024
_THINKING_HEADROOM_TOKENS = 4000


class AnthropicProvider:
    """Async Anthropic Messages-API adapter with tool use + prompt caching.

    The adapter is constructed once per gateway. A test can inject a
    duck-typed ``client`` (shaped like ``AsyncAnthropic``) so the SDK is
    never imported during tests.

    When the gateway supplies a ``dispatch`` callback and the request
    carries ``tools``, the adapter offers those tools to the model and runs
    a bounded tool-use loop. When ``dispatch`` is ``None`` the behaviour is
    a plain single-shot completion.
    """

    name = "anthropic"

    def __init__(
        self,
        *,
        client: Any = None,
        api_key: str | None = None,
    ) -> None:
        self._client = client
        self._api_key = api_key

    def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            from anthropic import AsyncAnthropic
        except ImportError as exc:
            raise ProviderUnavailableError(
                "anthropic package is not installed; install "
                "``anthropic>=0.121.0,<1.0`` or set the AI provider to "
                "``openai`` / ``deterministic``.",
            ) from exc
        api_key = self._api_key or os.getenv("ANTHROPIC_API_KEY", "")
        if not api_key:
            raise ProviderUnavailableError(
                "ANTHROPIC_API_KEY is not set; cannot construct Anthropic client.",
            )
        self._client = AsyncAnthropic(api_key=api_key, max_retries=0)
        return self._client

    async def execute(
        self,
        request: AIRequest,
        *,
        model: str,
        dispatch: ToolDispatch | None = None,
    ) -> str:
        client = self._ensure_client()
        if request.context.task == AITask.SETUP_SUGGEST or getattr(
            client, "max_retries", 0
        ):
            # Injected SDK clients must not turn one hop into several paid calls.
            client = client.with_options(max_retries=0)
        system = _system_blocks(request.system_prompt)
        messages: list[dict[str, Any]] = [
            {"role": "user", "content": _user_content(request)},
        ]
        output_config = _output_config(request)
        choice = request.tool_choice
        budget = request.tool_budget
        # NONE disables model-visible tools entirely (single-shot answer).
        offer_tools = (
            bool(request.tools)
            and dispatch is not None
            and choice.mode is not ToolRequirementMode.NONE
        )
        tool_params = _to_anthropic_tools(request.tools) if offer_tools else None
        max_tokens = request.max_output_tokens or _DEFAULT_MAX_TOKENS
        if model == SONNET_MODEL:
            # It always thinks, and thinking counts inside the same cap.
            max_tokens += _THINKING_HEADROOM_TOKENS
            output_config = {**(output_config or {}), "effort": "low"}
        state = ToolLoopState(budget)
        seen: set[str] = set()

        for hop in range(budget.max_hops + 1):
            allow_tools = tool_params is not None and state.may_offer_tools(hop)
            if hop == 0:
                state.check_offer(choice, request.tools if allow_tools else ())
            kwargs: dict[str, Any] = {
                "model": model,
                "max_tokens": max_tokens,
                "system": system,
                "messages": messages,
            }
            if model == "claude-haiku-5-5":
                kwargs["thinking"] = {"type": "disabled"}
            if output_config is not None:
                kwargs["output_config"] = output_config
            if allow_tools:
                kwargs["tools"] = tool_params
                # Sonnet 5.6 rejects a forced tool; ``check_choice`` still
                # refuses a turn that skipped a required one.
                kwargs["tool_choice"] = (
                    {"type": "auto"}
                    if model == SONNET_MODEL
                    else _anthropic_tool_choice(choice, hop)
                )

            request.verify_visual_source()
            with (
                state.guard_submission(
                    terminal=model == "claude-haiku-5-5", images=bool(request.images)
                ),
                meter.observe(
                    "provider",
                    "text." + request.context.task.value,
                    provider="anthropic",
                    model=model,
                ) as hop_usage,
            ):
                response = await client.messages.create(**kwargs)
                if (
                    model == "claude-haiku-5-5"
                    and getattr(response, "model", None) != model
                ):
                    raise ModelPolicyError("unexpected model identity")
                usage = getattr(response, "usage", None)
                record_tokens(
                    request,
                    provider=self.name,
                    observed=hop_usage,
                    reported=usage,
                    model=model,
                    fresh=token_count(usage, "input_tokens"),
                    cache_read=token_count(usage, "cache_read_input_tokens"),
                    cache_write=token_count(usage, "cache_creation_input_tokens"),
                    output=token_count(usage, "output_tokens"),
                )
            blocks = _blocks_of(response)
            tool_uses = _tool_uses(blocks)
            expected = "tool_use" if tool_uses else "end_turn"
            if getattr(
                response,
                "stop_reason",
                None if model == "claude-haiku-5-5" else expected,
            ) != expected or any(
                getattr(block, "type", None)
                not in {"text", "tool_use", "thinking", "redacted_thinking"}
                or (
                    block.type == "text"
                    and not isinstance(getattr(block, "text", None), str)
                )
                for block in blocks
            ):
                raise ModelPolicyError("anthropic: refused or incomplete")
            state.check_choice(
                hop, choice, [getattr(call, "name", "") for call in tool_uses]
            )
            if tool_uses:
                state.check_batch(hop, len(tool_uses))
            _validate_calls(tool_uses, kwargs.get("tools", []), seen)

            if not tool_uses:
                text = _extract_text(blocks)
                if text is None or not text.strip():
                    raise ModelPolicyError(
                        "anthropic: empty response (no text content)"
                    )
                return text

            # The model asked for one or more tools. Echo its turn (the full
            # content blocks), then append each tool result, then loop.
            # ``dispatch`` never raises — failures come back as a JSON error
            # string the model can react to.
            messages.append(
                {"role": "assistant", "content": getattr(response, "content", blocks)},
            )
            tool_results: list[dict[str, Any]] = []
            for tool_use in tool_uses:
                raw_input = getattr(tool_use, "input", None)
                arguments = raw_input if isinstance(raw_input, dict) else {}
                state.record_call(hop)
                result = cap_tool_result(
                    await dispatch(  # type: ignore[misc]
                        getattr(tool_use, "name", "") or "",
                        arguments,
                    ),
                    budget.max_result_chars,
                )
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": getattr(tool_use, "id", ""),
                        "content": result,
                    },
                )
            tool_results[-1]["content"] += state.note_for_next_hop(
                hop,
                wrote_text=_extract_text(blocks) is not None,
            )
            messages.append({"role": "user", "content": tool_results})

        # Unreachable: the final hop sets ``allow_tools=False`` and returns
        # above. Guard anyway so a contract change is loud.
        raise RuntimeError("anthropic: tool loop did not terminate")


def _user_content(request: AIRequest) -> str | list[dict[str, Any]]:
    """The payload as text, with the pictures in front when there are any."""
    text = json.dumps(request.payload, default=str)
    if not request.images:
        return text
    blocks: list[dict[str, Any]] = []
    for image in request.images:
        blocks.append({"type": "text", "text": f"{image.label}:"})
        blocks.append(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": image.media_type,
                    "data": base64.b64encode(image.data).decode("ascii"),
                },
            },
        )
    return [*blocks, {"type": "text", "text": text}]


def _system_blocks(system_prompt: str) -> list[dict[str, Any]]:
    """Wrap the system prompt as a cache-marked text block.

    ``cache_control`` makes the stable system prefix prompt-cacheable; it is
    a no-op (no error) when the prefix is shorter than the model's minimum
    cacheable length.
    """
    return [
        {
            "type": "text",
            "text": system_prompt,
            "cache_control": {"type": "ephemeral"},
        },
    ]


def _to_anthropic_tools(specs: tuple[AIToolSpec, ...]) -> list[dict[str, Any]]:
    """Translate provider-neutral specs into Anthropic ``tools`` entries.

    Note the Anthropic shape: a flat ``{name, description, input_schema}``
    (no OpenAI-style ``function`` wrapper, and ``input_schema`` rather than
    ``parameters``).
    """
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "input_schema": spec.parameters,
        }
        for spec in specs
    ]


def _anthropic_tool_choice(choice: AIToolChoice, hop: int) -> dict[str, Any]:
    """Map the neutral tool-choice policy onto Anthropic's ``tool_choice`` for this hop.

    ``{"type": "auto"}`` every hop is the historical default. A ``REQUIRED_*`` policy forces a
    tool only on the **first** tool-offering hop, then relaxes to ``auto`` so a later hop can
    produce the final answer. ``REQUIRED_ANY`` / ``REQUIRED_GROUP`` → ``{"type": "any"}`` (the
    group is already narrowed by the resolver); ``REQUIRED_TOOL`` → ``{"type": "tool", ...}``.
    """
    if choice.mode is ToolRequirementMode.AUTO or hop > 0:
        return {"type": "auto"}
    if choice.mode is ToolRequirementMode.REQUIRED_TOOL and choice.tool_name:
        return {"type": "tool", "name": choice.tool_name}
    return {"type": "any"}


def _output_config(request: AIRequest) -> dict[str, Any] | None:
    """Build ``output_config`` for ``AIResponseMode.JSON`` with a schema."""
    if request.mode is not AIResponseMode.JSON or not request.response_schema:
        return None
    schema = request.response_schema
    # The neutral contract carries the OpenAI ``json_schema`` wrapper
    # (``{name, schema, strict}``); Anthropic wants the bare JSON Schema.
    if isinstance(schema, dict) and "schema" in schema:
        schema = schema["schema"]
    return {"format": {"type": "json_schema", "schema": schema}}


def _blocks_of(response: Any) -> list[Any]:
    """Return the response content blocks as a list (never ``None``)."""
    content = getattr(response, "content", None)
    return list(content) if content else []


def _tool_uses(blocks: list[Any]) -> list[Any]:
    return [b for b in blocks if getattr(b, "type", None) == "tool_use"]


def _extract_text(blocks: list[Any]) -> str | None:
    """Concatenate the text blocks of a Messages response."""
    parts = [
        getattr(b, "text", "") for b in blocks if getattr(b, "type", None) == "text"
    ]
    text = "".join(part for part in parts if part)
    return text or None


def _validate_calls(
    calls: list[Any], tools: list[dict[str, Any]], seen: set[str]
) -> None:
    """Validate the entire batch before executing any calls."""
    offered = {spec["name"]: spec["input_schema"] for spec in tools}
    for call in calls:
        key = getattr(call, "id", None)
        name = getattr(call, "name", None)
        args = getattr(call, "input", None)
        if not isinstance(key, str) or not key.strip() or key in seen:
            raise ModelPolicyError("anthropic: invalid tool id")
        if (
            not isinstance(name, str)
            or name not in offered
            or not isinstance(args, dict)
        ):
            raise ModelPolicyError("anthropic: invalid tool call")
        validate_arguments(offered[name], args)
        seen.add(key)
