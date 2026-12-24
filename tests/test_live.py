"""Runs against a throwaway WordPress + Elementor site seeded with demo/seed.php. Skipped without WP_TEST_* settings."""

import concurrent.futures
import os
from pathlib import Path

import httpx
import pytest

from wpmcp import elementor as el
from wpmcp.client import WordPress
from wpmcp.editor import Editor
from wpmcp.elementor import EditError

pytestmark = [pytest.mark.live, pytest.mark.skipif(not os.getenv("WP_TEST_URL"), reason="WP_TEST_URL not set")]


@pytest.fixture(scope="module")
def live():
    media = Path(__file__).parent.parent / "demo" / "media"
    return Editor(WordPress(os.environ["WP_TEST_URL"], os.environ["WP_TEST_USER"], os.environ["WP_TEST_APP_PASSWORD"], media))


@pytest.fixture(scope="module")
def home(live):
    return next(p for p in live.list_pages()["documents"] if p["slug"] == "home")


def heading(live, home):
    return next(f for f in live.get_page(home["id"])["text"] if f["widget"] == "heading")


def test_edit_goes_live_and_restore_undoes_it(live, home):
    field, before = heading(live, home), live._doc(home["id"])["elements"]
    new = 'Accents é & "quotes" \\ backslash'
    out = live.update_text(home["id"], field["ref"], new, field["value"])
    assert heading(live, home)["value"] == new
    assert "backslash" in httpx.get(home["url"]).text
    live.restore(home["id"], out["undo_snapshot"])
    assert live._doc(home["id"])["elements"] == before


def test_two_writers_only_one_wins(live, home):
    doc, field = live._doc(home["id"]), heading(live, home)
    writes = [el.set_values(doc["elements"], {field["ref"]: f"Writer {i}"}) for i in range(4)]

    def save(elements):
        try:
            return bool(live._save(doc, "race", elements=elements))
        except EditError as exc:
            assert "409" in str(exc)
            return False
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        assert sum(pool.map(save, writes)) == 1
    live.restore(home["id"], live.snapshots(home["id"])["snapshots"][0]["id"])


def test_seo_round_trip(live, home):
    out = live.update_seo(home["id"], {"description": "It's a \"test\" description"})
    page = httpx.get(home["url"]).text
    assert "test&quot; description" in page or "test&#034; description" in page
    live.restore(home["id"], out["undo_snapshot"])


def test_anonymous_users_get_nothing(live, home):
    base = live.wp.url + "/wp-json/mcp-editor/v1"
    for path in ("/site", "/documents", f"/documents/{home['id']}", "/template-parts"):
        assert httpx.get(base + path).status_code == 401
    assert httpx.put(f"{base}/documents/{home['id']}", json={}).status_code == 401
