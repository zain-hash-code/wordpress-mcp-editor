"""Run the client's two tests against the demo site through a real MCP client session (stdio).

    python demo/run_demo.py

1. Edit a text and replace an image on a live Elementor page.
2. Clone the site into French: pages, SEO meta, header and footer.

The French text below was written by Claude. In Claude Desktop the model writes it live; here it is saved so the
run is repeatable. Results go to docs/demo-run.json.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent
FRENCH = json.loads((ROOT / "demo" / "french.json").read_text(encoding="utf-8"))
log: list[dict] = []


async def main() -> None:
    load_dotenv(ROOT / ".env")
    params = StdioServerParameters(command=sys.executable, args=["-m", "wpmcp.server"], cwd=str(ROOT), env=dict(os.environ))
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()

        async def call(name: str, **args):
            start = time.perf_counter()
            res = await session.call_tool(name, args)
            seconds = round(time.perf_counter() - start, 2)
            text = res.content[0].text if res.content else ""
            failed = bool(getattr(res, "is_error", False) or getattr(res, "isError", False))
            log.append({"tool": name, "seconds": seconds, "error": text if failed else None})
            print(f"{'x' if failed else '>'} {name:26} {seconds:5.2f}s  {text[:110] if failed else ''}")
            return text if failed else json.loads(text)

        def french(text: str) -> str:
            root = site["url"].rstrip("/")
            return FRENCH[text.replace(root, "{site}")].replace("{site}", root)

        def fetch(url: str) -> str:
            return httpx.get(url, follow_redirects=True, timeout=30).text

        site = await call("site_info")
        pages = {p["slug"]: p for p in (await call("list_pages"))["documents"]}
        home, services = pages["home"], pages["services"]

        print("\nTest 1: edit a text and replace an image")
        hit = (await call("find_text", query="Book a visit"))["matches"][0]
        await call("update_text", page_id=hit["page_id"], ref=hit["ref"], current_text="Something stale", new_text="x")
        edit = await call("update_text", page_id=hit["page_id"], ref=hit["ref"], current_text=hit["value"],
                          new_text="Book your first visit")
        image_ref = (await call("get_page", page_id=home["id"]))["images"][0]["ref"]
        swap = await call("replace_image", page_id=home["id"], ref=image_ref, image="new-treatment-room.jpg",
                          alt="Warm treatment room with a terracotta chair")
        live = fetch(home["url"])
        checks = {"new button text is live": "Book your first visit" in live, "old button text is gone": "Book a visit" not in live,
                  "new image is live": "new-treatment-room" in live, "old image is gone": "clinic-room" not in live}

        print("\nTest 2: clone the site into French")
        made = {}
        for slug, page in (("home", home), ("services", services)):
            units = (await call("get_translation_units", page_id=page["id"]))["units"]
            words = {k: french(v) for k, v in units.items()}
            made[slug] = await call("create_translation", page_id=page["id"], lang="fr", translations=words,
                                    slug={"home": "accueil", "services": "nos-services"}[slug])
            await call("set_status", page_id=made[slug]["id"], status="publish")
        for part in (await call("list_template_parts"))["parts"]:
            if part["slug"] in ("header", "footer"):
                await call("translate_template_part", slug=part["slug"], lang="fr",
                           translations={k: french(v) for k, v in part["units"].items()})
        await call("relink_language", lang="fr")
        fr = fetch(made["home"]["url"])
        body = re.sub(r"<(script|style)\b.*?</\1>", "", fr, flags=re.S)
        checks |= {
            "design identical (home)": made["home"]["design_identical"] is True,
            "design identical (services)": made["services"]["design_identical"] is True,
            "html lang is fr": 'lang="fr"' in fr[:600],
            "French meta title": FRENCH["Dentist near the harbor | Harbor Dental"] in fr.replace("&#039;", "'").replace("&rsquo;", "’"),
            "French meta description": "Cabinet dentaire convivial" in fr,
            "French footer": "du lundi au vendredi" in fr and "Monday to Friday" not in body,
            "French menu": ">Services</span>" in fr and ">Accueil</span>" in fr,
            "links stay in French": "/nos-services/" in body and 'href="/services/' not in body,
            "hreflang tags": 'hreflang="fr"' in fr and 'hreflang="x-default"' in fr,
            "English page unchanged": "Monday to Friday" in fetch(home["url"]),
        }

    print()
    for name, ok in checks.items():
        print("PASS" if ok else "FAIL", name)
    expected_refusal = [c for c in log if c["error"]]
    out = {"site": {k: site[k] for k in ("wordpress", "elementor", "seo", "theme")}, "checks": checks,
           "tool_calls": len(log), "refused_stale_edits": len(expected_refusal),
           "test_1_seconds": round(sum(c["seconds"] for c in log[2:7]), 1),
           "test_2_seconds": round(sum(c["seconds"] for c in log[7:]), 1), "calls": log,
           "undo_snapshot_example": edit["undo_snapshot"], "image": swap["after"]}
    (ROOT / "docs" / "demo-run.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    sys.exit(0 if all(checks.values()) and len(expected_refusal) == 1 else 1)


if __name__ == "__main__":
    asyncio.run(main())
