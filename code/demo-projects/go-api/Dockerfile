FROM scratch
COPY --chmod=0555 api /api
ARG REVISION
LABEL org.opencontainers.image.revision="${REVISION}"
USER 10001:10001
EXPOSE 8080
ENTRYPOINT ["/api"]
