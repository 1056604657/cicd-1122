set -eu
mvn -B -ntp clean verify
mkdir image
cp target/app.jar image/
