set -eu
export npm_config_registry=https://packages.example.invalid/repository/npm/
export npm_config_update_notifier=false npm_config_fund=false npm_config_audit=false
export npm_config_userconfig=/dev/null
npm ci --ignore-scripts --no-audit
npm run lint
npm test
npm run build
mkdir image
cp package*.json image/
mv dist image/
cd image
npm ci --omit=dev --ignore-scripts --no-audit
