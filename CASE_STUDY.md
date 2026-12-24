# Case study: WordPress MCP editor

> Own demo project by Zain Ul Abideen, built with Claude. Not client work.

Claude edits a live Elementor site and clones it into French over MCP, and the stored design is checked to be identical.

## Problem
Small edits to a WordPress site take a person who knows Elementor. Translating it means copying each page and pasting text widget by widget, and the menu, footer and meta tags are often forgotten. Letting an AI write to the page data directly is quick, but one dropped tag can break the layout.

## What I built
1. A WordPress plugin with REST endpoints for reading and saving Elementor pages, with locking, snapshots and language clones
2. An MCP server with 15 tools, so Claude Desktop or Claude Code can find a phrase, edit it, replace an image, or translate a page
3. Checks before each save: the page still says what the model read, and the HTML structure is unchanged
4. A full language clone: pages, SEO title and description, menu, header, footer, `hreflang` and internal links
5. A demo site and a script that run the client's two tests from start to finish

## Results
Measured on 24 Dec 2026 on a local WordPress 7.2 with Elementor 3.35 and Yoast SEO 29.1.

| Measure | Result |
|---|---|
| Edit a text and replace an image | 3.6 s of tool calls |
| Clone two pages with header, footer and meta tags into French | 7.2 s of tool calls |
| Checks on the live pages | 14 of 14 passed |
| Design after translation | identical on both pages |
| Four simultaneous saves | 1 saved, 3 refused |

![English page and its French clone](docs/english-french.png)

## Upwork fields
- **Title** (37/40): WordPress + Elementor editing via MCP
- **Role:** Sole developer, own demo project (not client work)
- **Description** (502/600): Claude edits a live WordPress + Elementor site through a custom MCP server: change a text, replace an image, or clone the whole site into another language with its menu, footer and SEO tags. Every edit is checked first, so a dropped tag or an outdated page is refused, and every change can be undone. In my test, two pages plus header, footer and meta tags were cloned into French in 7.2 s of tool calls, and the stored design was identical. Built with Python, the MCP SDK and a small WordPress plugin.
- **Skills:** Model Context Protocol, WordPress, Elementor, Python, Claude API
