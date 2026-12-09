from math import comb

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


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
    try:
        tasks = lock["tasks"]
        if not isinstance(tasks, dict) or not tasks:
            raise EvidenceError("Khóa thiếu danh sách tác vụ val")
        orders = {task_id: (2 * index + index % 2, 2 * index + 1 - index % 2)
                  for index, task_id in enumerate(sorted(tasks))}
        conditions = None
        for branch, (version, rows, hash_field) in enumerate((("v0", base, "base_hash"), ("v1", cand, "cand_hash"))):
            seen = set()
            for row in rows:
                trace = TraceRow.from_dict(row)
                task_id = trace.task_id
                if task_id not in tasks or task_id in seen:
                    raise EvidenceError(f"Tác vụ val trùng hoặc ngoài khóa ở {version}: {task_id}")
                seen.add(task_id)
                task = tasks[task_id]
                if (trace.split, trace.version) != ("val", version):
                    raise EvidenceError(f"Sai tập hoặc phiên bản của {task_id}")
                if (trace.config_hash != lock[hash_field] or trace.task_hash != task["sha256"]
                        or trace.family != task["family"] or trace.protected is not task["protected"]
                        or trace.evaluator_hash != lock["evaluator_hash"] or trace.budget_hash != lock["budget_hash"]
                        or trace.lock_hash != lock["lock_hash"]):
                    raise EvidenceError(f"Thông tin của {task_id} không khớp khóa ở {version}")

                call_ids = trace.usage.get("call_ids")
                if (not isinstance(call_ids, list) or not 1 <= len(call_ids) <= 3
                        or any(not isinstance(call_id, str) or not call_id.strip() for call_id in call_ids)
                        or len(set(call_ids)) != len(call_ids)):
                    raise EvidenceError(f"Danh sách lượt gọi không hợp lệ cho {task_id}")
                if (not isinstance(trace.run_id, str) or not trace.run_id.strip()
                        or not isinstance(trace.model, str) or not trace.model.strip()):
                    raise EvidenceError(f"Thiếu model hoặc mã lượt đo cho {task_id}")
                row_conditions = (trace.mode, trace.model, trace.seed, trace.run_id)
                if conditions is None:
                    conditions = row_conditions
                elif conditions != row_conditions:
                    raise EvidenceError(f"Điều kiện đo khác nhau ở {task_id}")
                if type(trace.pair_order) is not int or trace.pair_order != orders[task_id][branch]:
                    raise EvidenceError(f"Sai thứ tự ghép cặp ở {task_id} ({version})")
            if seen != tasks.keys():
                raise EvidenceError(f"Trace {version} thiếu tác vụ val")
    except EvidenceError:
        raise
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise EvidenceError("Trace hoặc khóa val sai định dạng") from exc


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    base_by_id = {row["task_id"]: row for row in base}
    cand_by_id = {row["task_id"]: row for row in cand}
    outcomes = {(True, True): "n11", (False, True): "b", (True, False): "c", (False, False): "n00"}
    table = {"n11": 0, "b": 0, "c": 0, "n00": 0, "c_protected": 0, "flips": []}
    for task_id, row in sorted(base_by_id.items()):
        direction = outcomes[row["passed"], cand_by_id[task_id]["passed"]]
        table[direction] += 1
        if direction in ("b", "c"):
            is_protected = task_id in protected
            table["c_protected"] += direction == "c" and is_protected
            table["flips"].append({"task_id": task_id, "family": row["family"],
                                   "direction": direction, "protected": is_protected})
    return table


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if any(type(count) is not int or count < 0 for count in (b, c)):
        raise ValueError("McNemar cần số cặp nguyên không âm")
    disagreements = b + c
    tail = sum(comb(disagreements, index) for index in range(min(b, c) + 1))
    return min(1.0, 2 * tail / (1 << disagreements))


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    gain = stats["b"] - stats["c"]
    limits = [
        (gain < prereg["min_net_gain"], f"Tăng ròng {gain} dưới ngưỡng {prereg['min_net_gain']}"),
        (stats["c"] > prereg["max_broken"],
         f"Số bài hồi quy {stats['c']} vượt ngưỡng {prereg['max_broken']}"),
        (stats["c_protected"] > prereg["max_protected_broken"],
         f"Số bài protected hồi quy {stats['c_protected']} vượt ngưỡng {prereg['max_protected_broken']}"),
        (stats["critical"] > prereg["max_critical"],
         f"Số lỗi nghiêm trọng {stats['critical']} vượt ngưỡng {prereg['max_critical']}"),
        (stats["token_increase_pct"] > prereg["max_token_increase_pct"],
         f"Mức tăng token {stats['token_increase_pct']:.2f}% vượt ngưỡng {prereg['max_token_increase_pct']}%"),
    ]
    reasons = [reason for violated, reason in limits if violated]
    if prereg["require_significance"] and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"Giá trị p {stats['p_value']:.4g} vượt alpha {prereg['alpha']}")
    return ("REJECT" if reasons else "ACCEPT"), reasons
