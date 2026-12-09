import copy
import json
from dataclasses import dataclass
from pathlib import Path

DEV_SPLIT = "dev"
MIN_EVIDENCE_EVENTS = 2
TEST_RESULT = "test_result"


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def _require_dev(row: dict) -> None:
    if not isinstance(row, dict) or row.get("split") != DEV_SPLIT:
        raise SplitError("Chỉ được phân tích trace của tập dev")


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    text = Path(path).read_text(encoding="utf-8")
    rows = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        row = json.loads(line)  # json.JSONDecodeError là một ValueError
        if not isinstance(row, dict):
            raise ValueError(f"Dòng {number} không phải object JSON")
        _require_dev(row)
        rows.append(row)
    return rows


def _failed_test_events(row: dict) -> list[dict]:
    events = row.get("events")
    if not isinstance(events, list):
        return []
    return [event for event in events
            if isinstance(event, dict) and event.get("type") == TEST_RESULT and event.get("passed") is False]


def _first_tag(row: dict) -> str | None:
    """Tag lỗi đầu tiên của tác vụ: ưu tiên failed_tags của row, rồi tới event."""
    candidates = [row.get("failed_tags") or []]
    candidates += [event.get("failed_tags") or [] for event in _failed_test_events(row)]
    for tags in candidates:
        if isinstance(tags, list) and tags and isinstance(tags[0], str) and tags[0]:
            return tags[0]
    return None


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if type(min_size) is not int or min_size < 1:
        raise ValueError("min_size phải là số nguyên ≥ 1")
    for row in rows:
        _require_dev(row)

    grouped: dict[str, dict[str, list[dict]]] = {}
    for row in rows:
        if row.get("passed") is not False:
            continue
        task_id, family, tag = row.get("task_id"), row.get("family"), _first_tag(row)
        if not (isinstance(task_id, str) and task_id and isinstance(family, str) and family and tag):
            continue
        events = grouped.setdefault(f"{family}:{tag}", {}).setdefault(task_id, [])
        events.extend(copy.deepcopy(event) for event in _failed_test_events(row))

    clusters = []
    for key, tasks in grouped.items():
        task_ids = sorted(tasks)
        evidence = [{"task_id": task_id, "split": DEV_SPLIT, "event": event}
                    for task_id in task_ids for event in tasks[task_id]]
        if len(task_ids) >= min_size and len(evidence) >= MIN_EVIDENCE_EVENTS:
            clusters.append(Cluster(key=key, task_ids=task_ids, evidence=evidence))
    clusters.sort(key=lambda cluster: (-len(cluster.task_ids), cluster.key))
    return clusters
