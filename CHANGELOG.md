# Changes

## 2.0.0

First version of this repository. The original one is version 1.0.0. The changes are compared with [rfayat/INSpECT@37a4183](https://github.com/rfayat/INSpECT/commit/37a4183).

### If you used the original version

- **Your annotation files can still be used.** They were previously called _VideoBase_, and do not contain the list of labels: open the file, then [type or import the labels](docs/labels.md). There is no `labels.json` file anymore.
- **Annotations are saved with their category**, e.g. `"Locomotion - Walking"` instead of `"Walking"`. It is added to the existing annotations as soon as something is modified.
- **Annotations are saved in the file that is open**, instead of a new file for each session. Previous versions are kept in a hidden folder, `.annotation_history`, and can be restored.
- Python 3.10 or later is required. It is installed by [uv](README.md#installation), with all the dependencies.

### Problems that could modify or lose annotations

- After adding or renaming a label, all boxes were unticked: ticking one then deleted the other annotations of the same category.
- Annotations made since the last change of snippet were lost when opening another file.
- After changing the user name, ticking a label also attributed the labels of the previous user to the new one.
- Ticking a label duplicated the ones of previous sessions in the new session, and unticking a label only removed it from the first session.
- A failed save could damage the file. It is now reported until the annotations can be saved, and the file is left untouched.
- If someone else has modified the file in the meantime, annotations are saved in another file instead of replacing it.
- Unknown fields of the file were deleted when saving it.

### Installation

- On Windows and Linux, INSpECT can be downloaded as a program, without installing Python or using the terminal.

### Projects

- Annotation files are created from a folder of snippets, whatever the names of the videos, and can be updated when snippets are added or moved. The snippets and cameras that are found are displayed first, with the missing videos.
- The labels of a new project are typed in INSpECT, or imported from a text, Word or Writer document. They are saved in the annotation file.
- Labels and categories can be added, renamed, moved and deleted in place. Annotations are updated.
- The date, the subject... can be read from the names of the videos.
- The last annotation files can be opened again from the menu.
- Missing or corrupted videos are listed, as well as the snippets whose videos have different numbers of frames.

### Annotating

- Labels are names that turn blue, instead of check boxes. They can have keyboard shortcuts.
- Annotations are saved at each click.
- Several users can annotate the same file. Each of them has their own progress, order of the snippets and keyboard shortcuts. User names are not case sensitive.
- Snippets are marked as seen, to distinguish the ones without any label from the ones that remain to be annotated.
- Snippets can be filtered by labels at any time, and not only when opening a file.
- The annotations, and the number of snippets with each label, can be exported to a spreadsheet.

### Videos

- Any number of cameras, instead of exactly 5. All of them can be displayed at once.
- Videos are played at the speed of the recording, which can be changed from ×0.1 to ×4.
- A bar displays the position in the video, and gives access to any moment.
- Videos can be zoomed, and viewed frame by frame.
- The last frame of `.mp4`, `.mov`, `.mkv` and `.webm` videos is displayed. The frames are the right ones when a video does not start at 0, or when its frame rate is not constant.
- Images are not flattened anymore when the window is narrow.
- Playback is faster, as only the cameras on display are decoded.

### Interface

- All the functions are in a menu, with keyboard shortcuts.
- A console displays what INSpECT does.
- The window fits in smaller screens, and the size of the videos can be changed.

### Code

- PySide6 and pydantic 2 replace PySide2 and pydantic 1. PyAV reads the videos, instead of pims.
- Unused dependencies are removed: pyqt5, moviepy, getpass4.
- Tests, run on Linux, Windows and macOS.
