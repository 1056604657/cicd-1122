set -eu
test ! -e .mvn
mvn -B -DfailIfNoTests=true -ntp -C -s ci-settings.xml clean verify
test -s target/site/jacoco/jacoco.xml
mkdir image
cp target/app.jar image/
