FROM ccr.example.invalid/platform/node:22-bookworm-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e
WORKDIR /app
COPY --chown=10001:10001 dist/ dist/
COPY --chown=10001:10001 node_modules/ node_modules/
ARG REVISION
LABEL org.opencontainers.image.revision="${REVISION}"
ENV APP_REVISION=$REVISION NODE_ENV=production
USER 10001:10001
EXPOSE 8080
ENTRYPOINT ["node","dist/main.js"]
