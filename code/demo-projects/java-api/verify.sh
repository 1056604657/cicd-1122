set -eu
mvn -B -ntp -C -s ci-settings.xml clean verify
mkdir image
cp target/app.jar image/
