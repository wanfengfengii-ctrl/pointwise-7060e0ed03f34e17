from dataclasses import dataclass

from studio.catalog.layouts import Layout
from studio.catalog.paper import PaperPosition, require_known_positions, require_name


@dataclass(frozen=True)
class TrialEffect:
    layout: str
    reading: str
    finish_positions: tuple[str, ...]


@dataclass(frozen=True)
class TrialDesign:
    name: str
    positions: tuple[str, ...]
    effects: tuple[TrialEffect, ...]


def _validate_trial(
    value: object, layouts: tuple[Layout, ...], paper: tuple[PaperPosition, ...]
) -> TrialDesign:
    if not isinstance(value, dict) or value.keys() != {'name', 'positions', 'effects'}:
        raise ValueError('试条须给出 name、positions、effects。')
    name = require_name(value['name'], '试条名称')
    positions = require_known_positions(value['positions'], paper, f'{name}的试压位')
    if not positions:
        raise ValueError(f'{name}须指定至少一个试压位。')

    effects = value['effects']
    expected = {layout.name for layout in layouts}
    if not isinstance(effects, dict) or effects.keys() != expected:
        raise ValueError(f'{name}须给出全部且仅有工单候选装版的效果。')

    normalized = []
    for layout in layouts:
        effect = effects[layout.name]
        if not isinstance(effect, dict) or effect.keys() != {'reading', 'finish_positions'}:
            raise ValueError(f'{name}在{layout.name}下须给出读数和补压位。')
        reading = require_name(effect['reading'], '读数')
        finish_positions = require_known_positions(
            effect['finish_positions'], paper, f'{name}在{layout.name}下的补压位'
        )
        normalized.append(TrialEffect(layout.name, reading, finish_positions))
    return TrialDesign(name, positions, tuple(normalized))


def validate_trial_effects(
    values: object, layouts: tuple[Layout, ...], paper: tuple[PaperPosition, ...]
) -> tuple[TrialDesign, ...]:
    if not isinstance(values, list):
        raise ValueError('试条须为数组。')
    trials = {}
    for value in values:
        trial = _validate_trial(value, layouts, paper)
        if trial.name in trials:
            raise ValueError(f'重复试条 {trial.name}。')
        trials[trial.name] = trial
    return tuple(trials[name] for name in sorted(trials))
