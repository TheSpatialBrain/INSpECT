"""
Read information, such as the subject or the date, from the names of the videos.

The user describes the names with a table: the `string` to look for, in which each piece of
information is replaced by letters, and the letters of each field. Then with "20211213_02_07_RF12":

    string   DDDDDDDD_SS_TT_AAAA
    date     DDDDDDDD
    session  SS
    trial    TT
    subject  AAAA
"""
import re
from typing import Dict, List, Optional
from core.models import Segment, VideoBase
from core.snippets import list_problems, video_name

STRING = 'string'
STANDARD_FIELDS = ('subject', 'date', 'session')  # Always in the annotation file
RESERVED_FIELDS = set(Segment.model_fields) - set(STANDARD_FIELDS)
# Letters and digits, but not "_" which is often a separator
CHARACTER = r'[^\W_]'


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
                regex += f'({CHARACTER}{{{len(code)}{at_least}}})'
                self._names.append(names[code])
            else:
                # Series of a same letter, for which the user has probably forgotten a line
                self._undefined += [m[0] for m in re.finditer(r'([^\W\d_])\1+', part)]
                regex += re.escape(part).replace(r'\*', '.*?')
        # A field at the edges has to be complete: no match rather than a part of it
        if self.string.startswith(tuple(codes)):
            regex = f'(?<!{CHARACTER}){regex}'
        if self.string.removesuffix('+').endswith(tuple(codes)):
            regex = f'{regex}(?!{CHARACTER})'
        self.regex = re.compile(regex)

    @staticmethod
    def code_regex(code: str) -> str:
        "Not as a part of a longer series of the same letters"
        return f'(?<!{code[0]}){code}(?!{code[-1]})'

    def check(self) -> None:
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
        "One line per row, with a tab or spaces between the two columns"
        table: Dict[str, str] = {}
        for line in text.splitlines():
            if line.startswith('\t') and line.strip():
                raise ValueError(f'"{line.strip()}" has no field name')
            line = line.strip()
            if not line:
                continue
            name, *code = line.split('\t' if '\t' in line else None, 1)
            name = name.strip()
            name = name.lower() if name.lower() in (STRING, *STANDARD_FIELDS) else name
            if name in table:
                raise ValueError(f'"{name}" is on several lines')
            table[name] = code[0].strip() if code else ''
        return cls(table)

    def table(self) -> Dict[str, str]:
        return {STRING: self.string, **self.codes}

    def to_text(self) -> str:
        return '\n'.join(f'{name}\t{code}' for name, code in self.table().items())

    def describe_matches(self, n_found: int, n_total: int) -> str:
        text = f'Found in {n_found} of the {n_total} names'
        if n_found == 0 and self._undefined:
            text += f'. No field has these letters: {", ".join(self._undefined)}'
        return text

    def read(self, name: str) -> Optional[Dict[str, str]]:
        "Value of each field, in the order of the table. None if the name does not match"
        match = self.regex.search(name)
        if match is None:
            return None
        values = dict(zip(self._names, match.groups(), strict=True))
        return {name: values[name] for name in self.codes}


def first_text(name: str) -> str:
    "Table to fill, with a real name in which the information can be replaced"
    return '\n'.join([f'{STRING}\t{name}', 'date\t', 'session\t', 'subject\t'])


def segment_name(segment: Segment) -> str:
    """
    Name in which the information is read: the part of the names of the videos which is the same
    for all the cameras. Snippets of old annotation files can be identified by something else: the
    name of the first video is used.
    """
    name = video_name(segment.files[0]) if segment.files else segment.uid
    return segment.uid if segment.uid and name.startswith(segment.uid) else name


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
        values = pattern.read(segment_name(segment))
        if values is None:
            unmatched.append(segment_name(segment))
            values = dict.fromkeys(pattern.codes, '')
        for name, value in values.items():
            set_field(segment, name, value)
    return unmatched


def set_field(segment: Segment, name: str, value: str) -> None:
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
    if all(pattern.read(segment_name(segment)) is None for segment in vb.segments):
        raise ValueError(f'"{pattern.string}" was not found in any name')
    for name in set(vb.name_pattern or {}) - {STRING, *pattern.codes}:
        for segment in vb.segments:
            if name in STANDARD_FIELDS:
                set_field(segment, name, '')
            else:
                segment.__pydantic_extra__.pop(name, None)
    vb.name_pattern = pattern.table()
    return read_fields(vb.segments, pattern)


def read_new_segments(vb: VideoBase, segments: List[Segment]) -> List[str]:
    "Use the pattern of the file, if there is one, for segments that were just added"
    return read_fields(segments, NamePattern(vb.name_pattern)) if vb.name_pattern else []


def describe_unmatched(pattern: NamePattern, unmatched: List[str], n_total: int) -> str:
    return (f'"{pattern.string}" was not found in {len(unmatched)} of the {n_total} names. Their '
            f'fields are empty ({", ".join(pattern.codes)}):\n{list_problems(unmatched)}')
