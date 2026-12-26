# INSpECT
[![DOI](https://zenodo.org/badge/825763459.svg)](https://zenodo.org/badge/latestdoi/825763459)

Interface for Navigating Spates of video Excerpts and Categorizing Them.

Jointly developed with [AquiNeuro](https://aquineuro.eu/en/team-en/) for the article Fayat et al., 2025, [DISSeCT: An unsupervised framework for high-resolution mapping of rodent behavior using inertial sensors](https://doi.org/10.1371/journal.pbio.3003431), PLOS Biology, doi:[10.1371/journal.pbio.3003431](https://doi.org/10.1371/journal.pbio.3003431). If you use parts of this code in a scientific publication, please be kind enough to include a citation of the original publication.

This repository is a fork of [rfayat/INSpECT](https://github.com/rfayat/INSpECT), see the [changes](CHANGELOG.md).

INSpECT helps you browse through a collection of short video scenes, filmed by one or several cameras, and lets you describe what happens in each of them by selecting labels. It was developed to help annotate segments clustered by [DISSeCT](https://github.com/TheSpatialBrain/DISSeCT-imu-python), and syllable instances isolated by [Keypoint MoSeq](https://github.com/dattalab/keypoint-moseq).

![INSpECT in use: selecting labels, zooming, displaying all the cameras and changing snippet](INSpECT_ui.gif)

## <a name="files"></a> What you need

To start a project, you need two things:

| Element | What it is |
|---|---|
| **[Snippets](#snippets)** | Short videos to annotate, already cut from your recordings, in the same folder. Each snippet has one video file per camera |
| **[List of labels](#labels)** | Text, Word or Writer document with the labels that you want to use, organized by categories, e.g. the label `Walking` in the category `Locomotion` |

From them, INSpECT creates the **[annotation file](#annotation_file)**. It contains everything: the labels, the list of the snippets, and the labels that each user gave to each snippet. This is the result of your work, and the only file that you open afterwards. The document with the labels is not needed anymore.

### <a name="organization"></a> Recommended organization

This is an example with 3 cameras:

```
my_project/
├── labels.txt
├── snippets/
│   ├── snippet1_1.avi
│   ├── snippet1_2.avi
│   ├── snippet1_3.avi
│   ├── snippet2_1.avi
│   ├── snippet2_2.avi
│   ├── snippet2_3.avi
│   ├── snippet3_1.avi
│   ├── snippet3_2.avi
│   ├── snippet3_3.avi
│   └── etc.
└── snippets_annotations.json      Created by INSpECT
```

We recommend to:

* **Use one folder per project**, with a subfolder that only contains the snippets
* **Name the videos `<snippet>_<camera>`**: a different name for each snippet, then the same camera names for all the snippets. `snippet1_left.avi` and `snippet1_right.avi` are even clearer than numbers
* **Keep the names short and easy to understand**, without elements that are the same for all the videos
* **Choose the names before starting**, and do not rename the videos afterwards: INSpECT uses their names to recognize them
* **Keep the annotation file next to the snippets folder**, which is the default. You can then move or copy the whole project to another place or computer

None of this is mandatory. The folders can have any name, the annotation file can be anywhere, and more complex names are accepted, see [Names of the videos](#names). The snippets in `data/snippets`, for example, have long names such as `20211213_AM-RF012-00-0275967-0276543-cam_02020172.avi`.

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

## Quick start

The repository includes 10 example snippets, in `data/snippets`. To try INSpECT with them, or with your own [snippets](#snippets):

1. Launch INSpECT: `uv run main.py`. Enter your name in `Current user`, at the top of the window. There are no labels yet, on the right
2. Type a few labels on the right, then click on `Use these labels`. Or click on `Import labels from a document`, and choose `examples/labels.txt`. The labels are displayed
3. In the menu, choose `File` > `New annotation file`. It is grayed out as long as there are no labels. Select the folder `data/snippets`, confirm that it contains 10 snippets from 6 cameras, then choose where to save the annotation file. The first snippet is displayed
4. Click on the labels that describe it: they turn blue. There is nothing to save: this is done at each click
5. Go to the next snippet with the `Next snippet` button or the right arrow key

To continue later, open the same annotation file with `File` > `Recent annotation files`, or `File` > `Open an annotation file`. It contains the labels, so there is no need to import them again.

## GUI use

1. Choose the `Current user`, at the top of the window. It is empty when INSpECT is launched, and you can not annotate without it. If there is only one user in the annotation file, this name is chosen when the file is opened. A name chosen in this way is not kept for another project. The list contains the users of the annotation file which is open: choose one, or enter a new name and press `Enter`. A snippet that this user has not seen yet is then displayed. Names are not case sensitive: they are always saved in lower case. Only the labels of this user are displayed, edited and counted in `Seen / Total` and `Labeled / Total`, so that several people can annotate the same snippets independently
2. Open an [annotation file](#annotation_file) with `File` > `Open an annotation file`, or import labels and create one. `Working on`, at the top of the window, displays its location. Snippets are shown in a random order, starting with the ones that the current user has not seen yet
3. Videos are played automatically, in a loop, at the speed at which they were recorded. Pause and play them with the button below the video (❚❚ or ▶), or with the space bar. Change the playback speed with the slider, from ×0.1 to ×4: it is relative to the speed of the recording, and also displayed in frames per second (fps). It is kept for the next snippets, until you click on `Normal speed`. To view a video frame by frame, use the ◀❚ and ❚▶ buttons on both sides of it, or `Ctrl` + left and right arrow keys (`Cmd` on macOS): this also pauses it. The light blue bar displays the position in the snippet: click on it, or drag the mouse, to go to another moment. The time under the cursor is displayed. Use `View` > `Progress bar`, or `Ctrl+K`, to hide it or to show it again
4. Each tab is a camera, named after the end of the video names. The last tab, `All cameras`, displays all of them at once: double-click on one to enlarge it. Change tab by clicking on a tab, with `Ctrl+Tab` and `Ctrl+Shift+Tab`, with `Page Up` and `Page Down`, or with `Alt+1`, `Alt+2`...
5. Zoom on a part of the video with the mouse wheel, up to ×20: what is under the cursor stays in place. Then drag the image to move it, and double-click to display the whole image again. The zoom is displayed in the corner, and is reset when you change snippet. There is no zoom in `All cameras`: double-click on a camera first
6. Select or unselect labels to annotate the snippet, with the mouse or with [keyboard shortcuts](#shortcuts). The selected ones are blue
7. <a name="seen"></a> There is nothing to do if none of the labels describe the snippet. A snippet is marked as **seen** by the current user when it is displayed for one second: it is then distinguished from the ones that remain to be annotated. This starts when you select a label or change snippet for the first time: the annotation file is not modified if you only open it to look at the first snippet. The last snippet is also marked when you try to go to the next one. `Seen / Total` displays your progress, and `Labeled / Total` how many of the snippets have labels
8. Change snippet with the `Previous snippet` and `Next snippet` buttons, or the left and right arrow keys. When there are no more snippets, or no more snippets that match the [filter](#filter), an orange strip appears on the side of the video (on the right after the last one, on the left before the first one) as long as the button or the key is held down, with a warning in the [console](#console)

The limit between the videos and the controls below them can be moved, to change the size of the videos.

### <a name="keys"></a> Keyboard and mouse

| Action | Keyboard | Mouse |
|---|---|---|
| Play or pause | Space bar | ▶ or ❚❚ button |
| Previous or next frame | `Ctrl` + left or right arrow | ◀❚ or ❚▶ button |
| Go to a moment of the snippet | | Click or drag on the light blue bar |
| Previous or next snippet | Left or right arrow | `Previous snippet`, `Next snippet` |
| Previous or next camera | `Page Up` or `Page Down`, `Ctrl+Shift+Tab` or `Ctrl+Tab` | Click on a tab |
| A given camera | `Alt+1`, `Alt+2`... | Click on its tab, or double-click on it in `All cameras` |
| Select or unselect a label | [The key that you chose](#shortcuts) | Click on the label |
| Show or hide the light blue bar | `Ctrl+K` | |
| Zoom | | Wheel |
| Move the zoomed image | | Drag it |
| Display the whole image | | Double-click on it |

On macOS, use `Cmd` instead of `Ctrl`, except with `Tab`. The functions of the menu also [have shortcuts](#menu).

If some videos of the annotation file are not found when it is opened, INSpECT displays a warning with their list. If they were moved, [update the file](#update).

### <a name="shortcuts"></a> Keyboard shortcuts of the labels

Labels can be selected and unselected with the keyboard. Use `Edit` > `Keyboard shortcuts`, click on a label, press the key of your choice, then click on `Save`. The key is displayed after the name of the label, e.g. `Walking  [W]`.

* Keys can be used alone, or with `Shift`. If a digit or a symbol needs `Shift` on your keyboard, only its name is displayed: `1`, and not `Shift+1`. Keys that are already used by INSpECT, such as the arrows, are refused
* If the key is already the shortcut of another label, INSpECT asks if you want to replace it
* Each user has their own shortcuts, saved in the annotation file. They are updated if you rename, move or delete a label
* While you type your user name, the keys are written in the field. Press `Enter` to use the shortcuts again

### <a name="filter"></a> Only displaying some snippets

To review some of the snippets, use `Tools` > `Filter snippets by labels`. Select one of the three buttons at the top, then click on labels:

| Button | Color |
|---|---|
| ✓ Must have this label | Green |
| ◆ Must have at least one of these labels | Blue |
| ✕ Must not have this label | Red |

A snippet is displayed if it meets all of these conditions. For example, with `Rearing_up` in green and `Sniffing_while_rearing` in red, you get the snippets with `Rearing_up`, but without `Sniffing_while_rearing`. Click again on a label to remove it from the filter. You can also choose the snippets that you have not [seen](#seen) yet, or the ones that you have seen and that have no label, e.g. to check them.

The number of matching snippets is displayed while you choose. If there are none, the filter can not be applied. Then, click on `Apply filter`:

* Only the matching snippets are then displayed with `Previous snippet` and `Next snippet`. The filter, and your position, are written below the videos
* Snippets that you have not seen yet do not have any label. They match a filter that only has red labels
* The filter uses the labels of the current user. It is removed if you change the user name
* If you unselect a label that is part of the filter, the snippet stays in the list until you apply a filter again
* Click on `Remove filter` to go back to all the snippets

### <a name="export"></a> Exporting the annotations

The `File` menu exports the annotations of the **current user** to a spreadsheet (`.xlsx`), which can be opened with Excel or LibreOffice, or read by Python, R or Matlab. To export the ones of someone else, change the `Current user` first. All the snippets are exported, even if there is a [filter](#filter).

`Export annotations`: one row per snippet, and one column per label, with 1 if the label is selected and 0 otherwise. Before the labels, the column `seen` is 1 if the user has [seen](#seen) the snippet. If it is 0, the snippet remains to be annotated: do not use the 0 of its labels. If there is information [read from the names](#name_pattern), it is placed before them. `(from the name)` is added to the fields called `snippet` or `seen`:

| snippet | subject | session | seen | Rearing - Initiation | Rearing - Rearing_up |
|---|---|---|---|---|---|
| 20211213_02_RF12-cam_ | RF12 | 02 | 1 | 1 | 1 |
| 20211214_01_RF13-cam_ | RF13 | 01 | 1 | 0 | 0 |
| 20211214_02_RF13-cam_ | RF13 | 02 | 0 | 0 | 0 |

Here, the user has seen the second snippet and did not select any label. The third one was not seen yet.

If the work is not finished, there are warnings below the table, after an empty row:

* `Warning: not all snippets have been seen (unseen = 1/3)`
* `Warning: not all snippets have labels (unlabelled = 2/3)`, which includes the unseen ones

If you read the file with a program, ignore these rows. For example, with Python: `df = pd.read_excel(path)`, then `df = df[df['seen'].notna()]`.

`Export counts`: two sheets, with numbers of snippets and percentages of the total number of snippets.

* `Labels`: snippets that have each label, alone or with other ones. A snippet with two labels is counted twice, so the sum can be more than 100%
* `Combinations`: snippets that have exactly these labels, and no other one, e.g. `Rearing - Initiation + Rearing - Rearing_up`. Each snippet is counted once, including `(no label)` for the ones that were seen, and `(not seen yet)`, so the sum is 100%

### Console

INSpECT writes what it does in the console, below the videos: files that are opened and saved in the history, number of snippets and cameras found in a folder... Warnings are in orange, and errors in red. The text can be selected and copied, e.g. to report a problem.

### <a name="menu"></a> Menu

The menu is at the top left of the window:

| Menu | Function | Shortcut | |
|---|---|---|---|
| **File** | Import labels from a document | `Ctrl+I` | [Define the labels](#labels) of a new project |
| | New annotation file | `Ctrl+N` | [Create an annotation file](#new_annotation_file) from a snippets folder, once there are labels |
| | Open an annotation file | `Ctrl+O` | Continue a project |
| | Recent annotation files | | Open again one of the last 10 annotation files. The list is specific to your account on this computer. `Clear this list` empties it, without deleting the files |
| | Export annotations | `Ctrl+A` | [Save a table](#export) of the snippets and of their labels |
| | Export counts | `Ctrl+C` | [Count the snippets](#export) with each label, and each combination of labels |
| | Quit | `Ctrl+Q` | |
| **Edit** | Edit labels | `Ctrl+E` | [Add, rename, move or delete labels and categories](#label_edit) |
| | Keyboard shortcuts | `Ctrl+Shift+K` | [Choose a key for each label](#shortcuts) |
| **View** | Progress bar | `Ctrl+K` | Show or hide the light blue bar with the position in the snippet. INSpECT remembers your choice |
| **Tools** | Filter snippets by labels | `Ctrl+F` | [Only display the snippets with some labels](#filter) |
| | Update from a snippets folder | `Ctrl+U` | [Add new snippets](#update) to the file which is open, or locate them again |
| | Read information from the names | `Ctrl+J` | [Save the date, the subject...](#name_pattern) of each snippet in the annotation file |
| | Restore a previous version | `Ctrl+R` | [Go back in the history](#history) of the file which is open |
| **Help** | INSpECT help | `F1` | Open this page |
| | About INSpECT | | Version, authors, license and article to cite |

On macOS, use `Cmd` instead of `Ctrl`. Functions that can not be used yet are grayed out. While you are typing in a field, or if you have clicked on the [console](#console), `Ctrl+A` and `Ctrl+C` select and copy the text, as usual.

## <a name="snippets"></a> Snippets

Snippets are videos that are already cut, and are always played entirely. All the videos must be in the same folder, which can have any name. They can be organized in subfolders, in any way. See also the [recommended organization](#organization).

### <a name="names"></a> Names of the videos

Names are easier to read if they are made of **the name of the snippet, followed by something specific to each camera**. For example:

```
20211213_AM-RF012-00-0275967-0276543-cam_02020172.avi
20211213_AM-RF012-00-0275967-0276543-cam_45810316.avi
20211214_PM-RF010-00-0148266-0148874-cam_02020172.avi
20211214_PM-RF010-00-0148266-0148874-cam_45810316.avi
```

contains two snippets and two cameras. `mouse1 left.mp4` and `mouse1 right.mp4` are also valid.

INSpECT guesses which part is the snippet and which part is the camera: it searches for the end of the names that is different for each camera, and is the same for all the snippets. Names are cut at a separator (`_`, `-`, a space...) if there is one.

Each name has a **constant part**, which is the same for all the videos of a snippet, and a **camera part**. In `mouse7_day3_left`, they are `mouse7_day3_` and `left`:

| | Same length? | Identical? |
|---|---|---|
| Constant part, for the cameras of a snippet | Yes | **Yes** |
| Constant part, from one snippet to another | Not needed | No, it must be different |
| Camera part, from one camera to another | Not needed | No, it must be different |
| Camera part, from one snippet to another | Yes | **Yes**: all the snippets have the same cameras |

For example, these names are valid, although their lengths are different:

```
mouse7_day3_left.avi
mouse7_day3_right.avi
mouse12_day10_left.avi
mouse12_day10_right.avi
```

These ones are not:

| Videos of a snippet | Problem |
|---|---|
| `mouse7_day3_left`, `mouse7_day03_right` | The constant part is not the same: `day3` and `day03` |
| `mouse7_day3_left`, `mouse7_day3_side` | The other snippets have a camera `right`, and not `side` |
| `mouse7_day3_left`, `mouse7_day3_Right` | Same problem: upper and lower case letters are different |
| `mouse7_day3_left` | There is no video for the camera `right` |

If you [describe the names with a table](#camera), the same rules apply, but each letter stands for exactly one character: `AAAAAA_dayD` finds `mouse7_day3` and not `mouse12_day10`. Use `+` to accept both: `A+_dayD+`.

If the camera is somewhere else in the names (e.g. `left_mouse1.avi` or `mouse1_cam1_trial1.avi`), or if the guess is wrong, you can [describe the names yourself](#camera) when you create the annotation file.

If the end of a name is `imu` (e.g. `cam_imu`), it is the last tab. It can be used to display a plot of the IMU signal.

If the names contain the subject, the date, the session... you can [save them in the annotation file](#name_pattern). This is optional, and has no effect on how the snippets are found.

Accepted formats: `.avi`, `.mp4`, `.mov`, `.mkv`, `.m4v`, `.mpg`, `.mpeg`, `.wmv` and `.webm`.

### <a name="name_pattern"></a> Information in the names

The names of the videos often contain the date, the subject, the session... To save them in the annotation file, for your analyses, open the file and use `Tools` > `Read information from the names` (`Ctrl+J`). Describe your names in the text on the left, with one field per line. It can be typed, or pasted from a spreadsheet. These fields are empty until then. For example, for `20211213_02_07_RF12-cam_1.avi`:

```
string	DDDDDDDD_SS_TT_AAAA
date	DDDDDDDD
session	SS
trial	TT
subject	AAAA
```

* `string` is the text to look for in the name of the snippet, without the part which is specific to each camera. In this text, each piece of information is replaced by letters. Only the useful part of the name is needed. **Delete the parts that change from one snippet to another**, such as the numbers of the frames, or replace them by `*`: otherwise, only one name matches
* The other lines are the fields, with any name you like, and the letters that represent them. Separate the columns with a tab or spaces
* Each letter stands for one letter or digit: with `AAAA`, `RF12` is found but `RF012` is not. If the length can change, add `+`, which means "or more": `A+` finds both
* **Letters never stand for a separator** (`-`, `_`, a space, `.` or any other symbol), even with `+`. Write the separators in the `string` line, as they are in the names. A value that contains a separator has to be split into several fields:

  | In the names | `string` | Fields |
  |---|---|---|
  | `2021-12-13_RF12` | `YYYY-MM-DD_AAAA` | `year`: `YYYY`, `month`: `MM`, `day`: `DD`, `subject`: `AAAA` |
  | `20211213_RF-012` | `DDDDDDDD_LL-NNN` | `date`: `DDDDDDDD`, `line`: `LL`, `number`: `NNN` |

* `*` stands for anything, including separators, for the parts that change but are not useful, e.g. `DDDDDDDD_*_AAAA`
* Everything else, such as `_`, has to be the same in the names. This includes letters that are not in the other lines of the table

The table at the bottom of the window displays what is found in all the names, while you type. Then click on `Apply`.

If some names do not match, their fields are empty and a warning is displayed in the console. If none of them match, the table can not be used.

Values are saved as they are written in the names. The table is also saved in the annotation file: it is used again for the snippets added by an [update](#update), and can be changed at any time.

### <a name="new_annotation_file"></a> Creating an annotation file

The [labels](#labels) have to be defined first: they are saved in the annotation file.

`File` > `New annotation file` lists all the videos of a folder and of its subfolders. A window displays how INSpECT understands the names, e.g. `10 snippets, 6 cameras: 02020172, ...`, with the list of the snippets and their cameras. **Check that it is correct**: some names can be read in several ways. For example, `mouse1_t1` and `mouse1_t2` can be two trials, or two cameras. If it is not correct, choose something else in the list at the top.

The following is also checked:

* All the snippets have the same cameras
* Two videos do not have the same name, even in different subfolders
* All the videos can be read

If a video is missing or has a different name, it is displayed first, in red, and the folder can not be used until this is corrected. If there is only one camera, choose the possibility with 1 camera: each video is a snippet.

#### <a name="camera"></a> If INSpECT does not find the cameras

Choose `Something else: describe the names with a table`, at the end of the list. The table is the one of [Information in the names](#name_pattern), with a line for the `camera`. For example, for `m1_cam1_trial1.avi`, `m1_cam2_trial1.avi`, `m1_cam1_trial2.avi`...:

```
string	AA_camC_trialT
camera	C
subject	AA
trial	T
```

The videos whose names only differ by the camera are a snippet, wherever the camera is. The other fields are optional, and are saved for each snippet. The table is saved in the annotation file, and is proposed again when you [update](#update) it.

Otherwise, **if a single video is not valid, the folder is refused** and the problems are listed. Files which are not videos, and hidden files, are ignored.

INSpECT also compares the number of frames of the videos of each snippet. If they are different, the cameras may not be synchronized: you get **a warning** with the list of these snippets, and you can choose to continue or not. If you continue, the shorter videos stay on their last frame until the end of the longest one.

By default, the annotation file is saved next to the snippets folder: `<name of the folder>_annotations.json`.

The annotation file contains the location of the videos relative to itself. You can move or copy both to another place or computer, as long as you move them together.

This can also be done from Python, from the INSpECT folder (`uv run python`):

```python
from core.snippets import generate_annotation_file

generate_annotation_file('my_project/snippets', 'my_project/labels.txt')
```

The file is saved next to the folder, unless you add another path. If the guess is not the right one, or if there is only one camera, specify the number of videos per snippet, e.g. `n_cameras=1`.

### <a name="update"></a> Updating an annotation file

`Tools` > `Update from a snippets folder` compares a folder with the annotation file which is open. The checks are the same as when creating a file, and the labels are not modified. Use it when:

* **You added snippets to the folder**: they are added to the annotation file, and are the next ones to be displayed
* **You moved the snippets**, or renamed their folder: their new location is saved

Existing annotations are not modified. Snippets that are not in the folder anymore are kept in the annotation file, with their annotations. INSpECT recognizes the snippets by the names of their videos, so do not rename the videos once you have started to annotate them.

## <a name="labels"></a> Labels

Labels are the names on which you can click, on the right. They are organized by categories, and are different for each project. When INSpECT is launched, there are none:

* **For a new project**, [type them](#label_typing) on the right of the window. Or write them in a text file (`.txt`), a Word document (`.docx`), or an OpenOffice / LibreOffice Writer document (`.odt`), and use `Import labels from a document`. They are saved in the annotation file when you create it, and the document is then unnecessary
* **For an existing project**, open its annotation file: its labels are displayed

If you import labels while an annotation file is open, INSpECT asks if you want to close it and start a new project. The labels of the open file are never replaced: [edit them](#label_edit) instead.

### <a name="label_typing"></a> Typing the labels

When INSpECT is launched, there is a field on the right of the window:

1. Type the name of a category, and press `Enter`. A hyphen appears: the next line is a label of this category
2. Type a label and press `Enter`, for each label
3. To start another category, press `Enter` again on an empty label: the hyphen disappears
4. Click on `Use these labels`

You can also paste a text which has the structure of the text files, below. What INSpECT understands is displayed under the field while you type, e.g. `Categories: 2, labels: 5`, or what has to be corrected. Afterwards, the labels can still be [edited](#label_edit).

The labels are saved when you create an annotation file, with `File` > `New annotation file`. If you close INSpECT or open another file before that, it asks for a confirmation, as they would be lost.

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

If the structure is not valid, nothing is imported and the problems are listed with their location. The [examples](examples) folder contains a valid file in each format, which can be used as a template.

##  <a name="label_edit"></a> Editing labels

Use `Edit` > `Edit labels` (`Ctrl+E`) to change the labels of the project, before or after creating the annotation file. The labels can then be edited in place. They can not be used to annotate during this time, with the mouse nor with their keyboard shortcuts. Click on `Done`, or press `Escape`, to go back to the annotation.

| Action | Mouse | Keyboard, on the selected item |
|---|---|---|
| Add a label or a category | `+ Add a label`, `+ Add a category` | |
| Rename | Double-click | `F2` or `Enter` |
| Move | Drag to the new position. A label goes where the blue line is. A category, which can be dragged from anywhere in its box, takes the place of the one in the blue frame | `Alt` + up or down arrow |
| Delete | ✕ | `Delete` |
| Select another item | Click | Up or down arrow |

These functions are also in a menu, with a right-click. When you type a name, press `Enter` or click elsewhere to accept it, and `Escape` to cancel.

A label can be **moved to another category**, by dragging it or with a right-click. As the category is a part of its name in the annotations, `Rearing - Initiation` then becomes, for example, `Locomotion - Initiation` in the annotations of all the users. If the label was already used, INSpECT displays the number of snippets and asks for a confirmation.

When you **delete** a category or a label that was used, INSpECT also displays the number of snippets and asks for a confirmation, as **the annotations are deleted too**.

Changes are immediately saved in the annotation file, both in its list of labels and in the annotations of all the users. They are not made in the document from which the labels were imported, nor in other annotation files.

The same label can be used in different categories, but not twice in the same one. The name of a category must be unique.

The file is saved in the [history](#history) before each deletion. If you delete something by mistake, use `Tools` > `Restore a previous version`.

## <a name="annotation_file"></a> Annotation file

The annotation file contains the labels of the project, the list of the snippets, and the annotations of all the users. INSpECT saves it each time a label is selected or unselected.

If this is not possible, e.g. because the disk is full or a network drive is disconnected, a window displays the reason, and `The last annotations are not saved` stays in red at the bottom of the window. You can continue to annotate: INSpECT tries again at each change. If you close it or open another file before that, it asks for a confirmation.

### <a name="history"></a> History

The first time that you change something after opening an annotation file, INSpECT makes a copy of the file as it was before. These previous versions are in a folder called `.annotation_history`, next to the annotation file. Their name ends with the date and time of the change:

```
rearing_annotations.json                              Current annotations
.annotation_history
    rearing_annotations_2026_12_24-11_06_00.json      Before the changes made from 11:06 on December 24
    rearing_annotations_2026_12_23-17_30_12.json      Before the changes made from 17:30 on December 23
```

Previously, these files were directly next to the annotation file, with a dot at the beginning of their name. They are moved to `.annotation_history` when an annotation file of the same folder is opened.

A copy is also made before an update from a folder, before deleting a label or a category, and before restoring a previous version. INSpECT keeps **the very first version, and the last 20 ones**. Older ones are deleted.

To go back to a previous version, use `Tools` > `Restore a previous version`. The list displays the date of each version, and its number of snippets seen by at least one user. The current version is saved in the history first, so that you can cancel by restoring it.

This folder is hidden, as its name starts with a dot. You do not need to see it, but if you want to:
* Windows: in the File Explorer, `View` > `Show` > `Hidden items`
* macOS: in the Finder, press `Cmd+Shift+.`
* Linux: in most file managers, press `Ctrl+H`

### Several users

Several people can annotate the same file one after the other. If two people have it open **at the same time**, e.g. in a shared folder, INSpECT detects that the file was changed by someone else, does not overwrite it, and saves your annotations in another file: `<name>_<date>.json`. The two files then have to be merged by hand, so it is better to give each person their own copy.

### Structure

You do not need this to use INSpECT, but it is useful to analyze the annotations. The file has the `labels` that can be used, a list of `segments`, one per snippet, and optional `notes`:

```json
{
  "labels": {
    "Rearing": ["Initiation", "Rearing_up"],
    "Sniffing": ["Sniffing_while_walking", "Sniffing_while_rearing"]
  },
  "shortcuts": {"marie": {"Rearing - Rearing_up": "R"}},
  "name_pattern": {"string": "DDDDDDDD_*-AAAAA-SS", "date": "DDDDDDDD", "subject": "AAAAA", "session": "SS"},
  "segments": [
    {
      "subject": "RF012",
      "date": "20211213",
      "session": "00",
      "uid": "20211213_AM-RF012-00-0275967-0276543-cam_",
      "folder": ".",
      "files": [
        "snippets/20211213_AM-RF012-00-0275967-0276543-cam_02020172.avi",
        "snippets/20211213_AM-RF012-00-0275967-0276543-cam_imu.avi"
      ],
      "frames": {"begin": 0, "end": 62},
      "annotations": [
        {
          "user": "marie",
          "date": "2026_12_24-11_06_00",
          "labels": ["Rearing - Rearing_up", "Sniffing - Sniffing_while_rearing"]
        }
      ]
    }
  ],
  "notes": null
}
```

* `labels`: labels that are displayed in INSpECT, for each category. They do not depend on the annotations
* `shortcuts`: for each user, keyboard key of the labels that have one
* `name_pattern`: optional, how to [read the names of the videos](#name_pattern)
* `subject`, `date`, `session`: animal, date and identifier of the recording, [read from the names](#name_pattern). Empty by default. The segments can have other fields, read in the same way
* `uid`: unique name of the snippet: what the names of its videos have in common
* `files`: one video per camera. Relative paths are searched for from the folder of the annotation file, then from `folder`, then from the current directory
* `frames`: `end` is the number of frames, of the longest video if they are different. Not used by INSpECT, which always plays the entire videos
* `annotations`: one element per user (in lower case) and session of work, `date` being the time at which the annotation file was opened
* `annotations` > `labels`: each label with its category, `"category - label"`
* `annotations` > `seen`: only there, and `true`, if the user has [seen](#seen) the snippet without selecting a label. A snippet that has labels was seen too

Other fields can be added, they are kept when saving the annotations.

### Files from previous versions

Files from previous versions of INSpECT do not contain the list of labels. To use them, open the file, then import the labels from a document: they are added to the file.

In older files, annotations are also saved without their category. The categories are added as soon as an annotation is modified, from the labels that you imported. Annotations whose label is not in the document, or is in several of its categories, are kept as they are and are not displayed. The console lists them.

The `labels.json` files are not used anymore. Write their labels in a document instead.

## Development

```bash
$ uv run pytest
$ uv run ruff check .
```

To display a message in the console from any function:

```python
from core.log import log

log.info('10 snippets were found')
```

The version is only written in `pyproject.toml`, from which `About INSpECT` reads it. For a release, remove `.dev0` (e.g. `1.0.0`), then run `uv lock`.

To update the dependencies, use `uv lock --upgrade`, run the tests and commit `uv.lock`.

## License

[MIT](LICENSE)
