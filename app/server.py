"""나만의 DART: 내 PC에서만 열리는 작은 웹 서버. 화면이 모두 닫히면 스스로 꺼진다."""
from __future__ import annotations
import json, mimetypes, os, queue, subprocess, sys, threading, time, urllib.request, webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import briefing
from dart_core import (DartError, RAW, add_company, build, change_company, companies, export_csv, fetch_company,
                       fetch_prices, quote, read_json, search)

PORT = 8800
URL = f"http://127.0.0.1:{PORT}"
STATIC = Path(__file__).resolve().parent / "static"
CLOSE_AFTER = 15        # 화면이 모두 닫힌 뒤 꺼지기까지(초). 새로고침은 1~2초면 다시 붙는다
CLIENTS: set[queue.Queue] = set()
LAST_SEEN = [time.time() + 75]      # 처음 켤 때는 브라우저가 뜰 시간을 더 준다
JOBS: dict[tuple, dict] = {}
JLOCK = threading.Lock()
REFRESH = {"at": 0.0, "busy": False, "errors": {}}
mimetypes.add_type("font/woff2", ".woff2")


def tell(**msg):
    for c in list(CLIENTS):
        c.put(msg)


# ---------- 새 보고서 확인 ----------

def refresh_all(everything=False):
    """새 보고서는 앱을 켤 때 한 번만 모두 확인한다(everything).
    화면을 열 때는 아직 자료가 없거나 앞서 받지 못한 회사만 받는다."""
    with JLOCK:
        todo = companies() if everything else [c for c in companies() if REFRESH["errors"].get(c["code"]) or not build(c["code"])]
        if REFRESH["busy"] or not todo or (not everything and time.time() - REFRESH["at"] < 60):
            return
        REFRESH["busy"] = True

    def one(c):
        code, err = c["code"], None
        try:
            fetch_company(code)
        except (DartError, OSError, ValueError, KeyError) as e:
            err = str(e) if isinstance(e, DartError) else "DART 자료를 읽지 못했어요."
        try:
            if time.time() - read_json(RAW / f"{code}_주가.json", {}).get("checked", 0) > 1800:
                fetch_prices(code)
        except (DartError, OSError, ValueError) as e:
            err = err or f"주가: {e}"
        REFRESH["errors"][code] = err
        tell(t="data", code=code)

    try:
        with ThreadPoolExecutor(3) as ex:
            list(ex.map(one, todo))
        export_csv()
    finally:
        REFRESH.update(busy=False, at=time.time())


# ---------- 브리핑 ----------

def brief_state(code, y, q, start=False) -> dict:
    d = build(code)
    cell = next((x for x in d["quarters"][-8:] if (x["y"], x["q"]) == (y, q)), None) if d else None
    if not cell:
        return {"state": "none"}
    key = (code, y, q)
    latest = d["quarters"][-1] is cell
    with JLOCK:
        job = JOBS.get(key)
        if job and job["state"] == "working":
            return {"state": "working", "sec": int(time.time() - job["t"])}
        have = briefing.saved(code, y, q, cell["rcept"])
        if have and not (start and not have["reasons"]):
            return {"state": "done", "data": have}
        if job and job["state"] == "error" and not start:
            return {"state": "error", "msg": job["msg"]}
        if not (start or latest):
            return {"state": "none"}
        JOBS[key] = {"state": "working", "t": time.time()}

    def work():
        try:
            briefing.make(code, y, q)
            with JLOCK: JOBS.pop(key, None)
        except Exception as e:
            msg = str(e) if isinstance(e, briefing.BriefError) else "브리핑을 만들다가 문제가 생겼어요."
            with JLOCK: JOBS[key] = {"state": "error", "msg": msg}
        tell(t="brief", code=code, y=y, q=q)
    threading.Thread(target=work, daemon=True).start()
    return {"state": "working", "sec": 0}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send(self, body, ctype="application/json; charset=utf-8", status=200):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def local(self):    # 다른 웹사이트가 이 서버를 몰래 부르지 못하게
        ok = self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
        origin = self.headers.get("Origin")
        return ok and (origin is None or origin in (URL, f"http://localhost:{PORT}"))

    def do_GET(self):
        if not self.local():
            return self.send({}, status=403)
        u = urlsplit(self.path)
        qs = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/api/ping": return self.send({"app": "my-dart"})
            if u.path == "/api/events": return self.events()
            if u.path == "/api/companies":
                threading.Thread(target=refresh_all, daemon=True).start()
                return self.send(companies())
            if u.path == "/api/search":
                mine = {c["code"] for c in companies()}
                try:
                    return self.send([{**x, "have": x["code"] in mine} for x in search(qs.get("q", "")[:40])])
                except DartError as e:
                    return self.send({"error": str(e)}, status=502)
            if u.path == "/api/quote":
                code = qs.get("code", "")
                if code not in {c["code"] for c in companies()}: return self.send({}, status=404)
                try:
                    return self.send(quote(code))
                except DartError as e:
                    return self.send({"error": str(e)}, status=502)
            if u.path == "/api/company":
                code = qs.get("code", "")
                if code not in {c["code"] for c in companies()}: return self.send({}, status=404)
                d = build(code) or {"code": code, "quarters": [], "prices": []}
                return self.send({**d, "error": REFRESH["errors"].get(code), "busy": REFRESH["busy"]})
            if u.path == "/api/brief": return self.brief(qs, False)
            f = STATIC / ("index.html" if u.path == "/" else u.path.removeprefix("/static/"))
            if f.resolve().is_relative_to(STATIC) and f.is_file():
                ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
                return self.send(f.read_bytes(), ctype + ("; charset=utf-8" if ctype.startswith("text") else ""))
            self.send({}, status=404)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        u = urlsplit(self.path)
        if not self.local():
            return self.send({}, status=403)
        if u.path == "/api/brief":
            return self.brief({k: v[0] for k, v in parse_qs(u.query).items()}, True)
        if u.path == "/api/companies":
            return self.edit_list()
        self.send({}, status=404)

    def edit_list(self):
        """관심 기업 추가(add), 삭제(remove), 이름 바꾸기(rename), 순서 바꾸기(move)."""
        try:
            m = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10_000)))
            action, code, name = str(m["action"]), str(m["code"]), str(m.get("name") or "")
            index = None if m.get("index") is None else int(m["index"])
        except (ValueError, KeyError, TypeError):
            return self.send({"error": "요청을 읽지 못했어요."}, status=400)
        note = None
        try:
            if action == "add":
                note = add_company(code, name[:20], index)
            else:
                change_company(action, code, name, index or 0)
        except DartError as e:
            return self.send({"error": str(e)}, status=409)
        except (OSError, ValueError, KeyError):
            return self.send({"error": "저장하지 못했어요. 잠시 뒤 다시 해 주세요."}, status=500)
        threading.Thread(target=export_csv, daemon=True).start()
        self.send({"list": companies(), "note": note})
        tell(t="companies")

    def brief(self, qs, start):
        try:
            code, y, q = qs["code"], int(qs["y"]), int(qs["q"])
        except (KeyError, ValueError):
            return self.send({}, status=400)
        if code not in {c["code"] for c in companies()}: return self.send({}, status=404)
        self.send(brief_state(code, y, q, start))

    def events(self):
        """열려 있는 화면마다 이 연결 하나를 유지한다. 끊기면 화면이 닫힌 것."""
        box: queue.Queue = queue.Queue()
        CLIENTS.add(box)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            while True:
                try:
                    msg = "data: " + json.dumps(box.get(timeout=2)) + "\n\n"
                except queue.Empty:
                    msg = ": .\n\n"
                self.wfile.write(msg.encode())
                self.wfile.flush()
        except OSError:
            pass
        finally:
            CLIENTS.discard(box)
            LAST_SEEN[0] = max(LAST_SEEN[0] if LAST_SEEN[0] < time.time() else 0, time.time())


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"


def serve():
    try:
        srv = Server(("127.0.0.1", PORT), Handler)
    except OSError:
        return      # 이미 켜져 있음

    def watch():
        while True:
            time.sleep(1)
            if not CLIENTS and time.time() - LAST_SEEN[0] > CLOSE_AFTER:
                briefing.stop_all()
                srv.shutdown()
                return
    threading.Thread(target=watch, daemon=True).start()
    threading.Thread(target=refresh_all, args=(True,), daemon=True).start()
    srv.serve_forever()
    os._exit(0)


def alive():
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return json.load(opener.open(URL + "/api/ping", timeout=2)).get("app") == "my-dart"
    except Exception:
        return False


def launch() -> bool:
    """더블클릭했을 때: 꺼져 있으면 켜고, 켜져 있으면 화면만 연다."""
    if not alive():
        kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
        subprocess.Popen([sys.executable, __file__, "--serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, cwd=Path(__file__).parent, **kw)
        for _ in range(60):
            if alive(): break
            time.sleep(0.25)
        else:
            return False
    webbrowser.open(URL)
    return True


if __name__ == "__main__":
    if "--serve" in sys.argv: serve()
    else: sys.exit(0 if launch() else 1)
