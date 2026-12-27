"""/whatsnew shows the whole item, and what it is about."""

from __future__ import annotations

from services import whats_new_service as service
from utils import whats_new
from utils.whats_new import News, news

LONG = News(
    date="2026-12-26", title="T", kind="fix", summary="s" * 300, everyone=True,
    points=("p" * 200, "q" * 200), features=("deathmatch", "xp", "gone"),
)


def test_every_real_item_fits_on_a_page_of_its_own():
    whats_new._load.cache_clear()
    items = news(staff=True)
    assert len(items) == 60
    for item in items:
        assert len(item.text) <= service.ON_A_PAGE, item.title


def test_a_full_page_stays_within_what_discord_takes():
    """Five items at their longest, with the line above each."""
    assert 5 * (service.ON_A_PAGE + 80 + 4 + 100) + 100 <= 6000
    assert service.ON_A_PAGE + 80 + 4 <= 1024


def test_the_points_are_there_and_a_post_stays_short():
    page = service.news_embed([LONG], title="x", limit=service.ON_A_PAGE)
    assert "• " + "p" * 200 in page.fields[0].value
    post = service.post_embed([LONG])
    assert len(post.fields[0].value) <= 400
    assert "/whatsnew" in post.footer.text


def test_features_have_the_names_people_know():
    assert service.about(LONG) == "Duels, Levels"
