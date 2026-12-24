import copy

import pytest

from wpmcp import elementor as el
from wpmcp.client import WordPress
from wpmcp.elementor import EditError


def ref_of(page, value):
    return next(f["ref"] for f in page["text"] if value in f["value"])


def test_get_page_lists_text_and_images_but_not_css_classes_or_urls(editor, wp):
    page = editor.get_page(wp.home_id)
    values = [f["value"] for f in page["text"]]
    assert "Book a visit" in values and "Bring your insurance card" in values
    assert not any("cta-main" in v or v.startswith("http") for v in values)
    assert len(page["images"]) == 1


def test_update_text_changes_only_that_field(editor, wp):
    before = copy.deepcopy(wp.docs[wp.home_id])
    page = editor.get_page(wp.home_id)
    ref = ref_of(page, "Book a visit")
    out = editor.update_text(wp.home_id, ref, "Book now", "Book a visit")
    after = wp.docs[wp.home_id]
    assert out["before"] == "Book a visit" and out["undo_snapshot"]
    assert el.get_field(after["elements"], after["schema"], ref).value == "Book now"
    assert el.set_values(after["elements"], {ref: "Book a visit"}) == before["elements"]


def test_repeater_items_are_addressed_by_their_own_id(editor, wp):
    page = editor.get_page(wp.home_id)
    ref = ref_of(page, "insurance card")
    assert "[a11ce01]" in ref
    editor.update_text(wp.home_id, ref, "Bring your ID", "Bring your insurance card")
    assert "Bring your ID" in [f["value"] for f in editor.get_page(wp.home_id)["text"]]


def test_stale_text_is_refused_and_nothing_is_saved(editor, wp):
    ref = ref_of(editor.get_page(wp.home_id), "Book a visit")
    with pytest.raises(EditError, match="nothing was changed"):
        editor.update_text(wp.home_id, ref, "X", "Old button")
    assert not any(m == "PUT" for m, _ in wp.requests)


def test_edit_between_read_and_write_is_refused(editor, wp, monkeypatch):
    ref = ref_of(editor.get_page(wp.home_id), "Book a visit")
    original = editor._doc

    def slow_read(page_id):
        doc = copy.deepcopy(original(page_id))
        wp.docs[page_id]["title"] = "Someone else saved"
        return doc
    monkeypatch.setattr(editor, "_doc", slow_read)
    with pytest.raises(EditError, match="409"):
        editor.update_text(wp.home_id, ref, "X", "Book a visit")


@pytest.mark.parametrize("bad", [
    "<p>No link any more</p>",
    '<p>We see <strong>you</strong>. <a href="https://evil.test">our services</a> now</p>',
    "<p>Hi</p><script>alert(1)</script>",
])
def test_html_fields_must_keep_their_tags_and_links(editor, wp, bad):
    field = next(f for f in editor.get_page(wp.home_id)["text"] if f["kind"] == "html")
    with pytest.raises(EditError, match="same HTML tags"):
        editor.update_text(wp.home_id, field["ref"], bad, field["value"])


def test_replace_image_keeps_size_settings(editor, wp):
    image = editor.get_page(wp.home_id)["images"][0]
    editor.replace_image(wp.home_id, image["ref"], "room.jpg", "A room")
    doc = wp.docs[wp.home_id]
    assert el.get_field(doc["elements"], doc["schema"], image["ref"]).value["id"] == 900
    widget = next(e for e in el.walk(doc["elements"]) if e.get("widgetType") == "image")
    assert widget["settings"]["image_size"] == "large"


@pytest.mark.parametrize("source,message", [
    ("../../etc/passwd", "not a file inside"), ("/etc/passwd", "not a file inside"),
    ("https://169.254.169.254/x.png", "not a file inside"), ("evil.jpg", "Only JPEG"),
])
def test_only_real_images_from_the_media_folder(editor, wp, source, message):
    image = editor.get_page(wp.home_id)["images"][0]
    with pytest.raises(EditError, match=message):
        editor.replace_image(wp.home_id, image["ref"], source, "")


def translated(units):
    return {k: v.replace("e", "é") if "<" not in v else v.replace("We see", "Nous voyons") for k, v in units.items()}


def test_translation_keeps_the_design(editor, wp):
    units = editor.page_units(wp.home_id)["units"]
    assert {"page.title", "seo.title", "seo.description"} <= set(units)
    out = editor.translate_page(wp.home_id, "fr", translated(units))
    assert out["design_identical"] is True and out["status"] == "draft"
    new = wp.docs[out["id"]]
    assert new["seo"]["title"] == translated(units)["seo.title"]
    old = wp.docs[wp.home_id]
    assert el.design_fingerprint(new["elements"], old["schema"]) == el.design_fingerprint(old["elements"], old["schema"])


def test_fingerprint_notices_a_design_change(wp):
    doc = wp.docs[wp.home_id]
    changed = copy.deepcopy(doc["elements"])
    next(e for e in el.walk(changed) if e.get("widgetType") == "button")["settings"]["background_color"] = "#000000"
    assert el.design_fingerprint(changed, doc["schema"]) != el.design_fingerprint(doc["elements"], doc["schema"])


def test_incomplete_translation_creates_nothing(editor, wp):
    units = translated(editor.page_units(wp.home_id)["units"])
    units.pop("page.title")
    units["made.up"] = "x"
    with pytest.raises(EditError, match="missing: page.title; unknown: made.up"):
        editor.translate_page(wp.home_id, "fr", units)
    assert len(wp.docs) == 1


def test_footer_translation_and_relinking(editor, wp):
    units = translated(editor.page_units(wp.home_id)["units"])
    new = editor.translate_page(wp.home_id, "fr", units)
    editor.set_status(new["id"], "publish")
    header = next(p for p in editor.template_parts()["parts"] if p["slug"] == "header")
    out = editor.translate_part("header", "fr", {k: v.replace("Home", "Accueil") for k, v in header["units"].items()})
    saved = next(p for p in wp.parts if p["slug"] == "header-fr")["content"]
    assert '"label":"Accueil"' in saved and "https://site.test/accueil/" in saved
    assert out["links_updated"] == 1


def test_link_mapping_keeps_anchors_and_ignores_other_sites():
    mapping = {"https://a.test/services/": "https://a.test/nos-services/"}
    assert el.map_url("https://a.test/services/#book", mapping) == "https://a.test/nos-services/#book"
    assert el.map_url("/services", mapping) == "https://a.test/nos-services/"
    assert el.map_url("https://b.test/services/", mapping) == "https://b.test/services/"
    assert el.map_url("/", mapping) == "/" and el.map_url("#top", mapping) == "#top"


def test_dynamic_and_unknown_widgets_are_left_alone():
    schema = {"heading": {"supported": True, "fields": {"title": "text"}}, "e-heading": {"supported": False}}
    page = [{"id": "a", "elType": "widget", "widgetType": "heading", "settings": {"title": "Hi", "__dynamic__": {"title": "[tag]"}}},
            {"id": "b", "elType": "widget", "widgetType": "e-heading", "settings": []}]
    assert el.text_fields(page, schema) == []
    assert el.unsupported(page, schema) == [{"element": "b", "widget": "e-heading"}]


def test_reads_retry_but_writes_do_not(editor, wp, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    wp.fail_next = 2
    assert editor.get_page(wp.home_id)["title"] == "Home"
    wp.requests.clear()
    wp.fail_next = 1
    with pytest.raises(EditError, match="503"):
        editor.wp.api("PUT", f"/documents/{wp.home_id}", json={})
    assert len(wp.requests) == 1


def test_credentials_are_never_sent_over_plain_http():
    with pytest.raises(ValueError, match="https"):
        WordPress("http://example.com", "u", "p")
    with pytest.raises(ValueError, match="https"):
        WordPress("http://localhost.evil.com", "u", "p")
    WordPress("http://127.0.0.1:8088", "u", "p")
