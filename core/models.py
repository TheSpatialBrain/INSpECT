from typing import List, Optional
from pydantic import BaseModel, ConfigDict, model_validator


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

    def label_in_annotation(self, label: str) -> bool:
        "Return True if the input label is in the annotations."
        return label in self.labels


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

    def label_in_segment(self, label: str) -> bool:
        "Return True if any of the annotations has the input label."
        return any(a.label_in_annotation(label) for a in self.annotations)

    def user_labels(self, user: str) -> List[str]:
        "Return the labels set by a user, over all of their annotation sessions."
        labels = [lb for an in self.annotations if an.user == user for lb in an.labels]
        return list(dict.fromkeys(labels))


class VideoBase(_Model):
    "Content of an annotation file: list of the snippets (segments), and their annotations"
    segments: List[Segment]
    notes: Optional[str] = None

    def segments_have_annotations(self) -> List[bool]:
        "Return a list of bool indicating if the segments are annotated."
        return [s.has_annotations() for s in self.segments]

    def label_in_segments(self, label: str) -> List[bool]:
        "Return a list of bool indicating if each segment has an input label."
        return [s.label_in_segment(label) for s in self.segments]


class Category(_Model):
    name: str
    labels: List[str]

    def full_label(self, label: str) -> str:
        "Name under which a label of this category is saved in the annotations."
        return f'{self.name} - {label}'

    def full_labels(self) -> List[str]:
        return [self.full_label(label) for label in self.labels]


class AllGroups(_Model):
    groups: List[Category]
