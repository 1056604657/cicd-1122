set -eu
export npm_config_registry=https://packages.example.invalid/repository/npm/
export npm_config_update_notifier=false npm_config_fund=false npm_config_audit=false
export npm_config_userconfig=/dev/null
# npm ci honors project-level settings and absolute tarball URLs in a lock.
test ! -e .npmrc && test ! -e npm-shrinkwrap.json || exit 1
node <<'JS'
const fs = require("node:fs");
const lock = JSON.parse(fs.readFileSync("package-lock.json", "utf8"));
if (lock.lockfileVersion !== 3 || !lock.packages[""]) throw Error("require lockfile v3");
for (const [name, pkg] of Object.entries(lock.packages)) {
  if (!name) continue;
  const url = new URL(pkg.resolved);
  if (pkg.link || !url.href.startsWith(process.env.npm_config_registry)
      || url.href !== pkg.resolved || url.search || url.hash || /%/u.test(url.pathname)
      || !/^sha512-[A-Za-z0-9+/]{86}==$/.test(pkg.integrity)) {
    throw Error("require an internal tarball with sha512 integrity");
  }
}
JS
npm ci --ignore-scripts --no-audit
npm run lint
npm test
npm run build
test -s coverage/lcov.info
mkdir image
cp package*.json image/
mv dist image/
cd image
npm ci --omit=dev --ignore-scripts --no-audit --no-bin-links
