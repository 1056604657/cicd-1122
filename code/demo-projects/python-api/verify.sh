set -eu
export PIP_CONFIG_FILE=/dev/null
index=https://packages.example.invalid/repository/pypi/simple/
python -m pip --isolated --disable-pip-version-check install --index-url "$index" --only-binary=:all: --require-hashes -r dev.txt
ruff check demoapi.py test_api.py
ruff format --check demoapi.py test_api.py
python -m pytest --cov=demoapi --cov-report=xml --cov-fail-under=85 --junitxml=junit.xml
mkdir image
python -m pip --isolated --disable-pip-version-check wheel --no-index --no-deps --no-build-isolation -w image .
python -m pip --isolated --disable-pip-version-check download --index-url "$index" --only-binary=:all: --require-hashes -r requirements.txt -d image
cp requirements.txt image/
