# INSpECT
[![DOI](https://zenodo.org/badge/825763459.svg)](https://zenodo.org/badge/latestdoi/825763459)

Interface for Navigating Spates of video Excerpts and Categorizing Them.

Jointly developed with [AquiNeuro](https://aquineuro.eu/en/team-en/) for the article [Fayat et al. 2024. (preprint)](https://www.biorxiv.org/content/10.1101/2024.09.20.613901v1), doi:[10.1101/2024.09.20.613901](https://doi.org/10.1101/2024.09.20.613901). If you use parts of this code in a scientific publication, please be kind enough to include a citation of the original publication.

This repository is a fork of [rfayat/INSpECT](https://github.com/rfayat/INSpECT), see the [changes](CHANGELOG.md).

## Installation
### 1. Install uv

[uv](https://docs.astral.sh/uv/) installs the dependencies of the application, and Python if needed. In a terminal:

* macOS and Linux:

  ```bash
  $ curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

* Windows (PowerShell):

  ```powershell
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  ```

Then, open a new terminal and check that `uv --version` displays a version number. Other ways to install uv, e.g. with Homebrew or WinGet, are listed in [its documentation](https://docs.astral.sh/uv/getting-started/installation/).

### 2. Linux only: install the Qt system library

On Debian / Ubuntu:

```bash
$ sudo apt install libxcb-cursor0
```

Without it, the application stops when it is launched, with this error:

```
qt.qpa.plugin: From 6.5.0, xcb-cursor0 or libxcb-cursor0 is needed to load the Qt xcb platform plugin.
qt.qpa.plugin: Could not load the Qt platform plugin "xcb" in "" even though it was found.
```

### 3. Download the repository

```bash
$ git clone https://github.com/TheSpatialBrain/INSpECT.git
$ cd INSpECT
```

### 4. Launch the application

From the INSpECT folder you can then launch the gui by running:

```bash
$ uv run main.py
```

The first launch takes longer and needs an internet connection: it downloads the dependencies in a `.venv` folder inside the repository. The versions are the ones of the `uv.lock` file.

By default the `labels.json` file in your local copy of the repository will be used to list available labels. Alternatively, you can provide the path to another label file as follows:

```bash
$ uv run main.py path/to/other_labels.json
```

## GUI use

1. Launch the gui as described above
2. Set a username if the automatically generated one is not valid. Only the labels of this user are displayed and edited
3. Open a [_VideoBase_ json file](#video_base) using the `Choose` button at the top of the window, or the [menu](#menu). Segments are shown in a random order, starting with the ones without annotations. To start with the segments that have some given labels instead, tick these labels before opening the file
4. Videos are autoplayed. Playback speed can be adjusted using the slider at bottom
5. Videos can be viewed frame by frame using the `Backward` and `Forward` buttons
6. One can scroll through clips using the `Previous` and `Next` buttons, or the left and right arrow keys. `Page Up` and `Page Down` change the camera
7. Checking / Unchecking the labels checkboxes will update the labels of the currently viewed video
8. The name of the label file in use is displayed above the labels. From the menu, you can [use another one](#label_files), from any folder, and [edit the labels](#label_edit)

Annotations are saved each time a label is checked or unchecked, in a new file next to the _VideoBase_ file: `<name>_<date>.json`. The original file is never modified. To resume the annotation, open the last saved file.

### <a name="menu"></a> Menu

The menu opens with the ☰ button, at the top left of the window:

| Function | Shortcut | |
|---|---|---|
| Open a video base file | `Ctrl+O` | Same as the `Choose` button |
| Load labels | `Ctrl+L` | [Use another label file](#label_files) |
| Import labels from a document | `Ctrl+I` | [Generate a label file](#label_files) from a text, Word or Writer document |
| Edit labels | `Ctrl+E` | [Add or rename labels, rename categories](#label_edit) |
| Help | `F1` | Open this page |
| Quit | `Ctrl+Q` | |

On macOS, use `Cmd` instead of `Ctrl`.

## Testing the GUI

An example video dataset for testing the ui is available [here](https://drive.google.com/drive/folders/1XJVYgZSXY3PVUDiT1vgqhJmSErdgJGaz?usp=sharing). Download the files in your local copy of INSpECT unzip the file and launch the gui using `uv run main.py`. Then, click on `choose` in the upper part of the window, and select the file `INSpECT_examples/schema.json`. 

After labeling multi-view video segments, a new json file with the labels will be saved in the same directory as the original `schema.json` file.

![UI example](INSpECT_ui.gif)



## <a name="label_files"></a> Label files

In the [menu](#menu):
* `Load labels` uses a label file (`.json`) located anywhere
* `Import labels from a document` generates a new label file from a text file (`.txt`), a Word document (`.docx`), or an OpenOffice / LibreOffice Writer document (`.odt`). You are asked where to save the label file, which is then loaded

Changing the label file does not modify the annotations. Labels which are not in the file in use are kept, but they are not displayed.

### Mandatory structure of the documents

In a **text file**, each category is on its own line, followed by its labels. Each label is on its own line and starts with a hyphen:

```
Category 1
- label 1
- label 2
Category 2
- label 3
- label 4
```

In a **Word or Writer document**, use a list with two levels, with bullets or numbers: categories are the items of the main list, and labels are the items of the sublists (press `Tab` at the beginning of an item to move it to a sublist). The document must not contain anything else, such as a title.

In all cases:
* A category must have at least one label, and a label must belong to a category
* The same label can be used in different categories, but not twice in the same one
* The name of a category must be unique
* Empty lines are ignored

If the structure is not valid, nothing is generated and the problems are listed with their location. The [examples](examples) folder contains a valid file in each format, which can be used as a template.

Label files can also be generated from Python, from the INSpECT folder (`uv run python`):

```python
from core.label_import import generate_labels_from_file

generate_labels_from_file('path/to/labels.docx')  # Creates path/to/labels.json
generate_labels_from_file('path/to/labels.docx', 'other/folder/my_labels.json')
```

An existing file is only replaced with `overwrite=True`.

##  <a name="label_edit"></a> Editing labels

Labels are organized by categories. There are multiple categories, and multiple label per category.
All label editing happens in the dialog box opened with `Edit labels`, in the [menu](#menu). Changes are saved in the label file in use.

In the `Add or rename a label` tab:
* To rename a label, choose its category, and its current name in the `Old label` combobox. Set a new name below in the `Label` line.
* To generate a new label, leave the `Old label` selector empty. Set a new name.
* To create a new category, type its name in the `Category` field, and set the name of its first label.

In the `Rename a category` tab, choose the category and set its new name.

The same label can be used in different categories, but not twice in the same one. The name of a category must be unique.

When a label or a category is renamed, all the annotations of the _VideoBase_ which is currently open are updated, for all users. **Other files are not updated**: they keep the previous name, and these annotations are not displayed anymore with the new label file. This is also what happens to all the files if you change a name directly in the label file, instead of using the interface.

##  <a name="video_base"></a> Structure of the Video Base JSON file

A _VideoBase_ file defines a set of video clips, plus its annotations and some metadata.
It is a JSON file with the following structure:
* Segments: list of video clips, and their metadata. Each segment is a dictionary with the following structure:
  * "subject": str, animal name
  * "date": str, date of recording
  * "session": str, session id,
  * "uid": str, some sort of unique identifier for this clip,
  * "folder": str, path the folder containing the videos. Used to find the files with a relative path.
  * "files": list of str, paths to the video clips of each camera. Relative paths are searched for from the current directory, `folder`, and the directory of the JSON file.
  * "frames": dict
    * "begin": int, first frame index
    * "end": int, index of the frame that follows the last one, i.e. the first frame of the next segment
  * "annotations": list of dicts
    * "user": str, username of the person annotating,
    * "date": str, date of annotations,
    * "labels": list of str, one element per label, including its category: `"category - label"`, e.g. `"Locomotion - Walking"`.

Other fields can be added, they are kept when saving the annotations.

In files from previous versions, labels are saved without their category. They can be opened, and the categories are added to the new file as soon as an annotation is modified, using the label file in use: load the right one before annotating. Labels which are not in this file, or which are in several of its categories, are kept as they are and are not displayed.

By default, the software works with different video clips, pre-cut: `end` is ignored and the videos are played until their end.
To work with long video files instead, and only play each segment from its `begin` frame until its `end` frame (excluded), use:

```bash
$ uv run main.py --use-frame-range
```

It can be slower, and going back and forth in a large video largely depends on the video format.

## Development

```bash
$ uv run pytest
$ uv run ruff check .
```

To update the dependencies, use `uv lock --upgrade`, run the tests and commit `uv.lock`.

## License

[MIT](LICENSE)
