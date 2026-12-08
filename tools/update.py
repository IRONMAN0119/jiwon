"""정부24 공공서비스(혜택) 정보를 받아 data.json / meta.json 을 다시 만든다.

사용법
  SERVICE_KEY=발급받은키 python3 tools/update.py            # API에서 새로 받기
  python3 tools/update.py --from-dir 내려받은폴더            # 이미 받아 둔 JSON으로 만들기
"""
import collections, datetime, json, os, re, sys, time, urllib.parse, urllib.request

BASE = "https://api.odcloud.kr/api/gov24/v3/"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIFE = ["JA0326","JA0327","JA0320","JA0317","JA0318","JA0319","JA0302","JA0303","JA0301","JA0328","JA0329","JA0330","JA0313","JA0314","JA0315","JA0316"]
HOUSE = ["JA0404","JA0403","JA0411","JA0401","JA0402","JA0412","JA0413","JA0414"]
INC = ["JA0201","JA0202","JA0203","JA0204","JA0205"]
SHORT = {"서울":"서울특별시","부산":"부산광역시","대구":"대구광역시","인천":"인천광역시","대전":"대전광역시","울산":"울산광역시","세종":"세종특별자치시","경기":"경기도","강원":"강원특별자치도","충북":"충청북도","충남":"충청남도","전북":"전북특별자치도","전남":"전남광주통합특별시","경남":"경상남도","경북":"경상북도","제주":"제주특별자치도"}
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
            if full:
                level, sido = 1, sidos.index(full[0])
            elif hit:
                b = max(hit, key=len)
                level, sido, gu = 2, sidos.index(uniq[b]), b
            elif sh:
                level, sido = 1, sidos.index(sh[0])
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


def main():
    if "--from-dir" in sys.argv:
        d = sys.argv[sys.argv.index("--from-dir") + 1]
        S, C = from_dir(d, "serviceList"), from_dir(d, "supportConditions")
    else:
        key = os.environ.get("SERVICE_KEY", "").strip()
        if not key:
            sys.exit("SERVICE_KEY 환경변수에 인증키를 넣어 주세요.")
        S, C = fetch("serviceList", key), fetch("supportConditions", key)
    if len(S) < MIN_ROWS or len(C) < MIN_ROWS:
        sys.exit(f"받은 건수가 너무 적습니다(목록 {len(S)}, 조건 {len(C)}). 기존 파일을 그대로 둡니다.")
    lines, meta = build(S, C)
    body = "[\n" + ",\n".join(json.dumps(l, ensure_ascii=False, separators=(",", ":")) for l in lines) + "\n]\n"
    old = os.path.join(ROOT, "data.json")
    if os.path.exists(old) and open(old, encoding="utf-8").read() == body:
        print("바뀐 내용이 없습니다.")
        return
    kst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    meta["updated"] = f"{kst.year}년 {kst.month}월 {kst.day}일"
    open(old, "w", encoding="utf-8").write(body)
    json.dump(meta, open(os.path.join(ROOT, "meta.json"), "w", encoding="utf-8"), ensure_ascii=False)
    print(f"제도 {len(lines)}건으로 갱신했습니다.")


if __name__ == "__main__":
    main()
