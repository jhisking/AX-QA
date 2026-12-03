# AX-QA Platform 컨테이너 이미지 (플랫폼 + 내장 워커)
# 외부 도구 CLI(Playwright, k6, promptfoo 등)는 별도 러너 서버에 설치하거나 이 이미지를 확장해 사용한다.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    AXQA_DATA_DIR=/data AXQA_HOST=0.0.0.0 AXQA_PORT=8080

WORKDIR /app
COPY requirements.txt requirements-ldap.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-ldap.txt
COPY axqa ./axqa
COPY LICENSE README.md ./

RUN useradd --system --uid 10001 --home /app axqa && mkdir -p /data && chown axqa /data
USER axqa
VOLUME ["/data"]
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/readyz', timeout=4).status == 200 else 1)"
CMD ["python", "-m", "axqa", "serve"]
