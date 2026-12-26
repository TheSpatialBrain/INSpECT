"""
Create, read, update and delete (CRUD): everything that can be done with an annotation file.

The content of the file is a VideoBase, called `vb` in the code, see core/models.py. The functions
do not depend on the interface, and are in this order:

- order of the snippets, reading and saving the file
- history: previous versions of the file, in a hidden folder
- location of the videos
- changes of the labels, of the categories and of the annotations
- filter

Labels are identified by their full name, "category - label", in the annotations and in the
shortcuts. Renaming or moving a label is then changing this text everywhere in the file.

Most functions that change the labels have these two arguments, and modify them in place:

- categories: list of the categories of the project, with their labels
- vb: content of the annotation file, or None if the labels are changed before creating the file

They raise a ValueError if the change is not possible, with a message for the user.
"""
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, Iterable, List, NamedTuple, Optional, Set, Tuple, Union
from pydantic import BaseModel
from core.models import Category, VideoBase, Segment, Annotation, normalize_user
import numpy as np

# Number of versions of an annotation file that are kept, in addition to the first one
MAX_VERSIONS = 20
DATE_FORMAT = '%Y_%m_%d-%H_%M_%S'
VERSION_REGEX = r'_(\d{4}_\d{2}_\d{2}-\d{2}_\d{2}_\d{2})(?:_(\d+))?'
HISTORY_FOLDER = '.annotation_history'
# Next to the annotation file, before there was a folder
OLD_VERSION_REGEX = r'\.(.+)' + VERSION_REGEX.replace(r'(?:_(\d+))?', r'(?:_\d+)?') + r'\.json'


def create_order(vb: VideoBase, user: str) -> np.ndarray:
    """Random order in which to show the segments. The ones that this user has not seen first"""
    seen = np.array(vb.segments_seen_by(user), dtype=bool)
    return np.append(np.random.permutation(np.flatnonzero(~seen)),
                     np.random.permutation(np.flatnonzero(seen)))


def load_videobase(json_path: Union[Path, str]) -> VideoBase:
    """Read an annotation file. Raises a ValueError if its content is not valid (pydantic too)."""
    vb = VideoBase.model_validate_json(Path(json_path).read_text(encoding='utf-8-sig'))
    problems = category_problems(vb.get_categories())
    if problems:
        raise ValueError('The labels are not valid:\n' + '\n'.join(f'- {p}' for p in problems))
    return vb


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


def undefined_labels(vb: VideoBase, categories: List[Category]) -> List[str]:
    """Labels that are used in the annotations, but that can not be displayed."""
    defined = {full for cat in categories for full in cat.full_labels()}
    defined.update(missing_categories(categories))
    used = {lb for seg in vb.segments for an in seg.annotations for lb in an.labels}
    return sorted(used - defined)


def dated_path(source: Union[Path, str], date: str,
               folder: Union[Path, str, None] = None) -> Path:
    """Path of a new file with the date in its name, by default in the folder of the source one."""
    source = Path(source)
    folder = source.parent if folder is None else Path(folder)
    path = folder / f'{source.stem}_{date}.json'
    n = 2
    while path.exists():
        path = folder / f'{source.stem}_{date}_{n}.json'
        n += 1
    return path


def history_folder(json_path: Union[Path, str]) -> Path:
    """Folder with the previous versions of the annotation files which are in the same folder."""
    return Path(json_path).parent / HISTORY_FOLDER


def create_history_folder(json_path: Union[Path, str]) -> Path:
    """Hidden folder of the previous versions, which is created if needed."""
    folder = history_folder(json_path)
    if not folder.is_dir():
        folder.mkdir(exist_ok=True)
        set_hidden(folder, True)
    return folder


def set_hidden(path: Path, hidden: bool) -> None:
    """On Windows, where a dot at the beginning of the name is not enough."""
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.kernel32.SetFileAttributesW(str(path), 2 if hidden else 128)  # Or normal


def move_old_versions(json_path: Union[Path, str]) -> int:
    """
    Move the previous versions which are next to the annotation files, as they were before there
    was a history folder. Return their number. The ones that can not be moved are still listed.
    """
    n_moved = 0
    for path in sorted(Path(json_path).parent.iterdir()):
        match = re.fullmatch(OLD_VERSION_REGEX, path.name)
        if match is None or not path.is_file():
            continue
        try:
            target = dated_path(f'{match[1]}.json', match[2], create_history_folder(json_path))
            path.rename(target)
        except FileNotFoundError:  # Moved by someone else at the same time
            continue
        set_hidden(target, False)  # The folder is hidden
        n_moved += 1
    return n_moved


def list_versions(json_path: Union[Path, str]) -> List[Path]:
    """Previous versions of an annotation file, from the oldest to the newest."""
    json_path = Path(json_path)
    name = re.escape(json_path.stem) + VERSION_REGEX + r'\.json'
    versions = []
    for folder, regex in [(history_folder(json_path), name), (json_path.parent, r'\.' + name)]:
        for path in (folder.iterdir() if folder.is_dir() else []):
            match = re.fullmatch(regex, path.name)
            if match is not None:
                versions.append((match[1], int(match[2] or 1), path))
    return [path for _, _, path in sorted(versions)]


def is_version(json_path: Union[Path, str]) -> bool:
    """Return True for a file of the history."""
    path = Path(json_path).absolute()
    return (path.parent.name == HISTORY_FOLDER
            or re.fullmatch(OLD_VERSION_REGEX, path.name) is not None)


def save_version(json_path: Union[Path, str], date: Optional[str] = None,
                 max_versions: int = MAX_VERSIONS) -> Path:
    """
    Copy an annotation file to its history, before modifying it: `<name>_<date>.json`, in the
    history folder. The first version is always kept, and only the last ones (max_versions) after
    it. The date is the current one by default.
    """
    if date is None:
        date = datetime.now().strftime(DATE_FORMAT)
    version = dated_path(json_path, date, create_history_folder(json_path))
    shutil.copyfile(json_path, version)
    for old in list_versions(json_path)[1:-max_versions]:
        old.unlink()
    return version


def version_date(version: Union[Path, str]) -> datetime:
    """Date at which a version was replaced by a newer one."""
    match = re.search(VERSION_REGEX + r'\.json$', Path(version).name)
    return datetime.strptime(match[1], DATE_FORMAT)


def restore_version(json_path: Union[Path, str], version: Union[Path, str]) -> None:
    """
    Replace an annotation file by one of its previous versions. The current one is saved in the
    history, to be able to cancel.
    """
    content = load_videobase(version)  # Before saving the current one, which can delete old ones
    if Path(json_path).exists():
        save_version(json_path)
    save_json(content, json_path)


def file_signature(json_path: Union[Path, str]) -> Optional[Tuple[int, int]]:
    """Changes when the file is modified. None if it does not exist."""
    try:
        stat = Path(json_path).stat()
    except FileNotFoundError:
        return None
    return stat.st_mtime_ns, stat.st_size


def resolve_video_path(file: str, folder: str, json_path: Union[Path, str]) -> Path:
    """
    Find a video file. Relative paths are searched for, in this order, from:
    the directory of the json file, the `folder` of the segment relative to this directory,
    the `folder` of the segment, and the current directory.
    """
    json_dir = Path(json_path).parent
    candidates = [json_dir / file, json_dir / folder / file, Path(folder) / file, Path(file)]
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(f'Video not found: {file}')


def missing_videos(vb: VideoBase, json_path: Union[Path, str]) -> List[str]:
    """Videos of an annotation file that can not be found."""
    missing = []
    for seg in vb.segments:
        for file in seg.files:
            try:
                resolve_video_path(file, seg.folder, json_path)
            except FileNotFoundError:
                missing.append(file)
    return missing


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


def create_category(categories: List[Category], name: str) -> List[Category]:
    """Add an empty category."""
    if name.strip() == '':
        raise ValueError('The name of the category can not be empty')
    if find_category(categories, name) is not None:
        raise ValueError(f'The category "{name}" already exists')
    categories.append(Category(name=name, labels=[]))
    return categories


def move_category(categories: List[Category], name: str, position: int) -> List[Category]:
    """Move a category to this position in the list. Annotations do not depend on the order."""
    match = find_category(categories, name)
    if match is None:
        raise ValueError(f'There is no category "{name}"')
    categories.insert(position, categories.pop(match[0]))
    return categories


def move_label(categories: List[Category], category: str, label: str,
               position: int) -> List[Category]:
    """Move a label to this position in its category."""
    match = find_category(categories, category)
    if match is None or label not in match[1].labels:
        raise ValueError(f'There is no label "{label}" in "{category}"')
    match[1].labels.remove(label)
    match[1].labels.insert(position, label)
    return categories


def change_category(categories: List[Category], vb: Optional[VideoBase], category: str, label: str,
                    new_category: str,
                    position: int) -> Tuple[List[Category], Optional[VideoBase]]:
    """Move a label to another category, and rename it in the annotations of all the users."""
    old, new = find_category(categories, category), find_category(categories, new_category)
    if old is None or new is None or label not in old[1].labels:
        raise ValueError(f'Can not move "{label}" from "{category}" to "{new_category}"')
    old_full, new_full = old[1].full_label(label), new[1].full_label(label)
    check_available(categories, new_full)
    old[1].labels.remove(label)
    new[1].labels.insert(position, label)
    rename_in_annotations(vb, old_full, new_full)
    return categories, vb


def rename_in_annotations(vb: Optional[VideoBase], old_full: str, new_full: str) -> None:
    """Rename a full label in the annotations and in the shortcuts of all the users."""
    for seg in (vb.segments if vb is not None else []):
        for an in seg.annotations:
            renamed = [new_full if lb == old_full else lb for lb in an.labels]
            an.labels = list(dict.fromkeys(renamed))
    change_shortcuts(vb, lambda label: new_full if label == old_full else label)


def check_available(categories: List[Category], full_label: str) -> None:
    """Raise a ValueError if a label with this full name already exists."""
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
    user = normalize_user(user)
    if label in segment.user_labels(user):
        return segment
    for an in segment.annotations:
        if an.user == user and an.date == date:
            an.labels.append(label)
            return segment
    segment.annotations.append(Annotation(user=user, date=date, labels=[label]))
    return segment


def mark_seen(segment: Segment, user: str, date: str) -> bool:
    """
    Remember that a user has seen a segment, to distinguish the ones without any label from the
    ones that remain to be annotated. Return False if it was already known.
    """
    user = normalize_user(user)
    if segment.is_seen_by(user):
        return False
    segment.annotations.append(Annotation(user=user, date=date, labels=[], seen=True))
    return True


def remove_annotation(segment: Segment, user: str, label: str) -> Segment:
    """
    Remove a label from all the annotation sessions of a user. Other users are not affected.
    Sessions that have no label left are removed, except one if there are no labels at all: the
    segment was still seen by the user.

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
    user = normalize_user(user)
    emptied: List[Annotation] = []
    for an in segment.annotations:
        if an.user == user and label in an.labels:
            an.labels = [lb for lb in an.labels if lb != label]
            if not an.labels and not an.seen:
                emptied.append(an)
    if emptied and not segment.is_seen_by(user):
        emptied.pop(0).seen = True
    # Compared by identity: other sessions can have the same content
    segment.annotations = [an for an in segment.annotations
                           if not any(an is empty for empty in emptied)]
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
    rename_in_annotations(vb, old_full, new_full)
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
        """New full label, or the same one if it does not belong to the renamed category."""
        if label in own or (label.startswith(cat.full_label('')) and not label.startswith(longer)
                            and label not in others):
            return renamed.full_label(label[len(cat.full_label('')):])
        return label

    own = set(cat.full_labels())
    others = {full for c in categories for full in c.full_labels()} - own
    for seg in (vb.segments if vb is not None else []):
        for an in seg.annotations:
            an.labels = list(dict.fromkeys(new_label(lb) for lb in an.labels))
    change_shortcuts(vb, new_label)
    categories[ix] = renamed
    return categories, vb


def change_shortcuts(vb: Optional[VideoBase],
                     new_label: Callable[[str], Optional[str]]) -> None:
    """Rename labels in the shortcuts of all the users, or delete them if the new name is None."""
    for user in list((vb.shortcuts or {}) if vb is not None else []):
        keys = {new_label(label): key for label, key in vb.user_shortcuts(user).items()}
        keys.pop(None, None)
        vb.set_user_shortcuts(user, keys)


def delete_label(categories: List[Category], vb: Optional[VideoBase], category: str,
                 label: str) -> Tuple[List[Category], Optional[VideoBase]]:
    """Delete a label of a category, and remove it from the annotations of all the users."""
    match = find_category(categories, category)
    if match is None or label not in match[1].labels:
        raise ValueError(f'{label} is not a label of {category}. Can not be deleted')
    cat = match[1]
    remove_from_annotations(vb, {cat.full_label(label)})
    cat.labels = [lb for lb in cat.labels if lb != label]
    return categories, vb


def delete_category(categories: List[Category], vb: Optional[VideoBase],
                    category: str) -> Tuple[List[Category], Optional[VideoBase]]:
    """Delete a category and its labels, and remove them from the annotations of all the users."""
    match = find_category(categories, category)
    if match is None:
        raise ValueError(f'{category} is not a valid category. Can not be deleted')
    ix, cat = match
    remove_from_annotations(vb, set(cat.full_labels()))
    del categories[ix]
    return categories, vb


def remove_from_annotations(vb: Optional[VideoBase], full_labels: Set[str]) -> None:
    """Remove labels from the annotations of all the users, and from the shortcuts."""
    change_shortcuts(vb, lambda label: None if label in full_labels else label)
    for seg in (vb.segments if vb is not None else []):
        for user in {an.user for an in seg.annotations}:
            for label in full_labels:
                remove_annotation(seg, user, label)


def count_snippets(vb: Optional[VideoBase], full_labels: Iterable[str]) -> int:
    """Number of snippets to which any user gave at least one of these labels."""
    full_labels = set(full_labels)
    return sum(any(full_labels.intersection(an.labels) for an in seg.annotations)
               for seg in (vb.segments if vb is not None else []))


class LabelFilter(NamedTuple):
    """Conditions on the labels of a snippet. Labels are full labels ("category - label")"""
    all_of: Tuple[str, ...] = ()
    any_of: Tuple[str, ...] = ()
    none_of: Tuple[str, ...] = ()
    # The other conditions are not used with one of these
    not_seen: bool = False
    no_label: bool = False  # Seen, without any label

    @property
    def labels(self) -> Tuple[str, ...]:
        """All the labels that are used by the filter."""
        return self.all_of + self.any_of + self.none_of

    def is_empty(self) -> bool:
        """Without any condition: all the snippets match."""
        return not (self.not_seen or self.no_label or self.labels)

    def describe(self) -> str:
        """Text for the user, e.g. "must have a; must not have b"."""
        if self.not_seen:
            return 'not seen yet'
        if self.no_label:
            return 'seen, without any label'
        parts = {'must have': self.all_of, 'must have at least one of': self.any_of,
                 'must not have': self.none_of}
        return '; '.join(f'{text} {", ".join(labels)}' for text, labels in parts.items() if labels)

    def matches(self, labels: Set[str], seen: bool = True) -> bool:
        """
        Test one snippet, from the full labels given by a user and whether this user has seen it.
        """
        if self.not_seen:
            return not seen
        if self.no_label:
            return seen and not labels
        return (labels.issuperset(self.all_of) and labels.isdisjoint(self.none_of)
                and (not self.any_of or not labels.isdisjoint(self.any_of)))


def filter_segments(vb: VideoBase, categories: List[Category], user: str,
                    label_filter: LabelFilter) -> List[int]:
    """Indexes of the segments that match a filter, from the labels given by a user."""
    full = missing_categories(categories)
    return [ix for ix, seg in enumerate(vb.segments)
            if label_filter.matches({full.get(lb, lb) for lb in seg.user_labels(user)},
                                    seg.is_seen_by(user))]
