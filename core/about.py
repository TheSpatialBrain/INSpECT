"""Information about INSpECT. The version and the authors are only written in one place."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = 'https://github.com/TheSpatialBrain/INSpECT'
ARTICLE_DOI = '10.1371/journal.pbio.3003431'


def find(pattern: str, file: str) -> str:
    """Text captured by a regular expression in a file of the repository. Empty if there is none."""
    match = re.search(pattern, (ROOT / file).read_text(encoding='utf-8'), re.MULTILINE)
    return '' if match is None else match[1]


def get_version() -> str:
    """Version of pyproject.toml, e.g. 1.0.0. Development versions end with .dev and a number"""
    return find(r'^version = "(.+)"$', 'pyproject.toml')


def get_authors() -> str:
    """Names in the first line of the license."""
    return find(r'^Copyright \(c\) [\d-]+ (.+)$', 'LICENSE')


def is_released(version: str) -> bool:
    """Development versions have a number such as 1.0.0.dev0."""
    return 'dev' not in version
