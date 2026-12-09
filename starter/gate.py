# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from fractions import Fraction
from math import comb

from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci

VAL_SPLIT = "val"
BRANCHES = (("base", "v0", "base_hash"), ("cand", "v1", "cand_hash"))
SHARED_LOCK_FIELDS = ("evaluator_hash", "budget_hash", "lock_hash")
RUN_IDENTITY = ("mode", "model", "seed", "run_id")
MIN_CALL_IDS, MAX_CALL_IDS = 1, 3
FLOAT_TOLERANCE = 1e-9


class EvidenceError(ValueError):
    pass


def _parse_rows(rows: list[dict], name: str) -> list[TraceRow]:
    if not isinstance(rows, list) or not rows:
        raise EvidenceError(f"Trace {name} rỗng hoặc sai kiểu")
    parsed = []
    for row in rows:
        try:
            parsed.append(TraceRow.from_dict(row))
        except (TypeError, ValueError, AttributeError) as exc:
            raise EvidenceError(f"Dòng trace {name} sai hợp đồng: {exc}") from exc
    return parsed


def _check_ids(rows: list[TraceRow], expected: set[str], name: str) -> None:
    ids = [row.task_id for row in rows]
    if len(ids) != len(set(ids)):
        raise EvidenceError(f"Trace {name} có task_id trùng")
    if set(ids) != expected:
        missing, extra = expected - set(ids), set(ids) - expected
        raise EvidenceError(f"Trace {name} khác tập task_id đã khóa (thiếu {len(missing)}, thừa {len(extra)})")


def _check_row(row: TraceRow, version: str, config_hash: str, lock: dict) -> None:
    task = lock["tasks"][row.task_id]
    if row.split != VAL_SPLIT or row.version != version:
        raise EvidenceError(f"{row.task_id}: sai split hoặc version")
    if row.config_hash != config_hash:
        raise EvidenceError(f"{row.task_id}: config_hash khác lock ({version})")
    if row.task_hash != task["sha256"] or row.family != task["family"] or row.protected != task["protected"]:
        raise EvidenceError(f"{row.task_id}: task_hash, family hoặc protected khác lock")
    for field in SHARED_LOCK_FIELDS:
        if getattr(row, field) != lock.get(field):
            raise EvidenceError(f"{row.task_id}: {field} khác lock")
    call_ids = row.usage.get("call_ids")
    if (not isinstance(call_ids, list) or not MIN_CALL_IDS <= len(call_ids) <= MAX_CALL_IDS
            or not all(isinstance(item, str) and item for item in call_ids)
            or len(set(call_ids)) != len(call_ids)):
        raise EvidenceError(f"{row.task_id}: usage.call_ids phải có 1–3 phần tử khác nhau")


def _expected_order(index: int, version: str) -> int:
    v0_first = index % 2 == 0
    runs_first = (version == "v0") == v0_first
    return 2 * index if runs_first else 2 * index + 1


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    tasks = lock.get("tasks") if isinstance(lock, dict) else None
    if not isinstance(tasks, dict) or not tasks:
        raise EvidenceError("Lock thiếu danh sách tác vụ")
    expected = set(tasks)
    order = {task_id: i for i, task_id in enumerate(sorted(expected))}
    identities = set()
    for rows, (name, version, hash_key) in zip((base, cand), BRANCHES):
        parsed = _parse_rows(rows, name)
        _check_ids(parsed, expected, name)
        config_hash = lock.get(hash_key)
        if not config_hash:
            raise EvidenceError(f"Lock thiếu {hash_key}")
        for row in parsed:
            _check_row(row, version, config_hash, lock)
            if type(row.pair_order) is not int or row.pair_order != _expected_order(order[row.task_id], version):
                raise EvidenceError(f"{row.task_id}: pair_order sai thứ tự chạy xen kẽ")
            identities.add(tuple(getattr(row, field) for field in RUN_IDENTITY))
    if len(identities) != 1:
        raise EvidenceError("Hai nhánh khác mode, model, seed hoặc run_id")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    after = {row["task_id"]: row for row in cand}
    counts = {"n11": 0, "b": 0, "c": 0, "n00": 0, "c_protected": 0}
    flips = []
    for row in sorted(base, key=lambda item: item["task_id"]):
        task_id = row["task_id"]
        before_ok, after_ok = bool(row["passed"]), bool(after[task_id]["passed"])
        if before_ok == after_ok:
            counts["n11" if before_ok else "n00"] += 1
            continue
        direction = "b" if after_ok else "c"
        is_protected = task_id in protected
        counts[direction] += 1
        counts["c_protected"] += int(direction == "c" and is_protected)
        flips.append({"task_id": task_id, "family": row.get("family", ""),
                      "direction": direction, "protected": is_protected})
    return {**counts, "flips": flips}


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if any(type(value) is not int or value < 0 for value in (b, c)):
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    tail = Fraction(sum(comb(m, i) for i in range(min(b, c) + 1)), 2 ** m)
    return float(min(Fraction(1), 2 * tail))


def _exceeds(value: float, limit: float) -> bool:
    return value > limit + FLOAT_TOLERANCE


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    b, c = stats["b"], stats["c"]
    gain = b - c
    reasons = []
    if gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng b − c = {gain} nhỏ hơn min_net_gain = {prereg['min_net_gain']}")
    if c > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c = {c} vượt max_broken = {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(f"Hồi quy protected c_protected = {stats['c_protected']} vượt "
                       f"max_protected_broken = {prereg['max_protected_broken']}")
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Lỗi nghiêm trọng critical = {stats['critical']} vượt max_critical = {prereg['max_critical']}")
    if _exceeds(stats["token_increase_pct"], prereg["max_token_increase_pct"]):
        reasons.append(f"Token tăng {stats['token_increase_pct']:.2f} % vượt max_token_increase_pct = "
                       f"{prereg['max_token_increase_pct']} %")
    if prereg.get("require_significance") is True and _exceeds(stats["p_value"], prereg["alpha"]):
        reasons.append(f"p = {stats['p_value']:.4f} lớn hơn alpha = {prereg['alpha']} (bắt buộc có ý nghĩa thống kê)")
    return ("REJECT", reasons) if reasons else ("ACCEPT", [])
