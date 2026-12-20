"""``!count_refresh`` — reset every counting channel and give it its proper name."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from cogs.counting import _channel_manager as cm


class _Chan:
    def __init__(self, cid: int, name: str, guild) -> None:
        self.id, self.name, self.guild = cid, name, guild
        self.mention = f"<#{cid}>"
        self.topic = None
        self.sent: list[str] = []

    async def edit(self, *, name=None, topic=None):
        if name:
            self.name = name
        self.topic = topic

    async def send(self, text, **_):
        self.sent.append(text)


class _Guild:
    def __init__(self) -> None:
        self.id = 1
        self.channels: dict[int, _Chan] = {}

    @property
    def text_channels(self):
        return list(self.channels.values())

    def get_channel(self, cid):
        return self.channels.get(cid)

    def add(self, cid, name):
        self.channels[cid] = _Chan(cid, name, self)
        return self.channels[cid]


def _cog(channels: dict):
    return SimpleNamespace(
        lock=asyncio.Lock(),
        count_data={"1": {"channels": channels}},
        _save_guild=lambda gid: asyncio.sleep(0),
    )


def _cfg(mode, **over):
    cfg = cm.default_channel_config(mode)
    cfg.update(over)
    return cfg


def test_refresh_renames_resets_and_migrates_legacy_skip():
    guild = _Guild()
    old_skip = guild.add(10, "skip-counting-20260515040000")
    hand = guild.add(11, "our-counting-room")
    rev = guild.add(12, "reverse-counting-20260601000000")
    channels = {
        "10": _cfg("skip", step=1, current_count=44),
        "11": _cfg("prime", current_count=7),
        "12": _cfg("reverse", current_count=500),
    }
    cog = _cog(channels)
    lines = asyncio.run(cm.refresh_all_channels(cog, guild, actor_id=5))

    assert len(lines) == 3
    assert old_skip.name == "skip-counting-by-5"  # legacy jump 1 → 5
    assert channels["10"]["step"] == 5 and channels["10"]["current_count"] == 0
    assert "Start with **5**" in old_skip.sent[-1]
    assert hand.name == "our-counting-room"  # hand-named: kept
    assert hand.topic and "Prime" in hand.topic
    assert rev.name == "countdown-from-1000"
    assert channels["12"]["current_count"] == 1000


def test_refresh_dedupes_names_and_reports_missing_channel():
    guild = _Guild()
    a = guild.add(10, "skip-counting-20260515040000")
    b = guild.add(11, "skip-counting-20260516040000")
    channels = {
        "10": _cfg("skip", step=5),
        "11": _cfg("skip", step=5),
        "99": _cfg("normal"),
    }
    lines = asyncio.run(cm.refresh_all_channels(_cog(channels), guild, actor_id=5))
    assert {a.name, b.name} == {"skip-counting-by-5", "skip-counting-by-5-2"}
    assert any("not found" in line for line in lines)


def test_bot_named_pattern():
    for name in (
        "skip-counting-20260515040000",
        "skip-counting-by-5",
        "skip-counting-by-5-2",
        "countdown-from-1000",
        "guess-the-number",
        "prime-counting",
    ):
        assert cm.BOT_NAMED.match(name), name
    assert not cm.BOT_NAMED.match("general")
    assert not cm.BOT_NAMED.match("our-counting-room")


def test_kickoff_reflects_live_state_when_counts_land_mid_refresh():
    # Codex P2 on #2479: a count landing in channel B while channel A is being
    # edited must not leave B's kickoff stale. B is reset (and announced) only
    # when its own turn comes, so its kickoff matches what the handler expects.
    guild = _Guild()
    a = guild.add(10, "counting")
    b = guild.add(11, "counting-2")
    channels = {"10": _cfg("normal", current_count=30), "11": _cfg("normal")}
    cog = _cog(channels)

    async def edit_and_count(*, name=None, topic=None):
        # While A is being edited, someone counts "1" in B.
        channels["11"]["current_count"] = 1
        a.topic = topic

    a.edit = edit_and_count
    asyncio.run(cm.refresh_all_channels(cog, guild, actor_id=5))
    # B was reset after that count landed, and its kickoff matches the state.
    assert channels["11"]["current_count"] == 0
    assert "Start with **1**" in b.sent[-1]
