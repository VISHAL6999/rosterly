FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ROSTERLY_MODE=production ROSTERLY_DATABASE=/data/registry.sqlite3
WORKDIR /app
COPY requirements.txt ./
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r requirements.txt && groupadd --gid 10001 rosterly && useradd --uid 10001 --gid rosterly --no-create-home rosterly && mkdir /data && chown rosterly:rosterly /data
COPY --chown=rosterly:rosterly rosterly ./rosterly
COPY --chown=rosterly:rosterly web ./web
COPY --chown=rosterly:rosterly server.py manage.py ./
USER rosterly
VOLUME /data
EXPOSE 8787
CMD ["python", "server.py", "--no-browser"]
