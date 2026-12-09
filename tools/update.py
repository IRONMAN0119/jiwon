"""정부24 공공서비스(혜택) 정보를 받아 data.json / meta.json 을 다시 만든다.

사용법
  SERVICE_KEY=발급받은키 python3 tools/update.py            # API에서 새로 받기
  python3 tools/update.py --from-dir 내려받은폴더            # 이미 받아 둔 JSON으로 만들기
"""
import collections, datetime, glob, html, importlib.util, json, os, re, sys, time, urllib.parse, urllib.request, zlib

BASE = "https://api.odcloud.kr/api/gov24/v3/"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIFE = ["JA0326","JA0327","JA0320","JA0317","JA0318","JA0319","JA0302","JA0303","JA0301","JA0328","JA0329","JA0330","JA0313","JA0314","JA0315","JA0316"]
HOUSE = ["JA0404","JA0403","JA0411","JA0401","JA0402","JA0412","JA0413","JA0414"]
INC = ["JA0201","JA0202","JA0203","JA0204","JA0205"]
SHORT = {"서울":"서울특별시","부산":"부산광역시","대구":"대구광역시","인천":"인천광역시","대전":"대전광역시","울산":"울산광역시","세종":"세종특별자치시","경기":"경기도","강원":"강원특별자치도","충북":"충청북도","충남":"충청남도","전북":"전북특별자치도","전남":"전남광주통합특별시","경남":"경상남도","경북":"경상북도","제주":"제주특별자치도"}
SITE = "https://jiwonfind.com/"  # 주소가 바뀌면 여기만 고친다
PAGES = 1000  # 조회수 상위 몇 개 제도에 안내 페이지를 만들지
MIN_ROWS = 5000  # 이보다 적게 받으면 뭔가 잘못된 것으로 보고 기존 파일을 지킨다


def fetch(name, key):
    if "%" not in key:
        key = urllib.parse.quote(key, safe="")
    rows, page = [], 1
    while True:
        url = f"{BASE}{name}?page={page}&perPage=1000&serviceKey={key}"
        for attempt in range(4):
            try:
                with urllib.request.urlopen(url, timeout=60) as res:
                    body = json.load(res)
                break
            except Exception as e:  # 키가 주소에 들어 있으므로 오류 내용은 종류만 남긴다
                print(f"{name} {page}쪽 실패({type(e).__name__}), 다시 시도 {attempt + 1}/4")
                time.sleep(5 * (attempt + 1))
        else:
            sys.exit(f"{name} {page}쪽을 받지 못했습니다.")
        data = body.get("data") or []
        rows += data
        print(f"{name} {page}쪽: {len(data)}건 (누적 {len(rows)} / 전체 {body.get('totalCount')})")
        if len(data) < 1000:
            return rows
        page += 1
        time.sleep(0.3)


def from_dir(d, name):
    rows = []
    for p in range(1, 100):
        f = os.path.join(d, f"{name}{p}.json")
        if not os.path.exists(f):
            break
        rows += json.load(open(f, encoding="utf-8-sig")).get("data") or []
    return rows


def clean(s, n):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def bits(c, keys):
    return sum(1 << i for i, k in enumerate(keys) if c.get(k) == "Y")


def build(S, C):
    C = {c["서비스ID"]: c for c in C}
    sidos = sorted({r["소관기관명"].split()[0] for r in S if r["소관기관유형"] in ("시군구", "광역시도")})
    sgg = collections.defaultdict(set)
    for r in S:
        if r["소관기관유형"] == "시군구" and len(r["소관기관명"].split()) == 2:
            a, b = r["소관기관명"].split()
            sgg[b].add(a)
    uniq = {b: list(a)[0] for b, a in sgg.items() if len(a) == 1 and len(b) >= 3}
    short = {k: v for k, v in SHORT.items() if v in sidos}
    fields = sorted({r["서비스분야"] or "기타" for r in S})
    seq = re.compile(r"svcSeq=(\d+)")
    lines = []
    for r in S:
        c = C.get(r["서비스ID"], {})
        t, org = r["소관기관유형"], r["소관기관명"] or ""
        level, sido, gu = 0, -1, ""
        parts = org.split()
        if t == "광역시도" and parts and parts[0] in sidos:
            level, sido = 1, sidos.index(parts[0])
        elif t == "시군구" and len(parts) == 2 and parts[0] in sidos:
            level, sido, gu = 2, sidos.index(parts[0]), parts[1]
        elif t in ("광역시도", "시군구", "교육청", "지방공기업", "지방출자_출연기관"):
            hit = [b for b in uniq if b in org] or [b for b in uniq if b[-1] in "시군" and len(b) >= 3 and b[:-1] in org]
            full = [s for s in sidos if s in org]
            sh = [v for k, v in short.items() if k in org]
            if hit:
                b = max(hit, key=len)
                level, sido, gu = 2, sidos.index(uniq[b]), b
            elif full or sh:
                name = (full or sh)[0]
                level, sido = 1, sidos.index(name)
                # 이름에 그 시·도의 구·군이 들어 있으면 동네 기관으로 본다 (예: ○○광역시 △△구 시설관리공단)
                local = [g for g, owners in sgg.items() if name in owners and g in org]
                if local:
                    level, gu = 2, max(local, key=len)
            else:
                level = 3
        u = r["사용자구분"] or ""
        ub = (1 if ("개인" in u or "가구" in u) else 0) | (2 if "소상공인" in u else 0)
        amin, amax = c.get("JA0110"), c.get("JA0111")
        amin = 0 if amin is None else int(amin)
        amax = 200 if (amax is None or int(amax) >= 100) else int(amax)
        m = seq.search(r.get("상세조회URL") or "")
        lines.append([
            r["서비스ID"], int(m.group(1)) if m else 0, clean(r["서비스명"], 60), clean(r["서비스목적요약"], 80),
            fields.index(r["서비스분야"] or "기타"), org, level, sido, gu, r["지원유형"] or "", clean(r["신청기한"], 36),
            ub, r["조회수"] or 0, amin, amax,
            (1 if c.get("JA0101") == "Y" else 0) | (2 if c.get("JA0102") == "Y" else 0),
            bits(c, INC), bits(c, LIFE), 1 if c.get("JA0322") == "Y" else 0, bits(c, HOUSE), 1 if c.get("JA0410") == "Y" else 0,
        ])
    lines.sort(key=lambda l: l[0])
    gu_map = {s: sorted(b for b, a in sgg.items() if s in a) for s in sidos}
    return lines, {"sidos": sidos, "gu": gu_map, "fields": fields}


PAGE_CSS = """:root{--paper:#faf7f2;--sheet:#fff;--ink:#2e2b3a;--muted:#7b7788;--soft:#ece6dc;--brand:#ff7a59;--brand-soft:#ffe7df;--mark:#ffe98a;--shadow:0 6px 22px rgba(60,45,30,.07)}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--paper:#1b1a20;--sheet:#26252d;--ink:#f1eff6;--muted:#a9a5b6;--soft:#3a3844;--brand:#ff9478;--brand-soft:#4a2a22;--mark:#6f6220;--shadow:0 6px 22px rgba(0,0,0,.3)}}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font-family:"Pretendard Variable",Pretendard,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;font-size:16px;line-height:1.7;letter-spacing:-.01em;word-break:keep-all}
h1,h2{font-family:"Jua","Pretendard Variable",sans-serif;font-weight:400;line-height:1.3;text-wrap:balance;margin:0}
a{color:var(--ink);font-weight:600;text-underline-offset:3px}
:focus-visible{outline:3px solid var(--brand);outline-offset:2px}
.wrap{max-width:760px;margin:0 auto;padding:0 20px}
.top{padding:22px 0 0}
.top a{font-family:"Jua",sans-serif;font-weight:400;font-size:1.35rem;text-decoration:none;background:linear-gradient(transparent 58%,var(--mark) 58%)}
main{padding:24px 0 56px;display:flex;flex-direction:column;gap:22px}
h1{font-size:clamp(1.7rem,4.8vw,2.4rem);overflow-wrap:anywhere}
.lead{margin:0;color:var(--muted)}
.facts{display:grid;grid-template-columns:auto minmax(0,1fr);gap:6px 16px;margin:0;background:var(--sheet);border-radius:22px;box-shadow:var(--shadow);padding:18px 20px;font-size:.93rem}
.facts dt{color:var(--muted);font-weight:600}
.facts dd{margin:0;overflow-wrap:anywhere}
section{display:flex;flex-direction:column;gap:8px}
h2{font-size:1.3rem}
.text{margin:0;white-space:pre-line;overflow-wrap:anywhere;max-width:65ch}
.cta{display:flex;flex-wrap:wrap;gap:10px}
.btn{display:inline-block;padding:11px 20px;border-radius:999px;font-weight:700;text-decoration:none;background:var(--sheet);box-shadow:var(--shadow)}
.btn.main{background:var(--brand);color:#fff}
.links{margin:0;padding-left:1.1em;display:flex;flex-direction:column;gap:4px}
.cols{columns:2 260px;column-gap:28px}
.cols li{break-inside:avoid}
.bul{margin:0;padding-left:1.2em;display:flex;flex-direction:column;gap:6px;max-width:65ch}
.asof{font-size:.85rem;color:var(--muted);margin:0}
.easy{background:var(--brand-soft);border-radius:18px;padding:14px 18px;margin:0}
.glist{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:12px}
.glist a{display:block;background:var(--sheet);border-radius:22px;box-shadow:var(--shadow);padding:18px 20px;text-decoration:none}
.glist b{display:block;font-size:1.08rem}
.glist span{display:block;color:var(--muted);font-weight:400;font-size:.92rem;margin-top:2px}
.note{font-size:.82rem;color:var(--muted);border-top:1.5px solid var(--soft);padding-top:14px;margin:0}
"""

HEAD = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="article">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{url}">
<meta property="og:site_name" content="내 지원금 찾기">
<meta property="og:image" content="https://jiwonfind.com/share.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Jua&display=swap">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/pretendard@1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<link rel="stylesheet" href="style.css">
<link rel="manifest" href="/manifest.webmanifest">
<meta name="theme-color" content="#ff7a59">
<link rel="icon" type="image/png" sizes="192x192" href="/icon-192.png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="지원금찾기">
</head>
<body>
<header class="top"><div class="wrap"><a href="../">내 지원금 찾기</a></div></header>
<div class="wrap"><main>
"""

FOOT = """<p class="note">이 페이지는 행정안전부 「대한민국 공공서비스(혜택) 정보」 공개 데이터를 {updated} 기준으로 옮긴 것입니다. 자격과 금액, 신청 기간은 바뀔 수 있으니 신청 전에 정부24나 담당 기관에서 꼭 확인하세요. 이 사이트는 정부 기관이 아닙니다. <a href="../about.html">사이트 소개</a> · <a href="../privacy.html">개인정보처리방침</a></p>
</main></div>
</body>
</html>
"""


def body_text(s):
    s = (s or "").replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"[ \t]+\n", "\n", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


CHUNKS = 128  # 제도 상세 내용을 나눠 담는 파일 수 (d/000.json ~ d/127.json)


def chunk_of(sid):
    return zlib.crc32(sid.encode("utf-8")) % CHUNKS


def apply_url(detail):
    """정부24 상세 자료에 적힌 온라인 신청 사이트 주소. 없거나 이상하면 빈 문자열."""
    u = ((detail or {}).get("온라인신청사이트URL") or "").strip()
    u = u.split()[0] if u else ""
    if u.startswith("www."):
        u = "https://" + u
    return u if re.match(r"^https?://[^\s\"'<>]+$", u) else ""


PHONE = re.compile(r"(?<![\d-])(0\d{1,2}-\d{3,4}-\d{4}|1\d{3}-\d{4}|1\d{2,3})(?![\d-]|년)")


def phone_of(text):
    """문의처 글에서 바로 걸 수 있는 전화번호 하나를 뽑는다. 없으면 빈 문자열."""
    m = PHONE.search(text or "")
    return m.group(1) if m else ""


DATE = re.compile(r"(?:(20\d{2})\s*[.\-/년]\s*)?(\d{1,2})\s*[.\-/월]\s*(\d{1,2})")


def end_date(t):
    """신청 기한 글에서 마감일(YYYYMMDD)을 읽는다. index.html 의 endDate 와 같은 규칙. 모르면 0."""
    if not t or re.search("상시|매년|수시|연중|이내|이후|별도|상이|…$", t):
        return 0
    k = t.rfind("~")
    if k < 0:
        return 0
    y = prev = last = 0
    for m in DATE.finditer(t):
        if m.group(1):
            y = int(m.group(1))
        mo, d = int(m.group(2)), int(m.group(3))
        if not y or not (1 <= mo <= 12) or not (1 <= d <= 31):
            continue
        v = y * 10000 + mo * 100 + d
        if not m.group(1) and v < prev:
            v += 10000
        prev = v
        if m.start() > k:
            last = max(last, v)
    return last


def write_chunks(S, D):
    """맞춤 결과에서 바로 보여 줄 제도 상세 내용을 d/ 아래에 나눠 저장한다. 조회수처럼 매일 바뀌는 값은 넣지 않는다."""
    out = os.path.join(ROOT, "d")
    os.makedirs(out, exist_ok=True)
    buckets = [dict() for _ in range(CHUNKS)]
    seq = re.compile(r"svcSeq=(\d+)")
    for r in S:
        sid = r["서비스ID"]
        d = D.get(sid) or {}
        m = seq.search(r.get("상세조회URL") or "")
        target, rule = body_text(r["지원대상"]), body_text(r["선정기준"])
        buckets[chunk_of(sid)][sid] = [
            clean(r["서비스명"], 80), body_text(r["서비스목적요약"]), r["소관기관명"] or "", r["서비스분야"] or "", r["지원유형"] or "",
            clean(r["신청기한"], 200), clean(r["신청방법"], 200), clean(r["접수기관"], 200), clean(r["전화문의"], 200),
            target, "" if rule in ("", target, "지원대상과 동일") else rule, body_text(r["지원내용"]),
            body_text(d.get("구비서류")), apply_url(d), int(m.group(1)) if m else 0,
        ]
    for i, b in enumerate(buckets):
        f = os.path.join(out, f"{i:03d}.json")
        new = json.dumps(b, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        if not os.path.exists(f) or open(f, encoding="utf-8").read() != new:
            open(f, "w", encoding="utf-8").write(new)


FRESH_DAYS = 45   # 이 기간 안에 처음 보인 제도를 '새 지원금'으로 보여 준다
FRESH_MIN = 20    # 그 기간에 새 제도가 적으면 최근 것부터 이만큼은 채운다


def track_fresh(S, today):
    """제도가 우리 데이터에 처음 나타난 날을 seen.json 에 기록하고, 최근 것 목록을 돌려준다."""
    f = os.path.join(ROOT, "seen.json")
    seen = json.load(open(f, encoding="utf-8")) if os.path.exists(f) else {}
    first_run = not seen
    for r in S:
        sid = r["서비스ID"]
        if sid not in seen:
            # 처음 만들 때는 정부 등록일을 쓰고, 그 뒤로는 우리가 처음 본 날을 쓴다
            reg = (r.get("등록일시") or "")[:8]
            seen[sid] = int(reg) if (first_run and reg.isdigit()) else today
    json.dump(seen, open(f, "w", encoding="utf-8"), separators=(",", ":"), sort_keys=True)
    live = {r["서비스ID"] for r in S if "개인" in (r["사용자구분"] or "") or "가구" in (r["사용자구분"] or "")}
    recent = sorted(((d, i) for i, d in seen.items() if i in live), reverse=True)
    t = datetime.date(today // 10000, today // 100 % 100, today % 100) - datetime.timedelta(days=FRESH_DAYS)
    cut = t.year * 10000 + t.month * 100 + t.day
    picked = [(d, i) for d, i in recent if d >= cut]
    if len(picked) < FRESH_MIN:
        picked = recent[:FRESH_MIN]
    return [[i, d] for d, i in picked[:300]]


CHANGED_DAYS = 7  # 정부가 내용을 고친 지 이 기간 안인 제도를 '내용 바뀜'으로 보여 준다


def recent_changes(S, today, skip):
    t = datetime.date(today // 10000, today // 100 % 100, today % 100) - datetime.timedelta(days=CHANGED_DAYS)
    cut = t.year * 10000 + t.month * 100 + t.day
    out = []
    for r in S:
        d = (r.get("수정일시") or "")[:8]
        u = r["사용자구분"] or ""
        if d.isdigit() and int(d) >= cut and r["서비스ID"] not in skip and ("개인" in u or "가구" in u):
            out.append((int(d), r["서비스ID"]))
    out.sort(reverse=True)
    return [[i, d] for d, i in out[:2000]]


def load_guides():
    f = os.path.join(ROOT, "tools", "guides.py")
    if not os.path.exists(f):
        return []
    spec = importlib.util.spec_from_file_location("guides", f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.GUIDES


def write_guides(by_id):
    """쉬운 말 안내 글을 guide/ 아래에 만든다. {제도ID: (slug, 제목)} 을 돌려준다."""
    guides = [g for g in load_guides() if g["id"] in by_id]
    out = os.path.join(ROOT, "guide")
    os.makedirs(out, exist_ok=True)
    e = html.escape
    head = HEAD.replace('href="style.css"', 'href="../s/style.css"')
    foot = """<p class="note">이 글은 {asof}을 쉬운 말로 옮긴 것입니다. 자격과 금액, 신청 기간은 바뀔 수 있으니 신청 전에 정부24나 담당 기관에서 꼭 확인하세요. 이 사이트는 정부 기관이 아닙니다. <a href="../about.html">사이트 소개</a> · <a href="../privacy.html">개인정보처리방침</a></p>
</main></div>
</body>
</html>
"""
    keep = {"index.html"}
    for g in guides:
        r = by_id[g["id"]]
        url = f"{SITE}guide/{g['slug']}.html"
        p = [head.format(title=e(g["title"] + " | 내 지원금 찾기"), desc=e(g["desc"]), url=e(url))]
        p.append(f"<h1>{e(g['title'])}</h1>\n<p class=\"easy\">{e(g['lead'])}</p>\n<p class=\"asof\">기준: {e(g['asof'])}</p>\n")
        for h2, items in g["sections"]:
            if len(items) == 1:
                body = f'<p class="text">{e(items[0])}</p>'
            else:
                body = '<ul class="bul">' + "".join(f"<li>{e(x)}</li>" for x in items) + "</ul>"
            p.append(f"<section><h2>{e(h2)}</h2>{body}</section>\n")
        p.append(f'<div class="cta"><a class="btn main" href="../s/{g["id"]}.html">신청 방법 자세히 보기</a><a class="btn" href="../#find">나한테 맞는 지원금 찾기</a></div>\n')
        others = [x for x in guides if x is not g]
        if others:
            p.append('<section><h2>다른 지원금도 쉽게 보기</h2><ul class="links">' + "".join(f'<li><a href="{x["slug"]}.html">{e(x["title"])}</a></li>' for x in others) + "</ul></section>\n")
        p.append(foot.format(asof=e(g["asof"])))
        open(os.path.join(out, g["slug"] + ".html"), "w", encoding="utf-8").write("".join(p))
        keep.add(g["slug"] + ".html")
    title, desc = "지원금 쉬운 안내 | 내 지원금 찾기", "실업급여, 근로장려금, 내일배움카드처럼 많이 찾는 지원금을 누가, 얼마나, 어떻게 받는지 쉬운 말로 정리했습니다."
    p = [head.format(title=e(title), desc=e(desc), url=e(SITE + "guide/")), '<h1>지원금 쉬운 안내</h1>\n<p class="lead">많이 찾는 지원금을 누가, 얼마나, 어떻게 받는지 쉬운 말로 풀었어요.</p>\n<ul class="glist">']
    p += [f'<li><a href="{g["slug"]}.html"><b>{e(g["title"])}</b><span>{e(g["lead"])}</span></a></li>' for g in guides]
    p.append('</ul>\n<div class="cta"><a class="btn main" href="../#find">나한테 맞는 지원금 찾기</a><a class="btn" href="../s/">인기 지원금 모아보기</a></div>\n')
    p.append(FOOT.format(updated="각 글에 적힌 날짜"))
    open(os.path.join(out, "index.html"), "w", encoding="utf-8").write("".join(p))
    for f in os.listdir(out):
        if f.endswith(".html") and f not in keep:
            os.remove(os.path.join(out, f))
    return {g["id"]: (g["slug"], g["title"]) for g in guides}


def write_pages(S, fields_of, updated, guides, D, today):
    """조회수 상위 제도마다 검색에 걸리는 안내 페이지를 만든다. 만든 제도 ID 목록을 돌려준다."""
    out = os.path.join(ROOT, "s")
    os.makedirs(out, exist_ok=True)
    by_id = {r["서비스ID"]: r for r in S}
    people = [r for r in S if "개인" in (r["사용자구분"] or "") or "가구" in (r["사용자구분"] or "")]
    people.sort(key=lambda r: -(r["조회수"] or 0))
    chosen = [r["서비스ID"] for r in people[:PAGES]]
    chosen += [i for i in guides if i in by_id and i not in set(chosen)]
    had = {os.path.basename(f)[:-5] for f in glob.glob(os.path.join(out, "*.html"))} - {"index"}
    chosen += sorted(i for i in had if i in by_id and i not in set(chosen))  # 한번 만든 주소는 제도가 있는 한 유지
    for gone in had - set(chosen):
        os.remove(os.path.join(out, gone + ".html"))
    open(os.path.join(out, "style.css"), "w", encoding="utf-8").write(PAGE_CSS)
    e = html.escape
    by_field = collections.defaultdict(list)
    for i in chosen:
        by_field[by_id[i]["서비스분야"] or "기타"].append(by_id[i])
    for i in chosen:
        r = by_id[i]
        name = clean(r["서비스명"], 80)
        title = f"{name} 신청 방법과 지원 대상 | 내 지원금 찾기"
        desc = clean(f"{r['소관기관명']} {name}. {r['서비스목적요약'] or ''} 지원 대상, 지원 내용, 신청 방법을 정리했습니다.", 150)
        url = f"{SITE}s/{i}.html"
        p = [HEAD.format(title=e(title), desc=e(desc), url=e(url))]
        p.append(f"<h1>{e(name)}</h1>\n<p class=\"lead\">{e(body_text(r['서비스목적요약']))}</p>\n")
        end = end_date(clean(r["신청기한"], 200))
        if 0 < end < today:
            p.append('<p class="easy">이번 신청 기간은 지났어요. 다음 신청 기간에 다시 열릴 수 있으니 담당 기관 공지를 확인해 보세요.</p>\n')
        if i in guides:
            p.append(f'<p class="easy">정부 설명이 어렵다면 <a href="../guide/{guides[i][0]}.html">쉬운 말로 풀어 쓴 안내</a>를 먼저 보세요.</p>\n')
        facts = [("담당 기관", r["소관기관명"]), ("분야", r["서비스분야"]), ("지원 형태", r["지원유형"]), ("신청 기한", r["신청기한"]), ("신청 방법", r["신청방법"]), ("접수 기관", r["접수기관"]), ("문의", r["전화문의"])]
        p.append('<dl class="facts">' + "".join(f"<dt>{e(k)}</dt><dd>{e(clean(v, 200))}</dd>" for k, v in facts if v) + "</dl>\n")
        target, rule = body_text(r["지원대상"]), body_text(r["선정기준"])
        for head, text in (("누가 받을 수 있나요", target), ("선정 기준", "" if rule in ("", target, "지원대상과 동일") else rule), ("무엇을 지원하나요", body_text(r["지원내용"]))):
            if text:
                p.append(f"<section><h2>{head}</h2><p class=\"text\">{e(text)}</p></section>\n")
        gov = r.get("상세조회URL") or "https://www.gov.kr"
        det = D.get(i) or {}
        docs = body_text(det.get("구비서류"))
        if docs:
            p.append(f'<section><h2>준비할 서류</h2><p class="text">{e(docs)}</p></section>\n')
        site = apply_url(det)
        tel = phone_of(r["전화문의"])
        gov = f"https://www.gov.kr/portal/rcvfvrSvc/dtlEx/{i}"  # 휴대폰에서도 앱 없이 열리는 정부24 주소
        btns = (f'<a class="btn main" href="{e(site)}" rel="noopener">온라인 신청 사이트로 가기</a>' if site else "")
        btns += f'<a class="btn{"" if site else " main"}" href="{e(gov)}" rel="noopener">정부24에서 신청·확인하기</a>'
        btns += (f'<a class="btn" href="tel:{tel}">전화로 문의하기 {tel}</a>' if tel else "")
        btns += '<a class="btn" href="../#find">나한테 맞는 지원금 찾기</a>'
        p.append(f'<div class="cta">{btns}</div>\n<p class="asof">정부24 화면에서 ‘타 사이트 이동’을 누르면 신청 사이트의 첫 화면으로 가요. 거기서 제도 이름을 검색하거나 메뉴에서 찾아 주세요.</p>\n')
        near = [x for x in by_field[r["서비스분야"] or "기타"] if x["서비스ID"] != i][:6]
        if near:
            p.append(f"<section><h2>{e(r['서비스분야'] or '기타')} 분야에서 많이 찾는 제도</h2><ul class=\"links\">" + "".join(f'<li><a href="{x["서비스ID"]}.html">{e(clean(x["서비스명"], 60))}</a> · {e(x["소관기관명"] or "")}</li>' for x in near) + "</ul></section>\n")
        p.append(FOOT.format(updated=e(updated)))
        new = "".join(p)
        f = os.path.join(out, i + ".html")
        if not os.path.exists(f) or open(f, encoding="utf-8").read() != new:
            open(f, "w", encoding="utf-8").write(new)
    # 모아보기
    title, desc = "많이 찾는 정부 지원 제도 모아보기 | 내 지원금 찾기", f"정부24에서 많이 찾는 지원 제도 {len(chosen):,}개를 분야별로 모았습니다. 제도별 지원 대상과 신청 방법을 확인하세요."
    p = [HEAD.format(title=e(title), desc=e(desc), url=e(SITE + "s/")), "<h1>요즘 많이 찾는 지원금</h1>\n<p class=\"lead\">정부24에서 조회가 많은 제도를 분야별로 모았습니다. 내 조건에 맞는 것만 보려면 <a href=\"../#find\">맞춤 찾기</a>를 이용하세요.</p>\n"]
    for fld in sorted(by_field):
        p.append(f"<section><h2>{e(fld)}</h2><ul class=\"links cols\">" + "".join(f'<li><a href="{x["서비스ID"]}.html">{e(clean(x["서비스명"], 60))}</a></li>' for x in by_field[fld]) + "</ul></section>\n")
    p.append(FOOT.format(updated=e(updated)))
    open(os.path.join(out, "index.html"), "w", encoding="utf-8").write("".join(p))
    # 사이트맵
    def day(r):
        d = r.get("수정일시") or r.get("등록일시") or ""
        return f"{d[:4]}-{d[4:6]}-{d[6:8]}" if len(d) >= 8 and d[:8].isdigit() else ""
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">', f"<url><loc>{SITE}</loc></url>", f"<url><loc>{SITE}s/</loc></url>", f"<url><loc>{SITE}guide/</loc></url>", f"<url><loc>{SITE}about.html</loc></url>", f"<url><loc>{SITE}privacy.html</loc></url>"]
    sm += [f"<url><loc>{SITE}guide/{slug}.html</loc></url>" for slug, _ in guides.values()]
    for i in sorted(chosen):
        d = day(by_id[i])
        sm.append(f"<url><loc>{SITE}s/{i}.html</loc>" + (f"<lastmod>{d}</lastmod>" if d else "") + "</url>")
    sm.append("</urlset>\n")
    open(os.path.join(ROOT, "sitemap.xml"), "w", encoding="utf-8").write("\n".join(sm))
    return sorted(chosen)


def main():
    if "--from-dir" in sys.argv:
        d = sys.argv[sys.argv.index("--from-dir") + 1]
        S, C = from_dir(d, "serviceList"), from_dir(d, "supportConditions")
        D = {x["서비스ID"]: x for x in from_dir(d, "serviceDetail") if x.get("서비스ID")}
    else:
        key = os.environ.get("SERVICE_KEY", "").strip()
        if not key:
            sys.exit("SERVICE_KEY 환경변수에 인증키를 넣어 주세요.")
        S, C = fetch("serviceList", key), fetch("supportConditions", key)
        try:  # 구비서류와 온라인 신청 주소. 못 받아도 나머지는 그대로 만든다
            D = {d["서비스ID"]: d for d in fetch("serviceDetail", key) if d.get("서비스ID")}
        except SystemExit as err:
            print(f"상세 자료를 받지 못해 건너뜁니다: {err}")
            D = {}
    if len(S) < MIN_ROWS or len(C) < MIN_ROWS:
        sys.exit(f"받은 건수가 너무 적습니다(목록 {len(S)}, 조건 {len(C)}). 기존 파일을 그대로 둡니다.")
    lines, meta = build(S, C)
    body = "[\n" + ",\n".join(json.dumps(l, ensure_ascii=False, separators=(",", ":")) for l in lines) + "\n]\n"
    data_path, meta_path = os.path.join(ROOT, "data.json"), os.path.join(ROOT, "meta.json")
    same = os.path.exists(data_path) and open(data_path, encoding="utf-8").read() == body
    prev = json.load(open(meta_path, encoding="utf-8")).get("updated") if os.path.exists(meta_path) else None
    kst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    meta["updated"] = prev if (same and prev) else f"{kst.year}년 {kst.month}월 {kst.day}일"
    guides = write_guides({r["서비스ID"]: r for r in S})
    meta["pages"] = write_pages(S, meta["fields"], meta["updated"], guides, D, kst.year * 10000 + kst.month * 100 + kst.day)
    meta["chunks"] = CHUNKS
    meta["fresh"] = track_fresh(S, kst.year * 10000 + kst.month * 100 + kst.day)
    meta["changed"] = recent_changes(S, kst.year * 10000 + kst.month * 100 + kst.day, {f[0] for f in meta["fresh"]})
    write_chunks(S, D)
    print(f"상세 자료 {len(D)}건을 반영했습니다.")
    open(data_path, "w", encoding="utf-8").write(body)
    json.dump(meta, open(meta_path, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"제도 {len(lines)}건, 안내 페이지 {len(meta['pages'])}개를 만들었습니다." + (" (데이터 변화 없음)" if same else ""))


if __name__ == "__main__":
    main()
