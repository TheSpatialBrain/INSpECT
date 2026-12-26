LICENSES OF INSpECT AND OF THE PROGRAMS THAT IT CONTAINS

The code of INSpECT is under the MIT license, see INSpECT.txt. This package also contains other
programs, that INSpECT uses to display the interface and to read the videos. They have their own
licenses, which are in this folder. Because some of them are under the GNU General Public License
(GPL), the whole package, unlike the code of INSpECT, can only be redistributed under the terms of
the GPL, version 3 (GPL-3.txt).

Program             License                             Source code
------------------  ----------------------------------  --------------------------------------------
INSpECT             MIT                                 https://github.com/TheSpatialBrain/INSpECT
Python              Python Software Foundation License  https://www.python.org/downloads/source
Qt, PySide6         LGPL 3 (LGPL-3.txt)                 https://download.qt.io/official_releases
PyAV                BSD                                 https://github.com/PyAV-Org/PyAV
FFmpeg              LGPL 3 (LGPL-3.txt)                 https://ffmpeg.org/download.html
x264                GPL 2 or later (GPL-2.txt)          https://code.videolan.org/videolan/x264
x265                GPL 2 or later (GPL-2.txt)          https://bitbucket.org/multicoreware/x265_git
NumPy, OpenBLAS     BSD                                 https://github.com/numpy/numpy

PyAV is distributed with FFmpeg, x264, x265 and other libraries for the videos. The version of each
of them, and the way they are built, are in https://github.com/PyAV-Org/pyav-ffmpeg

The version of each Python package is in the name of its folder, with its complete license.

The libraries of Qt and FFmpeg are separate files, in the folder "_internal": they can be replaced
by other versions.
