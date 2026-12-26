FROM ccr.example.invalid/platform/python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
RUN --network=none --mount=type=bind,target=/wheels,source=. \
    python -m pip --disable-pip-version-check install --no-cache-dir --no-index --only-binary=:all: --find-links=/wheels --require-hashes -r /wheels/requirements.txt && \
    python -m pip --disable-pip-version-check install --no-cache-dir --no-index --no-deps /wheels/demoapi-*.whl
ARG REVISION
LABEL org.opencontainers.image.revision="${REVISION}"
ENV APP_REVISION=$REVISION PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 8080
ENTRYPOINT ["uvicorn","demoapi:app","--host","0.0.0.0","--port","8080","--no-proxy-headers","--no-server-header"]
