set -eu
npm ci --ignore-scripts --no-audit
npm test
npm run build
mkdir image
mv dist image/
printf '%s' "$CI_COMMIT_SHA" > image/dist/version
cp nginx.conf image/
