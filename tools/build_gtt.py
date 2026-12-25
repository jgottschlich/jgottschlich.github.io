#!/usr/bin/env python3
"""Build the Goju Tech Talk (GTT) section of goju.dev.

    python3 tools/build_gtt.py           build every GTT page
    python3 tools/build_gtt.py --check   only validate the data

Reads
    gtt/data/episodes.json   every long-form upload, newest first (the one file to edit)
    gtt/data/channel.json    description, schedule, platform links, and redirects from old addresses
    gtt/notes/<id>.md        optional deep-dive notes for one episode
    index.html               the site header, footer and base styles are copied from it,
                             so GTT pages always match the rest of the site
Writes
    gtt/index.html, gtt/<year>/index.html, gtt/v/<id>/index.html, gtt/catalog.json,
    404.html, sitemap.xml, robots.txt

Standard library only (Python 3.8 or later). See gtt/README.md.
"""
import datetime as dt
import hashlib
import html
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GTT = ROOT / "gtt"
SITE = "https://goju.dev"
KINDS = {"video": "v", "live": "l", "members": "m"}
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
AP = ["Jan.", "Feb.", "March", "April", "May", "June", "July",
      "Aug.", "Sept.", "Oct.", "Nov.", "Dec."]
SIZES_GRID = "(max-width: 700px) 92vw, 360px"
SIZES_WIDE = "(max-width: 820px) 92vw, 520px"
BATCH = 24


def esc(s):
    return html.escape(str(s), quote=True)


def fail(msg):
    sys.exit("build_gtt: " + msg)


# ---------- data ----------

def load():
    data = json.loads((GTT / "data" / "episodes.json").read_text(encoding="utf-8"))
    channel = json.loads((GTT / "data" / "channel.json").read_text(encoding="utf-8"))
    eps, seen = [], set()
    for n, e in enumerate(data["episodes"]):
        where = "episode %d (%s)" % (n + 1, e.get("id", "?"))
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", e.get("id", "")):
            fail(where + ": id must be the 11-character YouTube video id")
        if e["id"] in seen:
            fail(where + ": duplicate id")
        seen.add(e["id"])
        try:
            day = dt.date.fromisoformat(e["date"])
        except Exception:
            fail(where + ": date must look like 2026-12-04")
        if e.get("kind") not in KINDS:
            fail(where + ": kind must be video, live or members")
        if not isinstance(e.get("secs"), int) or e["secs"] <= 0:
            fail(where + ": secs must be the length in seconds")
        for k in ("title", "summary"):
            if not str(e.get(k, "")).strip():
                fail(where + ": %s is empty" % k)
        chs = e.get("chapters", [])
        last = -1
        for ch in chs:
            if (not isinstance(ch, list) or len(ch) != 2 or not re.fullmatch(r"\d{1,2}(:\d{2}){1,2}", str(ch[0]))
                    or not str(ch[1]).strip()):
                fail(where + ": each chapter must look like [\"12:34\", \"What happens here\"]")
            if not last < to_secs(ch[0]) < e["secs"]:
                fail(where + ": chapter %s must come after the one before it and inside the video" % ch[0])
            last = to_secs(ch[0])
        notes = GTT / "notes" / (e["id"] + ".md")
        eps.append({
            "id": e["id"], "d": e["date"], "day": day, "y": day.year, "m": day.month,
            "s": e["secs"], "k": e["kind"], "title": e["title"], "t": display_title(e),
            "w": e["summary"].strip(), "sd": e.get("thumb") == "sd",
            "ch": e.get("chapters", []), "notes": notes.read_text(encoding="utf-8") if notes.exists() else "",
        })
    for f in sorted((GTT / "notes").glob("*.md")):
        if f.stem not in seen:
            print("build_gtt: warning: notes/%s has no matching episode in episodes.json" % f.name, file=sys.stderr)
    # newest first; ties keep the order of the file
    eps = [x for _, x in sorted(enumerate(eps), key=lambda p: (-p[1]["day"].toordinal(), p[0]))]
    return eps, channel


def display_title(e):
    t = e["title"].strip()
    if e["kind"] == "members":
        t = re.sub(r"^\[\s*(?:M|Members)\s*\]\s*", "", t)
        t = re.sub(r"^\(\s*Members\s*\)\s*", "", t)
    return t


def fmt_date(d):
    y, m, day = (int(x) for x in d.split("-"))
    return "%s %d, %d" % (AP[m - 1], day, y)


def fmt_dur(s):
    h, m, x = s // 3600, s % 3600 // 60, s % 60
    return "%d:%02d:%02d" % (h, m, x) if h else "%d:%02d" % (m, x)


def iso_dur(s):
    h, m, x = s // 3600, s % 3600 // 60, s % 60
    return "PT" + ("%dH" % h if h else "") + ("%dM" % m if m else "") + "%dS" % x


def to_secs(ts):
    p = [int(x) for x in ts.split(":")]
    while len(p) < 3:
        p.insert(0, 0)
    return p[0] * 3600 + p[1] * 60 + p[2]


def thumb(e, size="hq720"):
    b = "https://i.ytimg.com/vi/%s/" % e["id"]
    return b + ("hqdefault.jpg" if e["sd"] or size == "hq" else "hq720.jpg")


def yt(e, t=0):
    return "https://www.youtube.com/watch?v=" + e["id"] + ("&t=%ds" % t if t else "")


def hours(eps):
    return round(sum(e["s"] for e in eps) / 3600)


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


# ---------- shared chrome, copied from index.html ----------

def chrome():
    src = (ROOT / "index.html").read_text(encoding="utf-8")
    head = src.split("</head>")[0]
    root_css = re.search(r"<style>(.*?)</style>", head, re.S).group(1)
    m = re.search(r"<style>([^<]*)</style>\s*<header class=\"top\">(.*?)</header>", src, re.S)
    if not m:
        fail("could not find the site header in index.html")
    header_css, header = m.group(1), '<header class="top">' + m.group(2) + "</header>"
    base_css = re.search(r"<main>\s*<style>([^<]*)</style>", src, re.S).group(1)
    m = re.search(r"<style>([^<]*)</style>\s*<footer class=\"foot\">(.*?)</footer>", src, re.S)
    if not m:
        fail("could not find the site footer in index.html")
    foot_css, footer = m.group(1), '<footer class="foot">' + m.group(2) + "</footer>"
    fonts = "\n".join(re.findall(r"<link rel=\"preconnect\"[^>]*>|<link href=\"https://fonts\.googleapis\.com[^>]*>", head))

    def relink(h):
        h = h.replace('href="#home"', 'href="/"')
        h = re.sub(r'href="#([A-Za-z0-9-]+)"', r'href="/#\1"', h)
        return h

    header = relink(header)
    footer = relink(footer)
    css = "\n".join(x.strip() for x in (root_css, header_css, base_css, foot_css))
    return {"css": css, "fonts": fonts, "header": header, "footer": footer}


def versioned(path):
    return "/" + path.relative_to(ROOT).as_posix() + "?v=" + hashlib.sha1(path.read_bytes()).hexdigest()[:10]


# ---------- small markdown for deep-dive notes ----------

def md_inline(s, members):
    s = esc(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\[([^\]]+)\]\(((?:https?://|/)[^)\s]+)\)",
               lambda m: '<a href="%s"%s>%s</a>' % (m.group(2), "" if m.group(2).startswith("/") else ' target="_blank" rel="noopener"', m.group(1)), s)

    def ts(m):
        t = to_secs(m.group(1))
        if members:
            return '<span class="ts">%s</span>' % m.group(1)
        return '<button class="ts" type="button" data-t="%d">%s</button>' % (t, m.group(1))
    s = re.sub(r"\[(\d{1,2}(?::\d{2}){1,2})\](?!\()", ts, s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])", r"<em>\1</em>", s)
    return s


def md(text, members=False):
    out, para, lst = [], [], None

    def flush():
        nonlocal para, lst
        if para:
            out.append("<p>%s</p>" % md_inline(" ".join(para), members))
            para = []
        if lst:
            tag, items = lst
            out.append("<%s>%s</%s>" % (tag, "".join("<li>%s</li>" % md_inline(i, members) for i in items), tag))
            lst = None

    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if not line.strip():
            flush()
            continue
        h = re.match(r"^(#{1,4})\s+(.*)$", line)
        ul = re.match(r"^\s*[-*]\s+(.*)$", line)
        ol = re.match(r"^\s*\d+[.)]\s+(.*)$", line)
        if h:
            flush()
            level = min(4, len(h.group(1)) + 1)
            out.append("<h%d>%s</h%d>" % (level, md_inline(h.group(2), members), level))
        elif re.match(r"^\s*(-{3,}|\*{3,})\s*$", line):
            flush()
            out.append("<hr>")
        elif line.startswith(">"):
            flush()
            out.append("<blockquote><p>%s</p></blockquote>" % md_inline(line.lstrip("> "), members))
        elif ul or ol:
            if para:
                out.append("<p>%s</p>" % md_inline(" ".join(para), members))
                para = []
            tag = "ul" if ul else "ol"
            if lst and lst[0] != tag:
                flush()
            if not lst:
                lst = (tag, [])
            lst[1].append((ul or ol).group(1))
        else:
            if lst:
                flush()
            para.append(line.strip())
    flush()
    return "\n".join(out)


# ---------- pieces ----------

def badges(e):
    b = []
    if e["k"] == "live":
        b.append(("live", "Live"))
    if e["k"] == "members":
        b.append(("mem", "Members"))
    if e["notes"]:
        b.append(("deep", "Deep dive"))
    return b


def img(e, sizes, lazy=True, cls=""):
    b = "https://i.ytimg.com/vi/%s/" % e["id"]
    if e["sd"]:
        srcset, onerr = "%smqdefault.jpg 320w, %shqdefault.jpg 480w" % (b, b), ""
    else:
        srcset = "%smqdefault.jpg 320w, %shqdefault.jpg 480w, %shq720.jpg 1280w" % (b, b, b)
        onerr = (' onerror="this.onerror=null;this.removeAttribute(\'srcset\');'
                 'this.src=\'%shqdefault.jpg\'"' % b)
    return ('<img%s src="%shqdefault.jpg" srcset="%s" sizes="%s" width="480" height="270" alt="" %s decoding="async"%s>'
            % (' class="%s"' % cls if cls else "", b, srcset, sizes, 'loading="lazy"' if lazy else 'fetchpriority="high"', onerr))


def card(e, lazy=True, wide=False, label=""):
    ks = "".join('<span class="ep-k ep-%s">%s</span>' % b for b in badges(e))
    t = esc(e["t"])
    return ('<article class="ep%s">' % (" ep-wide" if wide else "")
            + '<div class="ep-th">' + img(e, SIZES_WIDE if wide else SIZES_GRID, lazy)
            + '<span class="ep-len">%s</span>' % fmt_dur(e["s"])
            + ('<span class="ep-ks">%s</span>' % ks if ks else "") + "</div>"
            + '<div class="ep-b">' + ('<p class="ep-lbl">%s</p>' % esc(label) if label else "")
            + '<h3 class="ep-t"><a href="/gtt/v/%s/">%s</a></h3>' % (e["id"], t)
            + '<p class="ep-s">%s</p>' % esc(e["w"])
            + '<p class="ep-m"><time datetime="%s">%s</time>' % (e["d"], fmt_date(e["d"]))
            + '<a class="ep-yt" href="%s" target="_blank" rel="noopener" aria-label="Watch on YouTube: %s">YouTube ↗</a></p>'
            % (esc(yt(e)), t)
            + "</div></article>")


def month_heading(y, m, n, year_page):
    hid = "m-%02d" % m if year_page else "m-%d-%02d" % (y, m)
    label = MONTHS[m - 1] if year_page else "%s %d" % (MONTHS[m - 1], y)
    return '<h2 class="mo" id="%s">%s <small>%s</small></h2>' % (hid, label, plural(n, "episode"))


def grid_html(eps, counts, year_page, limit=None):
    out, last = [], None
    for n, e in enumerate(eps[:limit] if limit else eps):
        key = (e["y"], e["m"])
        if key != last:
            out.append(month_heading(e["y"], e["m"], counts[key], year_page))
            last = key
        out.append(card(e, lazy=n >= 3))
    return "\n".join(out)


def month_counts(eps):
    c = {}
    for e in eps:
        c[(e["y"], e["m"])] = c.get((e["y"], e["m"]), 0) + 1
    return c


def platforms(channel):
    return ('<div class="wrap"><nav class="plat" aria-label="Goju Tech Talk elsewhere">'
            + "".join('<a href="%s" target="_blank" rel="noopener"><b>%s</b><span>%s</span></a>'
                      % (esc(p["url"]), esc(p["name"]), esc(p["handle"])) for p in channel["platforms"])
            + "</nav></div>")


SEARCH_ICON = ('<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" '
               'stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/></svg>')


def toolbar(placeholder, extra="", kinds=("video", "live", "members")):
    return ('<div class="gtb" id="tb"><div class="wrap">'
            '<label class="gq">' + SEARCH_ICON
            + '<input type="search" id="q" placeholder="%s" aria-label="%s" autocomplete="off" spellcheck="false"><kbd>/</kbd></label>'
            % (esc(placeholder), esc(placeholder))
            + '<div class="seg" role="group" aria-label="Show"><button type="button" data-k="" aria-pressed="true">All</button>'
            + "".join('<button type="button" data-k="%s" aria-pressed="false">%s</button>' % (k, l)
                      for k, l in (("video", "Videos"), ("live", "Live"), ("members", "Members")) if k in kinds)
            + '</div><button type="button" class="gbtn" id="sort" aria-label="Sort order">Newest first</button>'
            + extra + "</div></div>")


def page(c, *, title, desc, path, body, og_image, jsonld=None, extra_head=""):
    url = SITE + path
    ld = ('<script type="application/ld+json">%s</script>\n' % json.dumps(jsonld, ensure_ascii=False).replace("</", "<\\/")
          if jsonld else "")
    header = c["header"].replace('href="/gtt/"', 'href="/gtt/" aria-current="page"', 1) if path.startswith("/gtt/") else c["header"]
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="{ogtype}">
<meta property="og:site_name" content="Goju Tech Talk · goju.dev">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{og}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" type="image/png" href="/gtt/assets/gtt-icon-64.png">
<link rel="apple-touch-icon" href="/gtt/assets/gtt-touch.png">
{fonts}
<link rel="preconnect" href="https://i.ytimg.com">
<style>
{css}
</style>
<link rel="stylesheet" href="{gttcss}">
{extra}{ld}</head>
<body>
{header}
<main>
{body}
</main>
{footer}
<script src="{gttjs}" defer></script>
</body>
</html>
""".format(title=esc(title), desc=esc(desc), url=esc(url), og=esc(og_image),
           ogtype="video.other" if "/gtt/v/" in path else "website",
           fonts=c["fonts"], css=c["css"], gttcss=c["gttcss"], gttjs=c["gttjs"], extra=extra_head, ld=ld,
           header=header, body=body, footer=c["footer"])


def cfg_script(cfg):
    return '<script type="application/json" id="gtt-cfg">%s</script>' % json.dumps(cfg).replace("</", "<\\/")


# ---------- pages ----------

def main_page(c, eps, channel, years):
    vids = [e for e in eps if e["k"] == "video"]
    lives = [e for e in eps if e["k"] == "live"]
    first = eps[-1]["day"]
    stats = [("%d" % len(eps), "episodes"), ("%d" % len(lives), "live streams"),
             ("%d" % hours(eps), "hours"), ("%s %d" % (AP[first.month - 1], first.year), "first episode")]
    band = ('<section class="gband"><div class="wrap gband-in">'
            '<img class="glogo" src="/gtt/assets/gtt-logo.webp" width="440" height="400" alt="Goju Tech Talk logo" fetchpriority="high">'
            '<div><h1>Goju Tech Talk</h1><p class="glede">%s</p><ul class="gstats">%s</ul></div></div></section>'
            % (esc(channel["description"][0]),
               "".join("<li><b>%s</b>%s</li>" % (esc(a), esc(b)) for a, b in stats)))
    latest = []
    if vids:
        latest.append(card(vids[0], lazy=False, wide=True, label="Latest video"))
    if lives:
        latest.append(card(lives[0], lazy=False, wide=True, label="Latest live stream"))
    about = ('<section class="sec"><div class="wrap cols gabout">'
             '<div><h2>About GTT</h2>%s<p class="gsched"><b>Schedule</b> %s</p>'
             '<p class="gcta"><a class="gbtn gbtn-p" href="%s" target="_blank" rel="noopener">Subscribe on YouTube ↗</a></p></div>'
             '<div><h2>Latest</h2><div class="glatest">%s</div></div></div></section>'
             % ("".join("<p>%s</p>" % esc(p) for p in channel["description"][1:]), esc(channel["schedule"]),
                esc(channel["youtube"]), "".join(latest)))
    tiles = []
    for y in years:
        ys = [e for e in eps if e["y"] == y]
        pics = [e for e in ys if e["k"] != "members"][:4]
        tiles.append('<a class="ytile" href="/gtt/%d/"><span class="ymos">%s</span><span class="ytxt"><b>%d</b>'
                     '<span>%s</span><em>Walk through %d →</em></span></a>'
                     % (y, "".join('<img src="https://i.ytimg.com/vi/%s/mqdefault.jpg" width="320" height="180" alt="" loading="lazy" decoding="async">'
                                   % p["id"] for p in pics), y,
                        " · ".join(x for x in (plural(len(ys), "episode"),
                                               plural(sum(1 for e in ys if e["k"] == "live"), "live stream") if any(e["k"] == "live" for e in ys) else "",
                                               plural(hours(ys), "hour")) if x), y))
    years_sec = ('<section class="sec soft"><div class="wrap"><h2>Browse by year</h2>'
                 '<p class="lede">Every episode from one year on one page, month by month.</p>'
                 '<div class="years">%s</div></div></section>' % "".join(tiles))
    counts = month_counts(eps)
    year_links = "".join('<a href="/gtt/%d/">%d</a>' % (y, y) for y in years)
    grid = ('<section class="sec gall" id="all"><div class="wrap">'
            '<div class="gall-h"><h2>All episodes</h2><p class="gcount" id="count" aria-live="polite">%s</p></div>'
            '<div class="grid" id="grid">%s</div>'
            '<div class="gmore" id="more-wrap"%s><button type="button" class="gbtn" id="more">Load more episodes</button></div>'
            '<noscript><p class="note">Browse every episode by year: %s</p></noscript>'
            '</div></section>'
            % (plural(len(eps), "episode"), grid_html(eps, counts, False, BATCH),
               "" if len(eps) > BATCH else " hidden", year_links))
    tb = toolbar("Search %d episodes" % len(eps),
                 '<nav class="gyrs" aria-label="Years">%s</nav>' % year_links)
    body = (band + platforms(channel) + about + years_sec + tb + grid
            + cfg_script({"mode": "all", "pre": min(BATCH, len(eps)), "total": len(eps), "catalog": c["catalog"]}))
    jsonld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Goju Tech Talk",
              "url": SITE + "/gtt/", "description": channel["meta"],
              "about": {"@type": "Person", "name": "Justin (Goju) Gottschlich", "url": SITE + "/"}}
    return page(c, title="Goju Tech Talk · Justin (Goju) Gottschlich", desc=channel["meta"], path="/gtt/",
                body=body, og_image=SITE + "/gtt/assets/gtt-og.jpg", jsonld=jsonld)


def year_page(c, eps, channel, years, y):
    ys = [e for e in eps if e["y"] == y]
    lives = sum(1 for e in ys if e["k"] == "live")
    months = sorted({e["m"] for e in ys}, reverse=True)
    counts = month_counts(ys)
    nav = "".join('<a href="/gtt/%d/"%s>%d</a>' % (x, ' aria-current="page"' if x == y else "", x) for x in years)
    band = ('<section class="gband gband-sm"><div class="wrap gband-in">'
            '<a class="glogo-a" href="/gtt/" aria-label="Goju Tech Talk home"><img class="glogo" src="/gtt/assets/gtt-logo.webp" width="440" height="400" alt="Goju Tech Talk logo" fetchpriority="high"></a>'
            '<div><p class="geyebrow"><a href="/gtt/">Goju Tech Talk</a> · every episode from</p><h1>%d</h1>'
            '<ul class="gstats">%s</ul>'
            '<nav class="gyrnav" aria-label="Years"><a href="/gtt/">All years</a>%s</nav></div></div></section>'
            % (y, "".join("<li><b>%d</b>%s</li>" % (n, w) for n, w in ((len(ys), "episodes"), (lives, "live streams"),
                                                                      (hours(ys), "hours"), (len(months), "months")) if n), nav))
    chips = '<nav class="months" aria-label="Jump to a month">%s</nav>' % "".join(
        '<button type="button" data-m="%d">%s</button>' % (m, AP[m - 1].rstrip(".")[:3]) for m in months)
    tb = toolbar("Search %d episodes from %d" % (len(ys), y), chips, kinds={e["k"] for e in ys})
    grid = ('<section class="sec gall"><div class="wrap">'
            '<div class="gall-h"><h2 class="sr">Episodes from %d</h2><p class="gcount" id="count" aria-live="polite">%s</p></div>'
            '<div class="grid" id="grid">%s</div>'
            '<div class="gmore" id="more-wrap" hidden><button type="button" class="gbtn" id="more">Load more episodes</button></div>'
            '</div></section>' % (y, plural(len(ys), "episode") + " in %d" % y, grid_html(ys, counts, True)))
    body = band + platforms(channel) + tb + grid + cfg_script(
        {"mode": "year", "year": y, "pre": len(ys), "total": len(ys), "catalog": c["catalog"]})
    desc = "All %d Goju Tech Talk episodes from %d, month by month: %d live streams and %d hours of honest, anti-hype analysis of technology and AI." % (
        len(ys), y, lives, hours(ys))
    return page(c, title="Goju Tech Talk %d · Justin (Goju) Gottschlich" % y, desc=desc, path="/gtt/%d/" % y,
                body=body, og_image=SITE + "/gtt/assets/gtt-og.jpg")


def mini(e):
    return ('<li><a href="/gtt/v/%s/"><img src="https://i.ytimg.com/vi/%s/mqdefault.jpg" width="320" height="180" alt="" loading="lazy" decoding="async">'
            '<span><b>%s</b><span>%s · %s</span></span></a></li>' % (e["id"], e["id"], esc(e["t"]), fmt_date(e["d"]), fmt_dur(e["s"])))


def episode_page(c, eps, i):
    e = eps[i]
    newer = eps[i - 1] if i > 0 else None
    older = eps[i + 1] if i + 1 < len(eps) else None
    members = e["k"] == "members"
    t = esc(e["t"])
    crumbs = ('<nav class="gcrumbs" aria-label="Breadcrumb"><a href="/gtt/%d/">%d</a><span aria-hidden="true">›</span>'
              '<a href="/gtt/%d/#m-%02d">%s</a></nav>' % (e["y"], e["y"], e["y"], e["m"], MONTHS[e["m"] - 1]))
    bar = ('<div class="gbar"><div class="wrap gbar-in">'
           '<a class="gbar-brand" href="/gtt/"><img src="/gtt/assets/gtt-mark.webp" width="36" height="36" alt="">Goju Tech Talk</a>'
           + crumbs +
           '<form class="gbar-q" action="/gtt/" role="search"><label class="gq gq-sm">' + SEARCH_ICON +
           '<input type="search" name="q" placeholder="Search all episodes" aria-label="Search all episodes" autocomplete="off"></label></form>'
           "</div></div>")
    if members:
        player = ('<a class="player mem" href="%s" target="_blank" rel="noopener">%s'
                  '<span class="mem-o"><span class="ep-k ep-mem">Members only</span><b>Join on YouTube to watch ↗</b></span></a>'
                  % (esc(yt(e)), img(e, "(max-width: 980px) 94vw, 760px", lazy=False)))
    else:
        player = ('<div class="player" data-id="%s" data-title="%s"><button type="button" class="play" aria-label="Play: %s">%s'
                  '<span class="play-ic" aria-hidden="true"><svg width="30" height="30" viewBox="0 0 24 24"><path fill="#fff" d="M8 5.5v13l10.5-6.5z"/></svg></span>'
                  "</button></div>" % (e["id"], t, t, img(e, "(max-width: 980px) 94vw, 760px", lazy=False)))
    kb = "".join('<span class="ep-k ep-%s">%s</span>' % b for b in badges(e) if b[0] != "deep")
    meta = ('<p class="epi-m">%s<time datetime="%s">%s</time><span aria-hidden="true">·</span><span>%s</span></p>'
            % (kb, e["d"], fmt_date(e["d"]), fmt_dur(e["s"])))
    acts = ('<div class="epi-act"><a class="gbtn gbtn-p" href="%s" target="_blank" rel="noopener">%s ↗</a>'
            '<button type="button" class="gbtn" id="share" data-url="%s">Share</button></div>'
            % (esc(yt(e)), "Join on YouTube to watch" if members else "Watch on YouTube", esc(SITE + "/gtt/v/%s/" % e["id"])))
    chapters = ""
    if e["ch"]:
        rows = []
        for ts, label in e["ch"]:
            s = to_secs(ts)
            if members:
                rows.append('<li><a href="%s" target="_blank" rel="noopener"><span class="tt">%s</span><span>%s</span></a></li>'
                            % (esc(yt(e, s)), esc(ts), esc(label)))
            else:
                rows.append('<li><button type="button" data-t="%d"><span class="tt">%s</span><span>%s</span></button></li>'
                            % (s, esc(ts), esc(label)))
        chapters = '<section class="chapters"><h2>Chapters</h2><ol class="chap">%s</ol></section>' % "".join(rows)
    deep = ('<section class="deep" id="deep-dive"><h2>Deep dive</h2><div class="md">%s</div></section>' % md(e["notes"], members)
            if e["notes"] else "")

    def step(x, cls, label, key):
        if not x:
            return '<span class="epi-nav-none"></span>'
        return ('<a class="%s" href="/gtt/v/%s/" data-key="%s"><img src="https://i.ytimg.com/vi/%s/mqdefault.jpg" width="320" height="180" alt="" loading="lazy" decoding="async">'
                '<span><span class="dir">%s</span><b>%s</b><span class="when">%s</span></span></a>'
                % (cls, x["id"], key, x["id"], label, esc(x["t"]), fmt_date(x["d"])))
    epnav = ('<nav class="epi-nav" aria-label="Older and newer episodes">%s%s</nav>'
             % (step(older, "older", "← Older", "ArrowLeft"), step(newer, "newer", "Newer →", "ArrowRight")))
    same = [x for x in eps if x["y"] == e["y"] and x["m"] == e["m"] and x["id"] != e["id"]]
    side = ""
    if same:
        side = ('<aside class="epi-side"><h2>More from %s %d</h2><ul class="mini">%s</ul>'
                '<p><a class="more-link" href="/gtt/%d/#m-%02d">All %s from %s →</a></p></aside>'
                % (MONTHS[e["m"] - 1], e["y"], "".join(mini(x) for x in same[:6]), e["y"], e["m"],
                   plural(len(same) + 1, "episode"), MONTHS[e["m"] - 1]))
    body = (bar + '<article class="sec epi"><div class="wrap epi-in"><div class="epi-main">' + player
            + '<h1 class="epi-t">%s</h1>' % t + meta + acts + '<p class="epi-s">%s</p>' % esc(e["w"])
            + chapters + deep + epnav + "</div>" + side + "</div></article>")
    jsonld = {"@context": "https://schema.org", "@type": "VideoObject", "name": e["t"], "description": e["w"],
              "thumbnailUrl": [thumb(e)], "uploadDate": e["d"], "duration": iso_dur(e["s"]),
              "url": SITE + "/gtt/v/%s/" % e["id"], "embedUrl": "https://www.youtube.com/embed/" + e["id"],
              "author": {"@type": "Person", "name": "Justin (Goju) Gottschlich", "url": SITE + "/"},
              "isAccessibleForFree": not members}
    return page(c, title="%s · Goju Tech Talk" % e["t"], desc=e["w"], path="/gtt/v/%s/" % e["id"], body=body,
                og_image=thumb(e), jsonld=jsonld)


NOT_FOUND_JS = """(function () {
  var p = location.pathname, low = p.toLowerCase().replace(/\\/+$/, ""), moved = %s;
  for (var k in moved) if (low === k || low.indexOf(k + "/") === 0) { location.replace(moved[low] || moved[k]); return; }
  if (!/^\\/gtt(\\/|$)/.test(p)) return;
  var band = document.getElementById("nf"), lede = document.getElementById("nf-lede"), nav = document.getElementById("nf-nav");
  var logo = document.createElement("a");
  logo.className = "glogo-a"; logo.href = "/gtt/";
  logo.innerHTML = '<img class="glogo glogo-xs" src="/gtt/assets/gtt-mark.webp" width="192" height="192" alt="Goju Tech Talk">';
  band.insertBefore(logo, band.firstChild); band.classList.remove("gband-solo");
  var m = p.match(/^\\/gtt\\/v\\/([A-Za-z0-9_-]{11})\\/?$/);
  if (m) {
    lede.textContent = "This episode doesn't have a page on this site yet. It may be brand new.";
    var yt = document.createElement("a");
    yt.href = "https://www.youtube.com/watch?v=" + m[1]; yt.rel = "noopener"; yt.textContent = "Watch on YouTube \u2197";
    nav.insertBefore(yt, nav.firstChild);
  } else {
    lede.textContent = "That Goju Tech Talk page isn't here. Every episode is listed on the main GTT page.";
  }
})();"""


def not_found(c, channel):
    moved = {k.lower().rstrip("/"): v for k, v in channel.get("redirects", {}).items()}
    body = ('<section class="gband"><div class="wrap gband-in gband-solo" id="nf">'
            '<div><h1>Page not found</h1><p class="glede" id="nf-lede">That page isn\'t here. It may have moved when the site was rebuilt.</p>'
            '<nav class="gyrnav" id="nf-nav"><a href="/">Home</a><a href="/gtt/">Goju Tech Talk</a><a href="/#papers">Papers</a></nav></div></div></section>'
            '<script>%s</script>' % (NOT_FOUND_JS % json.dumps(moved, sort_keys=True).replace("</", "<\\/")))
    html_out = page(c, title="Page not found · Justin (Goju) Gottschlich", desc="Page not found.", path="/404.html",
                    body=body, og_image=SITE + "/gtt/assets/gtt-og.jpg")
    return html_out.replace('<link rel="canonical" href="https://goju.dev/404.html">\n', '<meta name="robots" content="noindex">\n')


# ---------- write ----------

def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    old = path.read_text(encoding="utf-8") if path.exists() else None
    if old != text:
        path.write_text(text, encoding="utf-8")
        return 1
    return 0


def build():
    eps, channel = load()
    if "--check" in sys.argv:
        print("build_gtt: data OK (%d episodes)" % len(eps))
        return
    years = sorted({e["y"] for e in eps}, reverse=True)
    catalog = [[e["id"], e["d"], e["s"], KINDS[e["k"]], e["t"], e["w"], int(e["sd"]), int(bool(e["notes"]))] for e in eps]
    changed = write(GTT / "catalog.json", json.dumps(catalog, ensure_ascii=False, separators=(",", ":")))
    c = chrome()
    c["gttcss"] = versioned(GTT / "assets" / "gtt.css")
    c["gttjs"] = versioned(GTT / "assets" / "gtt.js")
    c["catalog"] = versioned(GTT / "catalog.json")
    changed += write(GTT / "index.html", main_page(c, eps, channel, years))
    for y in years:
        changed += write(GTT / str(y) / "index.html", year_page(c, eps, channel, years, y))
    for i in range(len(eps)):
        changed += write(GTT / "v" / eps[i]["id"] / "index.html", episode_page(c, eps, i))
    changed += write(ROOT / "404.html", not_found(c, channel))
    # remove pages for episodes or years that are no longer in the data
    ids, ystr = {e["id"] for e in eps}, {str(y) for y in years}
    removed = 0
    for d in (GTT / "v").iterdir():
        if d.is_dir() and d.name not in ids and (d / "index.html").exists():
            shutil.rmtree(d)
            removed += 1
    for d in GTT.iterdir():
        if d.is_dir() and re.fullmatch(r"\d{4}", d.name) and d.name not in ystr:
            shutil.rmtree(d)
            removed += 1
    today = dt.date.today().isoformat()
    urls = [(SITE + "/", today), (SITE + "/gtt/", eps[0]["d"])]
    urls += [(SITE + "/gtt/%d/" % y, next(e["d"] for e in eps if e["y"] == y)) for y in years]
    urls += [(SITE + "/gtt/v/%s/" % e["id"], e["d"]) for e in eps]
    sitemap = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
               + "".join("  <url><loc>%s</loc><lastmod>%s</lastmod></url>\n" % (u, d) for u, d in urls) + "</urlset>\n")
    changed += write(ROOT / "sitemap.xml", sitemap)
    changed += write(ROOT / "robots.txt", "User-agent: *\nAllow: /\nSitemap: %s/sitemap.xml\n" % SITE)
    print("build_gtt: %d episodes, %d years, %d files written, %d stale pages removed"
          % (len(eps), len(years), changed, removed))


if __name__ == "__main__":
    build()
