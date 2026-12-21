"""Swear jar subsystem package — schema + message stage.

    schemas — the Settings Manager schema (enabled / word list / fine / react)
    stage   — the MessageStage that counts the jar's words in each message

The command surface (``/swearjar``, ``!swearjar``, the Help hook) lives in
``cogs/swearjar_cog.py``; every tally write lives in
``services/swearjar_service.py``.
"""
