# Preparing the videos

[← User guide](README.md)

- [Organizing a project](#organizing-a-project)
- [Naming the videos](#naming-the-videos)
- [Creating the annotation file](#creating-the-annotation-file)
- [If INSpECT does not find the cameras](#if-inspect-does-not-find-the-cameras)
- [Adding or moving snippets](#adding-or-moving-snippets)
- [Saving the date, the subject... of each snippet](#saving-the-date-the-subject-of-each-snippet)

Snippets are videos that are already cut: INSpECT always plays them entirely. Accepted formats are `.avi`, `.mp4`, `.mov`, `.mkv`, `.m4v`, `.mpg`, `.mpeg`, `.wmv` and `.webm`.

## Organizing a project

We recommend one folder per project. For example, with 3 cameras:

```
my_project/
├── labels.txt                     Optional
├── snippets/
│   ├── mouse1_left.avi
│   ├── mouse1_right.avi
│   ├── mouse1_top.avi
│   ├── mouse2_left.avi
│   ├── mouse2_right.avi
│   ├── mouse2_top.avi
│   └── etc.
└── snippets_annotations.json      Created by INSpECT
```

* **The videos are together in a folder**, that contains nothing else. It can have any name, and subfolders
* **The annotation file is next to this folder**, which is the default. You can then move or copy the whole project to another place or computer

## Naming the videos

The names tell INSpECT which videos show the same scene. The simplest is **the name of the snippet, then the name of the camera**, e.g. `mouse1_left.avi` and `mouse1_right.avi`:

* All the videos of a snippet start in the same way: `mouse1_`
* The cameras have the same names for all the snippets: `left`, `right`...
* Each snippet has a different name

Names can be longer, and their length can change from one snippet to another: `mouse7_day3_left`, `mouse12_day10_left`... **Choose them before starting**, and do not change them afterwards: INSpECT uses the names of the videos to recognize the snippets.

These names would not work:

| Videos of a snippet | Problem |
|---|---|
| `mouse7_day3_left`, `mouse7_day03_right` | They do not start in the same way: `day3` and `day03` |
| `mouse7_day3_left`, `mouse7_day3_Right` | The other snippets have a camera `right`, without a capital letter |
| `mouse7_day3_left` alone | There is no video for the camera `right` |

If the camera is somewhere else in your names, e.g. `mouse1_cam1_trial1.avi`, there is no need to rename them: [describe the names](#if-inspect-does-not-find-the-cameras) instead.

A camera whose name ends with `imu` is always the last one. It can be used for the plot of a signal, as in the example.

## Creating the annotation file

Define the [labels](labels.md) and enter your name in `Current user`. Then choose `File` > `New annotation file`, and select the folder of the snippets. INSpECT displays how it understands the names of the videos:

![The window that displays the content of the folder](images/folder_content.png)

**Check that this is correct.** Some names can be read in several ways: `mouse1_1` and `mouse1_2` can be two cameras, or two trials. If it is not correct, choose something else in the list at the top. If you have only one camera, choose the line with `1 camera`: each video is a snippet.

If a video is missing or has a different name, it is displayed first, in red. Correct the folder, then try again.

Then click on `Use this`. INSpECT also checks the videos:

* **If one of them can not be read, or if two of them have the same name**, the folder is refused, with the list of the problems
* **If the videos of a snippet do not have the same number of frames**, the cameras may not be synchronized. INSpECT displays the list of these snippets, and you can continue if this is normal. The shorter videos then stay on their last frame until the end of the longest one

Finally, choose where to save the annotation file. The default is next to the folder of the snippets.

## If INSpECT does not find the cameras

Choose the last line of the list, `Something else: describe the names with a table`. For example, for `m1_cam1_trial1.avi`, `m1_cam2_trial1.avi`, `m1_cam1_trial2.avi`...:

| Field | Letters |
|---|---|
| `string` | `AA_camC_trialT` |
| `camera` | `C` |
| `subject` | `AA` |
| `trial` | `T` |

The `string` line is a name in which each piece of information is replaced by letters, here `C` for the number of the camera. The videos whose names only differ by the `camera` belong to the same snippet. The other lines are optional: they are saved with each snippet. The [rules](#rules) are explained below.

You can type in the table, or paste one from a spreadsheet: click on a cell and press `Ctrl+V`.

## Adding or moving snippets

Open the annotation file, then use `Tools` > `Update from a snippets folder` when:

* **You added snippets to the folder**: they are added to the annotation file, and are the next ones to be displayed
* **You moved the videos**, or renamed their folder: their new location is saved

The annotations that you have already made are not modified. Snippets that are not in the folder anymore stay in the annotation file.

If you move the annotation file and the videos together, there is nothing to do.

## Saving the date, the subject... of each snippet

The names of the videos often contain information that is useful for the analyses. INSpECT can save it with each snippet, and add it to the [exports](export.md). This is optional, and can be done at any time.

Open the annotation file and choose `Tools` > `Read information from the names`:

![The window in which the names of the videos are described](images/names.png)

On the left, write one line per piece of information. Here, `20211213_AM-RF012-00-0275967...` is described by `DDDDDDDD_*-AAAAA-SS`: the date is represented by eight `D`, the subject by five `A` and the session by two `S`. The table below displays what is found in each name while you type. When it is correct, click on `Apply`.

### Rules

* **`string`** is the text to look for in the names, without the part that is specific to each camera. In this text, letters represent the information. You do not need to describe the whole name, only the useful part
* **The other lines** are the pieces of information, with any name that you like, and the letters that represent them. Separate them with a tab or spaces
* **Each letter stands for one letter or digit**: `AAAA` finds `RF12`, but not `RF012`. If the length can change, add `+`: `A+` finds both
* **`*` stands for anything**. Use it for the parts that change from one snippet to another and that you do not need, such as the numbers of the frames
* **Everything else has to be the same in all the names**, including the separators such as `_` and `-`. Letters never stand for a separator. If a value contains one, split it into several fields:

  | In the names | `string` | Fields |
  |---|---|---|
  | `2021-12-13_RF12` | `YYYY-MM-DD_AAAA` | `year`: `YYYY`, `month`: `MM`, `day`: `DD`, `subject`: `AAAA` |

If some names do not match, their fields are empty and the console lists them. The description is saved in the annotation file, and is used again for the snippets that you [add later](#adding-or-moving-snippets).
