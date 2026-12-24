"""The adventure engine: stories, heroes and the rules of a turn.

Pure: no Discord and no database. A story is data (:mod:`.story`), an
adventure is a value (:mod:`.state`), and :mod:`.rules` turns a value and the
players' choices into the next value plus the events that happened.
"""
