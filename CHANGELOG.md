# Changes since the original repository

Starting from [rfayat/INSpECT@37a4183](https://github.com/rfayat/INSpECT/commit/37a4183). Existing annotation files (previously called _VideoBase_) and labels files can be used as they are.

## Format of the annotations
- **Annotations are saved with their category**, e.g. `"Locomotion - Walking"` instead of `"Walking"`. The same label can be used in different categories. Existing files can still be opened: categories are added when an annotation is modified.
- **Annotations are saved in the file that is open**, instead of a new file for each session. Previous versions are kept in a history.
- If the file was modified by someone else in the meantime, annotations are saved in another file.

## Annotations that could be lost or modified
- After adding or renaming a label, all boxes were unticked: ticking one then deleted the other annotations of the same category.
- Annotations made since the last change of snippet were lost when opening another file.
- After changing the username, ticking a label also attributed the labels of the previous user to the new one.
- Ticking a label duplicated the ones of previous sessions in the new session, and unticking a label only removed it from the first session.
- Annotations are saved at each click, instead of when changing snippet. A failed save is reported and does not damage the existing file.
- Unknown fields of the JSON file are kept when saving.

## Videos
- Only the displayed camera is decoded, which makes the playback faster.
- Images are not flattened anymore when the window is narrow.
- Changing camera while the video is stopped updates the image.
- Moving the speed slider does not restart a stopped video.
- Any number of cameras, instead of exactly 5. The tabs have the name of the cameras, from the names of the videos.
- Missing or corrupted videos are reported, and other snippets can still be annotated.
- Videos are always played entirely: `begin` and `end` are not used.
- Relative paths are relative to the annotation file first.

## Interface
- A console displays what INSpECT does, below the videos.
- Annotation files can be created from a folder of snippets, whatever the names of the videos, and updated when snippets are added or moved.
- Previous versions of an annotation file can be restored.
- The functions about labels are in a menu, with keyboard shortcuts.
- Categories can be renamed from the interface.
- Another labels file can be loaded from the interface, from any folder.
- Labels files can be generated from a text file, a Word document or a Writer document.
- Labels files with empty names, or with the same label twice in a category, are refused.
- Empty labels are refused. Invalid files are reported.
- "Labeled / Total" is updated while annotating, and always counts all labeled snippets. A snippet with no label left counts as unlabeled.
- The window fits in smaller screens.
- A path can be typed in the file field.

## Installation
- PySide2 (discontinued) is replaced by PySide6, and pydantic 1 by pydantic 2. Python 3.10 or later is required.
- The installation uses uv, with locked versions of the dependencies.
- Unused dependencies are removed: pyqt5, moviepy, getpass4.
- Tests, and continuous integration on Linux, Windows and macOS.
