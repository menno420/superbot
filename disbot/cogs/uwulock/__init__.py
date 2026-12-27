"""Uwulock subsystem package — schema + message stage + webhook relay.

    schemas — the Settings Manager schema (enabled / default length / limit)
    relay   — rewrite one message: webhook repost under the member's name,
              then delete the original
    stage   — the MessageStage that routes locked members' messages to relay
    lock_words — the typed length and style, in either order

The command surface (``/speechlock``, the member menu, the expiry timers and
the boot reconcile sweep) lives in ``cogs/uwulock_cog.py``.
"""
