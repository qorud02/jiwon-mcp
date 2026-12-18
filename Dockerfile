# 보안 점검 대응: Alpine 기반(OS 패키지 최소) + 최신 보안 패치 적용
FROM python:3.12-alpine
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apk upgrade --no-cache && adduser -D -H runner
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip setuptools && pip install --no-cache-dir -r requirements.txt
COPY app ./app
USER runner
EXPOSE 8000
CMD ["sh","-c","uvicorn app.server:app --host 0.0.0.0 --port ${PORT:-8000}"]