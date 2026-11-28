from dataclasses import dataclass

from release.timeline import Timeline


@dataclass(frozen=True)
class Coverage:
    received_positions: tuple[int, ...]
    continuous_prefix: int
    missing_positions: tuple[int, ...]

    def to_dict(self) -> dict:
        return {
            'received_count': len(self.received_positions),
            'received_positions': list(self.received_positions),
            'continuous_prefix': self.continuous_prefix,
            'missing_positions': list(self.missing_positions),
        }


def calculate_coverage(timeline: Timeline, received_positions: set[int]) -> Coverage:
    received = []
    missing = []
    for segment in timeline.segments:
        position = segment.position
        if position in received_positions:
            received.append(position)
        else:
            missing.append(position)
    prefix = missing[0] - 1 if missing else len(timeline.segments)
    return Coverage(tuple(received), prefix, tuple(missing))
