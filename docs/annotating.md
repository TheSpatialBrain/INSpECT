# Annotating

[← User guide](README.md)

- [The window](#the-window)
- [Choosing the user](#choosing-the-user)
- [Selecting the labels](#selecting-the-labels)
- [Watching the videos](#watching-the-videos)
- [Following your progress](#following-your-progress)
- [Annotating with the keyboard](#annotating-with-the-keyboard)
- [Only displaying some snippets](#only-displaying-some-snippets)

## The window

![The window of INSpECT, with numbers that are explained below](images/window.jpg)

| | | |
|---|---|---|
| **1** | **Menu** | All the functions, see [Menu and keyboard shortcuts](shortcuts.md) |
| **2** | **Annotation file** | The one which is open |
| **3** | **Current user** | The person who annotates |
| **4** | **Cameras** | One tab per camera, and one to display all of them |
| **5** | **Video** | It is played in a loop |
| **6** | **Player** | Previous frame, pause, next frame, and position in the video |
| **7** | **Playback speed** | Relative to the speed of the recording |
| **8** | **Snippet and progress** | Name of the snippet, number of snippets that you have seen and labeled |
| **9** | **Console** | What INSpECT does. Warnings are in orange, and errors in red |
| **10** | **Labels** | The selected ones are blue |
| **11** | **Navigation** | Previous and next snippet |

Drag the small gray bar under the video to make it larger or smaller.

## Choosing the user

Enter your name in `Current user` and press `Enter`, or choose it in the list. You can not annotate without a name.

Several people can annotate the same snippets independently: each of them only sees their own labels, progress and keyboard shortcuts. If the annotation file has a single user, this name is chosen automatically: change it if you are someone else. Upper and lower case letters make no difference.

If several people work on the same project, see also [Several users](annotation_file.md#several-users).

## Selecting the labels

Click on the labels that describe the snippet: they turn blue. Click again to unselect one. **Everything is saved at each click.**

If no label describes the snippet, there is nothing to do: go to the next one. INSpECT remembers that you have [seen](#following-your-progress) it.

Go to another snippet with `Previous snippet` and `Next snippet`, or with the left and right arrow keys. An orange strip on the side of the video tells you that there are no more snippets in this direction.

Snippets are displayed in a random order, starting with the ones that you have not seen yet. The order is different each time you open the file.

## Watching the videos

* **Change camera** by clicking on a tab, or with `Page Up` and `Page Down`. The last tab, `All cameras`, displays all of them: double-click on one to enlarge it
* **Pause** with the button ❚❚ or the space bar, and do the same to play the video again
* **Go to another moment** by clicking on the light blue bar, or dragging the mouse on it. The time under the cursor is displayed
* **View the video frame by frame** with the buttons ◀❚ and ❚▶, or with `Ctrl` + left and right arrow keys
* **Change the speed** with the slider, from ×0.1 to ×4. It is kept for the next snippets, until you click on `Normal speed`
* **Zoom** with the mouse wheel, on what is under the cursor. Then drag the image to move it, and double-click to display the whole image again. This is not possible in `All cameras`

## Following your progress

Below the video, `Seen / Total` is the number of snippets that you have seen, and `Labeled / Total` the number of snippets to which you gave at least one label.

A snippet is **seen** when it has been displayed for one second. This is how INSpECT makes the difference between a snippet that no label describes, and a snippet that remains to be annotated.

This starts when you select a label or change snippet for the first time: if you open a file only to look at it, it is not modified. To mark the last snippet too, press the right arrow key.

## Annotating with the keyboard

You can give a key to each label. Choose `Edit` > `Keyboard shortcuts`, click on a label, press a key, and click on `Save` when you have finished. The key is displayed after the name of the label, e.g. `Walking  [W]`. Press it to select or unselect the label.

* Keys can be used alone, or with `Shift`. The ones that INSpECT already uses, such as the arrows, are refused
* Each user has their own keys. They are saved in the annotation file
* If the keys do nothing, the cursor may still be in `Current user`: press `Enter`

With the arrow keys to change snippet, you can then annotate without the mouse. See all the [keyboard shortcuts](shortcuts.md).

## Only displaying some snippets

To review some of the snippets, use `Tools` > `Filter snippets by labels`. Select one of the three conditions at the top, then click on the labels to which it applies:

![The window in which the filter is chosen](images/filter.png)

This filter displays the snippets that have the label `Rearing_up` (in green), but not `Sniffing_rearing` (in red). The number of matching snippets is updated while you choose.

You can also choose the snippets that you have not seen yet, or the ones that you have seen without giving them any label, e.g. to check them.

Click on `Apply filter`: only these snippets are now displayed. The filter is written below the video, with a button to remove it.

* The filter uses the labels of the current user, and is removed when you change user
* The snippets that you have not seen yet have no labels. They match a filter that only has labels in red
* If you unselect a label that is part of the filter, the snippet stays in the list until you apply a filter again
