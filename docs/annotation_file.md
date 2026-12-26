# The annotation file

[← User guide](README.md)

- [Moving or copying it](#moving-or-copying-it)
- [Going back to a previous version](#going-back-to-a-previous-version)
- [Several users](#several-users)
- [Reading it with a program](#reading-it-with-a-program)
- [Creating it with a program](#creating-it-with-a-program)
- [Files from the first versions of INSpECT](#files-from-the-first-versions-of-inspect)

The annotation file contains the labels of the project, the list of the snippets, and the annotations of all the users. Its extension is `.json`. INSpECT saves it at each change.

## Moving or copying it

The location of the videos is saved relative to the annotation file. If you move or copy **both of them together**, to another folder or computer, there is nothing else to do. Otherwise, [locate the videos again](snippets.md#adding-or-moving-snippets).

## Going back to a previous version

Use `Tools` > `Restore a previous version`. The list displays the date of each version, and how many snippets had been seen. The current version is added to this list, so that you can also go back to it.

INSpECT saves a version the first time that you change something after opening the file, and before the changes that are more difficult to correct: deleting labels, updating the snippets, reading information from the names, or restoring a version. It keeps **the very first version, and the last 20 ones**.

These versions are in a folder called `.annotation_history`, next to the annotation file. You do not need to open it, but if you want to, this is how to display hidden folders:

* Windows: in the File Explorer, `View` > `Show` > `Hidden items`
* macOS: in the Finder, press `Cmd+Shift+.`
* Linux: in most file managers, press `Ctrl+H`

## Several users

Several people can use the same annotation file, **one after the other**. Each of them chooses their name in `Current user`.

If they want to work at the same time, it is better to give each of them a copy of the file. If two people nevertheless modify the same file at the same time, e.g. in a shared folder, nothing is lost: INSpECT detects it, and saves the annotations of the second person in another file, `<name>_<date>.json`. The two files then have to be merged by hand.

## Reading it with a program

For most analyses, it is easier to use the [exports](export.md). You only need this section to read the annotation file itself. Here is an example with a single snippet:

```json
{
  "labels": {
    "Rearing": ["Initiation", "Rearing_up"],
    "Sniffing": ["Sniffing_floor", "Sniffing_rearing"]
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
          "labels": ["Rearing - Rearing_up", "Sniffing - Sniffing_rearing"]
        }
      ]
    }
  ],
  "notes": null
}
```

* `labels`: the labels of the project, by category
* `shortcuts`: for each user, the key of the labels that have one
* `name_pattern`: how to [read information in the names](snippets.md#saving-the-date-the-subject-of-each-snippet), if it was described
* `segments`: the snippets. For each of them:
  * `subject`, `date`, `session`: read from the names, empty by default. There can be other fields, with the names that you have chosen
  * `uid`: name of the snippet, i.e. what the names of its videos have in common
  * `files`: one video per camera. Their location is relative to the annotation file. If a video is not there, it is searched for from `folder`, then from the current directory
  * `frames`: `end` is the number of frames of the longest video. INSpECT does not use these values, and always plays the entire videos
  * `annotations`: one element per user and per session of work. `date` is the time at which the file was opened, and each label is saved with its category: `"category - label"`. If the user has seen the snippet without selecting any label, there is also `"seen": true`
* `notes`: free text, not displayed by INSpECT

You can add other fields: INSpECT keeps them.

## Creating it with a program

From the folder of INSpECT, with `uv run python`:

```python
from core.snippets import generate_annotation_file

generate_annotation_file('my_project/snippets', 'my_project/labels.txt')
```

The file is saved next to the folder, unless you add another location. If the cameras are not the right ones, specify the number of videos per snippet, e.g. `n_cameras=1`.

## Files from the first versions of INSpECT

They do not contain the list of labels. Open the file, then [type or import the labels](labels.md): they are added to the file.

In these files, annotations were also saved without their category. INSpECT adds the categories as soon as you change something. The labels that are not in your list, or that are in several categories, are kept but not displayed: the console lists them.

The `labels.json` files are not used anymore.
