from dataclasses import dataclass


@dataclass(frozen=True)
class Layout:
    name: str


def validate_layouts(values: object) -> tuple[Layout, ...]:
    if not isinstance(values, list) or not values:
        raise ValueError('候选装版须为非空数组。')

    names = set()
    for name in values:
        if not isinstance(name, str) or not name.isprintable() or name != name.strip():
            raise ValueError('装版名称须为非空可打印字符串，首尾不能含空白。')
        if name in names:
            raise ValueError(f'重复装版 {name}。')
        names.add(name)
    return tuple(Layout(name) for name in sorted(names))
