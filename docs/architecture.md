# Understanding the code

[← User guide](README.md)

This page is for people who want to modify INSpECT. See [Development](development.md) for the commands to run the tests.

- [The parts of the program](#the-parts-of-the-program)
- [Vocabulary](#vocabulary)
- [What happens when...](#what-happens-when)
- [Rules to follow](#rules-to-follow)
- [Where to start](#where-to-start)
- [Known limits](#known-limits)

## The parts of the program

INSpECT is written in Python. The interface uses [Qt](https://doc.qt.io/qtforpython-6/) (PySide6), the annotation file is described with [pydantic](https://docs.pydantic.dev), and the videos are read with [PyAV](https://pyav.basswood-io.com).

```mermaid
flowchart LR
    subgraph gui
        ui["ui.py<br>main window"]
        controls["controls.py<br>widgets and dialogs"]
        editor["label_editor.py<br>edition of the labels"]
    end
    subgraph core
        crud["crud.py<br>everything that is done<br>with the annotation file"]
        models["models.py<br>content of the<br>annotation file"]
        project["project.py<br>state of the work,<br>and saving"]
        order["order.py<br>order of the snippets,<br>position and filter"]
        reader["video_reader.py<br>plays the videos"]
        file["video_file.py<br>reads the images"]
        others["snippets.py, label_import.py<br>name_pattern.py, export.py"]
    end
    controls -- signals --> ui
    editor -- signals --> ui
    ui --> project
    ui --> crud
    project --> order
    project --> crud
    ui --> others
    ui --> reader
    order --> crud
    crud --> models
    others --> models
    reader --> file
```

| File | What it does |
|---|---|
| `main.py` | Launches the program |
| **`core/`** | **Everything that does not display anything** |
| `models.py` | Content of the annotation file: snippets, annotations, labels |
| `crud.py` | Reads, saves and modifies this content. History |
| `project.py` | State of the work: labels, open file, current snippet, changes to save |
| `order.py` | Order of the snippets, position of the current one, filter |
| `snippets.py` | Finds the snippets and the cameras in a folder, creates and updates the annotation file |
| `name_pattern.py` | Reads the date, the subject... in the names of the videos |
| `label_import.py` | Reads the labels of a text, Word or Writer document |
| `export.py` | Creates the spreadsheets |
| `video_file.py` | Gives the image number *n* of a video |
| `video_reader.py` | Plays the videos of a snippet together |
| `log.py` | Messages for the console |
| `about.py` | Version and authors |
| **`gui/`** | **The interface** |
| `ui.py` | Main window. Displays the project, and asks it to make the changes |
| `controls.py` | The other widgets and the dialogs |
| `label_editor.py` | Edition of the labels in the right panel |
| **`packaging/`** | Makes the program that can be downloaded, see [Development](development.md#making-the-packages) |
| **`tests/`** | One file per file of `core`, and `test_ui.py` for the whole interface |

`core` never uses `gui`. Its functions can be used in a script, without the interface.

## Vocabulary

Some names in the code are different from the ones of the interface:

| In the code | Meaning |
|---|---|
| segment, `seg` | A snippet. This is its name in the annotation file |
| `VideoBase`, `vb` | Content of an annotation file |
| `uid` | Name of a snippet |
| full label | `"category - label"`, e.g. `"Locomotion - Walking"`. This is how labels are saved in the annotations. In a `Category`, they are saved without the category |
| `c_...` | Current: `c_seg` is the current snippet |
| `ix` | Index |
| order | In which the snippets are displayed. It is random, and not the one of the file |
| version | Previous state of the annotation file, in the history |
| reading | One way to separate the snippets and the cameras in the names of the videos |
| `..._btn`, `..._lbl`, `..._le`, `..._cb`, `..._lyt` | Button, label (a text on the screen), line edit, combo box or check box, layout |

## What happens when...

### ...you click on a label

1. Qt changes the `LabelButton`, which turns blue. The `LabelPanel` emits the signal `label_toggled` with the full label
2. `UI.new_annotation` calls `Project.set_label`, which modifies the content of the file in memory, for the current user and the snippet on display
3. `UI.save_annotations` calls `Project.save`, which checks that nobody else has modified the file, saves the previous version in the history if this is the first change since the file was opened, and writes the whole file. The window then displays the errors, if there are any
4. `UI.update_counts` updates `Seen / Total` and `Labeled / Total`

A keyboard shortcut does the same, by clicking on the button.

### ...you open an annotation file

`UI.open_file` saves the previous one, and reads the new one with `Project.open`. If it is not valid, nothing changes. Otherwise, it displays the labels, chooses the order of the snippets and displays the first one.

### ...you change snippet

Everything goes through `UI.seg_ix`: giving it a new value displays the snippet. It is a position in `Project.order`, a `SnippetOrder`, which is the list of the snippets that can be displayed: the first ones are those that the user has not seen, and it is shorter if there is a filter. `UI.display_segment` then opens the videos and plays them.

After one second, `UI.snippet_seen` marks the snippet as seen, if the user has already done something with this file.

### ...a video is playing

A timer of the `VideoReader` goes to the next frame. It asks the `VideoFile` of the camera on display for the image, or all of them at the same time in `All cameras`. The images are sent with the signal `frame_ready` to `MultiVid`, which displays them.

`VideoFile` reads the time of all the frames when it opens a video. It can then find any frame exactly, which many libraries do not guarantee.

### ...you edit the labels

The `LabelEditor` only emits signals, such as `rename_label`. `UI.connect_label_editor` connects them to the functions of `crud.py`, through `UI.change_labels`, which makes the change with `Project.change_labels`, saves the file and updates the interface.

## Rules to follow

These rules prevent losing or mixing up annotations. Most of them were bugs at some point.

* **An annotation always goes to the snippet on display.** The snippet must not change when the user does something else, such as clicking elsewhere
* **Never replace a file without being able to go back**: use `crud.save_json`, which writes a temporary file first, and `Project.mark_changed(new_version=True)` for important changes
* **Never replace the work of someone else**: `Project.save` compares the file with its state when it was last read or saved
* **Only looking does not modify the file**
* **Finish changing the data before displaying a window.** While a message is on the screen, the rest of the interface still works: a timer can save the file, or the user field can lose the focus and change the order of the snippets
* **Rename labels everywhere**: annotations and shortcuts, for all the users. Use the functions of `crud.py`
* **Do not open windows from `core`**: a `Project` returns what happened or raises an error, and the window tells the user once everything is up to date
* **Do not modify the videos**
* **Accept the files of the first versions.** They have no list of labels, and their annotations have no category: see `crud.missing_categories`

About the code:

* The functions of `core` raise a `ValueError` or an `OSError` with a message for the user. The interface displays it with `UI.show_error`
* Use `log.info` and `log.warning` for the messages that do not need an answer
* Labels can contain `&`, that Qt uses for keyboard shortcuts: write `text.replace('&', '&&')` in buttons
* Each correction has a test that fails without it

## Where to start

**Adding a function to the menu**: add a line in `UI.create_menu`, and a function in `UI`. If it can not always be used, also complete `UI.update_controls`. Then document it in [Menu and keyboard shortcuts](shortcuts.md): a test checks it.

**Changing what is exported**: `annotation_table`, `label_counts` and `combination_counts`, in `core/export.py`, return simple tables.

**Accepting another type of document for the labels**: in `core/label_import.py`, write a function that returns the list of the `Item` of the document, and call it from `read_labels`.

**Accepting another format of video**: if PyAV can read it, add its extension to `VIDEO_SUFFIXES`, in `core/snippets.py`.

**Saving other information in the annotation file**: add an optional field in `core/models.py`, so that the existing files are still valid.

**Testing the interface**: the tests of `tests/test_ui.py` use the real window, without displaying it. The windows that wait for an answer have to be replaced with `monkeypatch`, otherwise the test never ends.

## Known limits

* The whole file is written at each click. This is not noticeable with 1,000 snippets, but takes about 0.2 s with 10,000 ones
* The annotations of all the users are in the same file, so two people can not work on it at the same time
* There is no function to cancel the last action, except restoring a previous version
