# Development

[← User guide](README.md)

To modify the code, start with [Understanding the code](architecture.md). From the folder of INSpECT:

```bash
uv run pytest
uv run ruff check .
```

These commands run the tests and check the code. GitHub also runs them for each pull request, on Linux, Windows and macOS.

To display a message in the console from any function:

```python
from core.log import log

log.info('10 snippets were found')
```

## Writing code

Comments and descriptions are for someone who reads the code for the first time:

* Each file, class and function starts with a description between `"""`: what it does, and what its arguments mean if this is not obvious. The functions that replace the ones of Qt, such as `paintEvent`, do not need it
* Comments explain **why** something is done, and not what the line does
* Lines have 100 characters at most

## Releasing a version

The version is only written in `pyproject.toml`, from which `About INSpECT` reads it. For a release, change it (e.g. `2.1.0`), run `uv lock`, and complete the [changes](../CHANGELOG.md). Between two releases, it can end with `.dev0` (e.g. `2.1.0.dev0`): `About INSpECT` then tells that it is a development version.

When it is merged, [create a release](https://github.com/TheSpatialBrain/INSpECT/releases/new) with a tag which is the same version, e.g. `v2.1.0`. The packages are then made, and added to the release after a few minutes.

To update the dependencies, use `uv lock --upgrade`, run the tests and commit `uv.lock`.

## Making the packages

The packages contain INSpECT, Python and all the dependencies, for the people who do not use the terminal. They are made by [PyInstaller](https://pyinstaller.org), with the settings of `packaging/INSpECT.spec`. GitHub makes them for each release, for Windows and Linux, as described in `.github/workflows/packages.yml`. They are not in the repository.

GitHub also makes them, without publishing them, when a pull request changes the dependencies or the settings, or with the button `Run workflow` of the [Actions](https://github.com/TheSpatialBrain/INSpECT/actions/workflows/packages.yml) tab. They can be downloaded at the bottom of the page of the run, for 14 days and with a GitHub account.

A package only works on the same system as the one on which it is made. To make it on your computer, in the folder `dist`:

```bash
uv sync --group package
uv run pyinstaller packaging/INSpECT.spec
```

`INSpECT-check`, in the same folder, checks that nothing is missing: it uses the main functions of INSpECT with an annotation file, which is modified. GitHub uses it for each package, then removes it.

If a new dependency is added, also complete the list of `packaging/licenses/README.txt`.

## Examples

The videos of `examples/snippets` are drawn by a program, `examples/make_snippets.py`. **Do not add videos of real experiments** to the repository: it is public, and a file that was added stays in its history, even if it is deleted afterwards.

To avoid mistakes, `.gitignore` ignores the folder `data`, and the videos, annotation files (`.json`) and spreadsheets (`.xlsx`) of all the folders, except the videos of the examples. It is still safer to keep your experiments outside the folder of INSpECT: `git add --force` adds ignored files.

## Documentation

The guide is in `docs`. When the interface changes, also update the pictures in `docs/images`, and the animation `INSpECT_ui.gif`. A test checks the links, and that all the functions of the menu are in [Menu and keyboard shortcuts](shortcuts.md).
