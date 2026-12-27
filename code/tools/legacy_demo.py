"""Generate a separate Go demonstration for the reviewed configuration-layer profile.

Run only on the original code/ tree or its reviewed intranet.py output.
No registry, network, signing identity or production configuration is required.
"""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

SERVICE = Path("demo-projects/go-api")
TEMPLATES = Path("ci-templates")
PROFILE = TEMPLATES / "go-api.yml"
PINS = ("verify.sh", "Dockerfile", "Dockerfile.dockerignore")
STG = '{"environment":"stg"}'

LOADER = """package main

import (
	"encoding/json"
	"errors"
	"os"
)

func loadEnvironment(path string) (string, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return "", err
	}
	var cfg struct {
		Environment string
	}
	if json.Unmarshal(data, &cfg) != nil || cfg.Environment == "" {
		return "", errors.New("invalid application configuration")
	}
	return cfg.Environment, nil
}
"""

LOADER_TEST = """package main

import (
	"os"
	"path/filepath"
	"testing"
)

func TestConfiguration(t *testing.T) {
	path := filepath.Join(t.TempDir(), "config.json")
	if _, err := loadEnvironment(path); err == nil {
		t.Fatal("missing configuration accepted")
	}
	for _, input := range []string{"invalid", "{}", `{"environment":"stg"}`} {
		if err := os.WriteFile(path, []byte(input), 0600); err != nil {
			t.Fatal(err)
		}
		env, err := loadEnvironment(path)
		if input == `{"environment":"stg"}` {
			if err != nil || env != "stg" {
				t.Fatalf("environment: %q, %v", env, err)
			}
		} else if err == nil {
			t.Fatal("invalid configuration accepted")
		}
	}
}
"""


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError("unexpected demo source or template pin")
    return text.replace(old, new)


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def render(source, destination):
    source = source.resolve(strict=True)
    target = destination.absolute()
    if (
        target != target.resolve()
        or target.exists()
        or source in target.parents
        or Path(__file__).resolve().parents[1] in target.parents
    ):
        raise ValueError("use a fresh directory outside source")

    def read(path):
        file = source / path
        if file.resolve() != file or not file.is_file():
            raise ValueError("ordinary input files required")
        return file.read_bytes().decode("utf-8")

    policy = json.loads(read("release-management/bridge/legacy.example.json"))
    (rule,) = policy["files"]
    if rule["path"] != "/app/config.json" or rule["stg_sha256"] != sha(STG + "\n"):
        raise ValueError("incompatible legacy example")
    # Copy an explicit list, excluding local credentials and build outputs.
    names = (
        *PINS,
        "main.go",
        "main_test.go",
        "go.mod",
        "go.sum",
        ".gitignore",
        ".gitlab-ci.yml",
    )
    files = {name: read(SERVICE / name) for name in names}
    profile = read(PROFILE)
    original = {name: sha(files[name]) for name in PINS}
    files["config.go"] = LOADER
    files["config_test.go"] = LOADER_TEST
    main = replace(files["main.go"], '\t"os"\n', "")
    main = replace(main, "func router()", "func router(env string)")
    main = replace(main, 'os.Getenv("APP_ENV")', "env")
    files["main.go"] = replace(
        main,
        "if err := router().Run",
        """env, err := loadEnvironment("/app/config.json")
	if err != nil {
		log.Fatal(err)
	}
	if err := router(env).Run""",
    )
    files["main_test.go"] = replace(
        files["main_test.go"],
        't.Setenv("APP_ENV", "stg")\n\tr := router()',
        'r := router("stg")',
    )
    files[".gitlab-ci.yml"] = replace(
        files[".gitlab-ci.yml"],
        "delivery-lab/platform/ci-templates",
        "delivery-lab/platform/ci-templates-legacy",
    )
    files["verify.sh"] += f"""printf '%s\\n' '{STG}' > image/config.json\n"""
    files["Dockerfile"] = replace(
        files["Dockerfile"],
        "ARG REVISION",
        "COPY --chmod=0444 config.json /app/config.json\nARG REVISION",
    )
    files["Dockerfile.dockerignore"] += "!config.json\n"
    for name in PINS:
        profile = replace(
            profile, f"{original[name]}  {name}\n", f"{sha(files[name])}  {name}\n"
        )

    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        root = Path(temp)
        (root / SERVICE).mkdir(parents=True)
        (root / TEMPLATES).mkdir()
        for name, text in files.items():
            (root / SERVICE / name).write_bytes(text.encode("utf-8"))
        (root / PROFILE).write_text(profile, encoding="utf-8")
        (root / TEMPLATES / "common.yml").write_text(
            read(TEMPLATES / "common.yml"), encoding="utf-8"
        )
        root.rename(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    render(args.source, args.out)
    print("Review the generated demo and its separate template project:", args.out)
