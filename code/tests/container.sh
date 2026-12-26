#!/bin/sh
# Run from a verified demo directory on an isolated test host only.
set -eu
: "${CI_COMMIT_SHA:?set the same build revision used by verify.sh}"
printf '%s\n' "$CI_COMMIT_SHA" | grep -Eq '^[a-f0-9]{40}$'
image="lab-$(basename "$PWD"):$CI_COMMIT_SHA"
docker build --network=none --build-arg "REVISION=$CI_COMMIT_SHA" -t "$image" -f Dockerfile image
test "$(docker image inspect --format '{{.Config.User}}' "$image")" = "10001:10001"
test "$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image")" = "$CI_COMMIT_SHA"
id=$(docker run -d --read-only --tmpfs /tmp:rw,nosuid,nodev,size=128m \
    --cap-drop ALL --security-opt=no-new-privileges -u 10001:10001 \
    -e APP_ENV=stg -p 127.0.0.1::8080 "$image")
trap 'docker rm -f "$id" >/dev/null || true' EXIT
port=$(docker inspect -f '{{(index (index .NetworkSettings.Ports "8080/tcp") 0).HostPort}}' "$id")
test -n "$port"
url=http://127.0.0.1:$port
for i in $(seq 1 120); do
    if curl --connect-timeout 2 --max-time 5 --noproxy '*' -fs "$url/readyz" >/dev/null; then break; fi
    sleep 1
done
curl --connect-timeout 2 --max-time 5 --noproxy '*' -fs "$url/healthz" | grep -qx ok
test "$(curl --connect-timeout 2 --max-time 5 --noproxy '*' -fs "$url/version")" = "$CI_COMMIT_SHA"
curl --connect-timeout 2 --max-time 5 --noproxy '*' -fs "$url/readyz" >/dev/null
curl --connect-timeout 2 --max-time 5 --noproxy '*' -fs "$url/" | grep -Eq 'stg|交付验证台'
echo "SMOKE PASSED $image"
