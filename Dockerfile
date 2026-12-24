FROM python:3.13-slim
ENV VIRTUAL_ENV=/opt/venv PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PRODUCTION=true PORT=8000
WORKDIR /app
COPY requirements.lock .
RUN python -m venv /opt/venv && /opt/venv/bin/python -m pip install --no-cache-dir -r requirements.lock \
    && /opt/venv/bin/python -m pip check && useradd --system --uid 10001 --create-home twiggy
COPY alembic.ini .
COPY migrations/ migrations/
COPY twiggy/ twiggy/
COPY dataset_twiggy_genie_v1/restaurants.json dataset_twiggy_genie_v1/dishes.json dataset_twiggy_genie_v1/
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ['PORT']+'/ready',timeout=7)"
CMD ["sh","-c","export MCP_URL=${MCP_URL:-http://127.0.0.1:${PORT}/mcp}; exec python -m uvicorn twiggy.api:app --host 0.0.0.0 --port \"$PORT\" --workers 1 --no-access-log"]
