# Exporting the annotations

[← User guide](README.md)

The `File` menu has two functions that create a spreadsheet (`.xlsx`). It can be opened with Excel or LibreOffice, or read by Python, R or Matlab.

They export the annotations of the **current user**. To export the ones of someone else, change `Current user` first. All the snippets are exported, even if there is a filter.

## Export annotations

One row per snippet, and one column per label: 1 if it is selected, 0 otherwise.

| snippet | subject | session | seen | Rearing - Initiation | Rearing - Rearing_up |
|---|---|---|---|---|---|
| 20211213_02_RF12-cam_ | RF12 | 02 | 1 | 1 | 1 |
| 20211214_01_RF13-cam_ | RF13 | 01 | 1 | 0 | 0 |
| 20211214_02_RF13-cam_ | RF13 | 02 | 0 | 0 | 0 |

* `seen` is 1 if the user has [seen](annotating.md#following-your-progress) the snippet. **If it is 0, do not use the values of the labels**: the snippet remains to be annotated. Here, the user saw the second snippet and gave it no label, and has not seen the third one
* The columns before `seen`, such as `subject`, are only there if you have [read them from the names of the videos](snippets.md#saving-the-date-the-subject-of-each-snippet). If one of them is also called `snippet` or `seen`, `(from the name)` is added to its title

If the work is not finished, there are warnings under the table, after an empty row: `not all snippets have been seen (unseen = 1/3)`, or `not all snippets have labels (unlabelled = 2/3)`. The second number includes the snippets that were not seen.

If you read the file with a program, ignore these rows. For example, with Python:

```python
import pandas as pd

df = pd.read_excel('snippets_annotations_marie_annotations.xlsx')
df = df[df['seen'].notna()]
```

## Export counts

Two sheets, with numbers of snippets and percentages of all the snippets:

* **Labels**: number of snippets with each label. A snippet with two labels is counted twice, so the sum can be more than 100%
* **Combinations**: number of snippets with exactly these labels, e.g. `Rearing - Initiation + Rearing - Rearing_up`. Each snippet is counted once, including `(no label)` and `(not seen yet)`, so the sum is 100%
