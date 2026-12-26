"""
Order in which the snippets are displayed, position of the current one, and filter.

These always change together: e.g. a filter shortens the list, and the position of the current
snippet in this list is then another one. SnippetOrder keeps them consistent, and does not depend on
the interface.
"""
from typing import Iterable, List, Optional
import numpy as np
from core.crud import LabelFilter, create_order
from core.models import Segment, VideoBase


class SnippetOrder:
    """
    List of the snippets to display, and position in this list.

    The functions which change the list return True if another snippet has to be displayed. The
    position is already the one of this snippet.

    Attributes
    ----------
    user: str
        User for whom the order was made: the snippets that this user has not seen come first
    position: int
        Of the current snippet, in the snippets that can be displayed. Not an index of vb.segments
    filter: LabelFilter or None
        Conditions that the snippets match, if they are not all displayed
    """

    def __init__(self, vb: Optional[VideoBase] = None):
        """Same order as in the annotation file, until the user is known: see start."""
        self.vb = vb
        self.user = ''
        self.position = 0
        self.filter: Optional[LabelFilter] = None
        # Indexes of vb.segments
        self._all: np.ndarray = np.arange(0 if vb is None else len(vb.segments))
        self._shown: np.ndarray = self._all  # Shorter if there is a filter

    def __len__(self) -> int:
        """Number of snippets that can be displayed."""
        return len(self._shown)

    @property
    def segments(self) -> List[Segment]:
        """Snippets that can be displayed, in this order."""
        return [self.vb.segments[ix] for ix in self._shown]

    @property
    def current_ix(self) -> int:
        """Index of the current snippet in vb.segments."""
        return int(self._shown[self.position])

    @property
    def current(self) -> Optional[Segment]:
        """Current snippet. None if no file is open."""
        return None if self.vb is None else self.vb.segments[self.current_ix]

    def has_position(self, position: int) -> bool:
        """Is there a snippet at this position?"""
        return 0 <= position < len(self)

    def start(self, user: str) -> None:
        """New random order, from the first snippet that this user has not seen."""
        self.user = user
        self.filter = None
        self._all = self._shown = create_order(self.vb, user)
        self.position = 0

    def change_user(self, user: str, stay: bool = False) -> bool:
        """
        Make a new order for another user. The current snippet becomes the first one, unless this
        user has already seen it and not all the other ones. stay: always keep the current snippet.
        """
        current = self.current_ix
        seen = self.vb.segments_seen_by(user)
        self.start(user)
        if seen[current] and not all(seen) and not stay:
            return True
        self._all = self._shown = np.insert(self._all[self._all != current], 0, current)
        return False

    def add_new_segments(self) -> None:
        """
        Snippets were added at the end of vb.segments. They are displayed just after the current
        one, in a random order. Removes the filter, which would hide them.
        """
        self.remove_filter()
        new = np.random.permutation(np.arange(len(self._all), len(self.vb.segments)))
        self._all = self._shown = np.insert(self._all, self.position + 1, new)

    def set_filter(self, label_filter: LabelFilter, matching: Iterable[int]) -> bool:
        """
        Only keep the snippets that match a filter. The current one stays if it is one of them.

        matching: their indexes in vb.segments, see crud.filter_segments. There is at least one.
        """
        self.filter = label_filter
        return self._show(self._all[np.isin(self._all, list(matching))])

    def remove_filter(self) -> bool:
        """Go back to all the snippets. The current one stays."""
        self.filter = None
        return self._show(self._all)

    def _show(self, shown: np.ndarray) -> bool:
        """Change the list, and stay on the same snippet if possible."""
        positions = np.flatnonzero(shown == self.current_ix)
        self._shown = shown
        self.position = int(positions[0]) if len(positions) > 0 else 0
        return len(positions) == 0
