import json
import shutil
import tempfile
from pathlib import Path

from harness.contracts import atomic_text, file_hash, read_json, tree_hash, write_json

# Giữ nguyên tên smoke ở mức module: test thay hàm này bằng bản giả.
# Cho sẵn thêm: harness.registry_ops.snapshot(registry_dir, version) kiểm schema
# state, checksum memory và manifest <version>.sha256.json; harness.contracts có
# file_hash, tree_hash, write_json, atomic_text; tools.lock có verify.
from harness.registry_ops import ReleaseBlocked, smoke, smoke_label, snapshot

RELEASE_VERSION = "v1"
SMOKE_REQUIRED = 3
ACCEPT = "ACCEPT"


def _require_smoke(result: dict) -> None:
    if not isinstance(result, dict) or result.get("passed") != SMOKE_REQUIRED or result.get("total") != SMOKE_REQUIRED:
        raise ReleaseBlocked(f"Smoke {smoke_label(result)} chưa đạt {SMOKE_REQUIRED}/{SMOKE_REQUIRED}")


def _verified_lock(workspace: Path, lock: Path) -> dict:
    from tools import lock as candidate_lock
    try:
        return candidate_lock.verify(workspace, lock)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ReleaseBlocked(f"Ứng viên hoặc PREREG khác lúc khóa: {exc}") from exc


def _check_gate_report(gate_report: Path, lock: Path, locked: dict) -> None:
    try:
        report = read_json(gate_report)
    except (OSError, ValueError) as exc:
        raise ReleaseBlocked("Không đọc được biên bản gate") from exc
    if not isinstance(report, dict) or report.get("decision") != ACCEPT or report.get("exit_code") != 0:
        raise ReleaseBlocked("Gate chưa ACCEPT")
    if report.get("lock_hash") != file_hash(lock):
        raise ReleaseBlocked("Biên bản gate không khớp lock")
    if report.get("cand_hash") != locked.get("cand_hash") or report.get("prereg_hash") != locked.get("prereg_hash"):
        raise ReleaseBlocked("Biên bản gate khác ứng viên hoặc PREREG đã khóa")


def _stage_snapshot(workspace: Path, candidate: str, staging: Path) -> Path:
    from tools import lock as candidate_lock
    source = candidate_lock.candidate_path(workspace, candidate)
    target = staging / RELEASE_VERSION
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__"))
    state_path = target / "state.json"
    state = read_json(state_path)
    write_json(state_path, {**state, "memory_sha256": file_hash(target / "memory.jsonl")})
    return target


def _install(registry: Path, staged: Path) -> str:
    target = registry / RELEASE_VERSION
    snapshot_hash = tree_hash(staged)
    if target.exists() or target.is_symlink():
        if target.is_symlink() or tree_hash(target) != snapshot_hash:
            raise ReleaseBlocked("versions/v1 đã có với nội dung khác")
    else:
        shutil.copytree(staged, target)
    write_json(registry / f"{RELEASE_VERSION}.sha256.json", {"snapshot_hash": snapshot_hash})
    snapshot(registry, RELEASE_VERSION)
    return snapshot_hash


def release(version: str, gate_report: Path, lock: Path, approve: bool) -> dict:
    """Nhận phiên bản v1, đường dẫn biên bản gate, lock và phê duyệt tường minh.

    lock là <workspace>/results/lock.json, vì vậy workspace = lock.parent.parent
    và registry = workspace/"versions". Trình tự:

    1. Chặn khi approve khác True hoặc version khác "v1".
    2. tools.lock.verify(workspace, lock) xác minh ứng viên và PREREG còn khớp.
    3. Biên bản gate phải ACCEPT, exit_code 0, lock_hash bằng file_hash(lock),
       cand_hash và prereg_hash khớp lock.
    4. Chép candidates/<tên trong lock> sang thư mục tạm, ghi lại
       state.json.memory_sha256 = file_hash(memory.jsonl).
    5. smoke(thư mục tạm, workspace) trả {"passed": 3, "total": 3} mới đi tiếp.
    6. Tạo versions/v1 (đã có mà tree_hash khác thì chặn), ghi
       versions/v1.sha256.json = {"snapshot_hash": ...}, rồi atomic_text ACTIVE.

    Trả {"active": "v1", "smoke": "3/3", "snapshot_hash": ...}; smoke là chuỗi
    do smoke_label tạo. Mọi điều kiện không đạt ném ReleaseBlocked và giữ
    ACTIVE. Ví dụ smoke 2/3 chặn phát hành v1.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    if approve is not True:
        raise ReleaseBlocked("Release cần người duyệt (--approve)")
    if version != RELEASE_VERSION:
        raise ReleaseBlocked("Chỉ release được phiên bản v1")
    lock, gate_report = Path(lock), Path(gate_report)
    workspace = lock.parent.parent
    registry = workspace / "versions"
    locked = _verified_lock(workspace, lock)
    _check_gate_report(gate_report, lock, locked)
    try:
        with tempfile.TemporaryDirectory() as folder:
            staged = _stage_snapshot(workspace, locked["candidate"], Path(folder))
            result = smoke(staged, workspace)
            _require_smoke(result)
            snapshot_hash = _install(registry, staged)
    except ReleaseBlocked:
        raise
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ReleaseBlocked(f"Không tạo được snapshot v1: {exc}") from exc
    atomic_text(registry / "ACTIVE", RELEASE_VERSION + "\n")
    return {"active": RELEASE_VERSION, "smoke": smoke_label(result), "snapshot_hash": snapshot_hash}


def rollback(to: str, registry_dir: Path) -> dict:
    """Nhận phiên bản đích và thư mục registry, trả biên bản khôi phục.

    snapshot(registry_dir, to) kiểm snapshot và state trước, sau đó
    smoke(đường dẫn snapshot) phải đạt, cuối cùng mới đổi ACTIVE nguyên tử bằng
    atomic_text. registry_dir có thể là bản nháp ngoài versions/, smoke mặc
    định lấy tác vụ từ workspace của lab. Trả active, smoke (chuỗi "3/3"),
    state_restored, state_sha256 (file_hash của state.json), memory_sha256
    (giá trị trong state). Nếu ACTIVE đã đúng đích, không ghi lại con trỏ và
    trả cùng biên bản. Snapshot thiếu, lỗi schema hoặc smoke trượt gây
    ReleaseBlocked. Ví dụ v1 về v0 cho active="v0", state_restored=True.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    registry_dir = Path(registry_dir)
    path, state = snapshot(registry_dir, to)
    result = smoke(path)
    _require_smoke(result)
    record = {"active": to, "smoke": smoke_label(result), "state_restored": True,
              "state_sha256": file_hash(path / "state.json"), "memory_sha256": state["memory_sha256"]}
    active_file = registry_dir / "ACTIVE"
    current = active_file.read_text(encoding="utf-8").strip() if active_file.is_file() else None
    if current != to:
        atomic_text(active_file, to + "\n")
    return record
