FROM python:3.12-slim@sha256:4840d514c583a4d3d8cad3940e68dee6f0f6f3635c12fcd0a3d74c21a5b93a54
WORKDIR /opt/metamemory
COPY metamemory/deploy/requirements.lock /opt/requirements.lock
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir --require-hashes -r /opt/requirements.lock \
    && groupadd --gid 10001 metamemory \
    && useradd --uid 10001 --gid 10001 --no-create-home metamemory \
    && mkdir -p /var/lib/metamemory \
    && chown 10001:10001 /var/lib/metamemory
COPY metamemory/src ./src
COPY metamemory/api ./api
COPY metamemory/schemas ./schemas
COPY metamemory/migrations ./migrations
COPY metamemory/flows ./flows
COPY metamemory/contracts ./contracts
COPY metamemory/bootstrap.py ./bootstrap.py
COPY metamemory/deploy/healthcheck.py ./healthcheck.py
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 METAMEMORY_STORAGE_DATA_DIR=/var/lib/metamemory
USER 10001:10001
EXPOSE 8000
ENTRYPOINT ["python", "/opt/metamemory/bootstrap.py"]
CMD ["--role", "api", "--host", "0.0.0.0"]
