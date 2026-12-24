"""Information about INSpECT. The version and the authors are only written in one place."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = 'https://github.com/TheSpatialBrain/INSpECT'
ARTICLE = 'https://doi.org/10.1101/2024.09.20.613901'


def find(pattern: str, file: str) -> str:
    match = re.search(pattern, (ROOT / file).read_text(encoding='utf-8'), re.MULTILINE)
    return '' if match is None else match[1]


def get_version() -> str:
    "Version of pyproject.toml, e.g. 1.0.0. Development versions end with .dev and a number"
    return find(r'^version = "(.+)"$', 'pyproject.toml')


def get_authors() -> str:
    return find(r'^Copyright \(c\) [\d-]+ (.+)$', 'LICENSE')


def is_released(version: str) -> bool:
    return 'dev' not in version
