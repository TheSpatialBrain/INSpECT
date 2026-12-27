"""
Check of a package: does it contain everything that INSpECT needs?

This becomes a second program in the package, which uses the same files as INSpECT:

    INSpECT-check <folder of the examples>

It creates an annotation file in this folder, plays the videos, selects a label and exports the
annotations. Any problem stops it with an error.
"""
import json
import sys
import tempfile
from pathlib import Path
from PySide6 import QtCore, QtWidgets
from core import about
from core.export import export_annotations
from core.label_import import read_labels
from core.snippets import read_snippets, write_annotation_file
from gui.ui import UI

USER = 'package check'


def wait(milliseconds: int):
    """Let the interface work during this time."""
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(milliseconds, loop.quit)
    loop.exec()


def check(examples: Path, folder: Path):
    """Use the main functions of INSpECT. folder: for the files which are only for this check."""
    # Not the preferences of the person who makes the package
    QtCore.QSettings.setPath(QtCore.QSettings.IniFormat, QtCore.QSettings.UserScope, str(folder))
    app = QtWidgets.QApplication(sys.argv[:1])
    window = UI()
    assert not window.windowIcon().pixmap(32).isNull(), 'No icon'
    assert about.get_version() and about.get_authors(), 'No version, or no authors'
    labels = read_labels(examples / 'labels.docx')
    path = write_annotation_file(read_snippets(examples / 'snippets'), labels,
                                 examples / 'check.json', overwrite=True)
    window.open_file(str(path))
    assert window.project.vb is not None, 'The annotation file was not opened'
    window.user_cb.setEditText(USER)
    window.user_confirmed()
    assert window.video_reader.n_frames > 0, 'The videos were not opened'
    positions = []
    window.video_reader.position_changed.connect(lambda *args: positions.append(args))
    wait(2000)
    assert len(positions) > 10, 'The videos are not played'
    button = next(iter(next(iter(window.panel.groups.values())).buttons.values()))
    button.click()
    spreadsheet = folder / 'export.xlsx'
    export_annotations(window.project.vb, USER, spreadsheet)
    assert spreadsheet.stat().st_size > 0, 'Nothing was exported'
    window.close()
    segments = json.loads(Path(path).read_text(encoding='utf-8'))['segments']
    saved = [an['labels'] for seg in segments for an in seg['annotations'] if an['user'] == USER]
    assert any(saved), 'The label was not saved'
    print(f'INSpECT {about.get_version()} works, with {app.platformName()}: '
          f'{len(positions)} images displayed, label saved: {saved}')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1]).resolve(), Path(tmp))
