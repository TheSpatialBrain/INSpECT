from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict, field_validator, model_serializer, model_validator


def normalize_user(user: str) -> str:
    "User names are not case sensitive, and are saved in lower case"
    return user.strip().lower()


class _Model(BaseModel):
    # - Numeric ids (e.g. "subject": 484) are accepted and stored as strings
    # - Unknown fields are kept, so that they are not lost when saving the file
    model_config = ConfigDict(coerce_numbers_to_str=True, extra='allow')


class Frames(_Model):
    begin: int
    end: int

    @model_validator(mode='after')
    def begin_smaller(self):
        if self.begin >= self.end:
            raise ValueError('First frame of fragment should come before last frame')
        return self


class Annotation(_Model):
    user: str
    date: str
    labels: List[str]
    # The user has seen the snippet, even if there are no labels. An empty list of labels is not
    # enough to know: there are some in old files
    seen: bool = False

    @model_serializer(mode='wrap')
    def without_default(self, handler):
        content = handler(self)
        if not self.seen:
            del content['seen']
        return content

    # Also when reading a file
    _normalize_user = field_validator('user')(normalize_user)


class Segment(_Model):
    subject: str
    date: str
    session: str
    uid: str
    folder: str
    files: List[str]
    frames: Frames
    annotations: List[Annotation]

    @model_serializer(mode='wrap')
    def with_custom_fields_first(self, handler):
        "Fields added by the user go with the subject, the date and the session"
        content = handler(self)
        first = ['subject', 'date', 'session', *(self.__pydantic_extra__ or {})]
        return {name: content[name] for name in [*first, *(n for n in content if n not in first)]}

    def has_annotations(self) -> bool:
        "Was the segment seen by any user? It is the case if there are labels"
        return any(an.seen or an.labels for an in self.annotations)

    def user_labels(self, user: str) -> List[str]:
        "Return the labels set by a user, over all of their annotation sessions."
        user = normalize_user(user)
        labels = [lb for an in self.annotations if an.user == user for lb in an.labels]
        return list(dict.fromkeys(labels))

    def is_seen_by(self, user: str) -> bool:
        "Has this user seen the segment? It is the case if there are labels"
        user = normalize_user(user)
        return any(an.seen or an.labels for an in self.annotations if an.user == user)


class Category(_Model):
    name: str
    labels: List[str]

    def full_label(self, label: str) -> str:
        "Name under which a label of this category is saved in the annotations."
        return f'{self.name} - {label}'

    def full_labels(self) -> List[str]:
        return [self.full_label(label) for label in self.labels]


class VideoBase(_Model):
    """
    Content of an annotation file: labels that can be used, by category, and list of the snippets
    (segments) with their annotations.
    """
    labels: Optional[Dict[str, List[str]]] = None  # None in files from previous versions
    # For each user, key of the full labels that have one, e.g. "W" or "Shift+W"
    shortcuts: Optional[Dict[str, Dict[str, str]]] = None
    # How to read the fields of the segments in the names of the videos, see core/name_pattern.py
    name_pattern: Optional[Dict[str, str]] = None
    segments: List[Segment]
    notes: Optional[str] = None

    @model_validator(mode='before')
    @classmethod
    def shortcuts_by_user(cls, content):
        "Shortcuts were first shared by all the users: give them to each user of the file"
        shortcuts = content.get('shortcuts') if isinstance(content, dict) else None
        if isinstance(shortcuts, dict) and any(isinstance(k, str) for k in shortcuts.values()):
            try:
                users = {an['user'] for seg in content['segments'] for an in seg['annotations']}
            except (KeyError, TypeError):  # Not a valid file, which is reported afterwards
                return content
            content = {**content, 'shortcuts': {user: dict(shortcuts) for user in users} or None}
        return content

    @field_validator('shortcuts')
    @classmethod
    def normalize_shortcut_users(cls, shortcuts):
        return shortcuts and {normalize_user(user): keys for user, keys in shortcuts.items()}

    def get_users(self) -> List[str]:
        "Users who have annotations or shortcuts in this file"
        users = {an.user for seg in self.segments for an in seg.annotations}
        return sorted(users.union(self.shortcuts or {}))

    def user_shortcuts(self, user: str) -> Dict[str, str]:
        return dict((self.shortcuts or {}).get(normalize_user(user), {}))

    def set_user_shortcuts(self, user: str, keys: Dict[str, str]) -> None:
        "Replace the shortcuts of a user. Other users are not affected"
        shortcuts = {**(self.shortcuts or {}), normalize_user(user): dict(keys)}
        self.shortcuts = {user: keys for user, keys in shortcuts.items() if keys} or None

    def get_categories(self) -> List[Category]:
        return [Category(name=name, labels=labels) for name, labels in (self.labels or {}).items()]

    def set_categories(self, categories: List[Category]) -> None:
        self.labels = {cat.name: list(cat.labels) for cat in categories} or None

    def segments_have_annotations(self) -> List[bool]:
        "Return a list of bool indicating if the segments were seen, by any user."
        return [s.has_annotations() for s in self.segments]

    def segments_seen_by(self, user: str) -> List[bool]:
        "Return a list of bool indicating if the segments were seen by this user."
        return [s.is_seen_by(user) for s in self.segments]

    def segments_labeled_by(self, user: str) -> List[bool]:
        "Return a list of bool indicating if the segments have labels from this user."
        return [len(s.user_labels(user)) > 0 for s in self.segments]
