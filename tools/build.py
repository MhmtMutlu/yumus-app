#!/usr/bin/env python3
"""Builds the static site from src/ into the repository root, then checks every page.

Pages are plain HTML templates with {{placeholders}}. Site-wide settings and the page groups live in
src/site.json; each language has src/i18n/<lang>.json (interface strings, page addresses and titles, video
texts). A "group" is one page in several languages (home, guide, types, videos, press, support, privacy, one per
video): hreflang, the language menu and the JSON-LD come from the group.

Usage (from anywhere, standard library only):
    python3 -I tools/build.py          # write the pages, sitemap, robots, llms.txt and the IndexNow key
    python3 -I tools/build.py --check  # exit 1 if a generated file is out of date or a check fails
    python3 -I tools/build.py --lint de  # check one language in memory (tr and en are built too), write nothing
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import posixpath
import re
import struct
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
PLACEHOLDER = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")
MAX_PASSES = 4  # values may contain placeholders (e.g. a title that names the app)
MAX_DESCRIPTION = 160
MAX_TITLE = 70
VIDEO_DIR = "assets/video"
TAG = re.compile(r"<[^>]+>")


# ---------- Loading ----------

def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def load_site(only: str | None = None) -> dict:
    site = load_json(SRC / "site.json")
    if only:
        site["languages"] = [lang for lang in site["languages"] if lang["code"] in ("tr", "en", only)]
    missing = [lang["code"] for lang in site["languages"] if not (SRC / "i18n" / f"{lang['code']}.json").exists()]
    if missing:
        print(f"note: no src/i18n file for {', '.join(missing)}; those languages are left out", file=sys.stderr)
    site["languages"] = [lang for lang in site["languages"] if lang["code"] not in missing]
    site["i18n"] = {lang["code"]: load_json(SRC / "i18n" / f"{lang['code']}.json") for lang in site["languages"]}
    return site


# ---------- Paths ----------

def page_dir(out: str) -> str:
    """Directory part of an output path, '' for the root."""
    return posixpath.dirname(out)


def rel_link(from_out: str, to_out: str) -> str:
    """Relative URL from one generated page to another page's directory (or file)."""
    target_dir = page_dir(to_out)
    rel = posixpath.relpath(target_dir or ".", page_dir(from_out) or ".")
    if posixpath.basename(to_out) != "index.html":
        rel = posixpath.join(rel, posixpath.basename(to_out))
        return rel if rel.startswith(".") else "./" + rel
    return "./" if rel == "." else rel + "/"


def root_prefix(out: str) -> str:
    depth = len([part for part in page_dir(out).split("/") if part])
    return "./" if depth == 0 else "../" * depth


def public_path(out: str) -> str:
    return "" if out == "index.html" else out.removesuffix("index.html")


def asset_version(relative: str) -> str:
    """Short content hash, appended as ?v= so browsers refetch a changed file."""
    return hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()[:10]


def plain(text: str) -> str:
    """Visible text of an HTML fragment, whitespace collapsed (for JSON-LD and checks)."""
    return re.sub(r"\s+", " ", html.unescape(TAG.sub(" ", text))).strip()


# ---------- Templates ----------

def render(template: str, values: dict, source: str) -> str:
    text = template
    for _ in range(MAX_PASSES):
        missing = sorted({key for key in PLACEHOLDER.findall(text) if key not in values})
        if missing:
            raise SystemExit(f"{source}: unknown placeholder(s): {', '.join(missing)}")
        new_text = PLACEHOLDER.sub(lambda match: str(values[match.group(1)]), text)
        if new_text == text:
            return text
        text = new_text
    if PLACEHOLDER.search(text):
        raise SystemExit(f"{source}: placeholders nest too deeply")
    return text


# ---------- Videos ----------

def mp4_duration(path: Path) -> float:
    """Duration in seconds from the movie header (mvhd) of an MP4 file."""
    data = path.read_bytes()

    def boxes(start: int, end: int):
        while start + 8 <= end:
            size, kind = struct.unpack(">I4s", data[start:start + 8])
            header = 8
            if size == 1:
                size = struct.unpack(">Q", data[start + 8:start + 16])[0]
                header = 16
            if size < header:
                return
            yield kind, start + header, start + size
            start += size

    for kind, body, end in boxes(0, len(data)):
        if kind != b"moov":
            continue
        for inner, ibody, _ in boxes(body, end):
            if inner == b"mvhd":
                if data[ibody] == 1:
                    timescale, duration = struct.unpack(">IQ", data[ibody + 20:ibody + 32])
                else:
                    timescale, duration = struct.unpack(">II", data[ibody + 12:ibody + 20])
                return duration / timescale
    raise SystemExit(f"{path}: no movie header")


def iso_duration(seconds: float) -> str:
    return f"PT{int(round(seconds))}S"


def clock(seconds: float) -> str:
    whole = int(round(seconds))
    return f"{whole // 60}:{whole % 60:02d}"


# ---------- Page list ----------

def build_pages(site: dict) -> list[dict]:
    pages: list[dict] = []
    for group in site["groups"]:
        for lang in site["languages"]:
            code = lang["code"]
            entry = site["i18n"][code]["pages"].get(group["id"])
            if not entry:
                continue
            pages.append({
                "id": f"{code}-{group['id']}",
                "group": group["id"],
                "lang": code,
                "kind": group["kind"],
                "layout": group.get("layout", "layout.html"),
                "src": entry.get("src", group.get("src", "").replace("{lang}", code)),
                "out": entry["out"],
                "title": entry["title"],
                "description": entry["description"],
                "body_class": group.get("body_class", "page-doc"),
                "parent": group.get("parent"),
                "sitemap": group.get("sitemap", True),
                "robots": group.get("robots", "index, follow"),
                "updated": entry.get("updated", group.get("updated", site["shared"]["updated_iso"])),
            })
    for video in site["videos"]:
        for lang in site["languages"]:
            code = lang["code"]
            text = site["i18n"][code].get("videos", {}).get(video["id"])
            hub = site["i18n"][code]["pages"].get("videos")
            if not text or not hub:
                continue
            pages.append({
                "id": f"{code}-video-{video['id']}",
                "group": f"video-{video['id']}",
                "lang": code,
                "kind": "video",
                "layout": "layout.html",
                "src": "pages/video.html",
                "out": f"{page_dir(hub['out'])}/{text['slug']}/index.html",
                "title": text["page_title"],
                "description": text["description"],
                "body_class": "page-doc page-video",
                "parent": "videos",
                "sitemap": True,
                "robots": "index, follow",
                "updated": video["upload"],
                "video": video,
                "video_text": text,
            })
    outs = [page["out"] for page in pages]
    duplicates = {out for out in outs if outs.count(out) > 1}
    if duplicates:
        raise SystemExit(f"two pages write the same file: {', '.join(sorted(duplicates))}")
    return pages


# ---------- Page values ----------

def lang_info(site: dict, code: str) -> dict:
    return next(lang for lang in site["languages"] if lang["code"] == code)


def find(pages_by_group: dict, group: str, lang: str, fallback: str | None = None) -> dict | None:
    pages = pages_by_group.get(group, {})
    return pages.get(lang) or (pages.get(fallback) if fallback else None)


def hreflang_links(site: dict, page: dict, pages_by_group: dict) -> str:
    group = pages_by_group[page["group"]]
    if len(group) < 2:
        return ""
    lines = [f'<link rel="alternate" hreflang="{code}" href="{site["base_url"]}{public_path(other["out"])}">'
             for code, other in group.items()]
    default = group.get(site["x_default"]) or group.get("en") or next(iter(group.values()))
    lines.append(f'<link rel="alternate" hreflang="x-default" href="{site["base_url"]}{public_path(default["out"])}">')
    return "\n".join(lines)


def lang_menu(site: dict, page: dict, pages_by_group: dict) -> str:
    items = []
    for lang in site["languages"]:
        code = lang["code"]
        target = find(pages_by_group, page["group"], code) or pages_by_group["home"][code]
        current = ' aria-current="true"' if code == page["lang"] else ""
        items.append(f'<li><a href="{rel_link(page["out"], target["out"])}" hreflang="{code}" lang="{code}"{current}>'
                     f'{lang["name"]}</a></li>')
    return "\n".join(items)


def crumb_trail(site: dict, page: dict, pages_by_group: dict) -> list[tuple[str, dict]]:
    """(visible name, page) from the home page to this page."""
    strings = site["i18n"][page["lang"]]["strings"]
    trail = []
    current: dict | None = page
    while current:
        if current["group"] == "home":
            trail.append((strings["crumb_home"], current))
            break
        name = current["video_text"]["title"] if current["kind"] == "video" else \
            site["i18n"][page["lang"]]["pages"][current["group"]]["crumb"]
        trail.append((name, current))
        current = find(pages_by_group, current.get("parent") or "home", page["lang"])
    return list(reversed(trail))


def crumbs_html(site: dict, page: dict, trail: list) -> str:
    if page["group"] == "home" or page["kind"] == "notfound":
        return ""
    strings = site["i18n"][page["lang"]]["strings"]
    items = []
    for index, (name, target) in enumerate(trail):
        if index == len(trail) - 1:
            items.append(f'<li aria-current="page">{name}</li>')
        else:
            items.append(f'<li><a href="{rel_link(page["out"], target["out"])}">{name}</a></li>')
    return (f'<nav class="crumbs wrap" aria-label="{strings["crumbs_label"]}"><ol>'
            + "".join(items) + "</ol></nav>")


def video_values(page: dict) -> dict:
    video, text = page["video"], page["video_text"]
    file = ROOT / VIDEO_DIR / f"{video['id']}.mp4"
    poster = ROOT / VIDEO_DIR / f"{video['id']}.jpg"
    if not file.exists() or not poster.exists():
        raise SystemExit(f"{video['id']}: run tools/web-videos.swift first ({file.name}, {poster.name})")
    seconds = mp4_duration(file)
    root = root_prefix(page["out"])
    return {
        "video_title": text["title"],
        "video_lead": text["lead"],
        "video_body": text["body"],
        "video_src": f"{root}{VIDEO_DIR}/{video['id']}.mp4",
        "video_poster": f"{root}{VIDEO_DIR}/{video['id']}.webp",
        "video_size": video["size"],
        "video_seconds": clock(seconds),
        "video_iso": iso_duration(seconds),
    }


def video_cards(site: dict, page: dict, pages_by_group: dict) -> str:
    strings = site["i18n"][page["lang"]]["strings"]
    cards = []
    for video in site["videos"]:
        target = find(pages_by_group, f"video-{video['id']}", page["lang"])
        if not target:
            continue
        text = target["video_text"]
        seconds = mp4_duration(ROOT / VIDEO_DIR / f"{video['id']}.mp4")
        cards.append(
            '<li class="video-card">'
            f'<a class="video-card__link" href="{rel_link(page["out"], target["out"])}">'
            f'<span class="video-card__media"><img src="{root_prefix(page["out"])}{VIDEO_DIR}/{video["id"]}.webp" '
            f'width="{video["size"]}" height="{video["size"]}" alt="" loading="lazy" decoding="async">'
            f'<span class="video-card__time">{clock(seconds)}</span></span>'
            f'<span class="video-card__title">{text["title"]}</span></a>'
            f'<p class="video-card__text">{text["card"]}</p>'
            '</li>')
    return f'<ul class="video-grid" aria-label="{strings["videos_list_label"]}">' + "".join(cards) + "</ul>"


def page_values(site: dict, page: dict, pages_by_group: dict) -> dict:
    lang = page["lang"]
    out = page["out"]
    strings = site["i18n"][lang]["strings"]
    info = lang_info(site, lang)
    values: dict = {}
    values.update(site["shared"])
    values.update(strings)
    is_video = page["kind"] == "video"
    og_image = f"{VIDEO_DIR}/{page['video']['id']}.jpg" if is_video else strings["og_image"]
    og_size = (page["video"]["size"], page["video"]["size"]) if is_video else (1200, 630)
    values.update({
        "lang": lang,
        "root": root_prefix(out),
        "title": page["title"],
        "description": page["description"],
        "body_class": page["body_class"],
        "canonical": site["base_url"] + public_path(out),
        "og_image_url": site["base_url"] + og_image,
        "og_image_type": "image/jpeg" if og_image.endswith(".jpg") else "image/png",
        "og_image_width": og_size[0],
        "og_image_height": og_size[1],
        "og_image_alt": plain(page["video_text"]["title"]) if is_video else strings["og_image_alt"],
        "og_type": "video.other" if is_video else "website",
        "og_locale": info["og_locale"],
        "base_path": site["base_path"],
        "css_version": asset_version("assets/css/site.css"),
        "js_version": asset_version("assets/js/slime.js"),
        "robots": page["robots"],
        "hreflang": hreflang_links(site, page, pages_by_group),
        "lang_menu": lang_menu(site, page, pages_by_group),
        "lang_short": info["short"],
    })
    for group in site["nav_groups"]:
        target = find(pages_by_group, group, lang, fallback="en")
        values[f"link_{group}"] = rel_link(out, target["out"]) if target else ""
    values["cta_block"] = (SRC / "partials" / "cta.html").read_text(encoding="utf-8").strip()
    if is_video:
        values.update(video_values(page))
    if page["kind"] in ("videos", "home"):
        values["video_cards"] = video_cards(site, page, pages_by_group)
    return values


# ---------- JSON-LD ----------

def json_ld(site: dict, page: dict, pages_by_group: dict, trail: list, body: str, values: dict) -> str:
    if page["kind"] == "notfound":
        return ""
    base = site["base_url"]
    shared = site["shared"]
    lang = page["lang"]
    strings = site["i18n"][lang]["strings"]
    url = base + public_path(page["out"])
    org = {"@type": "Organization", "@id": f"{base}#org", "name": shared["company"], "url": shared["company_url"],
           "email": shared["email"]}
    website = {"@type": "WebSite", "@id": f"{base}#website", "url": base, "name": strings["app"],
               "inLanguage": [item["code"] for item in site["languages"]], "publisher": {"@id": f"{base}#org"}}
    breadcrumb = {"@type": "BreadcrumbList", "@id": f"{url}#breadcrumb", "itemListElement": [
        {"@type": "ListItem", "position": index + 1, "name": plain(name),
         "item": base + public_path(target["out"])} for index, (name, target) in enumerate(trail)]}
    webpage_type = {"home": "WebPage", "article": "WebPage", "videos": "CollectionPage", "about": "AboutPage",
                    "faq": "FAQPage", "legal": "WebPage", "video": "WebPage"}[page["kind"]]
    webpage = {"@type": webpage_type, "@id": f"{url}#webpage", "url": url, "name": page["title"],
               "description": page["description"], "inLanguage": lang, "isPartOf": {"@id": f"{base}#website"},
               "breadcrumb": {"@id": f"{url}#breadcrumb"}, "dateModified": page["updated"],
               "about": {"@id": f"{base}#app"}}
    graph = [org, website, webpage, breadcrumb]
    home = pages_by_group["home"][lang]
    if page["kind"] in ("home", "about"):
        facts = site["facts"]
        graph.append({
            "@type": "MobileApplication", "@id": f"{base}#app", "name": strings["app"],
            "alternateName": plain(strings["store_name"]), "url": base + public_path(home["out"]),
            "description": plain(strings["app_summary"]), "operatingSystem": facts["operating_system"],
            "applicationCategory": "GameApplication", "applicationSubCategory": "Family",
            "softwareVersion": facts["version"], "inLanguage": facts["app_languages"],
            "isAccessibleForFree": True,
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": strings["currency"]},
            "installUrl": shared["store_url"], "image": base + "assets/img/app-icon.webp",
            "screenshot": [base + shot for shot in facts["screenshots"]],
            "publisher": {"@id": f"{base}#org"}, "author": {"@id": f"{base}#org"},
        })
    if page["kind"] == "article":
        headline = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.S)
        graph.append({
            "@type": "Article", "@id": f"{url}#article",
            "headline": plain(headline.group(1)) if headline else page["title"],
            "description": page["description"], "inLanguage": lang, "mainEntityOfPage": {"@id": f"{url}#webpage"},
            "datePublished": shared["published_iso"], "dateModified": page["updated"],
            "author": {"@id": f"{base}#org"}, "publisher": {"@id": f"{base}#org"},
            "image": base + strings["og_image"], "about": {"@id": f"{base}#app"},
        })
    if page["kind"] == "faq":
        questions = re.findall(r"<summary>(.*?)</summary>\s*<div class=\"faq__answer\">(.*?)</div>", body, re.S)
        webpage["mainEntity"] = [{"@type": "Question", "name": plain(question),
                                  "acceptedAnswer": {"@type": "Answer", "text": plain(answer)}}
                                 for question, answer in questions]
    if page["kind"] == "videos":
        items = []
        for video in site["videos"]:
            target = find(pages_by_group, f"video-{video['id']}", lang)
            if target:
                items.append({"@type": "ListItem", "position": len(items) + 1,
                              "url": base + public_path(target["out"]), "name": plain(target["video_text"]["title"])})
        webpage["mainEntity"] = {"@type": "ItemList", "itemListElement": items}
    if page["kind"] == "video":
        video = page["video"]
        graph.append({
            "@type": "VideoObject", "@id": f"{url}#video", "name": plain(page["video_text"]["title"]),
            "description": plain(page["video_text"]["description"]),
            "thumbnailUrl": [f"{base}{VIDEO_DIR}/{video['id']}.jpg"],
            "uploadDate": video["upload_datetime"], "duration": values["video_iso"],
            "contentUrl": f"{base}{VIDEO_DIR}/{video['id']}.mp4", "width": video["size"], "height": video["size"],
            "inLanguage": lang, "isFamilyFriendly": True,
            "publisher": {"@id": f"{base}#org"}, "creator": {"@id": f"{base}#org"},
            "about": {"@id": f"{base}#app"},
        })
        webpage["mainEntity"] = {"@id": f"{url}#video"}
        webpage["primaryImageOfPage"] = f"{base}{VIDEO_DIR}/{video['id']}.jpg"
    data = {"@context": "https://schema.org", "@graph": graph}
    text = json.dumps(data, ensure_ascii=False, indent=1)
    return '<script type="application/ld+json">\n' + text.replace("</", "<\\/") + "\n</script>"


# ---------- Checks ----------

class PageScan(HTMLParser):
    """Collects what the checks need from one generated page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.h1 = 0
        self.links: list[str] = []
        self.sources: list[str] = []
        self.ids: set[str] = set()
        self.images_missing: list[str] = []
        self.ld: list[str] = []
        self.title = ""
        self.description = ""
        self.text: list[str] = []
        self._in_ld = False
        self._in_title = False
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if "id" in attr:
            self.ids.add(attr["id"])
        if tag == "h1":
            self.h1 += 1
        if tag == "a" and "href" in attr:
            self.links.append(attr["href"])
        if tag in ("img", "source", "video", "script") and attr.get("src"):
            self.sources.append(attr["src"])
        if tag == "video" and attr.get("poster"):
            self.sources.append(attr["poster"])
        if tag == "link" and attr.get("rel") in ("stylesheet", "icon", "apple-touch-icon", "preload"):
            self.sources.append(attr["href"])
        if tag == "img" and ("alt" not in attr or "width" not in attr or "height" not in attr):
            self.images_missing.append(attr.get("src", "?"))
        if tag == "script" and attr.get("type") == "application/ld+json":
            self._in_ld = True
        if tag == "title":
            self._in_title = True
        if tag == "meta" and attr.get("name") == "description":
            self.description = attr.get("content", "")
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_ld = False
        if tag == "title":
            self._in_title = False
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)

    def handle_data(self, data):
        if self._in_ld:
            self.ld.append(data)
        elif self._in_title:
            self.title += data
        elif not self._skip:
            self.text.append(data)


def resolve(out: str, href: str) -> str | None:
    """Repository path a relative link points to, or None for external links."""
    if re.match(r"^[a-z]+:", href) or href.startswith("//"):
        return None
    path = href.split("#", 1)[0].split("?", 1)[0]
    if not path:
        return out
    joined = posixpath.normpath(posixpath.join(page_dir(out) or ".", path))
    if path.endswith("/") or joined == ".":
        joined = posixpath.join("" if joined == "." else joined, "index.html")
    return joined


def check(site: dict, pages: list[dict], written: dict[str, str]) -> list[str]:
    problems: list[str] = []
    banned = site["banned"]
    scans: dict[str, PageScan] = {}
    for out, text in written.items():
        scans[out] = PageScan()
        scans[out].feed(text)
    for page in pages:
        out = page["out"]
        scan = scans[out]
        if page["kind"] != "notfound" and scan.h1 != 1:
            problems.append(f"{out}: {scan.h1} <h1> elements (want 1)")
        if len(page["description"]) > MAX_DESCRIPTION:
            problems.append(f"{out}: description is {len(page['description'])} characters (max {MAX_DESCRIPTION})")
        title = html.unescape(scan.title)
        if len(title) > MAX_TITLE:
            problems.append(f"{out}: title is {len(title)} characters (max {MAX_TITLE})")
        for src in scan.images_missing:
            problems.append(f"{out}: <img {src}> needs alt, width and height")
        if page["kind"] == "notfound":
            continue  # its links resolve against <base href>, not the file's own folder
        for href in scan.links + scan.sources:
            target = resolve(out, href)
            if target is None:
                continue
            if target not in written and not (ROOT / target).exists():
                problems.append(f"{out}: broken link {href}")
                continue
            anchor = href.split("#", 1)[1] if "#" in href else ""
            if anchor and target in scans and anchor not in scans[target].ids:
                problems.append(f"{out}: missing anchor {href}")
        for block in scan.ld:
            try:
                data = json.loads(block)
            except json.JSONDecodeError as error:
                problems.append(f"{out}: JSON-LD does not parse ({error})")
                continue
            for node in data.get("@graph", []):
                if node.get("@id", "").endswith("#webpage"):
                    if node.get("name") != title:
                        problems.append(f"{out}: JSON-LD page name differs from <title>")
                    if node.get("description") != html.unescape(scan.description):
                        problems.append(f"{out}: JSON-LD description differs from the meta description")
        if page["kind"] == "legal":
            continue
        visible = " ".join([title, html.unescape(scan.description), " ".join(scan.text)])
        for pattern in banned["all"] + banned.get(page["lang"], []):
            if re.search(pattern, visible, re.I):
                problems.append(f"{out}: banned wording /{pattern}/")
    return problems


# ---------- Other files ----------

def llms_txt(site: dict, pages: list[dict]) -> str:
    template = (SRC / "llms.txt").read_text(encoding="utf-8")
    sections = []
    for lang in site["languages"]:
        lines = [f"- [{plain(page['title'])}]({site['base_url']}{public_path(page['out'])})"
                 for page in pages if page["lang"] == lang["code"] and page["sitemap"]]
        sections.append(f"### {lang['name']}\n" + "\n".join(lines))
    values = dict(site["shared"])
    values["pages"] = "\n\n".join(sections)
    values["base_url"] = site["base_url"]
    return render(template, values, "llms.txt")


def build(check_only: bool, lint: str | None = None) -> int:
    """Writes (or with check_only compares) every generated file; lint builds tr, en and one language in
    memory, runs the checks for that language and writes nothing (safe while others edit other languages)."""
    site = load_site(lint)
    pages = build_pages(site)
    tr = site["i18n"]["tr"]["strings"]
    pages.append({
        "id": "not-found", "group": "not-found", "lang": "tr", "kind": "notfound", "layout": "layout-404.html",
        "src": "pages/404.html", "out": "404.html", "title": tr["not_found_title"],
        "description": tr["not_found_description"], "body_class": "page-doc", "parent": None, "sitemap": False,
        "robots": "noindex", "updated": site["shared"]["updated_iso"],
    })
    pages_by_group: dict[str, dict[str, dict]] = {}
    for page in pages:
        pages_by_group.setdefault(page["group"], {})[page["lang"]] = page

    written: dict[str, str] = {}
    for page in pages:
        values = page_values(site, page, pages_by_group)
        trail = crumb_trail(site, page, pages_by_group) if page["kind"] != "notfound" else []
        values["crumbs"] = crumbs_html(site, page, trail)
        content = (SRC / page["src"]).read_text(encoding="utf-8")
        body = render(content, values, page["src"]).strip()
        values["content"] = body
        values["json_ld"] = json_ld(site, page, pages_by_group, trail, body, values)
        text = render((SRC / page["layout"]).read_text(encoding="utf-8"), values, page["layout"])
        written[page["out"]] = "\n".join(line.rstrip() for line in text.splitlines()) + "\n"

    urls = "\n".join(
        f"  <url><loc>{site['base_url']}{public_path(page['out'])}</loc><lastmod>{page['updated']}</lastmod></url>"
        for page in pages if page["sitemap"])
    extra = {
        "sitemap.xml": render((SRC / "sitemap.xml").read_text(encoding="utf-8"), {"urls": urls}, "sitemap.xml"),
        "robots.txt": render((SRC / "robots.txt").read_text(encoding="utf-8"), {"base_url": site["base_url"]},
                             "robots.txt"),
        "llms.txt": llms_txt(site, pages),
        f"{site['indexnow_key']}.txt": site["indexnow_key"] + "\n",
    }

    problems = check(site, pages, written)
    if lint:
        problems = [problem for problem in problems if any(problem.startswith(page["out"] + ":")
                                                           for page in pages if page["lang"] == lint)]
        for problem in problems:
            print("check: " + problem, file=sys.stderr)
        print(f"lint {lint}: {sum(page['lang'] == lint for page in pages)} pages, {len(problems)} problem(s)")
        return 1 if problems else 0
    stale: list[str] = []
    for out, text in list(written.items()) + list(extra.items()):
        target = ROOT / out
        if check_only:
            if not target.exists() or target.read_text(encoding="utf-8") != text:
                stale.append(out)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    if not check_only:
        print(f"wrote {len(written)} pages, sitemap.xml, robots.txt, llms.txt, IndexNow key")
    for problem in problems:
        print("check: " + problem, file=sys.stderr)
    if stale:
        print("out of date, run python3 -I tools/build.py: " + ", ".join(stale), file=sys.stderr)
    return 1 if problems or stale else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="only verify the generated files")
    parser.add_argument("--lint", metavar="LANG", help="build tr, en and LANG in memory, check LANG, write nothing")
    args = parser.parse_args()
    return build(args.check, args.lint)


if __name__ == "__main__":
    sys.exit(main())
