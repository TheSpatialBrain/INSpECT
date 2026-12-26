"""
Read information, such as the subject or the date, from the names of the videos.

The user describes the names with a table: the `string` to look for, in which each piece of
information is replaced by letters, and the letters of each field. Then with "20211213_02_07_RF12":

    string   DDDDDDDD_SS_TT_AAAA
    date     DDDDDDDD
    session  SS
    trial    TT
    subject  AAAA

A line `camera` can also describe which part of the names is the camera.
"""
import re
from typing import Dict, List, NamedTuple, Optional, Sequence
from core.models import Segment, VideoBase
from core.snippets import Reading, Snippets, camera_names, list_problems, single_camera, video_name

STRING = 'string'
# Not a field of the snippets: the videos whose names only differ by the camera are a snippet
CAMERA = 'camera'
STANDARD_FIELDS = ('subject', 'date', 'session')  # Always in the annotation file
RESERVED_FIELDS = set(Segment.model_fields) - set(STANDARD_FIELDS)
# Letters and digits, but not "_" which is often a separator
CHARACTER = r'[^\W_]'
STAR = '\0'  # "*" in a regular expression which is not finished yet


class NamePattern:
    """
    Parameters
    ----------
    table: dict
        String to look for (key "string"), and the letters that represent each field. Fields
        without letters are ignored. In the string:
        - letters stand for the same number of letters or digits, or at least this number if they
          are followed by "+"
        - "*" stands for anything
        - everything else has to be the same in the names

    Raises
    ------
    ValueError
        If the table is not valid
    """

    def __init__(self, table: Dict[str, str]) -> None:
        self.string = table.get(STRING, '')
        self.codes = {name: code for name, code in table.items() if name != STRING and code}
        self.check()
        # Longest first, as "A" can be one of the codes and "AA" another one
        codes = sorted(self.codes.values(), key=len, reverse=True)
        names = {code: name for name, code in self.codes.items()}
        self._names: List[str] = []  # Of each group
        self._undefined: List[str] = []
        regex = ''
        # The separator is captured by split: codes are at the odd positions
        found = '|'.join(self.code_regex(code) for code in codes)
        for ix, part in enumerate(re.split(f'((?:{found})\\+?)', self.string)):
            if ix % 2 == 1:
                code = part.removesuffix('+')
                at_least = ',' if part.endswith('+') else ''
                regex += f'(?P<field{len(self._names)}>{CHARACTER}{{{len(code)}{at_least}}})'
                self._names.append(names[code])
            else:
                # Series of a same letter, for which the user has probably forgotten a line
                self._undefined += [m[0] for m in re.finditer(r'([^\W\d_])\1+', part)]
                regex += re.escape(part).replace(r'\*', STAR)
        # A field at the edges has to be complete: no match rather than a part of it
        if self.string.startswith(tuple(codes)):
            regex = f'(?<!{CHARACTER}){regex}'
        if self.string.removesuffix('+').endswith(tuple(codes)):
            regex = f'{regex}(?!{CHARACTER})'
        self.regex = self.compile(regex)

    @staticmethod
    def compile(regex: str) -> re.Pattern:
        """
        Finish a regular expression in which each "*" is still STAR.

        With several "*", an ordinary expression tries all the possible lengths of each of them,
        which can take minutes for a single name that does not match. Instead, only the first text
        that is found after each "*" is kept: "(?=(...))" followed by a reference to what it has
        found is never tried again with something else. The result is the same, except when a field
        with "+" would have to be shorter for the following text to be found. This is why the
        ordinary expression is used for the fields with "+", if there are only one or two "*".
        """
        start, *parts = regex.split(STAR)
        parts = [part for part in parts if part]
        if len(parts) < 2 or (len(parts) == 2 and ',}' in regex):
            return re.compile('.*?'.join([start, *parts]))
        return re.compile(start + ''.join(
            f'(?=(?P<step{ix}>.*?{part}))(?P=step{ix})' for ix, part in enumerate(parts)))

    @property
    def fields(self) -> List[str]:
        """Fields to save for each snippet"""
        return [name for name in self.codes if name != CAMERA]

    @staticmethod
    def code_regex(code: str) -> str:
        """Not as a part of a longer series of the same letters"""
        return f'(?<!{code[0]}){code}(?!{code[-1]})'

    def check(self) -> None:
        """Raise a ValueError, with an explanation for the user, if the table is not valid."""
        if not self.string:
            raise ValueError(f'The table has no "{STRING}" line, with the text to look for')
        if not self.codes:
            raise ValueError('Give the letters of at least one field, e.g. date and DDDDDDDD')
        used: Dict[str, str] = {}
        for name, code in self.codes.items():
            if name in RESERVED_FIELDS:
                raise ValueError(f'"{name}" can not be used as a field: it is already in the '
                                 'annotation file, for something else')
            if not code.isalpha():
                raise ValueError(f'{name}: "{code}" must only contain letters')
            if code in used:
                raise ValueError(f'"{code}" is used for both {used[code]} and {name}')
            used[code] = name
            n_found = len(re.findall(self.code_regex(code), self.string))
            if n_found != 1:
                problem = 'is not' if n_found == 0 else 'is several times'
                raise ValueError(f'{name}: "{code}" {problem} in "{self.string}"')

    @classmethod
    def from_text(cls, text: str) -> 'NamePattern':
        """One line per row, with a tab or spaces between the two columns"""
        table: Dict[str, str] = {}
        for line in text.splitlines():
            if line.startswith('\t') and line.strip():
                raise ValueError(f'"{line.strip()}" has no field name')
            line = line.strip()
            if not line:
                continue
            name, *code = line.split('\t' if '\t' in line else None, 1)
            name = name.strip()
            name = name.lower() if name.lower() in (STRING, CAMERA, *STANDARD_FIELDS) else name
            if name in table:
                raise ValueError(f'"{name}" is on several lines')
            table[name] = code[0].strip() if code else ''
        return cls(table)

    def table(self) -> Dict[str, str]:
        """Table as it is saved in the annotation file. The parameter of the constructor."""
        return {STRING: self.string, **self.codes}

    def to_text(self) -> str:
        """Table as it is typed by the user. The opposite of from_text."""
        return '\n'.join(f'{name}\t{code}' for name, code in self.table().items())

    def describe_matches(self, n_found: int, n_total: int) -> str:
        """Text displayed below the table, with some help if not all the names match."""
        text = f'Found in {n_found} of the {n_total} names'
        if n_found == 0 and self._undefined:
            text += f'. No field has these letters: {", ".join(self._undefined)}'
        elif n_found < n_total:
            text += ('. In the string, delete the parts that are not the same in all the names, or '
                     'replace them by letters or *')
        return text

    def read(self, name: str) -> Optional[Dict[str, str]]:
        """Value of each field, in the order of the table. None if the name does not match"""
        match = self.regex.search(name)
        if match is None:
            return None
        values = {name: match[f'field{ix}'] for ix, name in enumerate(self._names)}
        return {name: values[name] for name in self.codes}

    def read_snippet(self, names: 'SnippetNames') -> Optional[Dict[str, str]]:
        """Values found in the names of a snippet. The camera is only in the names of the videos."""
        return self.read(names.video if CAMERA in self.codes else names.snippet)

    def group(self, names: Sequence[str]) -> Reading:
        """
        Snippets of a list of videos. The ones whose names only differ by the camera are together,
        wherever the camera is in the name. Without a camera, each video is a snippet.
        """
        if CAMERA not in self.codes:
            return Reading(single_camera(list(names)))
        snippets: Snippets = {}
        unmatched = []
        group = f'field{self._names.index(CAMERA)}'
        for name in sorted(names):
            match = self.regex.search(name)
            uid = ''
            if match is not None:
                uid = name[:match.start(group)] + name[match.end(group):]
                uid = re.sub(r'^[\W_]+', '', uid)
            if not uid:
                unmatched.append(name)
                continue
            videos = snippets.setdefault(uid, {})
            if match[group] in videos:
                raise ValueError(f'{videos[match[group]]} and {name} would be the same video')
            videos[match[group]] = name
        reading = Reading(snippets, unmatched)
        order = reading.cameras()
        return reading._replace(snippets={
            uid: {camera: videos[camera] for camera in order if camera in videos}
            for uid, videos in snippets.items()})


def first_text(name: str, with_camera: bool = False) -> str:
    """Table to fill, with a real name in which the information can be replaced"""
    fields = [CAMERA] * with_camera + ['date', 'session', 'subject']
    return '\n'.join([f'{STRING}\t{name}', *(f'{field}\t' for field in fields)])


class SnippetNames(NamedTuple):
    """Names in which the information is read"""
    snippet: str  # Without the camera
    video: str  # Of the first camera


def segment_names(segment: Segment) -> SnippetNames:
    """
    The name of the snippet is the part of the names of the videos which is the same for all the
    cameras. Snippets of old annotation files can be identified by something else: the name of the
    first video is used.
    """
    name = video_name(segment.files[0]) if segment.files else segment.uid
    is_part = segment.uid != '' and name.startswith(segment.uid)
    return SnippetNames(segment.uid if is_part else name, name)


def segment_cameras(segment: Segment, table: Optional[Dict[str, str]]) -> List[str]:
    """Name of the camera of each video, with the table of the annotation file if it has a camera"""
    if table and table.get(CAMERA):
        try:
            values = [NamePattern(table).read(video_name(file)) for file in segment.files]
        except ValueError:  # The file was edited by hand
            values = [None]
        cameras = [value[CAMERA] for value in values if value is not None]
        if len(set(cameras)) == len(segment.files):
            return cameras
    return camera_names(segment.files, segment.uid)


def read_fields(segments: List[Segment], pattern: NamePattern) -> List[str]:
    """
    Set the fields of the segments from their names. They are empty if a name does not match.

    Returns
    -------
    unmatched: list of str
        Names that do not match
    """
    unmatched = []
    for segment in segments:
        names = segment_names(segment)
        values = pattern.read_snippet(names)
        if values is None:
            unmatched.append(names.snippet)
        for name in pattern.fields:
            set_field(segment, name, values[name] if values else '')
    return unmatched


def set_field(segment: Segment, name: str, value: str) -> None:
    """
    Standard fields are attributes of the segment, and pydantic keeps the other ones separately.
    """
    if name in STANDARD_FIELDS:
        setattr(segment, name, value)
    else:
        segment.__pydantic_extra__[name] = value


def apply_pattern(vb: VideoBase, pattern: NamePattern) -> List[str]:
    """
    Set the fields of all the segments, and keep the pattern in the file for the next snippets.
    Fields that were only in the previous pattern are removed. Return the names that do not match.

    Raises
    ------
    ValueError
        If no name matches. Nothing is changed.
    """
    if all(pattern.read_snippet(segment_names(segment)) is None for segment in vb.segments):
        raise ValueError(f'"{pattern.string}" was not found in any name')
    for name in set(vb.name_pattern or {}) - {STRING, CAMERA, *pattern.codes}:
        for segment in vb.segments:
            if name in STANDARD_FIELDS:
                set_field(segment, name, '')
            else:
                segment.__pydantic_extra__.pop(name, None)
    vb.name_pattern = pattern.table()
    return read_fields(vb.segments, pattern)


def read_new_segments(vb: VideoBase, segments: List[Segment]) -> List[str]:
    """
    Read the names of segments that were just added, with the pattern of the file if there is one.

    Return the names that do not match.
    """
    return read_fields(segments, NamePattern(vb.name_pattern)) if vb.name_pattern else []


def describe_unmatched(pattern: NamePattern, unmatched: List[str], n_total: int) -> str:
    """Warning for the user, with the first names that do not match."""
    return (f'"{pattern.string}" was not found in {len(unmatched)} of the {n_total} names. Their '
            f'fields are empty ({", ".join(pattern.fields)}):\n{list_problems(unmatched)}')
