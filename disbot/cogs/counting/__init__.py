"""Counting subsystem internals.

Submodules host the parsing/game-logic primitives extracted from the
formerly monolithic cogs/counting_cog.py during D3:

    game_logic  — calculate_expected_count, is_prime, sequence helpers

Reading a number or a sum from a message is ``utils/written_maths``.

The cog file itself (cogs/counting_cog.py) hosts only Discord plumbing:
commands, listener, lifecycle, and admin helpers.  All business logic
lives in this package and can be tested without instantiating a cog.
"""
