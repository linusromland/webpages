FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY public.py dashboard.py *.html favicon.ico ./
COPY static/ ./static/
COPY --chmod=755 entrypoint.sh /entrypoint.sh
USER 65532:65532
EXPOSE 80
ENTRYPOINT ["/entrypoint.sh"]
