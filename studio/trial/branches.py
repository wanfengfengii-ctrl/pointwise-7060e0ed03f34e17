from dataclasses import dataclass

from studio.catalog.designs import TrialDesign, TrialEffect


@dataclass(frozen=True)
class ReadingBranch:
    reading: str
    layouts: tuple[str, ...]
    finish_positions: tuple[str, ...]


def evaluate_reading_branches(
    trial: TrialDesign, unavailable: frozenset[str]
) -> tuple[ReadingBranch, ...]:
    by_reading: dict[str, list[TrialEffect]] = {}
    for effect in trial.effects:
        by_reading.setdefault(effect.reading, []).append(effect)

    excluded = unavailable.union(trial.positions)
    branches = []
    for reading, effects in sorted(by_reading.items()):
        common = set(effects[0].finish_positions)
        for effect in effects[1:]:
            common.intersection_update(effect.finish_positions)
        branches.append(ReadingBranch(
            reading,
            tuple(effect.layout for effect in effects),
            tuple(sorted(common - excluded)),
        ))
    return tuple(branches)
