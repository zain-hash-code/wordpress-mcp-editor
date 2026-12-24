"""An in-memory stand-in for the companion plugin, loaded with data recorded from a real site."""

from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path

import httpx

FIXTURES = Path(__file__).parent / "fixtures"


class FakeWP:
    def __init__(self):
        home = json.loads((FIXTURES / "home.json").read_text(encoding="utf-8"))
        self.home_id = home["id"]
        self.docs = {home["id"]: home}
        self.parts = json.loads((FIXTURES / "parts.json").read_text(encoding="utf-8"))["parts"]
        self.snaps: dict[int, list[dict]] = {}
        self.requests: list[tuple[str, str]] = []
        self.fail_next = 0
        self.transport = httpx.MockTransport(self.handle)

    def hash(self, d: dict) -> str:
        return hashlib.sha256(json.dumps([d["title"], d["content"], d["elements"], d["seo"]]).encode()).hexdigest()[:16]

    def handle(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path.split("/wp-json")[-1]
        self.requests.append((req.method, path))
        if self.fail_next:
            self.fail_next -= 1
            return httpx.Response(503, json={"message": "busy"})
        if path.startswith("/wp/v2/media"):
            return httpx.Response(201, json={"id": 900, "source_url": "https://site.test/new.jpg"})
        body = json.loads(req.content) if req.content else {}
        path = path.removeprefix("/mcp-editor/v1")
        if path == "/documents":
            docs = list(self.docs.values()) if req.url.params["type"] == "page" else []
            return httpx.Response(200, json={"documents": docs, "total": len(docs)})
        if path == "/template-parts":
            return httpx.Response(200, json={"block_theme": True, "parts": self.parts})
        if m := re.fullmatch(r"/template-parts/([\w-]+)/translation", path):
            self.parts.append({"slug": f"{m[1]}-{body['lang']}", "area": m[1], "title": m[1], "content": body["content"]})
            return httpx.Response(200, json={"id": 77, "slug": self.parts[-1]["slug"], "area": m[1], "updated": False})
        m = re.fullmatch(r"/documents/(\d+)(?:/(\w+))?", path)
        doc = self.docs.get(int(m[1]))
        if not doc:
            return httpx.Response(404, json={"message": "No such page"})
        if m[2] is None and req.method == "GET":
            return httpx.Response(200, json={**doc, "hash": self.hash(doc)})
        if m[2] is None:
            if body["expected_hash"] != self.hash(doc):
                return httpx.Response(409, json={"message": "The page changed since it was read."})
            self.snaps.setdefault(doc["id"], []).append(copy.deepcopy(doc))
            doc.update({k: body[k] for k in ("elements", "content") if k in body})
            doc["seo"] = {**doc["seo"], **body.get("seo", {})}
            return httpx.Response(200, json={**doc, "hash": self.hash(doc), "snapshot": f"s{len(self.snaps[doc['id']])}"})
        if m[2] == "translation":
            new = {**copy.deepcopy(doc), **{k: body[k] for k in ("elements", "content", "title", "lang") if k in body},
                   "id": max(self.docs) + 1, "translation_of": doc["id"], "status": "draft", "url": "https://site.test/accueil/"}
            new["seo"] = {**new["seo"], **body["seo"]}
            self.docs[new["id"]] = new
            return httpx.Response(200, json=new)
        if m[2] == "status":
            doc["status"] = body["status"]
            return httpx.Response(200, json=doc)
        return httpx.Response(404, json={"message": "unknown route"})
