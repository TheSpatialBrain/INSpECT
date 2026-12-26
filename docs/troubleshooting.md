# Troubleshooting

[← User guide](README.md)

When something is not as expected, start with the console, below the videos: warnings are in orange, and errors in red.

## Installing and launching INSpECT

**On Windows, the program that was downloaded does not start**

* `Windows protected your PC`: click on `More info`, then on `Run anyway`
* A file is missing: extract the whole ZIP file, and leave `INSpECT.exe` in its folder
* It is blocked by your institute, or by an antivirus: [use the terminal](../README.md#use-the-terminal) instead

**`uv` is not recognized, or not found**

Close the terminal and open a new one. If this is not enough, restart the computer.

**`Failed to spawn: main.py`**

The terminal is not in the folder of INSpECT. Go to the one that contains the file `main.py` with `cd`. On Windows, when a ZIP file is extracted, there can be a folder `INSpECT-main` inside another folder with the same name.

**On Linux, `xcb-cursor0 or libxcb-cursor0 is needed to load the Qt xcb platform plugin`**

A library is missing. On Debian and Ubuntu: `sudo apt install libxcb-cursor0`.

## Starting a project

**`New annotation file` is grayed out**

There are no labels yet. [Type them or import them](labels.md) first.

**INSpECT does not find the right snippets or cameras**

Choose something else in the list at the top of the window. If nothing is correct, see [If INSpECT does not find the cameras](snippets.md#if-inspect-does-not-find-the-cameras).

**The folder is refused**

INSpECT lists the videos that have a problem: a missing camera, a name that is not like the other ones, two videos with the same name, or a video that can not be read. Correct them, then try again.

## Annotating

**The labels are gray, and nothing happens when clicking on them**

Enter your name in `Current user`, at the top of the window.

**My labels are not there anymore**

Check `Current user`: each user only sees their own labels. If you have deleted a label by mistake, [go back to a previous version](annotation_file.md#going-back-to-a-previous-version).

**The keyboard shortcuts do nothing**

The cursor may still be in `Current user`: press `Enter`. Also check that you are not [editing the labels](labels.md#changing-the-labels-of-a-project). Each user has their own shortcuts.

**Some snippets are missing**

There may be a filter: it is written below the video. Click on `Remove filter`.

**`Some annotations are not displayed, because their labels are not defined in this project`**

The file contains annotations with labels that are not in the list of the project. They are kept. To display them, [add these labels](labels.md#changing-the-labels-of-a-project), with exactly the same names and categories.

**The videos are slower than normal**

Check the playback speed. If the computer is not fast enough to play all the cameras at once, choose the tab of a single one.

## Files

**Some videos are not found**

They were moved or renamed, or their drive is not connected. If they were moved, use [`Tools` > `Update from a snippets folder`](snippets.md#adding-or-moving-snippets).

**`The last annotations are not saved` is displayed in red**

INSpECT can not write the annotation file, e.g. because the disk is full or a network drive is disconnected. Do not close it: solve the problem, then select a label or change snippet. The message disappears once everything is saved.

**My annotations were saved in another file**

Someone else, or another window of INSpECT, has modified the annotation file while you had it open. Both files are kept, see [Several users](annotation_file.md#several-users).

## Something else?

Copy the text of the console, and the one of the terminal if there is an error: they will help the developers to understand the problem.
