"""Numbers and maths the way people write them, worked out safely.

    parsing     — text → tokens; ``parse_message`` (one number, as the counting
                  game reads it) and ``equation_values`` (each side of an ``=``)
    expression  — works the tokens out, within a work limit
    _constants  — number words, symbols, functions and their limits

Pure functions.  Used by the counting game and by the check on the AI's own
equations (``services/ai_equation_check.py``).
"""
