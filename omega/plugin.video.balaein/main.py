# Credits https://github.com/humla/
# Credits https://github.com/reasonsrepo/
# Credits https://github.com/eintamil/

import base64
import datetime
import hashlib
import html
import json
import os
import re
import requests
import sys
import time
import urllib.parse
import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

ADDON = xbmcaddon.Addon(id="plugin.video.balaein")
BASE_URL = ADDON.getSetting("base_url").strip().rstrip("/")
DEBUG_LOG = ADDON.getSetting("log_level_debug")
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
REQUEST_TIMEOUT = 15
SESSION_TTL_SECONDS = 6 * 3600
PROFILE_DIR = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
COOKIE_CACHE_PATH = os.path.join(PROFILE_DIR, "session_cookies.json")


SETTINGS_KEYS = (
    "login_enabled",
    "login_username",
    "login_password",
    "default_language",
    "cache_session",
    "pages_per_load",
    "base_url",
    "log_level_debug",
    "show_featured",
    "show_recent",
    "show_most_watched",
    "show_staff_picks",
    "show_alpha",
    "show_year",
    "show_rating",
    "show_search",
    "uhd_tag_style",
    "show_quality_in_plot",
    "use_movie_fanart",
    "movie_view_mode",
)

VIEW_MODE_IDS = {
    "List": 50,
    "Poster": 51,
    "IconWall": 52,
    "Shift": 53,
    "InfoWall": 54,
    "WideList": 55,
    "Wall": 500,
    "Banner": 501,
    "FanArt": 502,
}


def get_current_view_id():
    try:
        if not xbmc.getCondVisibility("Container.Content(movies)"):
            return 0
        win_id = xbmcgui.getCurrentWindowId()
        view_id = xbmcgui.Window(win_id).getFocusId()
        if isinstance(view_id, int) and 50 <= view_id <= 599:
            return view_id
    except Exception as exc:
        add_log("get_current_view_id failed: " + str(exc), "debug")
    return 0


def capture_current_view_id():
    view_id = get_current_view_id()
    if view_id:
        ADDON.setSetting("saved_view_id", str(view_id))
        add_log("captured movie view id: " + str(view_id), "debug")
    return view_id


def apply_movie_view_mode():
    pref = ADDON.getSetting("movie_view_mode")
    if pref == "Default (Kodi)":
        return
    target_id = VIEW_MODE_IDS.get(pref, 0)
    if not target_id:
        raw_saved = ADDON.getSetting("saved_view_id")
        try:
            saved = int(raw_saved)
            if 50 <= saved <= 599:
                target_id = saved
        except (ValueError, TypeError):
            target_id = 0
    if target_id:
        add_log("applying movie view id: " + str(target_id), "debug")
        xbmc.sleep(50)
        xbmc.executebuiltin("Container.SetViewMode(%d)" % target_id)


def save_current_view(name, url, language, mode):
    view_id = capture_current_view_id()
    if view_id:
        ADDON.setSetting("movie_view_mode", "Auto (Remember Last)")
        xbmcgui.Dialog().notification(
            "balaein", "Saved view mode (%d) for all movie pages" % view_id
        )
    else:
        xbmcgui.Dialog().notification(
            "balaein", "Could not detect current movie view mode"
        )


def refresh_addon_state():
    global ADDON, BASE_URL, DEBUG_LOG
    ADDON = xbmcaddon.Addon(id="plugin.video.balaein")
    BASE_URL = ADDON.getSetting("base_url").strip().rstrip("/")
    DEBUG_LOG = ADDON.getSetting("log_level_debug")


def snapshot_settings():
    return {key: ADDON.getSetting(key) for key in SETTINGS_KEYS}


def add_log(message, level="notice"):
    if level == "error":
        xbmc.log(str(message), level=xbmc.LOGERROR)
    elif DEBUG_LOG == "true":
        xbmc.log(str(message), level=xbmc.LOGINFO)
    elif level == "debug":
        xbmc.log(str(message), level=xbmc.LOGDEBUG)
    else:
        xbmc.log(str(message), level=xbmc.LOGINFO)


def is_valid_base_url():
    return BASE_URL.startswith("http://") or BASE_URL.startswith("https://")


def ensure_base_url():
    if is_valid_base_url():
        return True
    add_log("invalid base_url: " + repr(BASE_URL), "error")
    xbmcgui.Dialog().ok(
        "Base URL Error",
        "Please set a valid Base URL (starting with http:// or https://) in Addon Settings and restart the addon.",
    )
    return False


def get_setting_bool(setting_id, default=True):
    val = ADDON.getSetting(setting_id)
    if val == "":
        return default
    return val.lower() == "true"


def get_pages_per_load():
    raw = ADDON.getSetting("pages_per_load")
    try:
        pages = int(raw)
        return max(1, min(5, pages))
    except (ValueError, TypeError):
        return 2


def get_addon_fanart():
    fanart = ADDON.getAddonInfo("fanart")
    return fanart if fanart else ""


def normalize_image_url(raw_image):
    if not raw_image:
        return ""
    img = str(raw_image).strip()
    if img.startswith("http://") or img.startswith("https://"):
        return img
    if img.startswith("//"):
        return "https:" + img
    if img.startswith("/"):
        return BASE_URL + img if is_valid_base_url() else img
    return "https://" + img


def extract_pageid(html_text):
    matches = re.findall(r"""data-pageid=["'](.*?)["']""", html_text)
    if not matches:
        return ""
    return html.unescape(matches[0])


def add_dir_item(
    name,
    url,
    mode,
    image,
    lang="",
    description="",
    isplayable=False,
    title=None,
    year=0,
    movie_id="",
    fanart="",
    extra_params=None,
    context_menu=None,
):
    u = (
        sys.argv[0]
        + "?url="
        + urllib.parse.quote_plus(url)
        + "&mode="
        + str(mode)
        + "&name="
        + urllib.parse.quote_plus(name)
        + "&lang="
        + urllib.parse.quote_plus(lang)
    )
    if extra_params:
        for k, v in extra_params.items():
            u += "&" + urllib.parse.quote_plus(str(k)) + "=" + urllib.parse.quote_plus(str(v))

    listitem = xbmcgui.ListItem(name)
    art = {"icon": image if image else "DefaultFolder.png", "thumb": image}
    if isplayable and image:
        art["poster"] = image
        art["icon"] = image
    if fanart:
        art["fanart"] = fanart
    elif isplayable:
        default_fanart = get_addon_fanart()
        if default_fanart:
            art["fanart"] = default_fanart
    listitem.setArt(art)

    tags = listitem.getVideoInfoTag()
    display_title = title if title is not None else name
    tags.setTitle(display_title)
    if description:
        tags.setPlot(description)
        tags.setPlotOutline(description[:200])
    if isplayable:
        tags.setMediaType("movie")
        tags.setOriginalTitle(display_title)
        if year:
            tags.setYear(int(year))
        if movie_id:
            tags.setUniqueIDs({"einthusan": str(movie_id)}, "einthusan")
        listitem.setProperty("IsPlayable", "true")
    if context_menu:
        listitem.addContextMenuItems(context_menu)

    ok = xbmcplugin.addDirectoryItem(
        handle=int(sys.argv[1]), url=u, listitem=listitem, isFolder=not isplayable
    )
    return ok


def get_params():
    paramstring = sys.argv[2] if len(sys.argv) > 2 else ""
    if not paramstring:
        return {}
    cleaned = paramstring.lstrip("?")
    return dict(urllib.parse.parse_qsl(cleaned, keep_blank_values=False))


def show_languages():
    add_log("base_url: " + BASE_URL)
    languages = [
        ("tamil", "", "Tamil"),
        ("hindi", "", "Hindi"),
        ("telugu", "", "Telugu"),
        ("malayalam", "", "Malayalam"),
        ("kannada", "", "Kannada"),
        ("bengali", "", "Bengali"),
        ("marathi", "", "Marathi"),
        ("punjabi", "", "Punjabi"),
    ]
    if ensure_base_url():
        lang_pattern = r'<li><a href=".*?\?lang=(.+?)"><div.*?div><img src="(.+?)"><p class=".*?-bg">(.+?)</p>'
        try:
            html1 = requests.get(BASE_URL, timeout=REQUEST_TIMEOUT).text
            lang_matches = re.findall(lang_pattern, html1)
            if len(lang_matches) == 0:
                add_log("check lang_pattern", "error")
            else:
                languages = lang_matches
        except requests.RequestException as exc:
            add_log("check base_url: " + str(exc), "error")
            xbmcgui.Dialog().ok(
                "Base URL Error",
                "Please check and update the Base URL in Addon Settings and restart the addon.",
            )
    for lang_item in languages:
        lang = str(lang_item[0])
        title = html.unescape(str(lang_item[2]))
        image = normalize_image_url(lang_item[1])
        add_dir_item(title, "", 1, image, lang)
    add_dir_item("Addon Settings", "", 2, "DefaultAddonService.png", "")
    xbmcplugin.endOfDirectory(int(sys.argv[1]), cacheToDisc=False)


def select_lang(name, url, language, mode):
    default_lang = ADDON.getSetting("default_language")
    if default_lang and default_lang != "Ask every time":
        if not ensure_base_url():
            xbmcplugin.endOfDirectory(int(sys.argv[1]), cacheToDisc=False)
            return
        add_log("auto-selecting default language: " + default_lang, "debug")
        select_menu(default_lang, "", default_lang.lower(), 1)
        return
    show_languages()


def select_menu(name, url, language, mode):
    if not ensure_base_url():
        xbmcplugin.endOfDirectory(int(sys.argv[1]), cacheToDisc=False)
        return
    postData = "lang=" + language
    menu_entries = [
        (
            "show_featured",
            "Featured",
            BASE_URL + "/movie/browse/?" + postData,
            3,
            "DefaultAddonsRecentlyUpdated.png",
        ),
        (
            "show_recent",
            "Recently Added",
            BASE_URL + "/movie/results/?find=Recent&" + postData,
            11,
            "DefaultRecentlyAddedMovies.png",
        ),
        (
            "show_most_watched",
            "Most Watched",
            BASE_URL + "/movie/results/?find=Popularity&ptype=View&tp=l30d&" + postData,
            11,
            "DefaultMovies.png",
        ),
        (
            "show_staff_picks",
            "Staff Picks",
            BASE_URL + "/movie/results/?find=StaffPick&" + postData,
            11,
            "DefaultDirector.png",
        ),
        (
            "show_alpha",
            "A-Z",
            BASE_URL + "/movie/results/?" + postData,
            4,
            "DefaultMovieTitle.png",
        ),
        (
            "show_year",
            "Year",
            BASE_URL + "/movie/results/?" + postData,
            5,
            "DefaultYear.png",
        ),
        (
            "show_rating",
            "Rating",
            BASE_URL + "/movie/results/?" + postData,
            8,
            "DefaultGenre.png",
        ),
        (
            "show_search",
            "Search",
            BASE_URL + "/movie/results/?" + postData,
            9,
            "DefaultAddonsSearch.png",
        ),
    ]

    for setting_id, label, target_url, target_mode, icon in menu_entries:
        if get_setting_bool(setting_id, True):
            add_dir_item(label, target_url, target_mode, icon, language)

    add_dir_item("Change Language", "", 12, "DefaultFolder.png", "")
    add_dir_item("Addon Settings", "", 2, "DefaultAddonService.png", "")
    xbmcplugin.endOfDirectory(int(sys.argv[1]), cacheToDisc=False)


def select_settings(name, url, language, mode):
    before = snapshot_settings()
    ADDON.openSettings()
    refresh_addon_state()
    after = snapshot_settings()
    if before != after:
        if (
            before["base_url"] != after["base_url"]
            or before["login_username"] != after["login_username"]
            or before["login_password"] != after["login_password"]
            or before["login_enabled"] != after["login_enabled"]
            or before["cache_session"] != after["cache_session"]
        ):
            clear_cached_cookies()
        xbmc.executebuiltin("Container.Refresh")


def menu_alpha(name, url, language, mode):
    add_dir_item("Numbers", url + "&find=Numbers", 11, "")
    for letter in map(chr, range(65, 91)):
        add_dir_item(letter, url + "&find=Alphabets&alpha=" + letter, 11, "")
    xbmcplugin.endOfDirectory(int(sys.argv[1]))


def menu_years(name, url, language, mode):
    add_dir_item("Decade", url, 6, "DefaultYear.png")
    add_dir_item("Years", url, 7, "DefaultYear.png")
    xbmcplugin.endOfDirectory(int(sys.argv[1]))


def submenu_decade(name, url, language, mode):
    postData = url + "&find=Decade&decade="
    values = [
        repr(x) for x in reversed(list(range(1940, datetime.date.today().year + 1, 10)))
    ]
    for attr_value in values:
        add_dir_item(
            str(attr_value) + "s", postData + str(attr_value), 11, "DefaultYear.png"
        )
    xbmcplugin.endOfDirectory(int(sys.argv[1]))


def submenu_years(name, url, language, mode):
    postData = url + "&find=Year&year="
    values = [
        repr(x) for x in reversed(list(range(1940, datetime.date.today().year + 1)))
    ]
    for attr_value in values:
        add_dir_item(attr_value, postData + str(attr_value), 11, "DefaultYear.png")
    xbmcplugin.endOfDirectory(int(sys.argv[1]))


def menu_rating(name, url, language, mode):
    postData = url + "&find=Rating"
    add_dir_item(
        "Action (4+ stars)",
        postData + "&action=4&comedy=0&romance=0&storyline=0&performance=0&ratecount=1",
        11,
        "",
    )
    add_dir_item(
        "Comedy (4+ stars)",
        postData + "&action=0&comedy=4&romance=0&storyline=0&performance=0&ratecount=1",
        11,
        "",
    )
    add_dir_item(
        "Romance (4+ stars)",
        postData + "&action=0&comedy=0&romance=4&storyline=0&performance=0&ratecount=1",
        11,
        "",
    )
    add_dir_item(
        "Storyline (4+ stars)",
        postData + "&action=0&comedy=0&romance=0&storyline=4&performance=0&ratecount=1",
        11,
        "",
    )
    add_dir_item(
        "Performance (4+ stars)",
        postData + "&action=0&comedy=0&romance=0&storyline=0&performance=4&ratecount=1",
        11,
        "",
    )
    xbmcplugin.endOfDirectory(int(sys.argv[1]))


def menu_search(name, url, language, mode):
    keyb = xbmc.Keyboard("", "Search")
    keyb.doModal()
    if keyb.isConfirmed():
        search_term = urllib.parse.quote_plus(keyb.getText())
        postData = url + "&query=" + search_term
        browse_results(name, postData, language, mode)


def browse_home(name, url, language, mode):
    add_log("browse_home: " + url)
    list_videos(url, "home")


def browse_results(name, url, language, mode):
    add_log("browse_results: " + url)
    params = get_params()
    if params.get("from_movies") == "1":
        pref = ADDON.getSetting("movie_view_mode")
        if not pref or pref == "Auto (Remember Last)":
            capture_current_view_id()
    list_videos(url, "results")


def format_uhd_label(title):
    style = ADDON.getSetting("uhd_tag_style")
    if style == "[4K UHD]":
        return title + " [4K UHD]"
    if style == "[UHD]":
        return title + " [UHD]"
    if style == "Clean":
        return title
    return title + " [COLOR blue]- Ultra HD[/COLOR]"


def list_videos(url, pattern):
    handle = int(sys.argv[1])
    if not ensure_base_url():
        xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
        return

    pages_to_load = get_pages_per_load()
    show_quality_in_plot = get_setting_bool("show_quality_in_plot", True)
    use_movie_fanart = get_setting_bool("use_movie_fanart", True)
    default_fanart = get_addon_fanart()

    video_list = []
    seen_ids = set()
    visited_urls = set()
    current_url = url
    next_page = ""
    had_error = False

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    try:
        for _ in range(pages_to_load):
            if not current_url or current_url in visited_urls:
                next_page = ""
                break
            visited_urls.add(current_url)
            try:
                page_items, next_page = scrape_videos(current_url, pattern, session)
            except requests.RequestException as exc:
                add_log("scrape_videos failed for " + current_url + ": " + str(exc), "error")
                had_error = True
                next_page = ""
                break
            for item in page_items:
                key = (item[0], item[1])
                if key not in seen_ids:
                    seen_ids.add(key)
                    video_list.append(item)
            if not next_page:
                break
            current_url = urllib.parse.urljoin(BASE_URL + "/", next_page.lstrip("/"))
    finally:
        session.close()

    xbmcplugin.setContent(handle, "movies")
    xbmcplugin.addSortMethod(handle, xbmcplugin.SORT_METHOD_UNSORTED)
    xbmcplugin.addSortMethod(handle, xbmcplugin.SORT_METHOD_TITLE_IGNORE_THE)
    xbmcplugin.addSortMethod(handle, xbmcplugin.SORT_METHOD_VIDEO_YEAR)

    save_view_cmd = "RunPlugin(%s?mode=13)" % sys.argv[0]
    movie_context_menu = [("Use this view for all movie pages", save_view_cmd)]

    if not video_list:
        msg = "Failed to load movies" if had_error else "No movies found"
        xbmcgui.Dialog().notification("balaein", msg)
        xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
        return

    if had_error:
        xbmcgui.Dialog().notification("balaein", "Partial results loaded (network error)")

    for video_item in video_list:
        lang, movie_id, movie_name, movie_def, raw_image, description, year = video_item
        image = normalize_image_url(raw_image)
        fanart = image if (use_movie_fanart and image) else default_fanart

        shd_plot = description
        if show_quality_in_plot:
            shd_plot = ("[HD] " + description).strip() if description else "[HD]"

        payload_shd = json.dumps(
            {
                "lang": lang,
                "movie_id": movie_id,
                "name": movie_name,
                "hdtype": "shd",
                "refurl": url,
            }
        )
        add_dir_item(
            movie_name,
            payload_shd,
            10,
            image,
            lang,
            shd_plot,
            isplayable=True,
            title=movie_name,
            year=year,
            movie_id=movie_id,
            fanart=fanart,
            context_menu=movie_context_menu,
        )

        if movie_def == "uhd":
            uhd_plot = description
            if show_quality_in_plot:
                uhd_plot = (
                    ("[Ultra HD] " + description).strip()
                    if description
                    else "[Ultra HD]"
                )
            payload_uhd = json.dumps(
                {
                    "lang": lang,
                    "movie_id": movie_id,
                    "name": movie_name,
                    "hdtype": "uhd",
                    "refurl": url,
                }
            )
            add_dir_item(
                format_uhd_label(movie_name),
                payload_uhd,
                10,
                image,
                lang,
                uhd_plot,
                isplayable=True,
                title=movie_name,
                year=year,
                movie_id=movie_id,
                fanart=fanart,
                context_menu=movie_context_menu,
            )

    if next_page:
        next_url = urllib.parse.urljoin(BASE_URL + "/", next_page.lstrip("/"))
        add_dir_item(
            ">>> Next Page >>>",
            next_url,
            11,
            "",
            extra_params={"from_movies": "1"},
        )

    xbmcplugin.endOfDirectory(handle, cacheToDisc=False)
    apply_movie_view_mode()


def scrape_videos(url, pattern, session=None):
    requester = session if session is not None else requests
    response = requester.get(url, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    html1 = response.text
    results = []
    next_page = ""
    current_year = datetime.date.today().year + 1

    if pattern == "home":
        regexstr = r'name="newrelease_tab".+?img src="(.+?)".+?href="/movie/watch/(.+?)/\?lang=(.+?)"><h2>(.+?)</h2>.+?i class=(.+?)</div>'
    else:
        regexstr = r'<div class="block1">.*?href=".*?watch/(.*?)/\?lang=(.*?)".*?<img src="(.+?)".+?<h3>(.+?)</h3>.+?i class(.+?)<p class=".*?synopsis">(.+?)</p>.+?<span>Wiki<'

    video_matches = re.findall(regexstr, html1)
    next_matches = re.findall(r'data-disabled="([^"]*)" href="(.+?)"', html1)
    if len(next_matches) > 0 and next_matches[-1][0] != "true":
        next_page = html.unescape(next_matches[-1][1])

    for item in video_matches:
        movie_name = html.unescape(str(item[3])).strip()
        movie_def = "uhd" if "ultrahd" in item[4] else "shd"
        year = 0
        year_match = re.search(r"<span[^>]*>\s*((?:19|20)\d{2})\s*</span>", item[4])
        if year_match:
            parsed_year = int(year_match.group(1))
            if 1900 <= parsed_year <= current_year:
                year = parsed_year

        if pattern == "home":
            image = item[0]
            movie_id = item[1]
            lang = item[2]
            description = ""
        else:
            movie_id = item[0]
            lang = item[1]
            image = item[2]
            description = html.unescape(str(item[5])).strip()

        results.append(
            (
                str(lang),
                str(movie_id),
                movie_name,
                movie_def,
                str(image),
                description,
                year,
            )
        )
    return results, next_page


def get_session_account_key(username, password):
    raw = (BASE_URL + "|" + username + "|" + password).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def load_cached_cookies(session, username, password):
    if not get_setting_bool("cache_session", True):
        return False
    try:
        if not os.path.exists(COOKIE_CACHE_PATH):
            return False
        with open(COOKIE_CACHE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("account_key") != get_session_account_key(username, password):
            add_log("cookie cache invalidated: account or base_url changed", "debug")
            return False
        if time.time() - float(data.get("timestamp", 0)) > SESSION_TTL_SECONDS:
            add_log("cookie cache expired", "debug")
            return False
        cookies = data.get("cookies", [])
        if not isinstance(cookies, list) or not cookies:
            return False
        for c in cookies:
            if isinstance(c, dict) and "name" in c and "value" in c:
                session.cookies.set(
                    c["name"],
                    c["value"],
                    domain=c.get("domain", ""),
                    path=c.get("path", "/"),
                )
        if not session.cookies:
            return False
        add_log("loaded cached session cookies", "debug")
        return True
    except Exception as exc:
        add_log("failed to load cookie cache: " + str(exc), "error")
        return False


def save_cached_cookies(session, username, password):
    if not get_setting_bool("cache_session", True):
        return
    try:
        cookies = [
            {
                "name": c.name,
                "value": c.value,
                "domain": c.domain,
                "path": c.path,
            }
            for c in session.cookies
            if not c.is_expired()
        ]
        if not cookies:
            return
        os.makedirs(PROFILE_DIR, exist_ok=True)
        payload = {
            "account_key": get_session_account_key(username, password),
            "timestamp": time.time(),
            "cookies": cookies,
        }
        with open(COOKIE_CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        add_log("saved session cookies to cache", "debug")
    except Exception as exc:
        add_log("failed to save cookie cache: " + str(exc), "error")


def clear_cached_cookies():
    try:
        if os.path.exists(COOKIE_CACHE_PATH):
            os.remove(COOKIE_CACHE_PATH)
    except Exception:
        pass


def parse_play_payload(raw_url):
    data = json.loads(raw_url)
    return (
        str(data["lang"]),
        str(data["movie_id"]),
        str(data["name"]),
        str(data["hdtype"]),
        str(data["refurl"]),
    )


def play_video(name, url, language, mode):
    if not ensure_base_url():
        return False

    LOGIN_ENABLED = get_setting_bool("login_enabled", False)
    LOGIN_USERNAME = ADDON.getSetting("login_username")
    LOGIN_PASSWORD = ADDON.getSetting("login_password")
    RETRY_KEY = ADDON.getSetting("retry_key")

    add_log("play_video: " + url)
    add_log("user_login: " + str(LOGIN_ENABLED))
    add_log("retry_key: " + RETRY_KEY, "debug")

    try:
        lang, movieid, moviename, hdtype, refurl = parse_play_payload(url)
    except (ValueError, KeyError, TypeError) as exc:
        add_log("invalid play payload: " + str(exc), "error")
        xbmcgui.Dialog().ok("Playback Error", "Invalid video parameters.")
        return False

    s = requests.Session()
    try:
        used_cached_session = False

        if LOGIN_ENABLED:
            used_cached_session = load_cached_cookies(s, LOGIN_USERNAME, LOGIN_PASSWORD)
            if not used_cached_session:
                if get_loggedin_session(s, lang, refurl):
                    save_cached_cookies(s, LOGIN_USERNAME, LOGIN_PASSWORD)
                else:
                    clear_cached_cookies()
                    xbmcgui.Dialog().ok(
                        "Login Failed",
                        "Could not log in to your account. Please verify your credentials in Addon Settings.",
                    )
                    return False

        result = get_video(
            s,
            lang,
            movieid,
            hdtype,
            refurl,
            RETRY_KEY,
            allow_auth_retry=used_cached_session,
        )

        if result == "auth_required" and LOGIN_ENABLED:
            add_log("cached session rejected; refreshing login", "debug")
            clear_cached_cookies()
            s.cookies.clear()
            if get_loggedin_session(s, lang, refurl):
                save_cached_cookies(s, LOGIN_USERNAME, LOGIN_PASSWORD)
                result = get_video(
                    s, lang, movieid, hdtype, refurl, RETRY_KEY, allow_auth_retry=False
                )
            else:
                xbmcgui.Dialog().ok(
                    "Login Failed",
                    "Could not refresh your login session. Please verify your credentials in Addon Settings.",
                )
                return False

        if result is False:
            return False
        return True
    except requests.RequestException as exc:
        add_log("network error during playback: " + str(exc), "error")
        xbmcgui.Dialog().ok(
            "Network Error",
            "Could not connect to server. Please check your connection and try again.",
        )
        return False
    finally:
        s.close()


def get_video(
    s,
    language,
    movieid,
    hdtype,
    refererurl,
    defaultejp="default",
    allow_auth_retry=False,
    allow_capacity_retry=True,
):
    video_url = "/movie/watch/%s/?lang=%s" % (movieid, language)

    check_go_premium = "Go Premium"
    check_sorry_message = "SERVERS ARE ALMOST AT CAPACITY"

    headers = {
        "Origin": BASE_URL,
        "Referer": refererurl,
        "User-Agent": USER_AGENT,
    }

    check_premium = s.get(
        BASE_URL + video_url,
        headers=headers,
        cookies=s.cookies,
        allow_redirects=False,
        timeout=REQUEST_TIMEOUT,
    )
    if check_premium.status_code in [301, 302, 307, 308]:
        location = check_premium.headers.get("location", "")
        add_log("check_premium: " + str(check_premium.status_code), "debug")
        add_log("redirect_location: " + location, "debug")
        if "/login/" in location:
            if allow_auth_retry:
                return "auth_required"
            xbmcgui.Dialog().ok(
                "Login Required",
                "Please check your Premium Membership login details in Addon Settings.",
            )
            return False
        if "/premium" in location:
            parsed_loc = urllib.parse.urlparse(location)
            if parsed_loc.path:
                video_url = parsed_loc.path
                if parsed_loc.query:
                    video_url += "?" + parsed_loc.query
            else:
                video_url = "/premium" + video_url

    if hdtype == "uhd" and "uhd=" not in video_url:
        separator = "&" if "?" in video_url else "?"
        video_url = video_url + separator + "uhd=true"

    add_log("get_video: " + str(video_url))

    html1 = s.get(
        BASE_URL + video_url,
        headers=headers,
        cookies=s.cookies,
        timeout=REQUEST_TIMEOUT,
    ).text

    if re.search(check_go_premium, html1):
        if allow_auth_retry:
            return "auth_required"
        add_log("go_premium: " + check_go_premium, "error")
        xbmcgui.Dialog().ok(
            "UltraHD Error - Premium Required",
            "Please add Premium Membership Login details in Addon Settings.",
        )
        return False

    ejp = ""
    if re.search(check_sorry_message, html1):
        add_log("sorry: " + check_sorry_message, "error")
        if defaultejp == "default":
            add_log("no old_ejp", "error")
            retry = xbmcgui.Dialog().yesno(
                "Server Error",
                "Einthusan servers are busy. Please try later or upgrade to Premium account.",
                yeslabel="Retry",
                nolabel="Close",
                autoclose=5000,
            )
            if retry and allow_capacity_retry:
                return get_video(
                    s,
                    language,
                    movieid,
                    hdtype,
                    refererurl,
                    defaultejp=defaultejp,
                    allow_auth_retry=allow_auth_retry,
                    allow_capacity_retry=False,
                )
            return False
        else:
            add_log("use old_ejp")
            ejp = defaultejp
    else:
        ejp_matches = re.findall(r"""data-ejpingables=["'](.*?)["']""", html1)
        ejp = ejp_matches[0] if ejp_matches else ""
        if ejp == "":
            add_log("no new_ejp", "error")
            xbmcgui.Dialog().yesno(
                "Loading Failed",
                "Please try after some time",
                yeslabel="OK",
                nolabel="Close",
                autoclose=5000,
            )
            return False
        else:
            add_log("found new_ejp")
            ADDON.setSetting("retry_key", ejp)

    add_log("using_ejp: " + ejp, "debug")
    jdata = json.dumps({"EJOutcomes": ejp, "NativeHLS": False})
    csrf1 = extract_pageid(html1)
    if not csrf1:
        add_log("missing data-pageid on watch page", "error")
        xbmcgui.Dialog().ok(
            "Playback Error",
            "Could not extract session token from video page.",
        )
        return False
    add_log("csrf1: " + csrf1, "debug")

    postdata = {
        "xEvent": "UIVideoPlayer.PingOutcome",
        "xJson": jdata,
        "arcVersion": "3",
        "appVersion": "59",
        "gorilla.csrf.Token": csrf1,
    }

    response = s.post(
        BASE_URL + "/ajax" + video_url,
        headers=headers,
        data=postdata,
        cookies=s.cookies,
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()

    try:
        ejl = json.loads(response.text)["Data"]["EJLinks"]
        decoded = decodeEInth(ejl)
        if not decoded:
            raise ValueError("EJLinks payload too short")
        url1 = json.loads(base64.b64decode(decoded).decode("utf-8"))["HLSLink"]
    except (ValueError, KeyError, TypeError) as exc:
        add_log("failed to parse HLS link: " + str(exc), "error")
        xbmcgui.Dialog().ok(
            "Playback Error",
            "Could not resolve stream URL from server response.",
        )
        return False

    add_log("url1: " + url1, "debug")

    stream_headers = urllib.parse.urlencode(
        {
            "Origin": BASE_URL,
            "Referer": BASE_URL + video_url,
            "User-Agent": USER_AGENT,
        },
        quote_via=urllib.parse.quote,
    )
    add_log("stream_headers: " + stream_headers, "debug")

    listitem = xbmcgui.ListItem(name)
    thumbnailImage = xbmc.getInfoImage("ListItem.Thumb")
    listitem.setArt({"icon": "DefaultVideo.png", "thumb": thumbnailImage})
    listitem.setProperty("IsPlayable", "true")
    listitem.setMimeType("application/vnd.apple.mpegurl")
    listitem.setContentLookup(False)

    if xbmc.getCondVisibility("System.HasAddon(inputstream.adaptive)"):
        add_log("using inputstream.adaptive", "debug")
        listitem.setPath(url1)
        listitem.setProperty("inputstream", "inputstream.adaptive")
        listitem.setProperty("inputstream.adaptive.manifest_headers", stream_headers)
        listitem.setProperty("inputstream.adaptive.stream_headers", stream_headers)
    else:
        url2 = url1 + "|" + stream_headers
        add_log("url2: " + url2, "debug")
        listitem.setPath(url2)

    xbmcplugin.setResolvedUrl(int(sys.argv[1]), True, listitem)
    return True


def get_loggedin_session(s, language, refererurl):
    LOGIN_USERNAME = ADDON.getSetting("login_username")
    LOGIN_PASSWORD = ADDON.getSetting("login_password")
    if not LOGIN_USERNAME or not LOGIN_PASSWORD:
        add_log("login enabled but username/password empty", "error")
        return False

    add_log("get_loggedin_session: " + refererurl)

    headers = {
        "Origin": BASE_URL,
        "Referer": refererurl,
        "User-Agent": USER_AGENT,
    }

    html1 = s.get(
        BASE_URL + "/login/?lang=" + language,
        headers=headers,
        allow_redirects=False,
        timeout=REQUEST_TIMEOUT,
    ).text

    csrf1 = extract_pageid(html1)
    if not csrf1:
        add_log("missing data-pageid on login page", "error")
        return False

    headers["X-Requested-With"] = "XMLHttpRequest"
    headers["Referer"] = BASE_URL + "/login/?lang=" + language

    postdata2 = {
        "xEvent": "Login",
        "xJson": json.dumps(
            {"Email": LOGIN_USERNAME, "Password": LOGIN_PASSWORD}
        ),
        "arcVersion": 3,
        "appVersion": 59,
        "tabID": csrf1 + "48",
        "gorilla.csrf.Token": csrf1,
    }

    login_resp = s.post(
        BASE_URL + "/ajax/login/?lang=" + language,
        headers=headers,
        cookies=s.cookies,
        data=postdata2,
        allow_redirects=False,
        timeout=REQUEST_TIMEOUT,
    )
    if not login_resp.ok:
        add_log("login request failed with status " + str(login_resp.status_code), "error")
        return False

    acc_resp = s.get(
        BASE_URL
        + "/account/?flashmessage=success%3A%3A%3AYou+are+now+logged+in.&lang="
        + language,
        headers=headers,
        cookies=s.cookies,
        timeout=REQUEST_TIMEOUT,
    )
    if "/login/" in acc_resp.url or not s.cookies:
        add_log("login verification failed: redirected to " + acc_resp.url, "error")
        return False

    csrf3 = extract_pageid(acc_resp.text)
    if csrf3:
        postdata4 = {
            "xEvent": "notify",
            "xJson": '{"Alert":"SUCCESS","Heading":"AWESOME!","Line1":"You+are+now+logged+in.","Buttons":[]}',
            "arcVersion": 3,
            "appVersion": 59,
            "tabID": csrf1 + "48",
            "gorilla.csrf.Token": csrf3,
        }

        s.post(
            BASE_URL + "/ajax/account/?lang=" + language,
            headers=headers,
            cookies=s.cookies,
            data=postdata4,
            timeout=REQUEST_TIMEOUT,
        )

    return True


def decodeEInth(lnk):
    t = 10
    if not lnk or len(lnk) <= t + 2:
        return ""
    # var t=10,r=e.slice(0,t)+e.slice(e.length-1)+e.slice(t+2,e.length-1)
    return lnk[0:t] + lnk[-1] + lnk[t + 2 : -1]


if __name__ == "__main__":
    refresh_addon_state()
    params = get_params()
    url = params.get("url", "")
    name = params.get("name", "")
    language = params.get("lang", "")
    try:
        mode = int(params.get("mode", 0))
    except (ValueError, TypeError):
        mode = 0

    function_map = {
        0: select_lang,
        1: select_menu,
        2: select_settings,
        3: browse_home,
        4: menu_alpha,
        5: menu_years,
        6: submenu_decade,
        7: submenu_years,
        8: menu_rating,
        9: menu_search,
        10: play_video,
        11: browse_results,
        12: lambda n, u, l, m: show_languages(),
        13: save_current_view,
    }

    handler = function_map.get(mode, select_lang)
    handler(name, url, language, mode)
