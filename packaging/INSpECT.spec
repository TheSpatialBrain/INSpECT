"""
Settings of PyInstaller, which makes a program that can be used without installing Python. See
"Making the packages" in docs/development.md.

The result is a folder, dist/INSpECT, with the program and everything that it needs. The second
program, INSpECT-check, uses the same files to check that nothing is missing, see check.py. It is
deleted before the folder is given to the users.
"""
import shutil
import sys
from importlib.metadata import distributions
from pathlib import Path

PACKAGING = Path(SPECPATH)
ROOT = PACKAGING.parent
ICON = str(PACKAGING / 'icon.ico')

program = Analysis(
    [str(ROOT / 'main.py')],
    pathex=[str(ROOT)],
    # At the same place as in the repository, see core/about.py and GUI_DIR in gui/ui.py
    datas=[(str(ROOT / 'gui' / 'icon.svg'), 'gui'), (str(ROOT / 'pyproject.toml'), '.'),
           (str(ROOT / 'LICENSE'), '.')],
)
check = Analysis([str(PACKAGING / 'check.py')], pathex=[str(ROOT)])
modules = PYZ(program.pure)
COLLECT(
    EXE(modules, program.scripts, exclude_binaries=True, name='INSpECT', icon=ICON,
        console=False),
    # With the modules and the files of INSpECT only: it would fail if some were missing
    EXE(modules, check.scripts, exclude_binaries=True, name='INSpECT-check', console=True),
    program.binaries, program.datas, name='INSpECT')

# The examples, without the script that draws the videos
shutil.copytree(ROOT / 'examples', Path(DISTPATH) / 'INSpECT' / 'examples',
                ignore=shutil.ignore_patterns('*.py', '*.json', '__pycache__', '.*'))

# Licenses of everything that is in the folder
licenses = Path(DISTPATH) / 'INSpECT' / 'licenses'
shutil.copytree(PACKAGING / 'licenses', licenses)
shutil.copy(ROOT / 'LICENSE', licenses / 'INSpECT.txt')
for place in ['LICENSE.txt', f'lib/python{sys.version_info[0]}.{sys.version_info[1]}/LICENSE.txt']:
    if (Path(sys.base_prefix) / place).is_file():
        shutil.copy(Path(sys.base_prefix) / place, licenses / 'Python.txt')
for package in distributions():
    for file in package.files or []:
        if '.dist-info' in file.parts[0] and any(
                word in file.name.upper() for word in ('LICENSE', 'LICENCE', 'COPYING', 'NOTICE')):
            target = licenses / f'{package.name}-{package.version}' / '_'.join(file.parts[1:])
            target.parent.mkdir(exist_ok=True)
            shutil.copy(file.locate(), target)
