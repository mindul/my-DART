"""DART 숫자를 받아와 분기(석 달치) 실적으로 바꾸고 data 폴더에 저장한다."""
from __future__ import annotations
import csv, html, io, json, re, threading, time, urllib.parse, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = DATA / "원본"
N_QUARTERS = 12
REPORTS = {1: "11013", 2: "11012", 3: "11014", 4: "11011"}
QEND = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}
LOCK = threading.RLock()
LISTING_LOCK = threading.Lock()

# 지표 이름 -> (재무제표 종류, 표준계정코드들, 회사가 쓰는 이름들)
ACCOUNTS = {
    "매출": (("IS", "CIS"), ("ifrs-full_Revenue",), ("매출액", "수익(매출액)", "영업수익", "매출")),
    "매출원가": (("IS", "CIS"), ("ifrs-full_CostOfSales",), ("매출원가",)),
    "판관비": (("IS", "CIS"), ("dart_TotalSellingGeneralAdministrativeExpenses",), ("판매비와관리비",)),
    "영업비용": (("IS", "CIS"), ("ifrs-full_OperatingExpense",), ("영업비용",)),
    "영업이익": (("IS", "CIS"), ("dart_OperatingIncomeLoss",), ("영업이익", "영업이익(손실)", "영업손실")),
    "세전이익": (("IS", "CIS"), ("ifrs-full_ProfitLossBeforeTax",),
             ("법인세비용차감전순이익", "법인세비용차감전순이익(손실)", "법인세차감전순이익")),
    "순이익": (("IS", "CIS"), ("ifrs-full_ProfitLoss",),
            ("당기순이익", "당기순이익(손실)", "분기순이익", "분기순이익(손실)", "반기순이익", "반기순이익(손실)")),
    # 판관비를 다르게 적거나, 판관비 밖에 따로 적는 회사가 있는 비용 (판관비를 맞춰 볼 때만 쓴다)
    "판매일반관리비": (("IS", "CIS"), ("ifrs-full_SellingGeneralAndAdministrativeExpense",), ("판매및일반관리비", "판매비와일반관리비", "판매비및일반관리비")),
    "판매비": (("IS", "CIS"), ("ifrs-full_SellingExpense",), ("판매비",)),
    "관리비": (("IS", "CIS"), ("ifrs-full_GeneralAndAdministrativeExpense",), ("관리비", "일반관리비")),
    "연구개발비": (("IS", "CIS"), ("ifrs-full_ResearchAndDevelopmentExpense", "dart_OrdinaryDevelopmentExpense",
                            "dart_OrdinaryDevelopmentExpenseSellingGeneralAdministrativeExpenses"),
              ("연구개발비", "경상연구개발비", "경상개발비", "경상연구비")),
    "대손상각비": (("IS", "CIS"), ("dart_BadDebtExpenses", "dart_BadDebtExpensesSellingGeneralAdministrativeExpenses"),
              ("대손상각비", "대손충당금환입(대손상각비)", "대손상각비(대손충당금환입)")),
    "기타영업비용": (("IS", "CIS"), ("dart_OtherOperatingExpense",), ("기타영업비용",)),
    "기타영업수익": (("IS", "CIS"), ("dart_OtherOperatingIncome",), ("기타영업수익",)),
    "재고": (("BS",), ("ifrs-full_Inventories", "ifrs-full_InventoriesTotal"), ("재고자산", "유동재고자산")),
    "영업현금": (("CF",), ("ifrs-full_CashFlowsFromUsedInOperatingActivities",),
             ("영업활동현금흐름", "영업활동으로인한현금흐름", "영업활동으로인한순현금흐름",
              "영업활동순현금흐름", "영업활동순현금흐름합계")),
}
FLOW = ("매출", "매출원가", "판관비", "영업비용", "영업이익", "세전이익", "순이익")
COLUMNS = ("매출", "매출원가", "매출총이익", "판관비", "영업비용", "영업이익", "세전이익", "순이익", "재고", "영업현금")


class DartError(Exception):
    pass


def api_key() -> str:
    """`.env`가 'DART_API_KEY=값' 이어도, 값만 한 줄 적혀 있어도 읽는다."""
    try:
        lines = (ROOT / ".env").read_text("utf-8-sig").splitlines()
    except OSError:
        raise DartError(".env 파일이 없어요. DART 인증키를 넣어 주세요.")
    bare = ""
    for ln in (x.strip() for x in lines):
        m = re.match(r"(?:export\s+)?DART_API_KEY\s*=\s*(.+)", ln)
        if m:
            return m.group(1).strip().strip("\"'")
        if re.fullmatch(r"[0-9a-fA-F]{40}", ln):
            bare = ln
    if not bare:
        raise DartError(".env 파일에서 DART_API_KEY를 찾지 못했어요.")
    return bare


def http_get(url: str, timeout=30, tries=3) -> bytes:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            return urllib.request.urlopen(req, timeout=timeout).read()
        except Exception as e:
            if i == tries - 1:
                # 주소에는 인증키가 들어 있으므로 오류에는 종류만 남긴다
                raise DartError(f"인터넷 연결에 문제가 있어요 ({type(e).__name__})") from None
            time.sleep(1 + i)


def dart(endpoint: str, **params) -> bytes:
    params["crtfc_key"] = api_key()
    return http_get(f"https://opendart.fss.or.kr/api/{endpoint}?" + urllib.parse.urlencode(params))


def dart_json(endpoint: str, **params) -> dict:
    d = json.loads(dart(endpoint, **params))
    if d.get("status") not in ("000", "013"):   # 013 = 자료 없음
        raise DartError(f"DART가 거절했어요: {d.get('message', '')}")
    return d


def write_atomic(path: Path, text: str, encoding="utf-8"):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(text.encode(encoding))
    tmp.replace(path)


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def save_json(path: Path, obj):
    write_atomic(path, json.dumps(obj, ensure_ascii=False, indent=1))


# ---------- 관심 기업 ----------

def companies() -> list[dict]:
    try:
        raw = (DATA / "관심기업.csv").read_bytes()
    except FileNotFoundError:
        return []
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:      # 엑셀이 저장한 한글 CSV
        text = raw.decode("cp949")
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        code = (r.get("종목코드") or "").strip().zfill(6)
        if re.fullmatch(r"[0-9A-Z]{6}", code) and (r.get("회사") or "").strip() and code not in {c["code"] for c in out}:
            out.append({"name": r["회사"].strip(), "code": code})
    return out


def save_companies(rows: list[dict]):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(["회사", "종목코드"])
    w.writerows([r["name"], r["code"]] for r in rows)
    try:
        write_atomic(DATA / "관심기업.csv", buf.getvalue(), "utf-8-sig")
    except PermissionError:
        raise DartError("관심기업.csv가 엑셀에서 열려 있어 저장하지 못했어요. 엑셀을 닫고 다시 해 주세요.")


def listing() -> dict:
    """종목코드 -> {이름, DART 고유번호}. 받아서 저장해 두고 일주일마다 새로 받는다."""
    path = RAW / "상장회사.json"
    with LISTING_LOCK:
        have = read_json(path, {})
        if have and time.time() - path.stat().st_mtime < 7 * 86400:
            return have
        try:
            body = dart("corpCode.xml")
            try:
                z = zipfile.ZipFile(io.BytesIO(body))
                xml = z.read(z.namelist()[0]).decode("utf-8")
            except zipfile.BadZipFile:      # 거절할 때는 압축 파일 대신 이유를 적은 글이 온다
                why = re.search(r"<message>\s*(.*?)\s*</message>", body.decode("utf-8", "replace"), re.S)
                raise DartError(f"DART가 거절했어요: {html.unescape(why.group(1))}" if why else
                                "DART에서 회사 목록을 받지 못했어요. 잠시 뒤 다시 해 주세요.") from None
        except DartError:
            if have:
                return have
            raise
        for block in re.findall(r"<list>(.*?)</list>", xml, re.S):
            tag = lambda t: html.unescape(re.search(rf"<{t}>\s*(.*?)\s*</{t}>", block, re.S).group(1))
            if tag("stock_code"):
                have[tag("stock_code")] = {"name": tag("corp_name"), "corp": tag("corp_code")}
        save_json(path, have)
        return have


# 흔히 부르는 이름 -> DART에 적힌 이름
NICK = {"네이버": "NAVER", "현대차": "현대자동차", "하이닉스": "SK하이닉스", "포스코": "POSCO", "엘지": "LG", "에스케이": "SK",
        "케이티": "KT", "기아차": "기아", "국민은행": "KB금융", "삼전": "삼성전자"}


LETTERS = dict(zip("abcdefghijklmnopqrstuvwxyz", "에이 비 씨 디 이 에프 지 에이치 아이 제이 케이 엘 엠 엔 오 피 큐 알 에스 티 유 브이 더블유 엑스 와이 제트".split()))


def spell(s: str) -> str:
    """영문자를 한글로 읽어 적는다. 'LG CNS'와 'LG씨엔에스'를 같은 이름으로 알아보기 위한 것."""
    return "".join(LETTERS.get(c, c) for c in re.sub(r"\s", "", s).lower())


def search(text: str, limit=8) -> list[dict]:
    flat = lambda s: re.sub(r"\s", "", s).lower()
    q = flat(text)
    if not q:
        return []
    qs = [q] + [flat(v) for k, v in NICK.items() if q == k]
    hits = []
    for code, c in listing().items():
        n = flat(c["name"])
        rank = min((0 if n == x or code.lower() == x else 1 if n.startswith(x) or code.lower().startswith(x) else 2 if x in n else 9) for x in qs)
        if rank == 9:
            n2, x2 = spell(n), spell(q)
            rank = 0.5 if n2 == x2 else 4 if len(q) > 1 and n2.startswith(x2) else 5 if len(q) > 1 and x2 in n2 else 9
        if rank < 9:
            hits.append((rank, len(n), n, code, c["name"]))
    return [{"code": h[3], "name": h[4]} for h in sorted(hits)[:limit]]


def add_company(code: str, name="", index=None) -> str | None:
    """확인을 거쳐 목록에 더한다. 알려 둘 점이 있으면 그 문장을 돌려준다."""
    info = listing().get(code)
    if not info:
        raise DartError("DART에서 이 종목코드를 찾지 못했어요.")
    if code in {c["code"] for c in companies()}:
        raise DartError("이미 관심 기업에 있어요.")
    d = build(code)
    if not d:       # 처음 보는 회사만 확인하고 받아온다. 지웠다가 되돌리면 바로 나온다
        about = dart_json("company.json", corp_code=info["corp"])
        if about.get("corp_cls") not in ("Y", "K", "N"):
            raise DartError(f"{info['name']}은(는) 지금 상장된 회사가 아니에요.")
        if about.get("acc_mt") != "12":
            raise DartError(f"{info['name']}은(는) {int(about.get('acc_mt') or 0)}월 결산이라 분기를 맞출 수 없어요. 12월 결산 회사만 볼 수 있어요.")
        fetch_company(code)
        for more in (fetch_prices, fetch_dividends):
            try:
                more(code)
            except (DartError, OSError, ValueError, KeyError):
                pass        # 주가와 배당은 앱을 다시 켤 때 또 받는다
        d = build(code)
        if not d:
            raise DartError(f"{info['name']}은(는) 연결 재무제표가 없어서 보여줄 수 없어요.")
    with LOCK:
        rows = [c for c in companies() if c["code"] != code]
        rows.insert(len(rows) if index is None else max(0, min(index, len(rows))), {"name": name or info["name"], "code": code})
        save_companies(rows)
    last = d["quarters"][-1]
    if last["v"]["매출"] is None or not last["ok"]:
        return "이 회사는 손익계산서 모양이 달라 일부 칸이 비어 있어요."
    return None


def change_company(action: str, code: str, name="", index=0):
    with LOCK:
        rows = companies()
        at = next((i for i, c in enumerate(rows) if c["code"] == code), None)
        if at is None:
            raise DartError("관심 기업에 없는 회사예요.")
        if action == "remove":
            rows.pop(at)        # 받아 둔 실적과 브리핑은 남겨 둔다
        elif action == "rename":
            name = re.sub(r"\s+", " ", name).strip()
            if not 1 <= len(name) <= 20:
                raise DartError("이름은 1~20자로 적어 주세요.")
            rows[at]["name"] = name
        elif action == "move":
            rows.insert(max(0, min(index, len(rows) - 1)), rows.pop(at))
        else:
            raise DartError("알 수 없는 요청이에요.")
        save_companies(rows)


# ---------- 받아오기 ----------

def disclosures(corp: str, kind: str, since: str) -> list[dict]:
    out, page = [], 1
    while True:
        d = dart_json("list.json", corp_code=corp, bgn_de=since, end_de=date.today().strftime("%Y%m%d"),
                      pblntf_ty=kind, page_no=page, page_count=100)
        out += d.get("list", [])
        if page >= int(d.get("total_page") or 1):
            return out
        page += 1


def quarter_list(last: tuple[int, int], n=N_QUARTERS) -> list[tuple[int, int]]:
    i = last[0] * 4 + last[1] - 1
    return [((k // 4), k % 4 + 1) for k in range(i - n + 1, i + 1)]


def qend(y, q) -> date:
    return date(y, *QEND[q])


def fetch_company(code: str) -> bool:
    """새 보고서가 있으면 받아온다. 무언가 바뀌었으면 True."""
    corp = listing().get(code, {}).get("corp")
    if not corp:
        raise DartError("DART에서 이 종목코드를 찾지 못했어요.")
    since = f"{date.today().year - 4}0101"
    with ThreadPoolExecutor(2) as ex:
        fa, fi = ex.submit(disclosures, corp, "A", since), ex.submit(disclosures, corp, "I", since)
        regular, exch = fa.result(), fi.result()

    latest: dict[str, dict] = {}        # "2026-3" -> 가장 최근에 접수된 보고서
    for x in regular:
        m = re.search(r"(분기|반기|사업)보고서 \((\d{4})\.(\d\d)\)", x["report_nm"])
        if not m or int(m.group(3)) % 3:
            continue
        k = f"{m.group(2)}-{int(m.group(3)) // 3}"
        if k not in latest or x["rcept_no"] > latest[k]["no"]:
            latest[k] = {"no": x["rcept_no"], "kind": m.group(1) + "보고서"}

    meta_path = RAW / f"{code}_공시.json"
    old = read_json(meta_path, {"reports": {}})
    changed = False

    def one(k):
        y, q = map(int, k.split("-"))
        prev = old["reports"].get(k, {})
        path = RAW / f"{code}_{y}Q{q}.json"
        new = latest[k]
        if path.exists() and prev.get("no") == new["no"] and prev.get("done"):
            return k, prev, False
        # 정정본이 목록에만 먼저 올라오는 일이 있어, 자료가 따라올 때까지 한 시간마다 다시 묻는다
        if path.exists() and prev.get("no") == new["no"] and time.time() - prev.get("tried", 0) < 3600:
            return k, prev, False
        d = dart_json("fnlttSinglAcntAll.json", corp_code=corp, bsns_year=y, reprt_code=REPORTS[q], fs_div="CFS")
        rows = [{f: x.get(f, "") for f in ("sj_div", "account_id", "account_nm", "thstrm_amount",
                 "thstrm_add_amount", "frmtrm_amount", "frmtrm_q_amount", "frmtrm_add_amount")}
                for x in d.get("list", []) if x["sj_div"] in ("IS", "CIS", "BS", "CF")]
        got = d["list"][0]["rcept_no"] if rows else ""
        now = time.time()
        first = prev.get("first", now) if prev.get("no") == new["no"] else now      # 정정본이 나오면 기다린 날을 새로 센다
        rec = {**new, "got": got, "tried": now, "first": first,
               "done": bool(rows) and (got >= new["no"] or now - first > 3 * 86400)}
        if not rows:
            return k, rec, False
        before = read_json(path)
        if before != rows:
            save_json(path, rows)
        return k, rec, before != rows

    window = [f"{y}-{q}" for y, q in quarter_list(max(tuple(map(int, k.split("-"))) for k in latest))] if latest else []
    # 누적에서 앞 분기까지를 빼려면, 가장 이른 분기의 바로 앞 보고서도 필요하다 (1분기는 뺄 것이 없다)
    y0, q0 = map(int, window[0].split("-")) if window else (0, 1)
    extra = {f"{y0}-{q0 - 1}"} if q0 > 1 else set()
    with ThreadPoolExecutor(4) as ex:
        reports = dict(old["reports"])
        for k, rec, ch in ex.map(one, [k for k in latest if k in set(window) | extra]):
            reports[k] = rec
            changed |= ch

    meta = {"reports": reports, "announce": announce_dates(exch, latest), "checked": time.time()}
    changed |= meta["announce"] != old.get("announce")
    with LOCK:
        save_json(meta_path, meta)
    return changed


DIV_LOCK = threading.Lock()


def fetch_dividends(code: str) -> bool:
    """실적을 받아 둔 보고서마다 '배당에 관한 사항'을 받는다. 무언가 바뀌었으면 True.

    실적과 따로 기록해, 배당을 못 받아도 실적은 그대로 나오고 다음에 다시 받는다."""
    corp = listing().get(code, {}).get("corp")
    reports = (read_json(RAW / f"{code}_공시.json") or {}).get("reports", {})
    path = RAW / f"{code}_배당.json"
    old = read_json(path, {})
    now = time.time()

    def need(k):
        have = old.get(k, {})
        return have.get("no") != reports[k]["no"] or not (have.get("done") or now - have["tried"] < 3600)

    def one(k):
        y, q = map(int, k.split("-"))
        no, have = reports[k]["no"], old.get(k, {})
        rows = dart_json("alotMatter.json", corp_code=corp, bsns_year=y, reprt_code=REPORTS[q]).get("list", [])
        first = have["first"] if have.get("no") == no else now
        # 정정본의 자료가 늦게 올라오는 일이 있어 사흘까지는 다시 묻는다
        done = bool(rows) and rows[0].get("rcept_no", "") >= no or now - first > 3 * 86400
        keep = [{f: x.get(f, "") for f in ("se", "stock_knd", "thstrm")} for x in rows]
        return k, {"no": no, "first": first, "tried": now, "done": done, "rows": keep or have.get("rows", [])}

    todo = [k for k in reports if need(k)]
    if not corp or not todo:
        return False
    with ThreadPoolExecutor(4) as ex:
        got = dict(ex.map(one, todo))
    with DIV_LOCK:
        save_json(path, {**read_json(path, {}), **got})
    return any(got[k]["rows"] != old.get(k, {}).get("rows") for k in got)


def announce_dates(exch: list[dict], latest: dict) -> dict:
    """분기 -> '연결재무제표 기준 잠정실적' 공시가 처음 나온 날.

    4분기에 잠정실적이 없으면 '매출액 또는 손익구조 변동' 공시 날짜를 대신 쓴다.
    """
    out = {}
    pick = lambda word: [(x["rcept_dt"], x["report_nm"].strip().startswith("[기재정정]")) for x in exch
                         if word in x["report_nm"].replace(" ", "")]
    early, yearly = pick("연결재무제표기준영업(잠정)실적"), pick("매출액또는손익구조")
    for k in latest:
        y, q = map(int, k.split("-"))
        start = qend(y, q)
        nxt = qend(y + (q == 4), q % 4 + 1)
        within = lambda hits: [(d, fix) for d, fix in hits if start.strftime("%Y%m%d") < d <= nxt.strftime("%Y%m%d")]
        inside = within(early) or (within(yearly) if q == 4 else [])
        first = sorted(d for d, fix in inside if not fix) or sorted(d for d, _ in inside)
        if first:
            out[k] = f"{first[0][:4]}-{first[0][4:6]}-{first[0][6:]}"
    return out


def fetch_prices(code: str) -> bool:
    start = (date.today() - timedelta(days=365 * 3 + 100)).strftime("%Y%m%d")
    url = ("https://fchart.stock.naver.com/siseJson.naver?requestType=1&timeframe=week"
           f"&symbol={code}&startTime={start}&endTime={date.today():%Y%m%d}")
    rows = re.findall(r'\["(\d{8})",\s*[\d.]+,\s*[\d.]+,\s*[\d.]+,\s*([\d.]+)', http_get(url).decode("utf-8", "replace"))
    if not rows:
        raise DartError("네이버 증권에서 주가를 받지 못했어요.")
    new = [[f"{d[:4]}-{d[4:6]}-{d[6:]}", int(float(p))] for d, p in rows if float(p) > 0]
    path = RAW / f"{code}_주가.json"
    old = read_json(path, {})
    save_json(path, {"rows": new, "checked": time.time()})
    return old.get("rows") != new


QUOTES: dict[str, tuple[float, dict]] = {}


def quote(code: str) -> dict:
    """네이버 증권의 현재가(장중) 또는 종가. 화면이 여러 개여도 10초에 한 번만 묻는다."""
    at, have = QUOTES.get(code, (0, None))
    if have and time.time() - at < 10:
        return have
    try:
        d = json.loads(http_get(f"https://m.stock.naver.com/api/stock/{code}/basic", timeout=8, tries=2))
        num = lambda k: float(str(d[k]).replace(",", ""))
        out = {"price": int(num("closePrice")), "diff": int(num("compareToPreviousClosePrice")),
               "rate": num("fluctuationsRatio"), "open": d.get("marketStatus") == "OPEN",
               "day": str(d.get("localTradedAt") or "")[:10]}
    except (KeyError, ValueError, TypeError):
        raise DartError("네이버 증권에서 주가를 받지 못했어요.") from None
    QUOTES[code] = (time.time(), out)
    return out


# ---------- 분기 숫자 계산 ----------

def _num(v):
    v = (v or "").replace(",", "").strip()
    return int(v) if re.fullmatch(r"-?\d+", v) else None


def _name(x):
    """항목 이름에서 빈칸과 앞 번호('I.', 'Ⅲ.', '1.')를 뺀다."""
    return re.sub(r"^(?:[IVX]+|[\u2160-\u217f]+|\d+)\.", "", re.sub(r"\s", "", x["account_nm"]))


def _row(rows, metric):
    divs, ids, names = ACCOUNTS[metric]
    # 분류 코드를 잘못 붙인 보고서가 있다(예: '영업비용'에 매출원가 코드). 이름이 다른 항목이면 코드를 믿지 않는다
    others = {n for m, (_, _, ns) in ACCOUNTS.items() if m != metric for n in ns}
    for div in divs:
        for test in (lambda x: x["account_id"] in ids and _name(x) not in others, lambda x: _name(x) in names):
            for x in rows or []:
                if x["sj_div"] == div and test(x) and _num(x["thstrm_amount"]) is not None:
                    return x
    return None


def _pick(rows, metric, *fields):
    r = _row(rows, metric)
    if r:
        for f in fields:
            v = _num(r[f])
            if v is not None:
                return v
    return None


def _div(rows) -> dict | None:
    """보고서 한 건의 배당(1월부터의 누적). '-'는 배당 없음(0), 줄 자체가 없으면 모름(None)."""
    def num(x):
        s = (x["thstrm"] or "").replace(",", "").strip()
        return 0 if s in ("-", "") else float(s) if re.fullmatch(r"-?\d+(\.\d+)?", s) else None

    find = lambda word: [x for x in rows if word in re.sub(r"\s", "", x["se"])]
    other = lambda x: "우선" in x["stock_knd"] or "종류" in x["stock_knd"]
    per, rate = find("주당현금배당금"), find("현금배당수익률")
    # 배당이 없는 회사는 주식 종류까지 '-'로 적기도 한다. 그때는 첫 줄을 보통주로 본다
    common = lambda xs: next((x for x in xs if "보통" in x["stock_knd"]), None) or next((x for x in xs if not other(x)), None)
    pref = lambda xs: next((x for x in xs if other(x) and num(x)), None)
    main = common(per)
    if main is None or num(main) is None:
        return None
    first = lambda xs: num(xs[0]) if xs else None
    val = lambda x: (num(x) or None) if x else None         # 수익률과 성향의 '-'는 0이 아니라 적지 않은 것
    total = first(find("현금배당금총액"))
    return {"per": num(main), "pref": num(pref(per)) if pref(per) else 0,
            "total": None if total is None else int(total * 1_000_000), "payout": first(find("현금배당성향")) or None,
            "rate": val(common(rate)), "prefRate": val(pref(rate)), "face": first(find("주당액면가액"))}


def dividends(code: str) -> dict | None:
    """분기 -> 누적 배당, 그리고 자료가 있는 마지막 분기까지의 최근 1년 주당 배당금."""
    raw = read_json(RAW / f"{code}_배당.json")
    if not raw:
        return None
    by = {k: _div(x["rows"]) for k, x in raw.items()}
    year = None
    for y, q in sorted((tuple(map(int, k.split("-"))) for k in by if by[k]), reverse=True)[:1]:
        now = by[f"{y}-{q}"]
        parts = [now] if q == 4 else [now, by.get(f"{y - 1}-4"), by.get(f"{y - 1}-{q}")]
        # 액면분할을 하면 앞뒤의 주당 금액을 더할 수 없다
        if None not in parts and len({p["face"] for p in parts if p["face"]}) <= 1:
            won = now["per"] if q == 4 else parts[0]["per"] + parts[1]["per"] - parts[2]["per"]
            if won >= 0:
                year = {"y": y, "q": q, "won": won}
    return {"by": by, "year": year, "pref": any(d and d["pref"] for d in by.values())}


def build(code: str) -> dict | None:
    """저장된 원본으로 12개 분기 표를 만든다. 모르는 값은 None으로 둔다."""
    meta = read_json(RAW / f"{code}_공시.json")
    if not meta:
        return None
    raw = {}
    for k in meta["reports"]:
        y, q = map(int, k.split("-"))
        rows = read_json(RAW / f"{code}_{y}Q{q}.json")
        if rows:
            raw[y, q] = rows
    if not raw:
        return None

    def newest(y, q, metric, now_fields, prev_fields):
        """1년 뒤 보고서에 다시 적힌 값(고친 숫자)이 있으면 그것을, 없으면 그때 보고서 값을."""
        v = _pick(raw.get((y + 1, q)), metric, *prev_fields)
        return v if v is not None else _pick(raw.get((y, q)), metric, *now_fields)

    def year_and_nine(y):
        """1년치와 9개월치를 읽는 함수의 짝: 둘 다 고친 값, 그다음 둘 다 그때 보고서 값."""
        read = lambda key, field: lambda metric: _pick(raw.get(key), metric, field)
        return ((read((y + 1, 4), "frmtrm_amount"), read((y + 1, 3), "frmtrm_add_amount")),
                (read((y, 4), "thstrm_amount"), read((y, 3), "thstrm_add_amount")))

    def flow(y, q, metric):
        if q < 4:
            now, prev = (("thstrm_amount",), ("frmtrm_q_amount",))
            if q == 1:
                now, prev = now + ("thstrm_add_amount",), prev + ("frmtrm_add_amount",)
            return newest(y, q, metric, now, prev)
        # 고친 숫자와 고치기 전 숫자를 섞어 빼면 틀린다. 둘 다 고친 값이거나, 둘 다 그때 보고서 값이어야 한다
        for get_year, get_nine in year_and_nine(y):
            year, nine = get_year(metric), get_nine(metric)
            if year is not None and nine is not None:
                return year - nine
        return None

    def cash_ytd(y, q):     # 현금흐름표는 언제나 1월부터의 누적으로 공시된다
        return _pick(raw.get((y, q)), "영업현금", "thstrm_amount", "thstrm_add_amount")

    quarters = []
    for y, q in quarter_list(max(raw)):
        v = {m: flow(y, q, m) for m in FLOW}
        notes = {}
        rev, op = v["매출"], v["영업이익"]
        for ms in (("매출원가", "판관비"), ("영업비용",)):      # 비용을 음수로 적은 보고서의 부호만 맞춘다
            parts = [v[m] for m in ms]
            if rev and op is not None and None not in parts and min(parts) < 0 and abs(rev + sum(parts) - op) <= tol(rev):
                v.update({m: -v[m] for m in ms})
        if None not in (rev, op, v["매출원가"]) and (v["판관비"] is not None or v["영업비용"] is None):
            want = rev - v["매출원가"] - op
            if v["판관비"] is None or abs(want - v["판관비"]) > tol(rev):
                found = sga(lambda m: flow(y, q, m), want, tol(rev))
                if not found and q == 4:        # 사업보고서와 분기보고서가 판관비를 다르게 적는 회사: 각각 맞춘 뒤 뺀다
                    for pair in year_and_nine(y):
                        year, nine = (sga_of(get) for get in pair)
                        if year and nine and abs(year[0] - nine[0] - want) <= tol(rev):
                            found = year[0] - nine[0], year[1] or nine[1]
                            break
                if found:
                    v["판관비"], note = found
                    if note:
                        notes["판관비"] = note
        v["매출총이익"] = rev - v["매출원가"] if rev is not None and v["매출원가"] is not None else None
        split = v["매출원가"] is not None and v["판관비"] is not None
        if split:
            v["영업비용"] = v["매출원가"] + v["판관비"]
        cost = v["영업비용"]
        if not split:
            for m in ("매출원가", "매출총이익", "판관비"):
                if v[m] is None:
                    notes[m] = "이 회사는 매출원가와 판관비를 나누지 않고 영업비용 하나로 공시해요." if cost is not None \
                        else "보고서에서 이 항목을 찾지 못했어요."
        ok = None not in (rev, cost, op) and abs(rev - cost - op) <= tol(rev)
        if None not in (rev, cost, op) and not ok:
            notes["검산"] = "매출에서 비용을 빼도 공시된 영업이익과 맞지 않아, 비용 칸을 비워 뒀어요."
            for m in ("매출원가", "매출총이익", "판관비", "영업비용"):
                v[m] = None
        v["재고"] = _pick(raw.get((y, q)), "재고", "thstrm_amount")
        c, p = cash_ytd(y, q), (0 if q == 1 else cash_ytd(y, q - 1))
        v["영업현금"] = c - p if c is not None and p is not None else None
        for m in COLUMNS:
            if v.get(m) is None and m not in notes and not (m == "영업비용"):
                notes[m] = "보고서에서 이 항목을 찾지 못했어요."
        rep = meta["reports"].get(f"{y}-{q}", {})
        quarters.append({"y": y, "q": q, "end": qend(y, q).isoformat(), "v": {m: v.get(m) for m in COLUMNS},
                         "split": split and ok, "ok": ok, "notes": notes, "rcept": rep.get("got") or rep.get("no"),
                         "kind": rep.get("kind"), "announce": meta["announce"].get(f"{y}-{q}")})
    price = read_json(RAW / f"{code}_주가.json", {})
    return {"code": code, "quarters": quarters, "prices": price.get("rows", []), "checked": meta["checked"],
            "dividends": dividends(code)}


def sga_of(get) -> tuple[int, str] | None:
    """보고서 한 건 안에서 매출-매출원가-영업이익과 꼭 맞는 판관비."""
    rev, cogs, op = get("매출"), get("매출원가"), get("영업이익")
    return None if None in (rev, cogs, op) else sga(get, rev - cogs - op, tol(rev))


def sga(get, want, allow) -> tuple[int, str] | None:
    """판관비를 다르게 적은 회사: 아는 항목을 더한 값이 want(매출-매출원가-영업이익)와 꼭 맞을 때만 (판관비, 알릴 말)을 돌려준다."""
    sell, admin, other, income = get("판매비"), get("관리비"), get("기타영업비용"), get("기타영업수익")
    bases = [(get("판관비"), ""), (get("판매일반관리비"), ""), (None if None in (sell, admin) else sell + admin, "판매비와 관리비를 더한 값이에요.")]
    apart = {"연구개발비": get("연구개발비"), "대손상각비": get("대손상각비"),
             "기타영업손익": None if other is None and income is None else (other or 0) - (income or 0)}
    apart = {m: won for m, won in apart.items() if won}
    for n in range(len(apart) + 1):         # 더하는 항목이 적은 설명부터
        for base, note in bases:
            for ms in combinations(apart, n):
                total = None if base is None else base + sum(apart[m] for m in ms)
                if total is not None and abs(total - want) <= allow:
                    more = f"판관비에 이 회사가 따로 공시한 {', '.join(ms)}도 더했어요." if ms else ""
                    return total, " ".join(filter(None, (note and "판관비는 " + note, more)))
    return None


def tol(rev):   # 반올림 차이만 허용한다 (최소 300만 원)
    return max(3_000_000, abs(rev) * 1e-6)


# ---------- CSV 저장 ----------

def export_csv():
    """표 파일은 엑셀에서 한글이 깨지지 않게 저장한다. 금액 단위는 원."""
    def dump(name, header, rows):
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\r\n")
        w.writerow(header)
        w.writerows(rows)
        try:
            write_atomic(DATA / name, buf.getvalue(), "utf-8-sig")
        except PermissionError:     # 엑셀로 열어 둔 파일은 다음 기회에 저장
            pass

    with LOCK:
        perf, gaps, prices = [], [], []
        for c in companies():
            d = build(c["code"])
            if not d:
                continue
            for x in d["quarters"]:
                label = f"{x['y']}Q{x['q']}"
                perf.append([c["name"], c["code"], label] + ["" if x["v"][m] is None else x["v"][m] for m in COLUMNS]
                            + [x["announce"] or "", x["rcept"] or ""])
                gaps += [[c["name"], label, m, why] for m, why in x["notes"].items() if x["v"].get(m) is None]
                if not x["announce"]:
                    gaps.append([c["name"], label, "실적발표일", "연결 기준 잠정실적 공시를 찾지 못했어요."])
            prices += [[c["name"], c["code"], day, p] for day, p in d["prices"]]
        dump("분기실적.csv", ["회사", "종목코드", "분기", *COLUMNS, "실적발표일", "보고서접수번호"], perf)
        dump("빈칸.csv", ["회사", "분기", "항목", "이유"], gaps)
        dump("주가_주간.csv", ["회사", "종목코드", "날짜", "종가"], prices)


if __name__ == "__main__":
    def job(c):
        fetch_company(c["code"]); fetch_prices(c["code"]); fetch_dividends(c["code"])
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(job, companies()))
    export_csv()
    for c in companies():
        print("\n" + c["name"], "(단위: 억 원)")
        print("분기   " + "".join(f"{m:>9}" for m in COLUMNS), " 발표일")
        for x in build(c["code"])["quarters"]:
            print(f"{x['y']}Q{x['q']}" + "".join(f"{'-' if x['v'][m] is None else format(round(x['v'][m] / 1e8), ','):>11}" for m in COLUMNS),
                  x["announce"], "OK" if x["ok"] else "검산X")
