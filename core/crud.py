import json
import os
import tempfile
from pathlib import Path
from typing import Dict, List, Union, Tuple, Optional
from pydantic import BaseModel
from core.models import Category, VideoBase, AllGroups, Segment, Annotation
import numpy as np


def create_order(vb: VideoBase,
                 labels_ticked_all: Optional[List[str]] = None):
    """
    Create the order in which videos will be shown.

    Parameters
    ----------
    vb: VideoBase
    labels_ticked_all: list of full labels ("category - label"), optional
        - None: random order
        - Empty: segments without any annotation first
        - Otherwise: segments with at least one of these labels first

    Returns
    -------
    order: np.ndarray
        Indexes of the segments, in the order in which they should be shown
    n_first: int
        Number of segments in the group that is shown first
    """
    n_total = len(vb.segments)
    if labels_ticked_all is None:
        return np.random.permutation(n_total), n_total

    if len(labels_ticked_all) == 0:
        first = ~np.array(vb.segments_have_annotations(), dtype=bool)
    else:
        first = np.any([vb.label_in_segments(label) for label in labels_ticked_all], axis=0)
        first = first.astype(bool)

    order = np.append(np.random.permutation(np.flatnonzero(first)),
                      np.random.permutation(np.flatnonzero(~first)))
    return order, int(first.sum())


def load_videobase(json_path: Union[Path, str]) -> VideoBase:
    return VideoBase.model_validate_json(Path(json_path).read_text(encoding='utf-8-sig'))


def category_problems(categories: List[Category]) -> List[str]:
    """
    List the empty or duplicated names. The same label can be in several categories, as long as
    their full labels ("category - label"), which are saved in the annotations, are different.
    """
    problems = []
    names = set()
    owners = {}
    for cat in categories:
        if cat.name.strip() == '':
            problems.append('a category has no name')
        elif cat.name in names:
            problems.append(f'category "{cat.name}" appears several times')
            continue
        names.add(cat.name)
        for label in cat.labels:
            full = cat.full_label(label)
            if label.strip() == '':
                problems.append(f'empty label in "{cat.name}"')
            elif owners.get(full) == cat.name:
                problems.append(f'label "{label}" is twice in "{cat.name}"')
            elif full in owners:
                problems.append(f'"{full}" can be a label of both "{owners[full]}" '
                                f'and "{cat.name}"')
            owners.setdefault(full, cat.name)
    return problems


def load_labels(json_path: Union[Path, str]) -> List[Category]:
    text = Path(json_path).read_text(encoding='utf-8-sig')
    categories = AllGroups.model_validate_json(text).groups
    problems = category_problems(categories)
    if problems:
        raise ValueError('\n'.join(f'- {p}' for p in problems))
    return categories


def save_json(model: BaseModel, json_path: Union[Path, str]) -> None:
    """
    Write a model to a json file.

    The content goes to a temporary file which then replaces the target: if anything goes wrong
    while writing, the previous version of the file is left untouched.
    """
    json_path = Path(json_path).resolve()
    content = json.dumps(model.model_dump(), indent=2)
    fd, tmp_path = tempfile.mkstemp(dir=json_path.parent, prefix=f'.{json_path.stem}_',
                                    suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as jf:
            jf.write(content)
            jf.flush()
            os.fsync(jf.fileno())
        # mkstemp creates private files, use the permissions a regular file would have
        if json_path.exists():
            os.chmod(tmp_path, json_path.stat().st_mode & 0o777)
        else:
            umask = os.umask(0)
            os.umask(umask)
            os.chmod(tmp_path, 0o666 & ~umask)
        os.replace(tmp_path, json_path)
    except BaseException:
        Path(tmp_path).unlink(missing_ok=True)
        raise


def missing_categories(categories: List[Category]) -> Dict[str, str]:
    """
    Full label of each label, to read files from previous versions, in which annotations are saved
    without their category. Labels which are in several categories are left out: there is no way
    to know which one was meant.
    """
    full_labels = {full for cat in categories for full in cat.full_labels()}
    owners: Dict[str, List[str]] = {}
    for cat in categories:
        for label in cat.labels:
            owners.setdefault(label, []).append(cat.full_label(label))
    return {label: fulls[0] for label, fulls in owners.items()
            if len(fulls) == 1 and label not in full_labels}


def add_categories(vb: VideoBase, categories: List[Category]) -> bool:
    """
    Add their category to the annotations of previous versions, when there is no ambiguity.
    Other ones are left as they are. Return True if anything changed.
    """
    full = missing_categories(categories)
    changed = False
    for seg in vb.segments:
        for an in seg.annotations:
            if any(lb in full for lb in an.labels):
                an.labels = list(dict.fromkeys(full.get(lb, lb) for lb in an.labels))
                changed = True
    return changed


def annotated_path(source: Union[Path, str], date: str) -> Path:
    """Path of a new file, next to the source one, in which to save the annotations."""
    source = Path(source)
    path = source.parent / f'{source.stem}_{date}.json'
    n = 2
    while path.exists():
        path = source.parent / f'{source.stem}_{date}_{n}.json'
        n += 1
    return path


def resolve_video_path(file: str, folder: str, json_path: Union[Path, str]) -> Path:
    """
    Find a video file. Relative paths are searched for, in this order, from:
    the current directory, the `folder` of the segment, the directory of the json file, and
    the `folder` of the segment relative to the directory of the json file.
    """
    json_dir = Path(json_path).parent
    candidates = [Path(file), Path(folder) / file, json_dir / file, json_dir / folder / file]
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(f'Video not found: {file}')


def find_category(categories: List[Category], category: str) -> Union[Tuple[int, Category], None]:
    """
    Find a category, and its index, by its name

    Parameters
    ----------
    categories: List[Category]
    category: str

    Returns
    -------
    ix: int
    cat: Category
    """
    for ix, cat in enumerate(categories):
        if cat.name == category:
            return ix, cat
    return None


def create_label(categories: List[Category], category: str, label: str) -> List[Category]:
    """
    Add a label to a given category. Creates the category if needed.
    Avoids duplicating labels in the same category

    Parameters
    ----------
    categories: List[Category]
    category: str
        Name of the category to add to
    label: str

    Returns
    -------
    cat: List[Category]

    """
    if label.strip() == '' or category.strip() == '':
        raise ValueError('The label and its category can not be empty')
    match = find_category(categories, category)
    if match is not None and label in match[1].labels:
        return categories
    check_available(categories, f'{category} - {label}')
    if match is None:
        categories.append(Category(name=category, labels=[label]))
    else:
        match[1].labels.append(label)
    return categories


def check_available(categories: List[Category], full_label: str) -> None:
    if any(full_label in cat.full_labels() for cat in categories):
        raise ValueError(f'"{full_label}" already exists')


def create_annotation(segment: Segment, user: str, date: str, label: str) -> Segment:
    """
    Add a label to a given segment. Either to an existing annotation session or to a new one.
    Nothing is done if the user already set this label, in this session or in a previous one.

    Parameters
    ----------
    segment: Segment
    user: str
    date: str
    label: str
        Full label: "category - label"

    Returns
    -------
    segment: models.Segment
        Updated segment
    """
    if label in segment.user_labels(user):
        return segment
    for an in segment.annotations:
        if an.user == user and an.date == date:
            an.labels.append(label)
            return segment
    segment.annotations.append(Annotation(user=user, date=date, labels=[label]))
    return segment


def remove_annotation(segment: Segment, user: str, label: str) -> Segment:
    """
    Remove a label from all the annotation sessions of a user. Other users are not affected.
    Sessions that have no label left are removed, so that the segment counts as unlabelled again.

    Parameters
    ----------
    segment: Segment
    user: str
    label: str
        Full label: "category - label"

    Returns
    -------
    segment: models.Segment
        Updated segment
    """
    kept = []
    for an in segment.annotations:
        if an.user == user and label in an.labels:
            an.labels = [lb for lb in an.labels if lb != label]
            if not an.labels:
                continue
        kept.append(an)
    segment.annotations = kept
    return segment


def rename_label(categories: List[Category], vb: Optional[VideoBase], category: str, old_label: str,
                 new_label: str) -> Tuple[List[Category], Optional[VideoBase]]:
    """Rename a label of a category, and in all the annotations (of all users) of a VideoBase."""
    match = find_category(categories, category)
    if match is None or old_label not in match[1].labels:
        raise ValueError(f'{old_label} is not a label of {category}. Can not be renamed')
    if new_label.strip() == '':
        raise ValueError('The new label can not be empty')
    if new_label == old_label:
        return categories, vb
    _, cat = match
    old_full, new_full = cat.full_label(old_label), cat.full_label(new_label)
    # Would merge both labels, with no way to tell them apart afterwards
    check_available(categories, new_full)
    cat.labels = [new_label if lb == old_label else lb for lb in cat.labels]
    for seg in (vb.segments if vb is not None else []):
        for an in seg.annotations:
            renamed = [new_full if lb == old_full else lb for lb in an.labels]
            an.labels = list(dict.fromkeys(renamed))
    return categories, vb


def rename_category(categories: List[Category], vb: Optional[VideoBase], old_name: str,
                    new_name: str) -> Tuple[List[Category], Optional[VideoBase]]:
    """
    Rename a category, and in all the annotations (of all users) of a VideoBase. This includes the
    annotations whose label is not in the category anymore.
    """
    match = find_category(categories, old_name)
    if match is None:
        raise ValueError(f'{old_name} is not a valid category. Can not be renamed')
    if new_name.strip() == '':
        raise ValueError('The new name can not be empty')
    if new_name == old_name:
        return categories, vb
    ix, cat = match
    renamed = cat.model_copy(update={'name': new_name})
    problems = category_problems([*categories[:ix], renamed, *categories[ix + 1:]])
    if problems:
        raise ValueError('\n'.join(problems))

    # A category can start with the name of another one: "a" and "a - b"
    longer = tuple(c.full_label('') for c in categories
                   if c.name.startswith(cat.full_label('')))

    def new_label(label: str) -> str:
        if label in own or (label.startswith(cat.full_label('')) and not label.startswith(longer)):
            return renamed.full_label(label[len(cat.full_label('')):])
        return label

    own = set(cat.full_labels())
    for seg in (vb.segments if vb is not None else []):
        for an in seg.annotations:
            an.labels = list(dict.fromkeys(new_label(lb) for lb in an.labels))
    categories[ix] = renamed
    return categories, vb
