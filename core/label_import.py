"""
Read the labels of a project from a text file, a Word (.docx) or a Writer (.odt) document.

The expected structure is described in docs/labels.md.
"""
import codecs
import re
import zipfile
from pathlib import Path
from typing import Iterator, List, NamedTuple, Optional, Union
from xml.etree import ElementTree
from core.crud import category_problems
from core.models import Category

DOCUMENT_SUFFIXES = ('.txt', '.docx', '.odt')
MAX_PROBLEMS = 10


class Item(NamedTuple):
    """Non-empty line of a text file, or paragraph of a document"""
    where: str
    level: Optional[int]  # 0: category, 1: label, more: too deep, None: not in a list
    text: str


def read_labels(source: Union[Path, str]) -> List[Category]:
    """
    Read the categories and labels of a text file, a Word document or a Writer document.

    Raises a ValueError if the structure is not the expected one. The message lists the problems.
    """
    source = Path(source)
    suffix = source.suffix.lower()
    if suffix == '.txt':
        items = read_txt(source)
    elif suffix in ('.docx', '.odt'):
        try:
            items = list(read_docx(source) if suffix == '.docx' else read_odt(source))
        except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, RuntimeError) as e:
            # RuntimeError: protected by a password
            raise ValueError(f'{source.name} is not a valid {suffix} document') from e
    else:
        raise ValueError(f'{source.name}: only {", ".join(DOCUMENT_SUFFIXES)} files are supported. '
                         'Other documents have to be saved in one of these formats first')
    return build_categories(items, source.name)


def parse_labels(text: str) -> List[Category]:
    """
    Read the categories and labels of a text typed in the interface, with the structure of the text
    files.

    Raises a ValueError that lists the problems, as read_labels.
    """
    return build_categories(parse_lines(text, 'the text'), 'the text')


def build_categories(items: List[Item], name: str) -> List[Category]:
    """
    Last step for all the formats: put the labels in their category, and check the structure.

    name is the one of the document, for the message of the ValueError which lists the problems.
    """
    categories: List[Category] = []
    problems = []
    for where, level, text in items:
        quoted = f'{where} ("{text}")'
        if level is None:
            problems.append(f'{quoted}: not part of a list')
        elif text == '':
            problems.append(f'{where}: empty label')
        elif level == 0:
            categories.append(Category(name=text, labels=[]))
        elif level > 1:
            problems.append(f'{quoted}: too many levels, only categories and labels are expected')
        elif not categories:
            problems.append(f'{quoted}: label without a category')
        else:
            categories[-1].labels.append(text)
    if not items:
        problems.append('the file is empty')
    if not problems:  # Otherwise, these ones may only be consequences of the previous ones
        problems = [f'category "{c.name}" has no label' for c in categories if not c.labels]
        problems += category_problems(categories)
    if problems:
        shown = [f'- {p}' for p in problems[:MAX_PROBLEMS]]
        if len(problems) > MAX_PROBLEMS:
            shown.append(f'... and {len(problems) - MAX_PROBLEMS} more')
        raise ValueError(f'The structure of {name} is not valid:\n' + '\n'.join(shown))
    return categories


def clean(text: str) -> str:
    """Without the spaces around the text, and with a single one between the words."""
    return ' '.join(text.split())


# Text files
def decode(content: bytes) -> str:
    """Text files have no information about their encoding: try the usual ones."""
    if content.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return content.decode('utf-16')
    try:
        return content.decode('utf-8-sig')
    except UnicodeDecodeError:
        return content.decode('cp1252')  # Older Windows editors


def read_txt(source: Path) -> List[Item]:
    """Items of a text file."""
    return parse_lines(decode(source.read_bytes()), source.name)


def parse_lines(text: str, name: str) -> List[Item]:
    """
    One item per line that is not empty. Labels start with a hyphen, and the other lines are
    categories.
    """
    items = []
    for n, line in enumerate(text.splitlines(), start=1):
        line = clean(line)
        if line == '':
            continue
        where = f'line {n}'
        if line.startswith('-'):
            items.append(Item(where, 1, line[1:].strip()))
        elif re.match('[*+•·‣▪◦–—]', line):
            # Would otherwise silently become a category
            raise ValueError(f'The structure of {name} is not valid:\n'
                             f'- {where} ("{line}"): labels have to start with a hyphen "-"')
        else:
            items.append(Item(where, 0, line))
    return items


# Documents: zip files containing xml. Tags are compared without their namespace, as it depends
# on the version of the format
def read_xml(source: Path, member: str) -> ElementTree.Element:
    """Parse one of the files of a Word or Writer document, which is a zip archive."""
    with zipfile.ZipFile(source) as archive:
        return ElementTree.fromstring(archive.read(member))


def tag(element: ElementTree.Element) -> str:
    """Name of an element, without its namespace."""
    return element.tag.rpartition('}')[2]


def attribute(element: Optional[ElementTree.Element], name: str) -> Optional[str]:
    """Value of an attribute, from its name without namespace. None if it is not there."""
    if element is None:
        return None
    return next((v for k, v in element.attrib.items() if k.rpartition('}')[2] == name), None)


def read_docx(source: Path) -> Iterator[Item]:
    """
    Items of a Word document, one per paragraph.

    In this format, a list is not an element that contains its items: each paragraph has a list
    number and a level, that can be written in the paragraph itself or in its style.
    """
    try:
        styles = {attribute(s, 'styleId'): s
                  for s in read_xml(source, 'word/styles.xml').iterfind('{*}style')}
    except KeyError:
        styles = {}

    def list_level(paragraph: ElementTree.Element) -> Optional[int]:
        """The list can be set by the paragraph itself, by its style or by a parent of its style"""
        level = num_id = style_level = None
        element, seen = paragraph, set()
        while element is not None:
            properties = element.find('{*}pPr')
            if properties is not None:
                numbering = properties.find('{*}numPr')
                if numbering is not None:
                    if level is None:
                        level = attribute(numbering.find('{*}ilvl'), 'val')
                    if num_id is None:
                        num_id = attribute(numbering.find('{*}numId'), 'val')
            if element is paragraph:
                style_id = None if properties is None else attribute(
                    properties.find('{*}pStyle'), 'val')
            else:
                # Built-in styles such as "List Bullet 2" are different lists, all of level 0
                name = attribute(element.find('{*}name'), 'val') or ''
                match = re.fullmatch(r'list (?:bullet|number) (\d)', name.lower())
                if match is not None and style_level is None:
                    style_level = int(match[1]) - 1
                style_id = attribute(element.find('{*}basedOn'), 'val')
            element = None if style_id in seen else styles.get(style_id)
            seen.add(style_id)
        if num_id is None or num_id == '0':  # 0: removed from the list
            return None
        return max(int(level or 0), style_level or 0)

    body = read_xml(source, 'word/document.xml').find('{*}body')
    if body is None:
        raise KeyError('body')
    for n, paragraph in enumerate(body.iterfind('.//{*}p'), start=1):
        # Deleted text (tracked changes) has another tag
        parts = [(e.text or '') if tag(e) == 't' else ' '
                 for e in paragraph.iter() if tag(e) in ('t', 'tab', 'br')]
        text = clean(''.join(parts))
        if text != '':
            yield Item(f'paragraph {n}', list_level(paragraph), text)


def read_odt(source: Path) -> Iterator[Item]:
    """Items of a Writer document, one per paragraph. The level is the number of lists around it."""
    ignored = ('tracked-changes', 'annotation', 'note', 'sequence-decls')

    def content(element: ElementTree.Element) -> str:
        """
        Text of a paragraph, including its formatted parts, but not the notes and the comments.
        """
        text = element.text or ''
        for child in element:
            if tag(child) in ('s', 'tab', 'line-break'):
                text += ' '
            elif tag(child) not in ignored:
                text += content(child)
            text += child.tail or ''
        return text

    def paragraphs(element: ElementTree.Element, depth: int):
        """Depth and text of all the paragraphs. depth is the number of lists around the element."""
        for child in element:
            if tag(child) in ('p', 'h'):
                yield depth, clean(content(child))
            elif tag(child) not in ignored:
                yield from paragraphs(child, depth + (tag(child) == 'list'))

    text = read_xml(source, 'content.xml').find('{*}body/{*}text')
    if text is None:
        raise KeyError('text')
    for n, (depth, paragraph) in enumerate(paragraphs(text, 0), start=1):
        if paragraph != '':
            yield Item(f'paragraph {n}', depth - 1 if depth > 0 else None, paragraph)
