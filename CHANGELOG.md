# Changes since the original repository

Starting from [rfayat/INSpECT@37a4183](https://github.com/rfayat/INSpECT/commit/37a4183). Existing _VideoBase_ and label files can be used as they are.

## Format of the annotations
- **Annotations are saved with their category**, e.g. `"Locomotion - Walking"` instead of `"Walking"`. The same label can be used in different categories. Existing files can still be opened: categories are added to the new file when an annotation is modified.

## Annotations that could be lost or modified
- After adding or renaming a label, all boxes were unticked: ticking one then deleted the other annotations of the same category.
- Annotations made since the last change of segment were lost when opening another file.
- After changing the username, ticking a label also attributed the labels of the previous user to the new one.
- Ticking a label duplicated the ones of previous sessions in the new session, and unticking a label only removed it from the first session.
- Annotations are saved at each click, instead of when changing segment. A failed save is reported and does not damage the existing file.
- Unknown fields of the JSON file are kept when saving.
- Opening the same file twice does not overwrite the first annotations.

## Videos
- Only the displayed camera is decoded, which makes the playback faster.
- Images are not flattened anymore when the window is narrow.
- Changing camera while the video is stopped updates the image.
- Moving the speed slider does not restart a stopped video.
- Any number of cameras, instead of exactly 5.
- Missing or corrupted videos are reported, and other segments can still be annotated.
- `--use-frame-range` plays the segments from their `begin` frame until their `end` frame, which is excluded. By default, `end` is still ignored.
- Relative paths can be relative to the JSON file.

## Interface
- The functions about labels are in a menu, with keyboard shortcuts.
- Categories can be renamed from the interface.
- Another label file can be loaded from the interface, from any folder.
- Label files can be generated from a text file, a Word document or a Writer document.
- Label files with empty names, or with the same label twice in a category, are refused.
- Empty labels are refused. Invalid files are reported.
- "Labeled / Total" is updated while annotating, and always counts all labeled segments. A segment with no label left counts as unlabeled.
- The window fits in smaller screens.
- A path can be typed in the file field.

## Installation
- PySide2 (discontinued) is replaced by PySide6, and pydantic 1 by pydantic 2. Python 3.10 or later is required.
- The installation uses uv, with locked versions of the dependencies.
- Unused dependencies are removed: pyqt5, moviepy, getpass4.
- Tests, and continuous integration on Linux, Windows and macOS.
