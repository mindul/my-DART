"""같은 무선랜의 휴대폰에서 보기: 처음 한 번 번호(또는 QR)로 확인한 기기만 들여보낸다."""
from __future__ import annotations
import hmac, ipaddress, os, re, secrets, socket, threading, time

from dart_core import DATA, read_json, save_json

FILE = DATA / "휴대폰.json"         # 저장소에 올라가지 않는다
COOKIE = "mydart"
WINDOW, PER_IP, IN_ALL = 600, 5, 30     # 10분 동안 한 기기 5번, 모두 합쳐 30번까지만 틀릴 수 있다
FAILS: list[tuple[float, str]] = []
LOCK = threading.Lock()


def secret() -> dict:
    with LOCK:
        d = read_json(FILE, {})
        if not (isinstance(d, dict) and re.fullmatch(r"\d{6}", str(d.get("code"))) and len(str(d.get("token"))) >= 32):
            d = {"code": f"{secrets.randbelow(10**6):06d}", "token": secrets.token_hex(24)}
            save_json(FILE, d)
            os.chmod(FILE, 0o600)
        return d


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8", "replace"), b.encode())


def known(cookie_header: str) -> bool:
    m = re.search(rf"(?:^|;\s*){COOKIE}=([0-9a-f]+)", cookie_header or "")
    return bool(m) and _same(m.group(1), secret()["token"])


def try_code(code: str, ip: str) -> str:
    """'ok', 'wrong', 'wait' 가운데 하나."""
    right = secret()["code"]
    with LOCK:
        now = time.time()
        FAILS[:] = [f for f in FAILS if now - f[0] < WINDOW]
        if len(FAILS) >= IN_ALL or sum(f[1] == ip for f in FAILS) >= PER_IP:
            return "wait"
        if _same(re.sub(r"\s", "", code), right):
            return "ok"
        FAILS.append((now, ip))
        return "wrong"


def at_home(ip: str) -> bool:
    """공유기 안쪽 주소인지. 인터넷에서 바로 들어오는 접속은 받지 않는다."""
    try:
        a = ipaddress.ip_address(ip)
        return a.is_private or a.is_loopback
    except ValueError:
        return False


def lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))     # 실제로 보내는 것은 없고, 밖으로 나갈 때 쓰는 내 주소만 알아낸다
        ip = s.getsockname()[0]
        return ip if at_home(ip) and not ip.startswith("127.") else ""
    except OSError:
        return ""
    finally:
        s.close()


def info(port: int) -> dict:
    """'컴퓨터이름.local' 주소는 쓰지 않는다. 없는 이름을 자기 서버로 돌리는 통신사가 있어 번호가 밖으로 샐 수 있다."""
    ip, code = lan_ip(), secret()["code"]
    if not ip:
        return {"error": "무선랜 주소를 찾지 못했어요. 이 컴퓨터가 와이파이에 연결돼 있는지 확인해 주세요."}
    url = f"http://{ip}:{port}"
    return {"url": url, "code": code, "qr": qr(f"{url}/p?c={code}")}


PAGE = """<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>나만의 DART</title>
<style>*{box-sizing:border-box;margin:0}body{font:16px/1.6 -apple-system,"Apple SD Gothic Neo",sans-serif;background:#0a0a0a;color:#fff;padding:56px 24px;word-break:keep-all}
main{max-width:360px;margin:auto}h1{font-size:26px;margin-bottom:22px}h1 b{color:#ff4b38}p{color:#c4c4c4}.bad{color:#ff8b7d;margin-top:14px}
input{width:100%;height:56px;margin:22px 0 10px;background:#1b1b1b;border:1px solid #5a5a5a;border-radius:0;color:#fff;font:700 26px/1 inherit;font-size:26px;letter-spacing:8px;text-align:center}
button{width:100%;height:52px;border:0;border-radius:0;background:#fff;color:#111;font:inherit;font-weight:700}</style></head><body><main><h1>MY <b>DART</b></h1>
<p>컴퓨터 화면 왼쪽 위의 ‘폰 연결’을 누르면 나오는 숫자 여섯 자리를 넣어 주세요. 이 기기에서는 처음 한 번만 하면 돼요.</p>
<form action="/p"><input name="c" inputmode="numeric" autocomplete="off" maxlength="6" aria-label="숫자 여섯 자리" required><button>연결</button></form>%s</main></body></html>"""
SAY = {"": "", "wrong": '<p class="bad" role="alert">숫자가 맞지 않아요. 다시 확인해 주세요.</p>',
       "wait": '<p class="bad" role="alert">여러 번 틀려서 잠시 막았어요. 10분 뒤에 다시 해 주세요.</p>'}


def page(state="") -> bytes:
    return PAGE.replace("%s", SAY[state]).encode()


# ---------- QR (버전 4, 오류 정정 L, 영문·숫자 78자까지) ----------

def _ecc(data: list[int], n=20) -> list[int]:
    exp, log, x = [0] * 512, [0] * 256, 1
    for i in range(255):
        exp[i], log[x] = x, i
        x = x << 1 ^ (0x11D if x & 128 else 0)
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    mul = lambda a, b: exp[log[a] + log[b]] if a and b else 0
    gen = [1]
    for i in range(n):
        gen = [a ^ b for a, b in zip(gen + [0], [0] + [mul(g, exp[i]) for g in gen])]
    rem = data + [0] * n
    for i in range(len(data)):
        k = rem[i]
        for j, g in enumerate(gen):
            rem[i + j] ^= mul(g, k)
    return rem[-n:]


def qr(text: str) -> list[str]:
    raw, size = text.encode("ascii"), 33
    assert len(raw) <= 78
    bits = "0100" + f"{len(raw):08b}" + "".join(f"{b:08b}" for b in raw) + "0000"
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [0xEC, 0x11] * 40
    data = data[:80]
    stream = "".join(f"{b:08b}" for b in data + _ecc(data)) + "0" * 7
    m: list[list[int | None]] = [[None] * size for _ in range(size)]     # m[y][x]

    def block(cx, cy, r, dark):
        for y in range(cy - r, cy + r + 1):
            for x in range(cx - r, cx + r + 1):
                if 0 <= x < size and 0 <= y < size:
                    m[y][x] = int(dark(max(abs(x - cx), abs(y - cy))))
    for i in range(size):
        m[6][i] = m[i][6] = int(i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        block(cx, cy, 4, lambda d: d not in (2, 4))
    block(26, 26, 2, lambda d: d != 1)
    f = [0x77C4 >> i & 1 for i in range(15)]        # 오류 정정 L, 무늬 0번
    for i in range(15):
        a = (8, i) if i < 6 else (8, 7) if i == 6 else (8, 8) if i == 7 else (7, 8) if i == 8 else (14 - i, 8)
        b = (size - 1 - i, 8) if i < 8 else (8, size - 15 + i)
        for x, y in (a, b):
            m[y][x] = f[i]
    m[size - 8][8] = 1
    k, up = 0, True
    for right in (*range(size - 1, 6, -2), 5, 3, 1):
        for y in (range(size - 1, -1, -1) if up else range(size)):
            for x in (right, right - 1):
                if m[y][x] is None:
                    m[y][x] = int(stream[k]) ^ ((x + y) % 2 == 0)
                    k += 1
        up = not up
    return ["".join(map(str, r)) for r in m]
