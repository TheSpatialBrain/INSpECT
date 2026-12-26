import re
import zipfile
from pathlib import Path
import pytest
from core.label_import import parse_labels, read_labels

ROOT = Path(__file__).parents[1]
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
ODT = ' '.join(f'xmlns:{k}="urn:oasis:names:tc:opendocument:xmlns:{k}:1.0"'
               for k in ('office', 'text'))
VALID = [(0, 'Move'), (1, 'walk'), (1, 'run'), (0, 'Other'), (1, 'groom')]
EXPECTED = [('Move', ['walk', 'run']), ('Other', ['groom'])]


def write_txt(path, items):
    path.write_text('\n'.join({0: '', 1: '- '}[level] + text for level, text in items))


def write_docx(path, items):
    def paragraph(level, text):
        numbering = '' if level is None else (
            f'<w:pPr><w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="1"/></w:numPr></w:pPr>')
        return f'<w:p>{numbering}<w:r><w:t>{text}</w:t></w:r></w:p>'
    content = ''.join(paragraph(*item) for item in items)
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('word/document.xml',
                         f'<w:document {W}><w:body>{content}</w:body></w:document>')


def write_odt(path, items):
    def paragraph(level, text):
        depth = 0 if level is None else level + 1
        return ('<text:list><text:list-item>' * depth + f'<text:p>{text}</text:p>'
                + '</text:list-item></text:list>' * depth)
    content = ''.join(paragraph(*item) for item in items)
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('content.xml', f'<office:document-content {ODT}><office:body><office:text>'
                                        f'{content}</office:text></office:body>'
                                        '</office:document-content>')


WRITERS = {'.txt': write_txt, '.docx': write_docx, '.odt': write_odt}


def read(path):
    return [(c.name, c.labels) for c in read_labels(path)]


@pytest.mark.parametrize('suffix', WRITERS)
def test_examples_are_identical(suffix):
    categories = read_labels(ROOT / f'examples/labels{suffix}')
    assert len(categories) == 8
    assert categories == read_labels(ROOT / 'examples/labels.txt')


@pytest.mark.parametrize('suffix', WRITERS)
def test_valid_structure(tmp_path, suffix):
    path = tmp_path / f'doc{suffix}'
    WRITERS[suffix](path, VALID)
    assert read(path) == EXPECTED


@pytest.mark.parametrize('suffix', WRITERS)
def test_same_label_in_two_categories(tmp_path, suffix):
    path = tmp_path / f'doc{suffix}'
    WRITERS[suffix](path, [*VALID, (1, 'walk')])
    assert read(path) == [('Move', ['walk', 'run']), ('Other', ['groom', 'walk'])]


@pytest.mark.parametrize('suffix', WRITERS)
@pytest.mark.parametrize('items, message', [
    ([], 'the file is empty'),
    ([(1, 'walk'), *VALID], '("walk"): label without a category'),
    ([*VALID, (0, 'Last')], 'category "Last" has no label'),
    ([*VALID, (0, 'Move'), (1, 'jump')], 'category "Move" appears several times'),
    ([*VALID, (1, 'groom')], 'label "groom" is twice in "Other"')])
def test_invalid_structure(tmp_path, suffix, items, message):
    path = tmp_path / f'doc{suffix}'
    WRITERS[suffix](path, items)
    with pytest.raises(ValueError) as error:
        read_labels(path)
    assert message in str(error.value)


@pytest.mark.parametrize('suffix', ['.docx', '.odt'])
@pytest.mark.parametrize('level, message', [
    (None, 'paragraph 6 ("x"): not part of a list'),
    (2, 'paragraph 6 ("x"): too many levels')])
def test_invalid_document_level(tmp_path, suffix, level, message):
    path = tmp_path / f'doc{suffix}'
    WRITERS[suffix](path, [*VALID, (level, 'x')])
    with pytest.raises(ValueError) as error:
        read_labels(path)
    assert message in str(error.value)


@pytest.mark.parametrize('line, message', [
    ('- ', 'line 3: empty label'), ('* run', 'line 3 ("* run"): labels have to start with')])
def test_invalid_text_line(tmp_path, line, message):
    path = tmp_path / 'doc.txt'
    path.write_text(f'Move\n- walk\n{line}\n')
    with pytest.raises(ValueError) as error:
        read_labels(path)
    assert message in str(error.value)


@pytest.mark.parametrize('encoding', ['utf-8', 'utf-8-sig', 'utf-16', 'cp1252'])
def test_text_variants(tmp_path, encoding):
    path = tmp_path / 'doc.TXT'
    path.write_bytes('Déplacement\r\n\r\n  -  marche   lente \r\n-saut\r\n'.encode(encoding))
    assert read(path) == [('Déplacement', ['marche lente', 'saut'])]


def test_word_list_styles(tmp_path):
    "List Bullet and List Bullet 2 are different lists, without explicit level"
    def style(name):
        return (f'<w:style w:styleId="{name.replace(" ", "")}"><w:name w:val="{name}"/>'
                '<w:pPr><w:numPr><w:numId w:val="3"/></w:numPr></w:pPr></w:style>')

    def paragraph(style_id, text):
        return (f'<w:p><w:pPr><w:pStyle w:val="{style_id}"/></w:pPr>'
                f'<w:del><w:r><w:delText>deleted</w:delText></w:r></w:del>'
                f'<w:r><w:t>{text[:2]}</w:t></w:r><w:r><w:t>{text[2:]}</w:t></w:r></w:p>')
    path = tmp_path / 'doc.docx'
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('word/styles.xml', f'<w:styles {W}>{style("List Bullet")}'
                                            f'{style("List Bullet 2")}</w:styles>')
        archive.writestr('word/document.xml', f'<w:document {W}><w:body>'
                         f'{paragraph("ListBullet", "Move")}{paragraph("ListBullet2", "walk")}'
                         '</w:body></w:document>')
    assert read(path) == [('Move', ['walk'])]


@pytest.mark.parametrize('name', ['labels.doc', 'labels.docx', 'labels.odt'])
def test_unreadable_document(tmp_path, name):
    (tmp_path / name).write_text('something else')
    with pytest.raises(ValueError, match=name):
        read_labels(tmp_path / name)


def test_typed_labels():
    categories = parse_labels('Rearing\n- Initiation\n-Rearing  up\n\nLocomotion\n- Walking\n')
    assert [(c.name, c.labels) for c in categories] == [
        ('Rearing', ['Initiation', 'Rearing up']), ('Locomotion', ['Walking'])]
    for text, message in [('- x', 'line 1 ("x"): label without'), ('a', '"a" has no label'),
                          ('a\n* x', 'hyphen'), ('a\n- x\n- x', 'twice')]:
        with pytest.raises(ValueError, match=re.escape(message)):
            parse_labels(text)


def test_empty_word_document(tmp_path):
    with zipfile.ZipFile(tmp_path / 'a.docx', 'w') as archive:
        archive.writestr('word/document.xml', '<document/>')
    with pytest.raises(ValueError, match='not a valid .docx document'):
        read_labels(tmp_path / 'a.docx')
