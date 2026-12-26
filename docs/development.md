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

To update the dependencies, use `uv lock --upgrade`, run the tests and commit `uv.lock`.

## Documentation

The guide is in `docs`. When the interface changes, also update the pictures in `docs/images`, and the animation `INSpECT_ui.gif`. A test checks the links, and that all the functions of the menu are in [Menu and keyboard shortcuts](shortcuts.md).
