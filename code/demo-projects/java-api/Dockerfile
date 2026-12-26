FROM ccr.example.invalid/platform/eclipse-temurin:21-jre-jammy@sha256:c49679030e6d840bd2ec87f6f0fe4bef44f788db4b80128c2b09f71563aa1a7f
COPY --chown=10001:10001 app.jar /app.jar
ARG REVISION
LABEL org.opencontainers.image.revision="${REVISION}"
ENV APP_REVISION=$REVISION
USER 10001:10001
EXPOSE 8080
ENTRYPOINT ["java","-XX:MaxRAMPercentage=65","-jar","/app.jar"]
