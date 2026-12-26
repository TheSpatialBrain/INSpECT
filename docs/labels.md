# Labels

[← User guide](README.md)

- [Typing the labels](#typing-the-labels)
- [Importing the labels from a document](#importing-the-labels-from-a-document)
- [Changing the labels of a project](#changing-the-labels-of-a-project)

Labels are the names that you select to describe a snippet. They are organized by categories, and each project has its own ones. When you launch INSpECT, there are none: define them for a new project, or open an annotation file, which contains them.

The labels are saved when you [create the annotation file](snippets.md#creating-the-annotation-file). If you close INSpECT before that, it warns you that the labels you have typed would be lost.

## Typing the labels

<img src="images/typing_labels.png" alt="The field in which the labels are typed" width="350">

1. Type the name of a category, and press `Enter`. A hyphen appears: the next line is a label
2. Type a label and press `Enter`, for each label of this category
3. To start another category, press `Enter` again: the hyphen disappears
4. When the list is complete, click on `Use these labels`

The number of categories and labels is displayed under the field, or what has to be corrected. You can also paste a list that has this structure.

## Importing the labels from a document

This is useful if you already have a list, or use the same labels for several projects. Click on `Import labels from a document`, or use `File` > `Import labels from a document`.

* **Text file** (`.txt`): each category is on its own line, followed by its labels, which start with a hyphen:

  ```
  Rearing
  - Initiation
  - Rearing up
  Locomotion
  - Walking
  - Trotting
  ```

* **Word (`.docx`) or Writer (`.odt`) document**: use a list with two levels, with bullets or numbers. Categories are the items of the main list, and labels are the items of the sublists: press `Tab` at the beginning of an item to move it to a sublist. The document must not contain anything else, such as a title

The folder [examples](../examples) contains a valid file in each format, that you can use as a template.

A category must have at least one label. The same label can be in several categories, but only once in each of them. If something is not valid, nothing is imported and INSpECT tells you where the problems are.

The document is not used anymore once the annotation file is created. If you import labels while an annotation file is open, INSpECT asks if you want to close it and start a new project: the labels of an existing project are never replaced.

## Changing the labels of a project

Labels can be changed at any time, even when the snippets are already annotated. Use `Edit` > `Edit labels`, or `Ctrl+E`:

<img src="images/editing_labels.png" alt="Editing the labels" width="350">

| To... | With the mouse | With the keyboard |
|---|---|---|
| Add a label or a category | `+ Add a label`, `+ Add a category` | |
| Rename | Double-click on the name | `F2` |
| Move | Drag it. A label goes where the blue line is, and a category takes the place of the one in the blue frame | `Alt` + up or down arrow |
| Delete | ✕ | `Delete` |

A right-click gives access to the same functions. Press `Enter` to accept a name that you type, or `Escape` to cancel. When you have finished, click on `Done` or press `Escape`. In the meantime, the labels can not be used to annotate.

**The changes are saved immediately, also in the existing annotations, for all the users.** For example, if you rename `Walking`, all the snippets that have this label get the new name.

* **Moving a label to another category** changes its name in the annotations: `Rearing - Initiation` becomes `Locomotion - Initiation`. INSpECT asks for a confirmation if the label is already used
* **Deleting a label also deletes the annotations that use it.** INSpECT displays the number of snippets and asks for a confirmation. If you made a mistake, [go back to the previous version](annotation_file.md#going-back-to-a-previous-version)
