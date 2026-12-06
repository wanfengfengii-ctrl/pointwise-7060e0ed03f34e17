"""随压头交接的报办标记：固定原纸、原条与实位的对应。"""
import json


MARKER_LIMIT = 65_536
MARKER_FIELDS = ('paper', 'permit', 'position')


class MarkerError(ValueError):
    pass


def build_marker(job_id: str, permit_no: int, position: str) -> str:
    marker = json.dumps(
        {'paper': job_id, 'permit': permit_no, 'position': position},
        ensure_ascii=False, sort_keys=True, separators=(',', ':'),
    )
    if len(marker.encode('utf-8')) > MARKER_LIMIT:
        raise MarkerError('报办标记超出压头容量。')
    return marker


def parse_marker(marker: object) -> dict[str, object]:
    if not isinstance(marker, str) or not marker or not marker.isprintable():
        raise MarkerError('报办标记须为非空可打印字符串。')
    if len(marker.encode('utf-8')) > MARKER_LIMIT:
        raise MarkerError('报办标记超出压头容量。')
    try:
        value = json.loads(marker)
    except ValueError as error:
        raise MarkerError('报办标记不是有效的保全 JSON。') from error
    if not isinstance(value, dict) or set(value.keys()) != set(MARKER_FIELDS):
        raise MarkerError('报办标记缺少原纸、原条或实位字段。')
    return value
