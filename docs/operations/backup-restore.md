# 백업·복구

```bash
# 서버 실행 중에도 일관된 백업(SQLite 온라인 백업 + 증적 + 키)
python -m axqa --data-dir /var/lib/axqa backup /backup/axqa-$(date +%F).zip

# 복구(서버 중지 후)
systemctl stop axqa
python -m axqa --data-dir /var/lib/axqa restore /backup/axqa-2026-12-03.zip --force
systemctl start axqa
python -m axqa --data-dir /var/lib/axqa verify-audit   # 감사 로그 무결성 확인
```
- 백업 파일에는 `master.key` 가 포함된다. 백업 매체 접근을 통제하고 암호화된 저장소에 보관한다(명세 12.1 백업 암호화).
- 권장: 매일 백업, 30일 보관, 분기별 복구 리허설(별도 서버에 restore 후 로그인·보고서 다운로드 확인).
- cron 예: `0 2 * * * axqa /opt/axqa/.venv/bin/python -m axqa --data-dir /var/lib/axqa backup /backup/axqa-$(date +\%F).zip`
