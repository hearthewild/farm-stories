# Farm Stories engine in a container (docs/SELF-HOSTING.md). Build from the repository root:
#   docker build -f deploy/docker/Dockerfile -t farmstories-engine engine
# or use compose.yaml beside this file. The farm lives in a volume at /farm (farm.gpkg, farm.media; never the vault).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt boto3 \
 && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin farm \
 && mkdir -p /farm && chown 10001:10001 /farm

COPY farmstories /app/farmstories
WORKDIR /app
USER 10001

VOLUME ["/farm"]
EXPOSE 8788
HEALTHCHECK --interval=60s --timeout=10s --start-period=60s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8788/sync/hello', timeout=8)"

# --remote: behind a proxy nothing counts as "this computer" (no vault, no undo list), and the jobs that need the
# farm's own network wait for the laptop. 0.0.0.0 inside the container; publish it on 127.0.0.1 only (compose.yaml).
CMD ["python", "-m", "farmstories", "serve", "/farm/farm.gpkg", "--host", "0.0.0.0", "--port", "8788", "--remote"]
