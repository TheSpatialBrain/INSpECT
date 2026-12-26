# INSpECT
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.17077911.svg)](https://doi.org/10.5281/zenodo.17077911)

Interface for Navigating Spates of video Excerpts and Categorizing Them.

INSpECT helps you browse through a collection of short video scenes, filmed by one or several cameras, and lets you describe what happens in each of them by selecting labels. It was developed to help annotate segments clustered by [DISSeCT](https://github.com/TheSpatialBrain/DISSeCT-imu-python), and syllable instances isolated by [Keypoint MoSeq](https://github.com/dattalab/keypoint-moseq).

![INSpECT in use: selecting labels, zooming, displaying all the cameras and changing snippet](INSpECT_ui.gif)

- [What you need](#what-you-need)
- [Installation](#installation)
- [Quick start](#quick-start)
- [User guide](#user-guide)
- [Citation](#citation)

## What you need

| | |
|---|---|
| **Snippets** | Short videos, already cut from your recordings, in the same folder. If you filmed with several cameras, each snippet has one video file per camera. See [Preparing the videos](docs/snippets.md) |
| **Labels** | The words that describe what happens in the videos, organized by categories, e.g. the label `Walking` in the category `Locomotion`. You can type them in INSpECT, or import them from a text, Word or Writer document. See [Labels](docs/labels.md) |

From them, INSpECT creates an **annotation file**. It contains everything: the labels, the list of the snippets, and the labels that each user gave to each snippet. This is the result of your work, and the only file that you open afterwards. Your videos are never modified.

## Installation

INSpECT works on Windows, macOS and Linux. There are two ways to install it:

* [Download the program](#download-the-program), on Windows and Linux. This is the easiest way
* [Use the terminal](#use-the-terminal), on any system. Choose it on macOS, to have the last changes, or to modify INSpECT

### Download the program

Download it from the [last release](https://github.com/TheSpatialBrain/INSpECT/releases/latest), in `Assets`. There is nothing else to install.

On **Windows**:

1. Download `INSpECT-...-windows.zip`
2. Right-click on it and choose `Extract All`. INSpECT does not work from inside the ZIP file
3. In the folder `INSpECT`, double-click on `INSpECT.exe`. The other files are needed: do not move it out of this folder. You can create a shortcut

The first time, Windows can display `Windows protected your PC`, because the program is not signed. Click on `More info`, then on `Run anyway`. If your institute blocks it, [use the terminal](#use-the-terminal).

On **Linux** (Ubuntu 22.04, or any system from 2022 or later), extract `INSpECT-...-linux.tar.gz`, and launch the file `INSpECT` which is in the folder `INSpECT`.

To update INSpECT, download the new version and replace the folder.

### Use the terminal

Commands are typed in a terminal: open `PowerShell` on Windows, or `Terminal` on macOS and Linux.

#### 1. Install uv

[uv](https://docs.astral.sh/uv/) downloads everything that INSpECT needs, including Python.

On **Windows**:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

On **macOS and Linux**:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then **close the terminal and open a new one**, and check that this command displays a version number:

```bash
uv --version
```

On **Linux**, INSpECT also needs a system library. On Debian and Ubuntu:

```bash
sudo apt install libxcb-cursor0
```

#### 2. Download INSpECT

* **Without git**: [download the ZIP file](https://github.com/TheSpatialBrain/INSpECT/archive/refs/heads/main.zip) and extract it. You get a folder called `INSpECT-main`
* **With git**:

  ```bash
  git clone https://github.com/TheSpatialBrain/INSpECT.git
  ```

Do not keep your own videos and annotation files in this folder, so that you can replace it to [update INSpECT](#updating-inspect).

#### 3. Launch INSpECT

In the terminal, go to the folder of INSpECT, the one that contains `main.py`, with `cd` followed by its location. You can also type `cd` and a space, then drag the folder to the terminal. For example:

```bash
cd Downloads/INSpECT-main
```

Then:

```bash
uv run main.py
```

The first launch takes longer and needs an internet connection. The next times, only these two commands are needed.

#### Updating INSpECT

* **Without git**: download the ZIP file again, and replace the folder
* **With git**: use `git pull` in the folder of INSpECT

Your annotation files can still be opened, see the [changes](CHANGELOG.md).

If something does not work, see [Troubleshooting](docs/troubleshooting.md).

## Quick start

The folder of INSpECT contains 10 example snippets, filmed by 5 cameras. If you have downloaded the program, they are in another file of the [last release](https://github.com/TheSpatialBrain/INSpECT/releases/latest), `INSpECT-example.zip`, that you have to extract. To try INSpECT in a few minutes:

1. **Launch INSpECT**, and enter your name in `Current user`, at the top of the window
2. **Choose the labels**: on the right, click on `Import labels from a document` and choose `labels.txt`, which is in the folder `examples`, or directly in `INSpECT-example`. You could also type a few labels of your own, then click on `Use these labels`
3. **Create the annotation file**: in the menu, choose `File` > `New annotation file`, and select the folder `snippets`, which is in the folder `data`, or directly in `INSpECT-example`. INSpECT displays what it has found: 10 snippets with 6 videos each, the last one being the plot of a signal. Click on `Use this`, then choose where to save the file. The first snippet is displayed
4. **Annotate**: click on the labels that describe the snippet. They turn blue. There is no need to save, this is done at each click
5. **Go to the next snippet** with the right arrow key, or with `Next snippet`

To continue later, use `File` > `Recent annotation files`. You do not need to import the labels again.

## User guide

| I want to... | Page |
|---|---|
| Name and organize my videos, create an annotation file, add snippets afterwards | [Preparing the videos](docs/snippets.md) |
| Define the labels, change them during the project | [Labels](docs/labels.md) |
| Use the window, annotate faster, filter the snippets, work with several users | [Annotating](docs/annotating.md) |
| Get a spreadsheet to analyze the annotations | [Exporting the annotations](docs/export.md) |
| Go back to a previous version, share the annotations, read the file with a program | [The annotation file](docs/annotation_file.md) |
| Find a function or a keyboard shortcut | [Menu and keyboard shortcuts](docs/shortcuts.md) |
| Solve a problem | [Troubleshooting](docs/troubleshooting.md) |
| Modify INSpECT | [Development](docs/development.md), [Understanding the code](docs/architecture.md) |

In INSpECT, press `F1` to open this guide.

## Citation

Jointly developed with [AquiNeuro](https://aquineuro.eu/en/team-en/) for the article Fayat et al., 2025, [DISSeCT: An unsupervised framework for high-resolution mapping of rodent behavior using inertial sensors](https://doi.org/10.1371/journal.pbio.3003431), PLOS Biology, doi:[10.1371/journal.pbio.3003431](https://doi.org/10.1371/journal.pbio.3003431). If you use parts of this code in a scientific publication, please be kind enough to include a citation of the original publication.

This repository is a fork of [rfayat/INSpECT](https://github.com/rfayat/INSpECT), see the [changes](CHANGELOG.md).

## License

[MIT](LICENSE)
