from dataclasses import asdict, dataclass

from device.receipts import PlayedReceipt
from release.timeline import FrozenSegment


@dataclass(frozen=True)
class ReportEntry:
    position: int
    exhibit_id: str
    segment_id: str
    recording_id: str
    revision: str
    title: str
    language: str
    start_ms: int
    end_ms: int
    duration_ms: int
    receipt_id: str
    receipt: PlayedReceipt

    @classmethod
    def from_dict(cls, item: dict) -> 'ReportEntry':
        return cls(**{**item, 'receipt': PlayedReceipt.from_dict(item['receipt'])})

    def to_dict(self) -> dict:
        return asdict(self)


def build_report_entry(segment: FrozenSegment, language: str, receipt: PlayedReceipt) -> ReportEntry:
    return ReportEntry(
        position=segment.position,
        exhibit_id=segment.exhibit_id,
        segment_id=segment.segment_id,
        recording_id=segment.recording_id,
        revision=segment.revision,
        title=segment.title,
        language=language,
        start_ms=segment.start_ms,
        end_ms=segment.end_ms,
        duration_ms=segment.duration_ms,
        receipt_id=receipt.receipt_id,
        receipt=receipt,
    )
