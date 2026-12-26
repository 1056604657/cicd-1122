FROM ccr.example.invalid/platform/nginx:stable-alpine@sha256:83cc137be6094da4a311e2882a048eb15d463ff06250f4c05dd611d27468bdce
COPY --chown=10001:10001 nginx.conf /etc/nginx/nginx.conf
COPY --chown=10001:10001 dist/ /usr/share/nginx/html/
ARG REVISION
LABEL org.opencontainers.image.revision="${REVISION}"
USER 10001:10001
EXPOSE 8080
ENTRYPOINT ["nginx","-g","daemon off;"]
