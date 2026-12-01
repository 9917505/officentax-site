"""Daily refresh: latest 4 YouTube shorts and career years in index.html."""
import datetime, html, re, sys, urllib.request
import xml.etree.ElementTree as ET

PAGE = "index.html"
SHORTS_FEED = "https://www.youtube.com/feeds/videos.xml?playlist_id=UUSHiIzZP7Oi8ssuGuV1w3ljrg"
CAREER_BASE_YEAR = 2009  # 2026 -> 17 years; +1 every Jan 1
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}


def latest_shorts(n=4):
    req = urllib.request.Request(SHORTS_FEED, headers={"User-Agent": "Mozilla/5.0"})
    root = ET.fromstring(urllib.request.urlopen(req, timeout=30).read())
    out = []
    for e in root.findall("a:entry", NS)[:n]:
        vid = e.find("yt:videoId", NS).text
        title = re.sub(r"\s*#\S+", "", e.find("a:title", NS).text).strip().rstrip(".")
        out.append((vid, html.escape(title, quote=True)))
    if len(out) < n:
        sys.exit(f"feed returned {len(out)} shorts, keeping page as is")
    return out


def main():
    s = open(PAGE, encoding="utf-8").read()
    items = "".join(
        f'\n      <li><div class="short"><iframe src="https://www.youtube-nocookie.com/embed/{v}" '
        f'title="쇼츠: {t}" loading="lazy" allow="accelerometer; encrypted-media; picture-in-picture" '
        f'allowfullscreen></iframe></div><p>{t}</p></li>'
        for v, t in latest_shorts()
    )
    s = re.sub(r"(<!-- shorts:start -->).*?(\s*<!-- shorts:end -->)",
               lambda m: m.group(1) + items + m.group(2), s, count=1, flags=re.S)
    years = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).year - CAREER_BASE_YEAR
    s = re.sub(r"<span data-career>\d+</span>", f"<span data-career>{years}</span>", s)
    s = re.sub(r'(<meta name="description" content=")\d+년 경력', rf"\g<1>{years}년 경력", s, count=1)
    open(PAGE, "w", encoding="utf-8").write(s)


if __name__ == "__main__":
    main()
