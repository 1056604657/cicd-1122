set -eu
export PIP_CONFIG_FILE=/dev/null
# Require compiled hash locks. Disallow direct URLs, nested files and extra indexes.
python -IS <<'PYTHON'
import re
from pathlib import Path
for name in ("dev.txt", "requirements.txt"):
    for line in Path(name).read_text().splitlines():
        text = line.strip().removesuffix(chr(92)).strip()
        if text and not text.startswith("#") and not re.fullmatch(
            r"[A-Za-z0-9_.-]+==[A-Za-z0-9_.+-]+|--hash=sha256:[a-f0-9]{64}", text
        ):
            raise ValueError("unexpected dependency directive in " + name)
PYTHON
index=https://packages.example.invalid/repository/pypi/simple/
python -I -m pip --isolated --disable-pip-version-check install --index-url "$index" --only-binary=:all: --require-hashes -r dev.txt
ruff check demoapi.py test_api.py
ruff format --check demoapi.py test_api.py
python -m pytest --cov=demoapi --cov-report=xml --cov-fail-under=85 --junitxml=junit.xml
mkdir image
python -I -m pip --isolated --disable-pip-version-check wheel --no-index --no-deps --no-build-isolation -w image .
python -I -m pip --isolated --disable-pip-version-check download --index-url "$index" --only-binary=:all: --require-hashes -r requirements.txt -d image
cp requirements.txt image/
