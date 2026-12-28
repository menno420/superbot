"""OpenAI provider adapter — the only module that imports ``openai``.

The invariant test
``tests/unit/invariants/test_ai_btd6_boundaries.py::test_provider_sdk_imports_only_in_providers``
fails if any other production module imports the ``openai`` SDK
directly. All consumers route through
:class:`core.runtime.ai.gateway.AIGateway`.
"""

from __future__ import annotations

import base64
import json
import logging
import os
from types import SimpleNamespace
from typing import Any

from core.runtime.ai import funding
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
from core.runtime.ai.routing import OPENAI_TRANSPORTS, ModelPolicyError, retired

logger = logging.getLogger("bot.runtime.ai.openai_provider")

# Historical hop limit, kept as documentation + the default ``AIToolBudget.max_hops``
# (they must agree). The live bound is now ``request.tool_budget.max_hops``; a request
# without a budget uses this value, so default behaviour is unchanged.
_TOOL_HOP_LIMIT = 4


class OpenAIProvider:
    """Async OpenAI chat-completions adapter with strict JSON schema.

    The adapter is constructed once per gateway. A test can inject a
    duck-typed ``client`` (e.g. a ``MagicMock`` shaped like
    ``AsyncOpenAI``) without importing the SDK.

    When the gateway supplies a ``dispatch`` callback and the request
    carries ``tools``, the adapter offers those tools to the model and
    runs a bounded tool-call loop (see :data:`_TOOL_HOP_LIMIT`). When
    ``dispatch`` is ``None`` the behaviour is identical to a plain
    single-shot completion.
    """

    name = "openai"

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
            from openai import AsyncOpenAI
        except ImportError as exc:
            raise ProviderUnavailableError(
                "openai package is not installed; install ``openai>=2.53.0,<3.0`` "
                "or set AI provider to ``deterministic``.",
            ) from exc
        api_key = self._api_key or os.getenv("OPENAI_API_KEY", "")
        if not api_key:
            raise ProviderUnavailableError(
                "OPENAI_API_KEY is not set; cannot construct OpenAI client.",
            )
        self._client = AsyncOpenAI(api_key=api_key, max_retries=0)
        return self._client

    async def execute(
        self,
        request: AIRequest,
        *,
        model: str,
        dispatch: ToolDispatch | None = None,
    ) -> str:
        if retired(self.name, model):
            raise ProviderUnavailableError("model_retired")
        transport = OPENAI_TRANSPORTS.get(model)
        if model.startswith("gpt-6") and transport is None:
            raise ModelPolicyError("unverified_transport")
        seen: set[str] = set()
        client = self._ensure_client()
        billing = funding.TextBilling(request, self.name)
        if (
            billing.active
            or request.context.task == AITask.SETUP_SUGGEST
            or getattr(client, "max_retries", 0)
        ):
            # Injected SDK clients must not turn one hop into several paid calls.
            client = client.with_options(max_retries=0)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": request.system_prompt},
            {"role": "user", "content": _user_content(request)},
        ]
        response_format = _response_format(request)
        choice = request.tool_choice
        budget = request.tool_budget
        # NONE disables model-visible tools entirely (single-shot answer); otherwise the
        # historical "offer when tools present and a dispatch is wired" rule holds.
        offer_tools = (
            bool(request.tools)
            and dispatch is not None
            and choice.mode is not ToolRequirementMode.NONE
        )
        tool_params = _to_openai_tools(request.tools) if offer_tools else None
        state = ToolLoopState(budget)

        for hop in range(budget.max_hops + 1):
            allow_tools = tool_params is not None and state.may_offer_tools(hop)
            if hop == 0:
                state.check_offer(choice, request.tools if allow_tools else ())
            kwargs: dict[str, Any] = {"model": model, "messages": messages}
            kwargs["store"] = False
            if transport:
                kwargs["reasoning_effort"] = transport.effort
            # Honour the request's output cap (the Anthropic adapter already
            # does). The safety model (gpt-4o-mini) takes ``max_tokens``; the
            # gpt-5 models refuse that name.
            if request.max_output_tokens:
                kwargs[_output_cap_name(model)] = request.max_output_tokens
            if response_format is not None:
                kwargs["response_format"] = response_format
            if allow_tools:
                kwargs["tools"] = tool_params
                kwargs["tool_choice"] = _openai_tool_choice(choice, hop)

            if transport and transport.responses:
                create, args = client.responses.create, _responses_args(kwargs)
            else:
                create, args = client.chat.completions.create, kwargs
            with state.guard_submission():
                async with billing.observed_submission(hop, create, args) as (
                    raw,
                    hop_usage,
                ):
                    try:
                        response = (
                            _as_chat(raw) if transport and transport.responses else raw
                        )
                    except (AttributeError, TypeError, ValueError):
                        raise ModelPolicyError("openai: malformed response") from None
                    usage = getattr(response, "usage", None)
                    # OpenAI counts the cached part inside ``prompt_tokens``.
                    cached = token_count(
                        getattr(usage, "prompt_tokens_details", None),
                        "cached_tokens",
                    )
                    written = token_count(
                        getattr(usage, "prompt_tokens_details", None),
                        "cache_write_tokens",
                    )
                    record_tokens(
                        request,
                        provider=self.name,
                        observed=hop_usage,
                        reported=usage,
                        model=model,
                        fresh=token_count(usage, "prompt_tokens") - cached - written,
                        cache_read=cached,
                        cache_write=written,
                        output=token_count(usage, "completion_tokens"),
                    )
            message = _message_of(response)
            tool_calls = getattr(message, "tool_calls", None) if message else None

            if request.context.task in (
                AITask.IMAGE_FIGHT_CHECK,
                AITask.PORTRAIT_CHECK,
            ):
                choices = getattr(response, "choices", None)
                if (
                    not choices
                    or len(choices) != 1
                    or getattr(choices[0], "finish_reason", None) != "stop"
                    or not funding.model_matches(
                        model, getattr(response, "model", None)
                    )
                    or getattr(message, "refusal", None)
                    or tool_calls
                ):
                    raise ModelPolicyError(
                        "openai: refused or ambiguous classifier turn"
                    )
            if not (transport and transport.responses):
                if not message or len(response.choices) != 1:
                    raise ModelPolicyError("openai: empty response or multiple choices")
                if (
                    getattr(message, "function_call", None) is not None
                    or (tool_calls is not None and not isinstance(tool_calls, list))
                    or not isinstance(
                        getattr(message, "content", None), (str, type(None))
                    )
                ):
                    raise ModelPolicyError("openai: malformed chat turn")
                expected = "tool_calls" if tool_calls else "stop"
                finish = getattr(response.choices[0], "finish_reason", None)
                if finish != expected and (transport or finish is not None):
                    raise ModelPolicyError("openai: incomplete chat turn")
            state.check_choice(
                hop, choice, [_call_name(call) for call in tool_calls or ()]
            )
            if tool_calls:
                state.check_batch(hop, len(tool_calls))
            parsed = _validate_turn(message, tool_calls, kwargs.get("tools", []), seen)
            if not allow_tools or not tool_calls:
                text = _extract_response_text(response)
                if text is None:
                    raise ModelPolicyError(
                        "openai: empty response (no choices/message/content)",
                    )
                return text

            # The model asked for one or more tools. Echo its tool-call
            # turn, then append each tool result, then loop for the
            # follow-up completion. ``dispatch`` never raises — failures
            # come back as a JSON error string the model can react to.
            turn = _assistant_tool_call_turn(message, tool_calls)
            if transport and transport.responses:
                # Stateless tool continuations must preserve ordered reasoning and
                # function items. Keep opaque state local to this request.
                turn["response_items"] = raw.output
            messages.append(turn)
            for call, arguments in zip(tool_calls, parsed, strict=True):
                state.record_call(hop)
                result = cap_tool_result(
                    await dispatch(  # type: ignore[misc]
                        _call_name(call),
                        arguments,
                    ),
                    budget.max_result_chars,
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": getattr(call, "id", ""),
                        "content": result,
                    },
                )
            messages[-1]["content"] += state.note_for_next_hop(
                hop,
                wrote_text=bool(getattr(message, "content", None)),
            )

        # Unreachable: the final hop sets ``allow_tools=False`` and
        # returns above. Guard anyway so a contract change is loud.
        raise RuntimeError("openai: tool loop did not terminate")


def _output_cap_name(model: str) -> str:
    if model.startswith(("gpt-5", "gpt-6")):
        return "max_completion_tokens"
    return "max_tokens"


def _user_content(request: AIRequest) -> str | list[dict[str, Any]]:
    """The payload as text, with the pictures in front when there are any."""
    text = json.dumps(request.payload, default=str)
    if not request.images:
        return text
    parts: list[dict[str, Any]] = []
    for image in request.images:
        encoded = base64.b64encode(image.data).decode("ascii")
        parts.append({"type": "text", "text": f"{image.label}:"})
        parts.append(
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:{image.media_type};base64,{encoded}",
                    "detail": "high" if image.detailed else "low",
                },
            },
        )
    return [*parts, {"type": "text", "text": text}]


def _response_format(request: AIRequest) -> dict[str, Any] | None:
    """Build the ``response_format`` kwarg for ``request.mode``."""
    if request.mode is not AIResponseMode.JSON:
        return None
    if request.response_schema:
        return {"type": "json_schema", "json_schema": request.response_schema}
    # JSON requested but no schema provided — fall back to the SDK's
    # loose JSON mode so callers still get parseable output.
    return {"type": "json_object"}


def _to_openai_tools(specs: tuple[AIToolSpec, ...]) -> list[dict[str, Any]]:
    """Translate provider-neutral specs into OpenAI ``tools`` entries."""
    return [
        {
            "type": "function",
            "function": {
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.parameters,
            },
        }
        for spec in specs
    ]


def _openai_tool_choice(choice: AIToolChoice, hop: int) -> Any:
    """Map the neutral tool-choice policy onto OpenAI's ``tool_choice`` for this hop.

    ``AUTO`` every hop is the historical default (byte-identical output). A ``REQUIRED_*``
    policy forces a tool only on the **first** tool-offering hop — guaranteeing "at least one"
    — then relaxes to ``"auto"`` so later hops can synthesise the final answer instead of being
    forced to keep calling tools. ``REQUIRED_GROUP`` arrives already narrowed to its group by
    the resolver, so "require any of the offered" is the correct mapping.
    """
    if choice.mode is ToolRequirementMode.AUTO or hop > 0:
        return "auto"
    if choice.mode is ToolRequirementMode.REQUIRED_TOOL and choice.tool_name:
        return {"type": "function", "function": {"name": choice.tool_name}}
    return "required"


def _assistant_tool_call_turn(message: Any, tool_calls: Any) -> dict[str, Any]:
    """Reconstruct the assistant message that requested ``tool_calls``."""
    return {
        "role": "assistant",
        "content": getattr(message, "content", None),
        "tool_calls": [
            {
                "id": getattr(call, "id", ""),
                "type": "function",
                "function": {
                    "name": _call_name(call),
                    "arguments": getattr(
                        getattr(call, "function", None),
                        "arguments",
                        "",
                    )
                    or "{}",
                },
            }
            for call in tool_calls
        ],
    }


def _call_name(call: Any) -> str:
    return getattr(getattr(call, "function", None), "name", "") or ""


def _unique_arguments(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("duplicate key")
    return values


def _message_of(response: Any) -> Any:
    """Return the first choice's message object, or ``None``."""
    choices = getattr(response, "choices", None)
    if not choices:
        return None
    return getattr(choices[0], "message", None)


def _extract_response_text(response: Any) -> str | None:
    """Pull the assistant message text out of a Chat Completions response."""
    message = _message_of(response)
    if message is None:
        return None
    content = getattr(message, "content", None)
    if not isinstance(content, str) or not content.strip():
        return None
    return content


def _input_items(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for message in messages:
        role = message["role"]
        content = message["content"]
        if "response_items" in message:
            items.extend(message["response_items"])
        elif role == "tool":
            items.append(
                {
                    "type": "function_call_output",
                    "call_id": message["tool_call_id"],
                    "output": content,
                },
            )
        elif role == "assistant":
            if content:
                items.append({"role": role, "content": content})
            for call in message["tool_calls"]:
                items.append(
                    {
                        "type": "function_call",
                        "call_id": call["id"],
                        **call["function"],
                    },
                )
        elif isinstance(content, list):
            parts = [
                {
                    "type": "input_image",
                    "image_url": part["image_url"]["url"],
                    "detail": part["image_url"]["detail"],
                }
                if part["type"] == "image_url"
                else {"type": "input_text", "text": part["text"]}
                for part in content
            ]
            items.append({"role": role, "content": parts})
        else:
            items.append(message)
    return items


def _responses_args(chat: dict[str, Any]) -> dict[str, Any]:
    args: dict[str, Any] = {
        "model": chat["model"],
        "store": False,
        "input": _input_items(chat["messages"]),
        "include": ["reasoning.encrypted_content"],
        "reasoning": {"effort": chat["reasoning_effort"]},
    }
    if "max_completion_tokens" in chat:
        args["max_output_tokens"] = chat["max_completion_tokens"]
    if "response_format" in chat:
        fmt = chat["response_format"]
        args["text"] = {"format": {"type": fmt["type"], **fmt.get("json_schema", {})}}
    if "tools" in chat:
        args["tools"] = [
            {"type": "function", **tool["function"], "strict": False}
            for tool in chat["tools"]
        ]
        choice = chat["tool_choice"]
        if isinstance(choice, dict):
            choice = {"type": "function", **choice["function"]}
        args["tool_choice"] = choice
    return args


def _as_chat(raw: Any) -> Any:
    """Normalize one stateless hop. Keep the existing dispatch loop and meter."""
    usage = getattr(raw, "usage", None)
    normalized = None
    if usage is not None:
        normalized = SimpleNamespace(
            prompt_tokens=usage.input_tokens,
            prompt_tokens_details=getattr(usage, "input_tokens_details", None),
            completion_tokens=usage.output_tokens,
        )
    calls = []
    chunks = []
    blocked = (
        getattr(raw, "status", None) != "completed"
        or getattr(raw, "error", None) is not None
        or getattr(raw, "incomplete_details", None) is not None
    )
    missing_state = False
    for item in getattr(raw, "output", None) or ():
        if getattr(item, "status", None) not in {None, "completed"}:
            blocked = True
        if item.type == "function_call":
            calls.append(SimpleNamespace(id=item.call_id, function=item))
        elif item.type == "message":
            phase = getattr(item, "phase", None)
            if phase not in {None, "final_answer", "commentary"}:
                blocked = True
            for part in item.content:
                if part.type != "output_text" or not isinstance(part.text, str):
                    blocked = True
                elif phase != "commentary":
                    # Preserve intermediate messages for continuation without
                    # exposing them as a final answer or prefix to JSON.
                    chunks.append(part.text)
        elif item.type == "reasoning":
            state = getattr(item, "encrypted_content", None)
            if not isinstance(state, str) or not state.strip():
                missing_state = True
        else:
            blocked = True
    if calls and missing_state:
        blocked = True
    message = SimpleNamespace(
        content="".join(chunks),
        tool_calls=calls,
        refusal=blocked,
    )
    return SimpleNamespace(usage=normalized, choices=[SimpleNamespace(message=message)])


def _validate_turn(
    message: Any, calls: Any, tools: Any, seen: set[str]
) -> list[dict[str, Any]]:
    """Validate the entire batch before executing any calls."""
    if message is None or getattr(message, "refusal", None):
        raise ModelPolicyError("openai: refused or incomplete")
    offered = {tool["function"]["name"]: tool["function"] for tool in tools}
    parsed = []
    for call in calls or ():
        key = getattr(call, "id", None)
        name = _call_name(call)
        if (
            getattr(call, "type", "function") != "function"
            or not isinstance(name, str)
            or name not in offered
            or not isinstance(key, str)
            or not key.strip()
            or key in seen
        ):
            raise ModelPolicyError("openai: invalid tool call")
        seen.add(key)
        try:
            raw = getattr(call.function, "arguments", None)
            if not isinstance(raw, str):
                raise ValueError("missing arguments")
            args = json.loads(raw, object_pairs_hook=_unique_arguments)
        except (ValueError, RecursionError):
            raise ModelPolicyError("openai: malformed arguments") from None
        validate_arguments(offered[name]["parameters"], args)
        parsed.append(args)
    return parsed
