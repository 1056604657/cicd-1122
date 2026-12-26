set -eu
npm ci --ignore-scripts --no-audit
npm run lint
npm test
npm run build
mkdir image
cp package*.json image/
mv dist image/
cd image
npm ci --omit=dev --ignore-scripts --no-audit
