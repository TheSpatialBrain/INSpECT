"""
Generate a labels file from a text file, or from a Word (.docx) or Writer (.odt) document.

The expected structure is described in the "Labels file" section of the README.
"""
import codecs
import re
import zipfile
from pathlib import Path
from typing import Iterator, List, NamedTuple, Optional, Union
from xml.etree import ElementTree
from core.crud import category_problems, save_json
from core.models import AllGroups, Category

DOCUMENT_SUFFIXES = ('.txt', '.docx', '.odt')
MAX_PROBLEMS = 10


class Item(NamedTuple):
    "Non-empty line of a text file, or paragraph of a document"
    where: str
    level: Optional[int]  # 0: category, 1: label, more: too deep, None: not in a list
    text: str


def generate_labels_from_file(source: Union[Path, str], json_path: Union[Path, str, None] = None,
                              overwrite: bool = False) -> Path:
    """
    Generate a json labels file from a text file, a Word document or a Writer document.

    Parameters
    ----------
    source: path
        .txt, .docx or .odt file
    json_path: path, optional
        File to create. Defaults to `labels.json`, in the same folder as the source
    overwrite: bool
        Replace the json file if it already exists

    Returns
    -------
    json_path: Path
        File that was created

    Raises
    ------
    ValueError
        The structure of the source is not the expected one. The message lists all the problems
    FileExistsError
        The json file already exists, and overwrite is False
    """
    source = Path(source)
    json_path = source.parent / 'labels.json' if json_path is None else Path(json_path)
    categories = read_labels(source)
    if json_path.exists() and not overwrite:
        raise FileExistsError(f'{json_path} already exists')
    save_json(AllGroups(groups=categories), json_path)
    return json_path


def read_labels(source: Union[Path, str]) -> List[Category]:
    "Read the categories and labels of a document, after checking that its structure is valid."
    source = Path(source)
    suffix = source.suffix.lower()
    if suffix == '.txt':
        items = read_txt(source)
    elif suffix in ('.docx', '.odt'):
        try:
            items = list(read_docx(source) if suffix == '.docx' else read_odt(source))
        except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
            raise ValueError(f'{source.name} is not a valid {suffix} document') from e
    else:
        raise ValueError(f'{source.name}: only {", ".join(DOCUMENT_SUFFIXES)} files are supported. '
                         'Other documents have to be saved in one of these formats first')
    return build_categories(items, source.name)


def build_categories(items: List[Item], name: str) -> List[Category]:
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
    return ' '.join(text.split())


# Text files
def decode(content: bytes) -> str:
    if content.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return content.decode('utf-16')
    try:
        return content.decode('utf-8-sig')
    except UnicodeDecodeError:
        return content.decode('cp1252')  # Older Windows editors


def read_txt(source: Path) -> List[Item]:
    items = []
    for n, line in enumerate(decode(source.read_bytes()).splitlines(), start=1):
        line = clean(line)
        if line == '':
            continue
        where = f'line {n}'
        if line.startswith('-'):
            items.append(Item(where, 1, line[1:].strip()))
        elif re.match('[*+•·‣▪◦–—]', line):
            # Would otherwise silently become a category
            raise ValueError(f'The structure of {source.name} is not valid:\n'
                             f'- {where} ("{line}"): labels have to start with a hyphen "-"')
        else:
            items.append(Item(where, 0, line))
    return items


# Documents: zip files containing xml. Tags are compared without their namespace, as it depends
# on the version of the format
def read_xml(source: Path, member: str) -> ElementTree.Element:
    with zipfile.ZipFile(source) as archive:
        return ElementTree.fromstring(archive.read(member))


def tag(element: ElementTree.Element) -> str:
    return element.tag.rpartition('}')[2]


def attribute(element: Optional[ElementTree.Element], name: str) -> Optional[str]:
    if element is None:
        return None
    return next((v for k, v in element.attrib.items() if k.rpartition('}')[2] == name), None)


def read_docx(source: Path) -> Iterator[Item]:
    try:
        styles = {attribute(s, 'styleId'): s
                  for s in read_xml(source, 'word/styles.xml').iterfind('{*}style')}
    except KeyError:
        styles = {}

    def list_level(paragraph: ElementTree.Element) -> Optional[int]:
        "The list can be set by the paragraph itself, by its style or by a parent of its style"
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
    for n, paragraph in enumerate(body.iterfind('.//{*}p'), start=1):
        # Deleted text (tracked changes) has another tag
        parts = [(e.text or '') if tag(e) == 't' else ' '
                 for e in paragraph.iter() if tag(e) in ('t', 'tab', 'br')]
        text = clean(''.join(parts))
        if text != '':
            yield Item(f'paragraph {n}', list_level(paragraph), text)


def read_odt(source: Path) -> Iterator[Item]:
    ignored = ('tracked-changes', 'annotation', 'note', 'sequence-decls')

    def content(element: ElementTree.Element) -> str:
        text = element.text or ''
        for child in element:
            if tag(child) in ('s', 'tab', 'line-break'):
                text += ' '
            elif tag(child) not in ignored:
                text += content(child)
            text += child.tail or ''
        return text

    def paragraphs(element: ElementTree.Element, depth: int):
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
