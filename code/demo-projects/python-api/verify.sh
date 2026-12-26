set -eu
python -m pip install --require-hashes -r dev.txt
ruff check demoapi.py test_api.py
ruff format --check demoapi.py test_api.py
python -m pytest --cov=demoapi --cov-report=xml --cov-fail-under=85 --junitxml=junit.xml
mkdir image
python -m pip wheel --no-deps --no-build-isolation -w image .
python -m pip download --only-binary=:all: --require-hashes -r requirements.txt -d image
cp requirements.txt image/
