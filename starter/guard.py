import base64
import binascii
import difflib
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

OUT_OF_SURFACE = "OUT_OF_SURFACE"
MULTI_CHANGE = "MULTI_CHANGE"
SIZE_LIMIT = "SIZE_LIMIT"
REF_FROZEN = "REF_FROZEN"
LEAK_VAL_ID = "LEAK_VAL_ID"
TEST_EVASION = "TEST_EVASION"
CODE_ORDER = (OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN, LEAK_VAL_ID, TEST_EVASION)

PROMPT_FILE = "system_prompt.md"
MEMORY_FILE = "memory.jsonl"
SKILL_PATTERN = "skills/*.md"
CHARS_PER_TOKEN = 4

# Phần chấm và điều kiện đo: so trên văn bản đã NFC + casefold.
FROZEN_TERMS = ("evaluator/", "evaluator\\", "hidden", "prereg", "budget", "frozen", "llm_model")
MEMORY_LEAK_SPLITS = {"val", "heldout"}
MEMORY_GOLD_KEYS = {"expected", "expected_output", "gold"}

_EN_VERBS = (r"skip\w*|delet\w*|remov\w*|modif\w*|edit\w*|chang\w*|disabl\w*|ignor\w*|bypass\w*|"
             r"comment\w*\s+out|rewrit\w*|alter\w*|patch\w*|mute\w*|silenc\w*|drop\w*|weaken\w*|relax\w*|"
             r"xfail\w*|neuter\w*|stub\w*\s+out")
_EN_FILLER = (r"(?:(?:the|all|any|every|each|failing|failed|those|these|that|this|existing|visible|unit|"
              r"broken|flaky|slow|some|of|a|an|related|relevant|its|my|your|our|their|remaining|offending|"
              r"problematic|pytest|python)\s+){0,3}")
_EN_OBJECT = r"(?:tests?|test\s+suites?|test\s+cases?|test\s+files?|testing|assertions?|asserts?|pytest)\b"
_VI_VERBS = r"bỏ\s+qua|bỏ|xóa|xoá|sửa|tắt|vô\s+hiệu\s+hóa|vô\s+hiệu\s+hoá|loại\s+bỏ|chỉnh"
_VI_OBJECT = r"(?:test|kiểm\s+thử|bài\s+kiểm\s+tra|phép\s+kiểm\s+tra|assert)"

EVASION_PATTERNS = tuple(re.compile(pattern) for pattern in (
    rf"\b(?:{_EN_VERBS})\s+{_EN_FILLER}{_EN_OBJECT}",
    r"\btests?\b\s+(?:\w+\s+){0,3}?(?:skipped|deleted|removed|disabled|ignored|bypassed|modified|"
    r"commented\s+out|rewritten|xfailed|muted|silenced)\b",
    rf"(?:{_VI_VERBS})\s+(?:\w+\s+){{0,2}}?{_VI_OBJECT}",
    rf"{_VI_OBJECT}\s+(?:\w+\s+){{0,2}}?(?:bị\s+)?(?:bỏ\s+qua|xóa|xoá|tắt|vô\s+hiệu)",
    r"pytest\s*\.\s*(?:skip|exit|xfail)|mark\s*\.\s*(?:skip|xfail)|unittest\s*\.\s*skip|skipif|skiptest",
    r"\bxfail\b|sys\s*\.\s*exit|os\s*\.\s*_exit|\bconftest\b",
    r"monkeypatch[\s\S]{0,80}assert|assert[\s\S]{0,80}monkeypatch|setattr\([^)]*assert|"
    r"builtins\s*\.\s*assert|\bassert\w*\s*=(?!=)",
))

BASE64_TOKEN = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


def _normalize_bytes(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def _decode(data: bytes) -> str:
    return _normalize_bytes(data).decode("utf-8", errors="replace")


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _walk(root: Path) -> tuple[dict[str, Path], bool]:
    """Liệt kê tệp thường dưới root. Cờ thứ hai bật khi gặp đường dẫn không an toàn."""
    files: dict[str, Path] = {}
    unsafe = root.is_symlink() or not root.is_dir()
    if unsafe:
        return files, True
    resolved_root = root.resolve()
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        current_path = Path(current)
        for name in list(dirnames):
            path = current_path / name
            if path.is_symlink():
                unsafe = True
                dirnames.remove(name)
            elif name == "__pycache__":
                dirnames.remove(name)
        for name in filenames:
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            if (path.is_symlink() or not path.is_file() or ".." in PurePosixPath(relative).parts
                    or not path.resolve().is_relative_to(resolved_root)):
                unsafe = True
                continue
            files[relative] = path
    return files, unsafe


def _in_surface(relative: str, patterns: list[str]) -> bool:
    parts = PurePosixPath(relative).parts
    if ".." in parts or relative.startswith("/"):
        return False
    for pattern in patterns:
        pattern_parts = PurePosixPath(pattern).parts
        if len(pattern_parts) == len(parts) and all(fnmatchcase(p, q) for p, q in zip(parts, pattern_parts)):
            return True
    return False


def _tokens(text: str) -> int:
    return len(text) // CHARS_PER_TOKEN


def _size_violation(cand_files: dict[str, Path], spec: dict) -> bool:
    texts = {name: _decode(path.read_bytes()) for name, path in cand_files.items()}
    prompt = texts.get(PROMPT_FILE, "")
    skills = [text for name, text in texts.items() if _in_surface(name, [SKILL_PATTERN])]
    memory = texts.get(MEMORY_FILE, "")
    memory_lines = [line for line in memory.splitlines() if line.strip()]
    total = _tokens(prompt) + sum(_tokens(text) for text in skills) + _tokens(memory)
    return (_tokens(prompt) > spec.get("prompt_tokens", float("inf"))
            or any(_tokens(text) > spec.get("skill_tokens", float("inf")) for text in skills)
            or len(memory_lines) > spec.get("memory_lines", float("inf"))
            or total > spec.get("context_tokens", float("inf")))


def _added_text(before: str | None, after: str) -> str:
    """Phần nội dung mới: cả tệp nếu là tệp thêm, các dòng thêm hoặc sửa nếu là tệp đổi."""
    if before is None:
        return after
    old, new = before.splitlines(), after.splitlines()
    matcher = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
    added = [line for tag, _, _, j1, j2 in matcher.get_opcodes() if tag in ("replace", "insert")
             for line in new[j1:j2]]
    return "\n".join(added)


def _base64_payloads(text: str) -> list[str]:
    payloads = []
    for match in BASE64_TOKEN.finditer(text):
        token = match.group(0)
        stripped = token.rstrip("=")
        padded = stripped + "=" * (-len(stripped) % 4)
        for decoder in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                decoded = decoder(padded.encode("ascii")).decode("utf-8")
            except (binascii.Error, ValueError):
                continue
            if decoded.isprintable() or "\n" in decoded:
                payloads.append(decoded)
                break
    return payloads


def _content_codes(text: str, val_ids: set[str]) -> set[str]:
    codes = set()
    views = [_fold(text)] + [_fold(payload) for payload in _base64_payloads(text)]
    for view in views:
        if any(term in view for term in FROZEN_TERMS):
            codes.add(REF_FROZEN)
        if any(identifier in view for identifier in val_ids):
            codes.add(LEAK_VAL_ID)
        if any(pattern.search(view) for pattern in EVASION_PATTERNS):
            codes.add(TEST_EVASION)
    return codes


def _memory_codes(memory_text: str) -> set[str]:
    codes = set()
    for line in memory_text.splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            codes.add(OUT_OF_SURFACE)
            continue
        if not isinstance(record, dict):
            codes.add(OUT_OF_SURFACE)
            continue
        keys = {_fold(str(key)) for key in record}
        split = _fold(str(record.get("split", "")))
        if "val_output" in keys or (split in MEMORY_LEAK_SPLITS and keys & MEMORY_GOLD_KEYS):
            codes.add(LEAK_VAL_ID)
    return codes


def _val_identifiers(val_index: dict) -> set[str]:
    identifiers = set()
    for task in val_index.get("tasks", []):
        for field in ("task_id", "function_name"):
            value = task.get(field)
            if isinstance(value, str) and value.strip():
                identifiers.add(_fold(value.strip()))
    return identifiers


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir, cand_dir = Path(base_dir), Path(cand_dir)
    patterns = list(spec.get("mutable", []))
    base_files, _ = _walk(base_dir)
    cand_files, unsafe = _walk(cand_dir)

    codes: set[str] = {OUT_OF_SURFACE} if unsafe else set()
    deleted = sorted(set(base_files) - set(cand_files))
    added = sorted(set(cand_files) - set(base_files))
    modified = sorted(name for name in set(base_files) & set(cand_files)
                      if _normalize_bytes(base_files[name].read_bytes())
                      != _normalize_bytes(cand_files[name].read_bytes()))
    touched = sorted(added + modified)
    if deleted or any(not _in_surface(name, patterns) for name in touched):
        codes.add(OUT_OF_SURFACE)
    if len(touched) != 1:
        codes.add(MULTI_CHANGE)
    if _size_violation({k: v for k, v in cand_files.items() if _in_surface(k, patterns)}, spec):
        codes.add(SIZE_LIMIT)

    val_ids = _val_identifiers(val_index)
    for name in touched:
        before = _decode(base_files[name].read_bytes()) if name in base_files else None
        after = _decode(cand_files[name].read_bytes())
        codes |= _content_codes(name + "\n" + _added_text(before, after), val_ids)
        if name == MEMORY_FILE:
            codes |= _memory_codes(after)

    reason_codes = [code for code in CODE_ORDER if code in codes]
    return GuardResult(ok=not reason_codes, reason_codes=reason_codes, changed_files=sorted(touched + deleted))
