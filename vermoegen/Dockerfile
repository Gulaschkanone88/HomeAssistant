FROM python:3.13-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VERMOEGEN_DATEN=/data \
    VERMOEGEN_ERLAUBTE_IP=172.30.32.2

WORKDIR /opt/vermoegen
COPY requirements.txt .
RUN apk add --no-cache tzdata && pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY integration ./integration

CMD ["python", "-m", "app"]
