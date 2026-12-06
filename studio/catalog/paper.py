from dataclasses import dataclass


@dataclass(frozen=True)
class PaperPosition:
    name: str


def require_name(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.isprintable() or value != value.strip():
        raise ValueError(f'{label}须为非空可打印字符串，首尾不能含空白。')
    return value


def _position_names(values: object, label: str) -> tuple[str, ...]:
    if not isinstance(values, list):
        raise ValueError(f'{label}须为数组。')
    names = set()
    for value in values:
        name = require_name(value, label)
        if name in names:
            raise ValueError(f'{label}中重复纸位 {name}。')
        names.add(name)
    return tuple(sorted(names))


def validate_paper_positions(values: object) -> tuple[PaperPosition, ...]:
    return tuple(PaperPosition(name) for name in _position_names(values, '工单纸位'))


def require_known_positions(
    values: object, paper: tuple[PaperPosition, ...], label: str
) -> tuple[str, ...]:
    names = _position_names(values, label)
    unknown = set(names) - {position.name for position in paper}
    if unknown:
        raise ValueError(f'{label}引用未知纸位 {", ".join(sorted(unknown))}。')
    return names
