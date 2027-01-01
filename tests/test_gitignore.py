"The videos and annotations of real experiments must not be added to the repository by mistake"
import shutil
import subprocess
from pathlib import Path
import pytest
from core.snippets import VIDEO_SUFFIXES

ROOT = Path(__file__).parents[1]
pytestmark = pytest.mark.skipif(shutil.which('git') is None or not (ROOT / '.git').exists(),
                                reason='INSpECT was not downloaded with Git')


def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True)


def is_ignored(path):
    "The file does not have to exist. --no-index: even if it is already in the repository"
    result = git('check-ignore', '--quiet', '--no-index', path)
    assert result.returncode in (0, 1), result.stderr
    return result.returncode == 0


@pytest.mark.parametrize('folder', ['', 'data/', 'examples/', 'examples/snippets/', 'my_project/'])
@pytest.mark.parametrize('suffix', VIDEO_SUFFIXES)
def test_videos(folder, suffix):
    assert is_ignored(f'{folder}20211213_rat1_cam1{suffix}')
    assert is_ignored(f'{folder}20211213_rat1_cam1{suffix.upper()}')


@pytest.mark.parametrize('path', [
    'data/notes.txt', 'annotations.json', 'my_project/snippets_annotations.json',
    'examples/snippets_annotations.json', 'my_project/annotations_me_counts.xlsx',
    'my_project/.annotation_history/annotations_2026_12_24-15_08_06.json',
    'my_project/.annotations_2026_12_24-15_08_06.json', 'my_project/.annotations_abc123.tmp',
])
def test_annotations(path):
    assert is_ignored(path)


def test_files_of_the_repository():
    "None of them is ignored: otherwise, a new version of it could be forgotten"
    assert git('ls-files', '--cached', '--ignored', '--exclude-standard').stdout == ''
    for path in ['core/new.py', 'docs/images/new.png', 'examples/labels.txt',
                 'examples/snippets/20260112_AM_toy1_trial01_front.mp4', 'packaging/INSpECT.spec']:
        assert not is_ignored(path)
