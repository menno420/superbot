"""What a wagered game says when it can't tell the players what their coins did."""

from __future__ import annotations

# The escrow rows survive a failed settlement, so the restart and daily
# recovery still pay every held stake back.
COINS_UNCONFIRMED = (
    "⚠️ I couldn't confirm the coins. A stake that is still held comes back "
    "automatically; tell staff if your balance looks wrong."
)
