from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict, field_validator, model_validator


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

    def has_annotations(self) -> bool:
        "Return True the segment has annotations."
        return len(self.annotations) > 0

    def user_labels(self, user: str) -> List[str]:
        "Return the labels set by a user, over all of their annotation sessions."
        user = normalize_user(user)
        labels = [lb for an in self.annotations if an.user == user for lb in an.labels]
        return list(dict.fromkeys(labels))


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
    shortcuts: Optional[Dict[str, str]] = None  # Key of each full label, e.g. "W" or "Shift+W"
    segments: List[Segment]
    notes: Optional[str] = None

    def get_categories(self) -> List[Category]:
        return [Category(name=name, labels=labels) for name, labels in (self.labels or {}).items()]

    def set_categories(self, categories: List[Category]) -> None:
        self.labels = {cat.name: list(cat.labels) for cat in categories} or None

    def segments_have_annotations(self) -> List[bool]:
        "Return a list of bool indicating if the segments are annotated."
        return [s.has_annotations() for s in self.segments]
