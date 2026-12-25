# balaein (Kodi 21+ Omega)

Omega-only clone of `repository.eintamil` / `plugin.video.einthusan`, enhanced for Kodi 21 (Omega) with `inputstream.adaptive` HLS playback, URL-encoded headers, customizable startup/menus, richer movie cards, and cached login sessions.

## Features (v1.0.0)

* **Startup & Menus**: Set a **Default Language** to skip the language picker on launch (with a **Change Language** shortcut inside the menu), and toggle individual menu categories (**Featured**, **Recently Added**, **Most Watched**, **Staff Picks**, **A-Z**, **Year**, **Rating**, **Search**) in **Addon Settings → Menus**.
* **Richer Movie Cards**: Uses Kodi's `movies` content type, `VideoInfoTag` movie metadata (clean UTF-8 title, unescaped plot/outline, optional year, Einthusan unique ID), poster/fanart artwork, configurable **Ultra HD Label Style**, and optional quality tags in the plot summary.
* **Faster Startup & Pagination**: Caches authenticated session cookies locally for 6 hours (with domain/path scoping; password is never cached, and changing credentials/Base URL invalidates cache immediately), verifies login before caching, reuses HTTP connections across pages, and lets you configure **Pages to Load at Once** (`1`–`5`).
* **Omega HLS Playback**: Uses `inputstream.adaptive` with properly URL-encoded `manifest_headers` and `stream_headers` (plus fallback if unavailable).
* **Hardened Parsing & Error Handling**: JSON playback payloads (safe with commas in search queries), HTML-unescaped pagination URLs, safe regex/JSON extraction, redirect validation, UTF-8 preservation, and Base URL validation.

## Structure

* `omega/plugin.video.balaein/` — Video add-on (`plugin.video.balaein` v1.0.0)
* `omega/repository.balaein/` — Kodi repository add-on (`repository.balaein` v1.0.0, Omega-only)
* `omega/zips/` — Packaged add-on zips, `addons.xml`, and `addons.xml.md5`
* `_addon_xml_generator.py` — Rebuilds zips and repository metadata for `omega/`

## Install Directly from Zip

1. In Kodi 21 (Omega), enable **Settings → System → Add-ons → Unknown sources**.
2. Ensure **InputStream Adaptive** is enabled (**Add-ons → My add-ons → VideoPlayer InputStream → InputStream Adaptive**).
3. Go to **Add-ons → Install from zip file** and select:
   `omega/zips/plugin.video.balaein/plugin.video.balaein-1.0.0.zip`

*(The hard dependency on `repository.balaein` was omitted from `plugin.video.balaein/addon.xml` so the add-on can be installed standalone.)*

## Rebuild After Editing

Whenever you bump a version in `omega/<addon>/addon.xml`, run from the repo root:

```bash
python3 _addon_xml_generator.py
```

Repository URLs in `omega/repository.balaein/addon.xml` point to `https://github.com/Balakumaran22/balaein`. Note that Kodi's built-in updater cannot authenticate against a Private GitHub repository directly; for private use, install the zip locally or use `repository.github` with a read-only token.

---
Credits: https://github.com/humla/, https://github.com/reasonsrepo/, https://github.com/eintamil/
