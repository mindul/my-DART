#!/bin/bash
# 더블클릭하면 서버를 켜고 브라우저를 연다. 이미 켜져 있으면 화면만 연다.
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
ROOT="$(cd "$(dirname "$0")" && pwd)"
fail() { echo; echo "$1"; echo; read -n 1 -s -r -p "아무 키나 누르면 끝납니다."; echo; exit 1; }

[ -f "$ROOT/app/server.py" ] || fail "이 파일은 my-DART 폴더 안에 두고 눌러 주세요."

PY=""
for p in /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
  [ -x "$p" ] && PY="$p" && break
done
if [ -z "$PY" ] && xcode-select -p >/dev/null 2>&1; then PY=/usr/bin/python3; fi
[ -n "$PY" ] || fail "파이썬이 필요해요. python.org에서 설치한 뒤 다시 눌러 주세요."

echo "나만의 DART를 켜는 중..."
"$PY" "$ROOT/app/server.py" || fail "앱을 켜지 못했어요. 다른 프로그램이 8800번 주소를 쓰고 있을 수 있어요. 자세한 원인은 data/오류기록.txt에 있어요."
echo "켜졌어요: http://127.0.0.1:8800"
echo "이 창은 닫아도 됩니다. 대시보드 탭을 모두 닫으면 서버도 잠시 뒤 꺼져요."
