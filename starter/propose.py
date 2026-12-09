import json
import shutil
from dataclasses import asdict
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record

DEV_SPLIT = "dev"
MAX_CARDS = 3
MAX_MEMORY_RECORDS = 5
EVENT_FIELDS = ("suite", "passed", "attempt", "failed_tags")
PROMPT_FILE = "system_prompt.md"
MEMORY_FILE = "memory.jsonl"

SYSTEM_MESSAGE = (
    "You improve the instructions of a Python bugfix agent. You receive summaries of its repeated "
    "failures on the dev split and its current configuration. Propose exactly one change to one "
    "mutable configuration file and reply with one JSON object holding exactly these fields: "
    "change_type (edit_prompt, add_skill or add_memory), target_file, content, target_cluster, "
    "hypothesis, predicted_delta_pp, predicted_token_change_pct."
)


def _require_dev(cluster: dict) -> None:
    if not isinstance(cluster, dict) or cluster.get("split") != DEV_SPLIT:
        raise ValueError("Proposer chỉ nhận cụm lỗi của tập dev")
    for item in cluster.get("evidence") or []:
        if not isinstance(item, dict) or item.get("split", DEV_SPLIT) != DEV_SPLIT:
            raise ValueError("Evidence của cụm phải thuộc tập dev")


def _card(cluster: dict) -> dict:
    events = []
    for item in cluster.get("evidence") or []:
        event = item.get("event") if isinstance(item, dict) else None
        if isinstance(event, dict):
            events.append({field: event[field] for field in EVENT_FIELDS if field in event})
    return {"key": cluster.get("key", ""), "count": len(cluster.get("task_ids") or []), "events": events}


def _config(config_dir: Path) -> dict:
    config_dir = Path(config_dir)
    files = [config_dir / PROMPT_FILE, *sorted((config_dir / "skills").glob("*.md")), config_dir / MEMORY_FILE]
    return {path.relative_to(config_dir).as_posix(): path.read_text(encoding="utf-8")
            for path in files if path.is_file() and not path.is_symlink()}


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    for cluster in clusters:
        _require_dev(cluster)
    limit = max(0, min(MAX_CARDS, int(max_cards)))
    payload = {"split": DEV_SPLIT, "cards": [_card(cluster) for cluster in clusters[:limit]],
               "config": _config(config_dir)}
    return [{"role": "system", "content": SYSTEM_MESSAGE},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, sort_keys=True)}]


def _normalized(text: str) -> str:
    return text.replace("\r\n", "\n")


def _memory_after(before: str, addition: str) -> str:
    lines = [line for line in _normalized(addition).split("\n") if line.strip()]
    if not 1 <= len(lines) <= MAX_MEMORY_RECORDS:
        raise ValueError("add_memory cần từ 1 đến 5 dòng JSON")
    if any(not isinstance(json.loads(line), dict) for line in lines):
        raise ValueError("Mỗi dòng memory phải là object JSON")
    prefix = before if not before or before.endswith("\n") else before + "\n"
    return prefix + "".join(line + "\n" for line in lines)


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir, out_dir = Path(base_dir), Path(out_dir)
    # Kiểm lại schema để một Proposal dựng tay cũng đi qua đúng các luật của parse_proposal.
    proposal = parse_proposal(json.dumps(asdict(proposal), ensure_ascii=False))
    if out_dir.exists() or out_dir.is_symlink():
        raise ValueError("Thư mục ứng viên đã tồn tại")
    source = base_dir / proposal.target_file
    if not source.resolve().is_relative_to(base_dir.resolve()):
        raise ValueError("Đường dẫn đề xuất nằm ngoài snapshot")
    exists = source.is_file()
    before = source.read_text(encoding="utf-8") if exists else ""

    if proposal.change_type == "add_skill":
        if exists:
            raise ValueError("Skill đã tồn tại")
        after = proposal.content
    elif proposal.change_type == "add_memory":
        after = _memory_after(before, proposal.content)
    else:
        after = proposal.content
    if _normalized(after) == _normalized(before) or not after.strip():
        raise ValueError("Đề xuất không tạo thay đổi")

    shutil.copytree(base_dir, out_dir, symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
    target = out_dir / proposal.target_file
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="\n") as stream:
        stream.write(after)
    write_candidate_record(out_dir, proposal, before, after)
    return out_dir
