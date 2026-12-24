# WordPress MCP editor: edit and translate live Elementor pages from Claude

Ask Claude to change a headline, swap a photo or clone a site into French, and it happens on the live **WordPress + Elementor** site through **MCP**. Only words and images change. The layout is checked after every translation, and every edit can be undone.

> Own demo project by Zain Ul Abideen, built with Claude. Not client work.

## Demo
▶️ **Video 1, edit a text and replace an image (60 s):** _add link after recording_
▶️ **Video 2, clone the site into French (60 s):** _add link after recording_

**Case study:** [CASE_STUDY.md](CASE_STUDY.md) · **Raw run log:** [docs/demo-run.json](docs/demo-run.json)

![English page and its French clone](docs/english-french.png)
*Left: the page after Claude changed the button and the photo. Right: the French clone, with its own menu, footer and SEO tags.*

## What it does
- **Edit text** in any Elementor widget, including items inside lists. The edit is refused if the page no longer says what Claude thinks it says.
- **Replace an image:** uploads to the media library, then points the widget at it. Size, crop and corners stay as they were.
- **Translate a page:** Claude gets every string (text, page title, SEO title and description), and must return all of them. The clone is saved as a draft.
- **Clone a site into a language:** pages, menu, header, footer, meta tags, `lang`, `hreflang`, and internal links that stay inside the language.
- **Undo:** the last 10 versions of each page are kept, and a restore can itself be undone.

## How it protects the design
| Risk | What stops it |
|---|---|
| The model drops a link or adds markup | Tags, links and classes in the new text must match the old text exactly |
| A translation shifts the layout | The stored clone is compared with the original: element tree, ids, widget types and every style setting |
| Two people edit at once | Content hash plus an atomic lock; the second save gets a 409 and changes nothing |
| CSS classes or shortcodes get "translated" | The plugin asks Elementor which settings are text, so third-party widgets work too |
| A lost reply causes a double write | Reads are retried, writes never are |
| The model is talked into uploading a private file | Images come only from one folder, and must really be images. URLs and other paths are refused |
| Leaked access | WordPress application passwords over HTTPS only, and WordPress' own permission check on every call |

## Results
Measured on 24 Dec 2026 with WordPress 7.2, Elementor 3.35, Yoast SEO 29.1 and a real MCP client session. The site was a local test install.

| Measure | Value |
|---|---|
| Client test 1: find text, edit it, replace an image | **3.6 s** |
| Client test 2: two pages, header, footer, meta tags and links into French | **7.2 s** |
| Checks on the live pages | **14 of 14 passed** |
| Stale edit sent on purpose | refused, nothing changed |
| Four writers saving at the same moment | 1 saved, 3 refused |
| Tests | 31 (27 offline, 4 against the live site) |

Times are for the tool calls. They don't include the time a model takes to write the French, which was prepared by Claude and saved in [`demo/french.json`](demo/french.json) so the run can be repeated.

## Stack
Python 3.11+ · MCP Python SDK v2 (stdio + Streamable HTTP) · WordPress REST API · a small PHP plugin · Elementor · Yoast SEO or Rank Math

```
wpmcp/server.py       15 MCP tools and the instructions the model gets
wpmcp/editor.py       the operations: read, check, save with a hash lock
wpmcp/elementor.py    field refs, safe edits, design fingerprint, link rewriting
wpmcp/markup.py       translatable text in HTML and block markup, structure comparison
wpmcp/client.py       HTTP client and image upload rules
wp-plugin/            the WordPress plugin: REST endpoints, snapshots, language clones, hreflang
demo/                 a demo clinic site and the script that runs both client tests
```

## Set it up on a site
1. Zip `wp-plugin/mcp-site-editor` and upload it under **Plugins → Add New → Upload**. Activate it.
2. Create a WordPress user for Claude. An **Editor** can change pages; headers and footers need an **Administrator**.
3. In that user's profile, add an **Application Password**.
4. Install the server:
   ```bash
   python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   cp .env.example .env                                  # site URL, user, application password, image folder
   ```
5. Add it to Claude Code: `claude mcp add wordpress-editor -- python -m wpmcp.server`, or to Claude Desktop with [this config](docs/claude_desktop_config.example.json).

Then try:
> Change the "Book a visit" button on the home page to "Book your first visit", and replace the hero photo with new-treatment-room.jpg.

> Clone the site into French, including meta tags, the menu and the footer. Show me the drafts before you publish.

Start on a staging copy. Take a normal backup before the first run on a live site.

## Tests
```bash
python -m pytest                       # offline, no accounts needed
```
The live tests need a throwaway WordPress with [`demo/seed.php`](demo/seed.php) loaded and `WP_TEST_URL`, `WP_TEST_USER`, `WP_TEST_APP_PASSWORD` set. The [CI workflow](.github/workflows/tests.yml) builds that site from scratch.

## Limits
- **Elementor 4 "atomic" elements** are reported as `not_editable`, not edited. Classic widgets are supported.
- **Headers and footers** are translated in block themes. For Elementor Pro's Theme Builder, the plugin can swap in a translated template, but that part has not been tested because it needs a Pro licence. Classic PHP themes keep their original footer.
- **Rank Math** field names are mapped but only Yoast was tested.
- It is not a bridge to WPML or Polylang. On a site that already uses one, keep using it for languages.
