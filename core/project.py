"""
State of the work: labels, annotation file which is open, snippet on display, and changes to save.

The window only displays a Project, and asks it to make the changes. A Project does not depend on
the interface: it never opens a window, and tells what happened with the values that it returns, or
with an OSError or a ValueError which has a message for the user.
"""
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional, Tuple, Union
from core import crud
from core.log import log
from core.models import Category, Segment, VideoBase
from core.order import SnippetOrder
from core.snippets import Update, update_from_snippets


class Project:
    """
    Labels, and annotation file if there is one.

    A project starts with the labels only: vb and path are None until an annotation file is opened.
    The functions which change the annotations do not save them, see save.

    Attributes
    ----------
    categories: list of Category
        Labels of the project. They are copied to vb when the file is saved
    labels_only_here: bool
        The labels were typed or edited, and are not in an annotation file yet
    vb: VideoBase or None
        Content of the annotation file
    path: Path or None
        Of the annotation file
    order: SnippetOrder
        Which snippets are displayed, in which order, and which one is the current one
    date: str
        Identifies the annotation session: when the file was opened
    unsaved: bool
        There are changes that are not in the file yet
    """

    def __init__(self) -> None:
        self.categories: List[Category] = []
        self.close()

    def close(self) -> None:
        """Go back to an empty project. Changes that are not saved are lost."""
        self.categories = []
        self.labels_only_here = False
        self.vb: Optional[VideoBase] = None
        self.path: Optional[Path] = None
        self.order = SnippetOrder()
        self.date = ''
        self.unsaved = False
        # Of the file as it was last read or saved, to know if someone else has modified it
        self._signature: Optional[Tuple[int, int]] = None
        self._has_version = False  # The file is already in the history, as it was before

    def open(self, path: Union[Path, str]) -> None:
        """
        Open an annotation file, instead of the current one. Changes that are not saved are lost.
        Nothing changes if the file is not valid, with an OSError or a ValueError.
        """
        if crud.is_version(path):
            raise ValueError('This file belongs to the history of an annotation file. To use '
                             'it, copy it to the folder of the annotation file, with another '
                             'name')
        signature = crud.file_signature(path)
        vb = crud.load_videobase(path)
        if len(vb.segments) == 0:
            raise ValueError('There are no segments in this file')
        categories = vb.get_categories()
        if not categories and self.vb is None:
            # File from the first versions: use the labels that were just typed or imported, if
            # any. They are added to the file when it is saved
            categories = self.categories
        self.close()
        self.categories = categories
        self.vb = vb
        self.path = Path(path)
        self.order = SnippetOrder(vb)
        self.date = datetime.now().strftime(crud.DATE_FORMAT)
        self._signature = signature

    @property
    def current(self) -> Optional[Segment]:
        """Current snippet. None if no file is open."""
        return self.order.current

    # Saving
    def mark_changed(self, new_version: bool = False) -> None:
        """
        Something has to be saved. new_version: also keep the file as it is now in the history, to
        be able to cancel this change. Otherwise, there is one version for each session.
        """
        self.unsaved = True
        if new_version:
            self._has_version = False

    def save(self) -> Optional[Path]:
        """
        Save the changes, if there are any. Raises an OSError if this is not possible: they are
        still to be saved.

        If someone else has modified the file, the project is saved in another one, which becomes
        the current one. Return the path of the file that was left to the other person in this case.
        """
        if not self.unsaved:
            return None
        self.vb.set_categories(self.categories)
        signature = crud.file_signature(self.path)
        left = None
        if signature is not None and signature != self._signature:
            path = crud.dated_path(self.path, self.date)
            crud.save_json(self.vb, path)
            left, self.path = self.path, path
            self._has_version = True  # This file only contains the current session
        else:
            if not self._has_version and signature is not None:
                version = crud.save_version(self.path)
                log.info('Previous version saved in the history: '
                         f'{crud.HISTORY_FOLDER}/{version.name}')
                self._has_version = True
            crud.save_json(self.vb, self.path)
        self._signature = crud.file_signature(self.path)
        self.unsaved = False
        return left

    # Annotations of the current snippet
    def set_label(self, user: str, label: str, checked: bool) -> None:
        """Add a full label ("category - label") to the current snippet, or remove it."""
        crud.add_categories(self.vb, self.categories)
        if checked:
            crud.create_annotation(self.current, user, self.date, label)
        else:
            crud.remove_annotation(self.current, user, label)
        self.mark_changed()

    def mark_seen(self, user: str) -> bool:
        """The user has seen the current snippet. Return False if this was already known."""
        if not self.categories or not crud.mark_seen(self.current, user, self.date):
            return False
        self.mark_changed()
        return True

    def user_labels(self, user: str) -> List[str]:
        """Full labels that a user gave to the current snippet, also in the old files."""
        full = crud.missing_categories(self.categories)
        return [full.get(label, label) for label in self.current.user_labels(user)]

    # Labels and snippets of the project
    def change_labels(self, change: Callable[[], object], new_version: bool = False) -> None:
        """
        Change the labels with a function without arguments, which uses the ones of core/crud.py. It
        raises a ValueError if the change is not possible. new_version: see mark_changed.
        """
        self.complete_labels()
        change()
        if self.vb is None:
            self.labels_only_here = len(self.categories) > 0
        else:
            self.mark_changed(new_version)

    def complete_labels(self) -> None:
        """
        In the files of the first versions, annotations have no category. Add it before a change
        that could make them ambiguous, e.g. the same label in another category.
        """
        if self.vb is not None:
            crud.add_categories(self.vb, self.categories)

    def count_snippets(self, full_labels: List[str]) -> int:
        """Snippets with at least one of these labels, for all the users"""
        self.complete_labels()
        return crud.count_snippets(self.vb, full_labels)

    def matching_segments(self, user: str, label_filter: crud.LabelFilter) -> List[int]:
        """Indexes of the segments that match a filter, for this user."""
        return crud.filter_segments(self.vb, self.categories, user, label_filter)

    def update_snippets(self, snippets: List[Segment]) -> Update:
        """
        Add the new snippets of a folder, which are the next ones to display, and locate the videos
        again. Raises a ValueError if they do not correspond to the ones of the file.
        """
        update = update_from_snippets(self.vb, snippets, self.path.parent)
        self.order.add_new_segments()
        if update.added or update.moved:
            self.mark_changed(new_version=True)
        return update
