# Changes since the original repository

Starting from [rfayat/INSpECT@37a4183](https://github.com/rfayat/INSpECT/commit/37a4183). Existing annotation files (previously called _VideoBase_) can be used, after importing the labels.

## Format of the annotations
- **The labels are saved in the annotation file.** There is no `labels.json` file anymore: the labels of a new project are imported from a text file, a Word document or a Writer document.
- **Annotations are saved with their category**, e.g. `"Locomotion - Walking"` instead of `"Walking"`. The same label can be used in different categories. Existing files can still be opened: categories are added when an annotation is modified.
- **Annotations are saved in the file that is open**, instead of a new file for each session. Previous versions are kept in a hidden folder, `.annotation_history`.
- If the file was modified by someone else in the meantime, annotations are saved in another file.

## Annotations that could be lost or modified
- After adding or renaming a label, all boxes were unticked: ticking one then deleted the other annotations of the same category.
- Annotations made since the last change of snippet were lost when opening another file.
- After changing the username, ticking a label also attributed the labels of the previous user to the new one.
- Ticking a label duplicated the ones of previous sessions in the new session, and unticking a label only removed it from the first session.
- Annotations are saved at each click, instead of when changing snippet. A failed save is reported and does not damage the existing file. A message stays at the bottom of the window until the annotations can be saved again.
- Unknown fields of the JSON file are kept when saving.

## Videos
- Only the displayed camera is decoded, which makes the playback faster.
- Images are not flattened anymore when the window is narrow.
- Changing camera while the video is stopped updates the image.
- Videos are played at the speed of the recording. The slider goes from ×0.1 to ×4, relative to this speed, and a button goes back to the normal one.
- Moving the speed slider does not restart a stopped video.
- All the cameras can be displayed at once.
- Any number of cameras, instead of exactly 5. The tabs have the name of the cameras, from the names of the videos.
- Missing or corrupted videos are reported, and other snippets can still be annotated.
- Videos are always played entirely: `begin` and `end` are not used.
- The last frame of `.mp4`, `.mov`, `.mkv` and `.webm` videos is displayed, and the frames are the right ones when a video does not start at 0 or when its frame rate is not constant. `pims` is not used anymore.
- Relative paths are relative to the annotation file first.

## Interface
- A console displays what INSpECT does, below the videos.
- Annotation files can be created from a folder of snippets, whatever the names of the videos, and updated when snippets are added or moved.
- Previous versions of an annotation file can be restored.
- All the functions are in a menu, with keyboard shortcuts.
- Labels and categories can be added, renamed, moved and deleted in place, with `Edit labels`. Labels can be moved to another category. Annotations are updated.
- There are no labels when INSpECT is launched. They come from the annotation file, or from the document that was imported.
- An annotation file can not be created before the labels are defined.
- A different number of frames between the cameras of a snippet is reported.
- Labels can have keyboard shortcuts, which are different for each user and are saved in the annotation file.
- The users of the annotation file are listed. The user name is empty at launch, and is needed to create an annotation file and to annotate.
- Videos that are not found are listed when opening a file.
- The size of the videos can be changed.
- The number of labeled snippets, and the order in which snippets are shown, depend on the current user.
- Information such as the date or the subject can be read from the names of the snippets, whatever their pattern.
- The snippets and the cameras found in a folder are displayed before using it, with the missing videos. The camera can be anywhere in the names, if they are described with a table.
- Videos can be zoomed with the mouse wheel, and viewed frame by frame with `Ctrl` + left and right arrow keys.
- Labels are displayed as names that turn blue when they are selected, instead of check boxes.
- A warning is displayed when trying to go after the last snippet, or before the first one: an orange strip on the side of the video, and a message in the console.
- Annotations can be exported to a spreadsheet, with one row per snippet and one column per label, and warnings if some snippets have not been seen or have no label. The number of snippets with each label, and each combination of labels, can also be exported.
- Snippets are marked as seen by the current user when they are displayed for one second, once this user has selected a label or changed snippet. The ones without any label are then distinguished from the ones that remain to be annotated, in the counts, the filter and the exports.
- A single button plays and pauses the video, also with the space bar.
- The buttons for the previous and the next frame have symbols, around the play button.
- A bar displays the position in the snippet. Click on it to go to another moment. It can be hidden with `View` > `Progress bar`.
- The last annotation files can be opened again from `File` > `Recent annotation files`.
- Long snippet names are shortened below the video, instead of making the window wider. The full name is displayed when the cursor is on it.
- The labels of a new project can be typed in INSpECT, instead of being imported from a document.
- Snippets can be filtered by labels, at any time. Previously, the ones with some given labels could be shown first, when opening a file.
- Empty labels are refused. Invalid files are reported.
- "Labeled / Total" (now "Seen / Total" and "Labeled / Total") is updated while annotating, and always counts all labeled snippets. A snippet with no label left counts as unlabeled.
- The window fits in smaller screens. Long labels are shortened, with the full name when the cursor is on them.
- Annotation files are opened from the menu. The location of the current one is displayed.
- User names are not case sensitive, and are saved in lower case.
- The first camera is selected when a file is opened, and `Ctrl+Tab` always changes camera.

## Installation
- PySide2 (discontinued) is replaced by PySide6, and pydantic 1 by pydantic 2. Python 3.10 or later is required.
- The installation uses uv, with locked versions of the dependencies.
- Unused dependencies are removed: pyqt5, moviepy, getpass4.
- Tests, and continuous integration on Linux, Windows and macOS.
