from dataclasses import asdict, dataclass

from catalog.revisions import RecordingRevision


@dataclass(frozen=True)
class FrozenSegment:
    position: int
    segment_id: str
    exhibit_id: str
    recording_id: str
    revision: str
    title: str
    duration_ms: int
    start_ms: int
    end_ms: int

    @classmethod
    def from_dict(cls, item: dict) -> 'FrozenSegment':
        return cls(**item)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Timeline:
    route_id: str
    language: str
    total_duration_ms: int
    segments: tuple[FrozenSegment, ...]

    @classmethod
    def from_dict(cls, item: dict) -> 'Timeline':
        return cls(**{**item, 'segments': tuple(FrozenSegment.from_dict(row) for row in item['segments'])})

    def to_dict(self) -> dict:
        return {
            'route_id': self.route_id,
            'language': self.language,
            'total_duration_ms': self.total_duration_ms,
            'segments': [segment.to_dict() for segment in self.segments],
        }


def build_timeline(
    edition_id: str, route_id: str, language: str, recordings: tuple[RecordingRevision, ...]
) -> Timeline:
    start_ms = 0
    segments = []
    for position, recording in enumerate(recordings, 1):
        end_ms = start_ms + recording.duration_ms
        segments.append(FrozenSegment(
            position=position,
            segment_id=f'{edition_id}.{position}',
            exhibit_id=recording.exhibit_id,
            recording_id=recording.recording_id,
            revision=recording.revision,
            title=recording.title,
            duration_ms=recording.duration_ms,
            start_ms=start_ms,
            end_ms=end_ms,
        ))
        start_ms = end_ms
    return Timeline(route_id, language, start_ms, tuple(segments))
