#!/usr/bin/env bash
# AX-QA Platform 오프라인(폐쇄망) 설치 — Linux
# 사용: sudo ./install.sh [설치경로=/opt/axqa] [데이터경로=/var/lib/axqa] [서비스계정=axqa]
# 전제: Python 3.10~3.13 (python3 -m venv 사용 가능). 인터넷 연결 불필요(wheels/ 폴더 사용).
set -euo pipefail
APP_DIR="${1:-/opt/axqa}"
DATA_DIR="${2:-/var/lib/axqa}"
SVC_USER="${3:-axqa}"
HERE="$(cd "$(dirname "$0")" && pwd)"
PY="${PYTHON:-python3}"

"$PY" -c 'import sys; assert sys.version_info >= (3, 10), "Python 3.10 이상이 필요합니다"'
echo "[1/5] 파일 복사 → $APP_DIR"
mkdir -p "$APP_DIR" "$DATA_DIR"
cp -r "$HERE/axqa" "$HERE/requirements.txt" "$HERE/requirements-ldap.txt" "$APP_DIR/"
[ -f "$HERE/VERSION" ] && cp "$HERE/VERSION" "$APP_DIR/"

echo "[2/5] 가상환경·의존성 설치(오프라인)"
"$PY" -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --no-index --find-links "$HERE/wheels" -r "$APP_DIR/requirements.txt" -r "$APP_DIR/requirements-ldap.txt"

echo "[3/5] 서비스 계정·권한"
id -u "$SVC_USER" >/dev/null 2>&1 || useradd --system --home "$DATA_DIR" --shell /usr/sbin/nologin "$SVC_USER"
mkdir -p "$DATA_DIR/workspace"
[ -f "$DATA_DIR/axqa.env" ] || cat > "$DATA_DIR/axqa.env" <<ENV
# AX-QA 설정 (docs/operations/configuration.md 참고)
AXQA_PORT=8080
AXQA_RUNNER_ALLOWED_ROOTS=$DATA_DIR/workspace
AXQA_ALLOW_EXTERNAL_LLM=false
ENV
chown -R "$SVC_USER" "$DATA_DIR"

echo "[4/5] DB 초기화"
sudo -u "$SVC_USER" AXQA_DATA_DIR="$DATA_DIR" "$APP_DIR/.venv/bin/python" -m axqa init

echo "[5/5] systemd 서비스 등록"
sed -e "s#__APP_DIR__#$APP_DIR#g" -e "s#__DATA_DIR__#$DATA_DIR#g" -e "s#__USER__#$SVC_USER#g" \
  "$HERE/deploy/systemd/axqa.service" > /etc/systemd/system/axqa.service
systemctl daemon-reload
systemctl enable --now axqa
echo
echo "설치 완료: http://<서버IP>:8080  (초기 관리자 비밀번호: $DATA_DIR/INITIAL_ADMIN_PASSWORD.txt)"
