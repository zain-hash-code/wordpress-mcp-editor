"""The operations behind the MCP tools. Every write re-reads the page, checks it, and saves with a hash lock."""

from __future__ import annotations

import re
from typing import Any

from . import elementor as el
from .client import WordPress
from .elementor import EditError
from .markup import replace_spans, skeleton, spans

SEO_FIELDS = ("title", "description", "focus_keyword", "og_title", "og_description")
LANG = re.compile(r"^[a-z]{2,3}(-[A-Z]{2})?$")


def _short(value: str, limit: int = 160) -> str:
    return value if len(value) <= limit else value[: limit - 1] + "…"


class Editor:
    def __init__(self, wp: WordPress):
        self.wp = wp

    # ------------------------------------------------------------------ read

    def site(self) -> dict:
        return {**self.wp.api("GET", "/site"), "images_available": self.wp.local_images()}

    def list_pages(self, search: str = "", kind: str = "page") -> dict:
        return self.wp.api("GET", "/documents", params={"search": search, "type": kind})

    def _doc(self, page_id: int) -> dict:
        return self.wp.api("GET", f"/documents/{page_id}")

    def _summary(self, doc: dict) -> dict:
        return {k: doc[k] for k in ("id", "title", "slug", "status", "url", "lang", "translation_of", "builder") if k in doc}

    def get_page(self, page_id: int) -> dict:
        doc = self._doc(page_id)
        out = {**self._summary(doc), "seo": doc["seo"]}
        if doc["elements"]:
            out["text"] = [{"ref": f.ref, "widget": f.widget, "kind": f.kind, "value": f.value}
                           for f in el.text_fields(doc["elements"], doc["schema"])]
            out["images"] = [{"ref": f.ref, "widget": f.widget, "url": f.value.get("url", ""), "alt": f.value.get("alt", "")}
                             for f in el.image_fields(doc["elements"], doc["schema"])]
            missing = el.unsupported(doc["elements"], doc["schema"])
            if missing:
                out["not_editable"] = missing
        else:
            out["text"] = [{"ref": f"content.{i}", "widget": "block", "kind": "text", "value": s.text}
                           for i, s in enumerate(spans(doc["content"]))]
            out["images"] = []
        return out

    def find_text(self, query: str, kind: str = "page") -> dict:
        needle, hits = query.casefold(), []
        for page in self.list_pages(kind=kind)["documents"]:
            for field in self.get_page(page["id"])["text"]:
                if needle in field["value"].casefold():
                    hits.append({"page_id": page["id"], "page": page["title"], "status": page["status"],
                                 "ref": field["ref"], "value": _short(field["value"])})
        return {"query": query, "matches": hits}

    # ----------------------------------------------------------------- write

    def _save(self, doc: dict, reason: str, **changes: Any) -> dict:
        saved = self.wp.api("PUT", f"/documents/{doc['id']}",
                            json={"expected_hash": doc["hash"], "reason": reason, **changes})
        return {"page_id": saved["id"], "url": saved["url"], "status": saved["status"], "undo_snapshot": saved["snapshot"]}

    def update_text(self, page_id: int, ref: str, new_text: str, current_text: str) -> dict:
        doc = self._doc(page_id)
        if doc["elements"]:
            field = el.get_field(doc["elements"], doc["schema"], ref)
            if field.kind not in ("text", "html"):
                raise EditError(f"{ref} is not a text field")
            if field.dynamic:
                raise EditError(f"{ref} is filled from a dynamic tag, so its text lives somewhere else")
            before = field.value
            self._same(ref, before, current_text)
            el.check_text(field, new_text)
            change = {"elements": el.set_values(doc["elements"], {ref: new_text})}
        else:
            m = re.fullmatch(r"content\.(\d+)", ref)
            found = spans(doc["content"])
            if not m or int(m[1]) >= len(found):
                raise EditError(f"No field '{ref}' on this page. Call get_page to see the current refs.")
            before = found[int(m[1])].text
            self._same(ref, before, current_text)
            change = {"content": replace_spans(doc["content"], {int(m[1]): new_text})}
        return {**self._save(doc, f"text {ref}", **change), "ref": ref, "before": before, "after": new_text}

    @staticmethod
    def _same(ref: str, actual: str, expected: str) -> None:
        if actual.strip() != expected.strip():
            raise EditError(f"{ref} doesn't contain the text you expected, so nothing was changed. It now says: {_short(actual, 400)}")

    def replace_image(self, page_id: int, ref: str, image: str, alt: str) -> dict:
        doc = self._doc(page_id)
        field = el.get_field(doc["elements"], doc["schema"], ref)
        if field.kind != "image" or field.dynamic:
            raise EditError(f"{ref} is not an image that can be replaced here")
        media = self.wp.upload_image(image, alt)
        old = field.value if isinstance(field.value, dict) else {}
        value = {**old, "id": media["id"], "url": media["url"], "alt": alt, "source": "library"}
        saved = self._save(doc, f"image {ref}", elements=el.set_values(doc["elements"], {ref: value}))
        return {**saved, "ref": ref, "before": old.get("url", ""), "after": media["url"], "alt": alt}

    def update_seo(self, page_id: int, seo: dict[str, str]) -> dict:
        self._check_seo(seo)
        doc = self._doc(page_id)
        return {**self._save(doc, "seo", seo=seo), "before": {k: doc["seo"].get(k, "") for k in seo}, "after": seo}

    @staticmethod
    def _check_seo(seo: dict[str, str]) -> None:
        bad = set(seo) - set(SEO_FIELDS)
        if bad or not seo:
            raise EditError(f"SEO fields are: {', '.join(SEO_FIELDS)}")

    def set_status(self, page_id: int, status: str) -> dict:
        return self._summary(self.wp.api("POST", f"/documents/{page_id}/status", json={"status": status}))

    def snapshots(self, page_id: int) -> dict:
        return self.wp.api("GET", f"/documents/{page_id}/snapshots")

    def restore(self, page_id: int, snapshot: str) -> dict:
        saved = self.wp.api("POST", f"/documents/{page_id}/restore", json={"snapshot": snapshot})
        return {**self._summary(saved), "undo_snapshot": saved["snapshot"]}

    # ----------------------------------------------------------- translation

    def page_units(self, page_id: int) -> dict:
        page = self.get_page(page_id)
        units = {"page.title": page["title"]}
        units |= {f"seo.{k}": v for k, v in page["seo"].items() if v}
        units |= {f["ref"]: f["value"] for f in page["text"]}
        out = {**self._summary(page), "units": units}
        if page.get("not_editable"):
            out["not_editable"] = page["not_editable"]
        return out

    @staticmethod
    def _complete(units: dict[str, str], given: dict[str, str]) -> None:
        missing, extra = sorted(set(units) - set(given)), sorted(set(given) - set(units))
        empty = sorted(k for k, v in given.items() if not str(v).strip())
        problems = [f"{label}: {', '.join(keys[:15])}" for label, keys in
                    (("missing", missing), ("unknown", extra), ("empty", empty)) if keys]
        if problems:
            raise EditError("The translation doesn't match the units. " + "; ".join(problems))

    def translate_page(self, page_id: int, lang: str, translations: dict[str, str], slug: str = "") -> dict:
        if not LANG.match(lang):
            raise EditError('lang must look like "fr" or "fr-CA"')
        doc = self._doc(page_id)
        units = self.page_units(page_id)["units"]
        self._complete(units, translations)
        body: dict[str, Any] = {
            "expected_hash": doc["hash"], "lang": lang, "slug": slug, "title": translations["page.title"],
            "seo": {k.removeprefix("seo."): v for k, v in translations.items() if k.startswith("seo.")},
        }
        texts = {k: v for k, v in translations.items() if not k.startswith(("seo.", "page."))}
        same_design = None
        if doc["elements"]:
            errors = []
            for field in el.text_fields(doc["elements"], doc["schema"]):
                try:
                    el.check_text(field, texts[field.ref])
                except EditError as exc:
                    errors.append(str(exc))
            if errors:
                raise EditError("Nothing was created. " + " | ".join(errors[:5]))
            new = el.set_values(doc["elements"], texts)
            body["elements"] = new
        else:
            body["content"] = replace_spans(doc["content"], {int(k.split(".")[1]): v for k, v in texts.items()})
        made = self.wp.api("POST", f"/documents/{page_id}/translation", json=body)
        if doc["elements"]:  # compare what WordPress actually stored, not what we meant to send
            stored = self._doc(made["id"])
            same_design = (el.design_fingerprint(stored["elements"], doc["schema"])
                           == el.design_fingerprint(el.set_values(doc["elements"], texts), doc["schema"]))
        return {**self._summary(made), "translated_units": len(translations), "design_identical": same_design,
                "note": "Saved as a draft. Check it, then call set_status to publish."}

    def template_parts(self) -> dict:
        data = self.wp.api("GET", "/template-parts")
        return {"block_theme": data["block_theme"],
                "parts": [{"slug": p["slug"], "area": p["area"], "title": p["title"],
                           "units": {str(i): s.text for i, s in enumerate(spans(p["content"]))}} for p in data["parts"]]}

    def _part(self, slug: str) -> dict:
        for p in self.wp.api("GET", "/template-parts")["parts"]:
            if p["slug"] == slug:
                return p
        raise EditError(f"No header or footer template part called '{slug}'")

    def translate_part(self, slug: str, lang: str, translations: dict[str, str]) -> dict:
        if not LANG.match(lang):
            raise EditError('lang must look like "fr" or "fr-CA"')
        content = self._part(slug)["content"]
        self._complete({str(i): s.text for i, s in enumerate(spans(content))}, translations)
        new = replace_spans(content, {int(k): v for k, v in translations.items()})
        if skeleton(new) != skeleton(content):
            raise EditError("The translation would change the template's markup, so nothing was saved")
        new, links = el.map_hrefs(new, self._link_map(lang))
        saved = self.wp.api("POST", f"/template-parts/{slug}/translation", json={"lang": lang, "content": new})
        return {**saved, "lang": lang, "translated_units": len(translations), "links_updated": links}

    def _link_map(self, lang: str) -> dict[str, str]:
        docs = [d for kind in ("page", "post") for d in self.list_pages(kind=kind)["documents"]]
        by_id = {d["id"]: d for d in docs}
        return {by_id[d["translation_of"]]["url"]: d["url"] for d in docs
                if d["lang"] == lang and d["status"] == "publish" and d["translation_of"] in by_id}

    def relink(self, lang: str) -> dict:
        """Run after publishing: internal links on translated pages go to translated pages."""
        mapping = self._link_map(lang)
        changed = []
        for page in self.list_pages()["documents"]:
            if page["lang"] != lang or not page["translation_of"]:
                continue
            doc = self._doc(page["id"])
            if doc["elements"]:
                new, count = el.rewrite_links(doc["elements"], doc["schema"], mapping)
                change: dict[str, Any] = {"elements": new}
            else:
                new, count = el.map_hrefs(doc["content"], mapping)
                change = {"content": new}
            if count:
                self._save(doc, f"relink {lang}", **change)
                changed.append({"page_id": page["id"], "links": count})
        for part in self.wp.api("GET", "/template-parts")["parts"]:
            base = part["slug"].removesuffix("-" + lang.lower())
            if base != part["slug"]:
                new, count = el.map_hrefs(part["content"], mapping)
                if count:
                    self.wp.api("POST", f"/template-parts/{base}/translation", json={"lang": lang, "content": new})
                    changed.append({"template_part": part["slug"], "links": count})
        return {"lang": lang, "pages_mapped": len(mapping), "changed": changed}
