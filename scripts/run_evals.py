#!/usr/bin/env python3
r"""Run the AI capability evals against live providers and print a scorecard.

Opt-in and paid: set ``RUN_EVALS=1`` and provide ``OPENAI_API_KEY`` and/or
``ANTHROPIC_API_KEY``. Example::

    RUN_EVALS=1 OPENAI_API_KEY=sk-... ANTHROPIC_API_KEY=sk-ant-... \\
        python3.10 scripts/run_evals.py --provider both

The harness machinery is covered by ``tests/evals/test_evals_harness.py`` in CI
(with a fake provider, no API); this script is the real run and is never part
of per-PR CI.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
# Mirror tests/conftest.py: a token must exist before disbot imports validate
# config, and both the repo root (for ``tests.evals``) and ``disbot/`` must be
# importable.
os.environ.setdefault("DISCORD_BOT_TOKEN_PRODUCTION", "EVAL_TOKEN_PLACEHOLDER")
for _path in (str(_ROOT), str(_ROOT / "disbot")):
    if _path not in sys.path:
        sys.path.insert(0, _path)


def _build_providers(selected: str) -> dict:
    from core.runtime.ai.providers import AnthropicProvider, OpenAIProvider

    providers: dict = {}
    if selected in ("openai", "both") and os.getenv("OPENAI_API_KEY"):
        providers["openai"] = OpenAIProvider()
    if selected in ("anthropic", "both") and os.getenv("ANTHROPIC_API_KEY"):
        providers["anthropic"] = AnthropicProvider()
    return providers


def _run_smoke() -> int:
    """Run the offline deterministic smoke matrix — no creds, no budget.

    This is the CI-runnable half of the versioned eval/smoke record: it proves
    the gateway's deterministic contract (gates, fallback, tool dispatch, audit,
    safety, redaction, config) with scripted providers. The faults the matrix
    injects are logged by the gateway by design, so quiet that logger for a
    clean scorecard.
    """
    import asyncio
    import logging

    logging.getLogger("bot.runtime.ai.gateway").setLevel(logging.CRITICAL)

    from tests.evals.smoke import render_report, run_matrix

    graded = asyncio.run(run_matrix())
    print(render_report(graded))
    failures = [case.id for case, grade in graded if not grade.passed]
    if failures:
        print(f"\nFAIL — {len(failures)} smoke case(s): {', '.join(failures)}")
        return 1
    print("\nPASS — offline smoke matrix all green")
    return 0


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if arguments[:1] == ["--lab"]:
        from tests.evals.lab import main as lab_main

        return int(lab_main(arguments[1:]))
    parser = argparse.ArgumentParser(description="Run AI capability evals.")
    parser.add_argument(
        "--provider",
        choices=["openai", "anthropic", "both"],
        default="both",
    )
    parser.add_argument("--threshold", type=float, default=0.8)
    parser.add_argument(
        "--category",
        default=None,
        help="run one category (e.g. tool_use), or vision for synthetic images only",
    )
    parser.add_argument(
        "--btd6",
        action="store_true",
        help="also run the BTD6 QA-accuracy corpus through the REAL production "
        "answer path (router → grounding → instruction assembly → gateway → "
        "faithfulness guard), so a result is what a live Discord user would get. "
        "Uses the configured default provider (set AI_DEFAULT_PROVIDER).",
    )
    parser.add_argument(
        "--btd6-only",
        action="store_true",
        help="run ONLY the BTD6 live corpus (skip the capability golden set).",
    )
    parser.add_argument(
        "--self",
        action="store_true",
        dest="self_knowledge",
        help="ask the AI the fixed questions about the bot itself, half in Dutch, "
        "and check that every command it names exists (about 32 answers)",
    )
    parser.add_argument(
        "--offers",
        action="store_true",
        help="ask the AI to open menus and change settings, as a member and as an "
        "administrator, with two tricks (14 answers)",
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="run the offline deterministic smoke matrix (no API keys / budget)",
    )
    args = parser.parse_args(argv)

    if args.smoke:
        return _run_smoke()

    if os.getenv("RUN_EVALS") != "1":
        print(
            "Refusing to run: set RUN_EVALS=1 — this makes real, paid API calls.\n"
            "Also provide OPENAI_API_KEY and/or ANTHROPIC_API_KEY.",
        )
        return 2

    # Tool cases need the gateway to actually offer tools to the model.
    os.environ.setdefault("AI_ENABLED", "1")
    os.environ.setdefault("AI_TOOLS_ENABLED", "1")

    if args.self_knowledge:
        from tests.evals import self_knowledge

        answers = asyncio.run(self_knowledge.run())
        print(self_knowledge.report(answers))
        return 1 if any(a.problems for a in answers) else 0

    if args.offers:
        from tests.evals import offers

        text = asyncio.run(offers.run())
        print(text)
        return 1 if "BAD [" in text else 0

    run_btd6 = args.btd6 or args.btd6_only
    overall_ok = True

    # --- BTD6 live corpus — the REAL production answer path -----------------
    # Replays each corpus question through router → grounding → instruction
    # assembly → gateway → faithfulness guard, against the configured default
    # provider (AI_DEFAULT_PROVIDER), so a result is the live answer.
    if run_btd6:
        from tests.evals.btd6_live_path import (
            live_suite_available,
            render_live_report,
            run_btd6_live_suite,
        )

        if not live_suite_available():
            print(
                "BTD6 live corpus needs a provider key (OPENAI_API_KEY / "
                "ANTHROPIC_API_KEY) and AI_DEFAULT_PROVIDER set to that provider.",
            )
            return 2
        outcomes = asyncio.run(run_btd6_live_suite())
        print(render_live_report(outcomes))
        passed = sum(1 for o in outcomes if o.passed)
        rate = passed / len(outcomes) if outcomes else 0.0
        btd6_ok = rate >= args.threshold
        overall_ok = overall_ok and btd6_ok
        print(
            f"\n{'PASS' if btd6_ok else 'FAIL'} — BTD6 live {rate:.0%} "
            f"(threshold {args.threshold:.0%})",
        )

    # --- capability golden set — per-provider A/B ---------------------------
    if not args.btd6_only:
        providers = _build_providers(args.provider)
        if not providers:
            print(
                "No usable providers — set OPENAI_API_KEY and/or ANTHROPIC_API_KEY "
                "for the providers you selected.",
            )
            return 2

        from tests.evals.cases import CASES, GOLDEN_SET_VERSION
        from tests.evals.harness import run_suite
        from tests.evals.smoke import SMOKE_MATRIX_VERSION

        if args.category == "vision":
            from tests.evals.vision import VISION_VERSION, vision_cases

            cases = vision_cases()
            suite = f"vision v{VISION_VERSION}"
            label = "vision"
        else:
            cases = [c for c in CASES if args.category in (None, c.category)]
            suite = f"golden set v{GOLDEN_SET_VERSION}"
            label = "golden"
        if not cases:
            print(f"No cases match category {args.category!r}.")
            return 2

        print(
            f"Eval record — {suite} "
            f"(live) · smoke matrix v{SMOKE_MATRIX_VERSION} (offline, run --smoke)",
        )
        card = asyncio.run(run_suite(cases, providers=providers))
        print(card.render())
        golden_ok = card.pass_rate >= args.threshold
        overall_ok = overall_ok and golden_ok
        print(
            f"\n{'PASS' if golden_ok else 'FAIL'} — {label} {card.pass_rate:.0%} "
            f"(threshold {args.threshold:.0%})",
        )

    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
