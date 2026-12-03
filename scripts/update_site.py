"""Daily refresh: latest 4 YouTube shorts and career years in index.html."""
import csv, datetime, html, io, re, sys, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

PAGE = "index.html"
SHORTS_FEED = "https://www.youtube.com/feeds/videos.xml?playlist_id=UUSHiIzZP7Oi8ssuGuV1w3ljrg"
CAREER_BASE_YEAR = 2009  # 2026 -> 17 years; +1 every Jan 1
TENANTS_CSV = ("https://docs.google.com/spreadsheets/d/e/2PACX-1vSFyTDYuYuZGHecuka6T9vzhv8Lw3sRckH8eixsxv1k4JEZ-Lpnh3CH4RH9kz_iv_waeSeKO65QoBo6"
               "/pub?output=csv")
KST = datetime.timezone(datetime.timedelta(hours=9))
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}


def latest_shorts(n=4):
    """Returns (channel name, [(video id, title)]) from the shorts playlist feed."""
    req = urllib.request.Request(SHORTS_FEED, headers={"User-Agent": "Mozilla/5.0"})
    root = ET.fromstring(urllib.request.urlopen(req, timeout=30).read())
    channel = (root.findtext("a:author/a:name", "", NS) or "").strip()
    out = []
    for e in root.findall("a:entry", NS)[:n]:
        vid = e.find("yt:videoId", NS).text
        title = re.sub(r"\s*#\S+", "", e.find("a:title", NS).text).strip().rstrip(".")
        out.append((vid, html.escape(title, quote=True)))
    if len(out) < n:
        raise ValueError(f"feed returned {len(out)} shorts")
    return channel, out


def fetch_tenants():
    """Masked public rows: 그룹, 대표, 나이, 형태, 업태, 종목, 입주연월, 상품. One entry per tenant."""
    raw = urllib.request.urlopen(TENANTS_CSV, timeout=30).read().decode("utf-8")
    rows = list(csv.DictReader(io.StringIO(raw)))
    if not rows or any("#REF!" in (r.get("그룹") or "") for r in rows):
        raise ValueError("public tenant sheet not readable")
    seen, out = set(), []
    for r in rows:
        g = r.get("그룹", "").strip()
        if not g or g in seen:
            continue
        seen.add(g)
        a = r.get("나이", "").strip()
        r["나이"] = a if a.isdigit() and int(a) < 100 else ""  # foreign or malformed ID numbers
        out.append(r)
    return out


def fetch_metrics():
    """Aggregate numbers from the 지표/값 columns of the same public sheet (no personal data)."""
    raw = urllib.request.urlopen(TENANTS_CSV, timeout=30).read().decode("utf-8")
    vals = {r.get("지표", "").strip(): r.get("값", "").strip() for r in csv.DictReader(io.StringIO(raw))}
    out = {}
    for key, name in (("renew", "재계약률(%)"), ("ended", "만료된 계약 수(갱신·상품전환·퇴실)"),
                      ("fixed", "고정석 빈자리"), ("single", "1인실 빈방"), ("double", "2인실 빈방")):
        if vals.get(name, "").isdigit():
            out[key] = int(vals[name])
    return out


def seats_text(m):
    """{'fixed': '4석', 'single': '2실', 'double': '만실'} from the vacancy counts; None if any count is missing."""
    if not all(k in m for k in ("fixed", "single", "double")):
        return None
    unit = {"fixed": "석", "single": "실", "double": "실"}
    return {k: (f"{m[k]}{unit[k]}" if m[k] else "만실") for k in unit}


def label(r):
    for f in (r.get("종목", ""), r.get("업태", "")):
        first = re.split(r"[,/·\n]", f)[0].strip()
        if first:
            return first.replace("중계", "중개")[:20]
    return ""


SITUATIONS = {  # panel id -> test on a tenant row
    "s1": lambda r, ym: "컨설팅" in r["종목"] + r["업태"],
    "s2": lambda r, ym: re.search(r"전자상거래|통신판매|도매|소매|무역|수출|수입", r["종목"] + r["업태"]) is not None,
    "s3": lambda r, ym: r["형태"] == "법인" and r["입주연월"] >= ym,
    "s5": lambda r, ym: "여행" in r["종목"] + r["업태"],
    "s6": lambda r, ym: r["나이"].isdigit() and int(r["나이"]) >= 60,
}


def peer_html(r):
    y, m = r["입주연월"].split("-")
    age = f', {r["나이"]}세' if r["나이"].isdigit() else ""
    kind = {"법인": "법인", "개인": "개인사업자"}.get(r["형태"], r["형태"])
    return (f'\n        <div class="peer"><b>{html.escape(r["대표"])} 대표님{age}</b>'
            f'<span>{html.escape(label(r))} · {html.escape(kind)}</span>'
            f'<span class="since">입주 {y}년 {m}월</span></div>')



def apply_tenants(s, today):
    try:
        ts = fetch_tenants()
    except Exception as e:  # keep the page as is when the sheet is unavailable
        print("tenants skipped:", e)
        return s
    dated = sorted((r for r in ts if re.fullmatch(r"\d{4}-\d{2}", r["입주연월"])
                    and r["대표"].strip()[:1] not in ("", "○") and label(r)), key=lambda r: r["입주연월"])
    two_years_ago = f"{today.year - 2}-{today.month:02d}"
    used = set()  # show each tenant in one panel only; narrow situations pick first
    for sid in ("s5", "s3", "s1", "s2", "s6"):
        test = SITUATIONS[sid]
        pick = [r for r in dated if r["그룹"] not in used and test(r, two_years_ago)][:3]
        used.update(r["그룹"] for r in pick)
        if not pick:
            continue
        block = "".join(peer_html(r) for r in pick)
        s = re.sub(rf'(data-peers="{sid}">.*?<!-- peers:start -->).*?(\s*<!-- peers:end -->)',
                   lambda m: m.group(1) + block + m.group(2), s, count=1, flags=re.S)
    stats = {"total": len(ts), "person": sum(r["형태"] == "개인" for r in ts), "corp": sum(r["형태"] == "법인" for r in ts),
             "longterm": sum(bool(re.fullmatch(r"\d{4}-\d{2}", r["입주연월"])) and r["입주연월"] <= two_years_ago for r in ts)}
    try:
        m = fetch_metrics()
        stats.update({k: m[k] for k in ("renew", "ended") if k in m})
        seats = seats_text(m)
        for k, v in (seats or {}).items():
            s = re.sub(rf'(data-seat="{k}">)[^<]*(<)', rf"\g<1>{v}\2", s)
    except Exception as e:  # keep the current numbers
        print("metrics skipped:", e)
    for k, v in stats.items():
        s = re.sub(rf'(data-stat="{k}">)[\d,]+(<)', rf"\g<1>{v:,}\2", s)
    y = today - datetime.timedelta(days=1)
    s = re.sub(r'(data-stat="date">)[^<]*(<)', rf"\g<1>{y.year}년 {y.month}월 {y.day}일\2", s)
    return s


def main():
    s = open(PAGE, encoding="utf-8").read()
    try:
        channel, shorts = latest_shorts()
        if channel:  # keep the page's channel name in step with YouTube
            s = re.sub(r"<span data-channel>[^<]*</span>",
                       f"<span data-channel>{html.escape(channel)}</span>", s)
        items = "".join(
            f'\n      <li><div class="short"><iframe src="https://www.youtube-nocookie.com/embed/{v}" '
            f'title="쇼츠: {t}" loading="lazy" allow="accelerometer; encrypted-media; picture-in-picture" '
            f'allowfullscreen></iframe></div></li>'
            for v, t in shorts
        )
        s = re.sub(r"(<!-- shorts:start -->).*?(\s*<!-- shorts:end -->)",
                   lambda m: m.group(1) + items + m.group(2), s, count=1, flags=re.S)
    except Exception as e:  # keep the current shorts when the feed is unavailable
        print("shorts skipped:", e)
    today = datetime.datetime.now(KST).date()
    s = apply_tenants(s, today)
    years = today.year - CAREER_BASE_YEAR
    s = re.sub(r"<span data-career>\d+</span>", f"<span data-career>{years}</span>", s)
    s = re.sub(r'(<meta name="description" content=")\d+년 경력', rf"\g<1>{years}년 경력", s, count=1)
    open(PAGE, "w", encoding="utf-8").write(s)


if __name__ == "__main__":
    main()
