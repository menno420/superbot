"""The quiz engine: topics, questions and the rules of a match.

Nothing in this package talks to Discord or the database.

* :mod:`services.quiz.questions` — what a question is, and drawing a set of them;
* :mod:`services.quiz.topics` — where questions come from (one entry per topic);
* :mod:`services.quiz.match` — the game modes and the scoring of one match;
* :mod:`services.quiz.config` — a server's choices.

Rows are written by :mod:`services.quiz_service`.
"""
