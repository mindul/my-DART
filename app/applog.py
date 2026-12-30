"""문제가 생겼을 때 원인을 찾기 위한 기록. data/오류기록.txt에 남기고, 커지면 오래된 것부터 지운다."""
from __future__ import annotations
import logging, re, threading
from logging.handlers import RotatingFileHandler

from dart_core import DATA

log = logging.getLogger("mydart")


class _Clean(logging.Formatter):
    def format(self, record):       # 인증키나 연결용 값처럼 보이는 긴 16진수는 남기지 않는다
        return re.sub(r"[0-9a-fA-F]{40,}", "(가림)", super().format(record))


def start():
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    log.propagate = False
    try:
        DATA.mkdir(exist_ok=True)
        h = RotatingFileHandler(DATA / "오류기록.txt", maxBytes=300_000, backupCount=1, encoding="utf-8")
    except OSError:
        h = logging.NullHandler()   # 기록을 못 해도 앱은 켜져야 한다
    h.setFormatter(_Clean("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    log.addHandler(h)
    threading.excepthook = lambda a: log.error("예상 못 한 문제", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
