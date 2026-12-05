import re
import tomllib
from pathlib import Path

import meanbb

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def _project_metadata() -> dict[str, object]:
    return tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]


def test_package_version_matches_project_metadata() -> None:
    assert _project_metadata()["version"] == meanbb.__version__


def test_version_is_a_prerelease() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+(a|b|rc)\d+", meanbb.__version__)


def test_console_script_and_supported_python_range_are_declared() -> None:
    project = _project_metadata()

    assert project["scripts"] == {"meanbb": "meanbb.cli:main"}
    assert project["requires-python"] == ">=3.11,<3.14"
    assert {
        f"Programming Language :: Python :: 3.{minor}" for minor in (11, 12, 13)
    } <= set(project["classifiers"])
