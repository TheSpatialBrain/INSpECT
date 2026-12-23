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
3. Open a [_VideoBase_ json file](#video_base) using the `Choose` button at the top of the window. Segments are shown in a random order, starting with the ones without annotations. To start with the segments that have some given labels instead, tick these labels before opening the file
4. Videos are autoplayed. Playback speed can be adjusted using the slider at bottom
5. Videos can be viewed frame by frame using the `Backward` and `Forward` buttons
6. One can scroll through clips using the `Previous` and `Next` buttons, or the left and right arrow keys. `Page Up` and `Page Down` change the camera
7. Checking / Unchecking the labels checkboxes will update the labels of the currently viewed video
8. Labels are stored in the `labels.json` file. They can be [edited](#label_edit) using the `Edit labels` button

Annotations are saved each time a label is checked or unchecked, in a new file next to the _VideoBase_ file: `<name>_<date>.json`. The original file is never modified. To resume the annotation, open the last saved file.

## Testing the GUI

An example video dataset for testing the ui is available [here](https://drive.google.com/drive/folders/1XJVYgZSXY3PVUDiT1vgqhJmSErdgJGaz?usp=sharing). Download the files in your local copy of INSpECT unzip the file and launch the gui using `uv run main.py`. Then, click on `choose` in the upper part of the window, and select the file `INSpECT_examples/schema.json`. 

After labeling multi-view video segments, a new json file with the labels will be saved in the same directory as the original `schema.json` file.

![UI example](INSpECT_ui.gif)



##  <a name="label_edit"></a> Editing labels

Labels are organized by categories. There are multiple categories, and multiple label per category.
All label editing happens in the dialog box opened by clicking on the `Edit labels` button.
* To rename a label choose the current name in the `Old label` combobox.
Set a new name below in the `Label` line. New name is set to all previous video labeled in the _VideoBase_ which is currently open, for all users. Other files are not updated.
* To generate a new label, leave the `Old label` selector empty. Set a new name.
* To create a new category, type its name in the `Category` field, and set the name of its first label.

The name of a label must be unique, over all the categories. To rename a category, edit the `labels.json` file.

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
    * "labels": list of str, one element per label.

Other fields can be added, they are kept when saving the annotations.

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
