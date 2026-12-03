# 설치 가이드

## 요구 사항
| 항목 | 최소 | 권장 |
|---|---|---|
| OS | Linux(x86_64, glibc 2.17+) 또는 Windows Server 2016+/Windows 10+ | RHEL/Rocky 8+, Ubuntu 22.04+, Windows Server 2022 |
| Python | 3.10 | 3.12 |
| CPU/메모리 | 2 vCPU / 4 GB | 4 vCPU / 8 GB (러너 동시 실행 시 증설) |
| 디스크 | 20 GB | 증적·로그 보존량 + 50 GB |
| 네트워크 | 인터넷 불필요(폐쇄망) | 사용자 → 8080(또는 리버스 프록시 443) |

## A. 폐쇄망 오프라인 설치(권장)
1. 인터넷 PC 에서 GitHub Releases 의 `axqa-offline-<버전>-linux.zip`(또는 `-windows.zip`)과 `.sha256` 을 받는다.
2. 해시를 확인하고(`sha256sum -c`), 승인된 반입 절차로 서버에 복사한다.
3. Linux
   ```bash
   unzip axqa-offline-<버전>-linux.zip && cd axqa-offline-<버전>-linux
   sudo ./install.sh /opt/axqa /var/lib/axqa axqa
   sudo cat /var/lib/axqa/INITIAL_ADMIN_PASSWORD.txt
   ```
   systemd 서비스 `axqa` 로 등록되어 부팅 시 자동 실행된다(`systemctl status axqa`).
4. Windows (관리자 PowerShell)
   ```powershell
   Expand-Archive axqa-offline-<버전>-windows.zip -DestinationPath .
   cd axqa-offline-<버전>-windows
   Set-ExecutionPolicy -Scope Process Bypass
   .\install.ps1 -AppDir C:\axqa -DataDir C:\axqa-data -RegisterTask
   ```
5. 브라우저로 `http://<서버>:8080` 접속 → admin / 초기 비밀번호 → 비밀번호 변경.
6. 방화벽에서 8080(또는 프록시 포트)만 허용한다.

## B. Docker
```bash
docker load -i axqa-image-<버전>.tar.gz          # 폐쇄망 반입 시
docker run -d --name axqa -p 8080:8080 -v axqa-data:/data ghcr.io/jhisking/ax-qa:<버전>
docker exec axqa cat /data/INITIAL_ADMIN_PASSWORD.txt
```
또는 `deploy/compose/docker-compose.yml` 사용.

## C. 소스에서 실행(개발)
```bash
pip install -r requirements.txt
python -m axqa serve --port 8080
```

## HTTPS
AX-QA 는 HTTP 로 동작한다. 운영에서는 기관 표준 리버스 프록시(nginx, Apache, IIS ARR, WAF)에서 TLS 를 종료하고,
`AXQA_COOKIE_SECURE=true` 로 설정한다. 프록시 예(nginx):
```nginx
location / { proxy_pass http://127.0.0.1:8080; proxy_set_header Host $host; proxy_set_header X-Forwarded-For $remote_addr;
             client_max_body_size 200m; proxy_read_timeout 300s; }
```

## 업그레이드
1. `python -m axqa backup backup-<날짜>.zip` 으로 백업
2. 서비스 중지 → 새 버전 설치 스크립트 실행(같은 경로) → 서비스 시작. DB 마이그레이션은 시작 시 자동 적용된다.
