import re
from pathlib import Path
import pytest
from PySide6 import QtWidgets
from gui.ui import HELP_URL, UI

ROOT = Path(__file__).parents[1]
PAGES = [ROOT / 'README.md', ROOT / 'CHANGELOG.md', *sorted((ROOT / 'docs').glob('*.md'))]


def anchors(page: Path):
    "Names that GitHub gives to the titles"
    text = re.sub(r'```.*?```', '', page.read_text(encoding='utf-8'), flags=re.DOTALL)
    titles = re.findall(r'^#+ (.+)$', text, flags=re.MULTILINE)
    return {re.sub(r'[^\w\- ]', '', title.lower()).replace(' ', '-') for title in titles}


@pytest.mark.parametrize('page', PAGES, ids=lambda page: page.name)
def test_links(page):
    text = page.read_text(encoding='utf-8')
    links = re.findall(r'\]\(([^)\s]+)\)', text) + re.findall(r'src="([^"]+)"', text)
    for link in links:
        if link.startswith('http'):
            continue
        file, _, anchor = link.partition('#')
        target = (page.parent / file).resolve() if file else page
        assert target.exists(), link
        assert not anchor or anchor in anchors(target), link


def test_every_page_is_in_the_guide():
    pages = {page.name for page in (ROOT / 'docs').glob('*.md')} - {'README.md'}
    for index in ('README.md', 'docs/README.md'):
        linked = set(re.findall(r'\((?:docs/)?(\w+\.md)\)', (ROOT / index).read_text('utf-8')))
        assert pages <= linked
    assert HELP_URL.endswith('/docs/README.md')


def test_the_whole_menu_is_documented(qtbot):
    ui = UI()
    qtbot.addWidget(ui)
    text = (ROOT / 'docs' / 'shortcuts.md').read_text(encoding='utf-8')
    rows = dict(re.findall(r'^\| (?:\*\*\w+\*\*)? ?\| ([^|]+) \| ([^|]*?) ?\|', text, re.MULTILINE))
    for menu in ui.menu_bar.findChildren(QtWidgets.QMenu):
        for action in menu.actions():
            name = re.sub(r'\.\.\.$| \(.*\)$', '', action.text().replace('&', ''))
            if name and not action.isSeparator():
                assert rows[name].strip('` ') == action.shortcut().toString(), name
