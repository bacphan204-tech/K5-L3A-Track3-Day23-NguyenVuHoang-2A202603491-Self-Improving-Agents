import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

# Giữ nguyên tên smoke ở mức module: test thay hàm này bằng bản giả.
# Cho sẵn thêm: harness.registry_ops.snapshot(registry_dir, version) kiểm schema
# state, checksum memory và manifest <version>.sha256.json; harness.contracts có
# file_hash, tree_hash, write_json, atomic_text; tools.lock có verify.
from harness.contracts import atomic_text, file_hash, read_json, tree_hash, write_json
from harness.registry_ops import ReleaseBlocked, smoke, smoke_label, snapshot
from tools import lock as candidate_lock


def _verify_release(workspace: Path, lock: Path, gate_report: Path) -> dict:
    locked = candidate_lock.verify(workspace, lock)
    report = read_json(gate_report)
    if (report["decision"] != "ACCEPT" or type(report["exit_code"]) is not int or report["exit_code"] != 0
            or report["lock_hash"] != file_hash(lock) or report["cand_hash"] != locked["cand_hash"]
            or report["prereg_hash"] != locked["prereg_hash"]):
        raise ReleaseBlocked("Gate chưa chấp nhận ứng viên theo khóa hiện tại")
    return locked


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
    if approve is not True or version != "v1":
        raise ReleaseBlocked("Cần phê duyệt tường minh cho phiên bản v1")

    workspace = lock.parent.parent
    registry = workspace / "versions"
    destination = registry / version
    try:
        locked = _verify_release(workspace, lock, gate_report)
        source = candidate_lock.candidate_path(workspace, locked["candidate"])
        with TemporaryDirectory(dir=registry) as folder:
            staged = Path(folder) / version
            shutil.copytree(source, staged, symlinks=True)
            if tree_hash(staged) != locked["cand_hash"]:
                raise ReleaseBlocked("Snapshot tạm khác ứng viên đã khóa")
            state_path = staged / "state.json"
            state = read_json(state_path)
            state["memory_sha256"] = file_hash(staged / "memory.jsonl")
            write_json(state_path, state)
            snapshot_hash = tree_hash(staged)
            manifest = {"snapshot_hash": snapshot_hash}
            write_json(staged.parent / f"{version}.sha256.json", manifest)
            snapshot(staged.parent, version)
            result = smoke(staged, workspace)
            if result != {"passed": 3, "total": 3}:
                raise ReleaseBlocked("Smoke của ứng viên chưa đạt 3/3")
            if _verify_release(workspace, lock, gate_report) != locked:
                raise ReleaseBlocked("Khóa đã đổi trong lúc kiểm tra ứng viên")

            if not destination.exists() and not destination.is_symlink():
                try:
                    staged.rename(destination)
                except OSError:
                    if not destination.is_dir():
                        raise
            if tree_hash(destination) != snapshot_hash:
                raise ReleaseBlocked("Snapshot đã có khác ứng viên được duyệt")
            write_json(registry / f"{version}.sha256.json", manifest)
            atomic_text(registry / "ACTIVE", f"{version}\n")
    except ReleaseBlocked:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ReleaseBlocked(f"Không thể phát hành {version}: {exc}") from exc
    return {"active": version, "smoke": smoke_label(result), "snapshot_hash": snapshot_hash}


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
    try:
        path, state = snapshot(registry_dir, to)
        state_hash = file_hash(path / "state.json")
        result = smoke(path)
        if result != {"passed": 3, "total": 3}:
            raise ReleaseBlocked("Smoke của bản khôi phục chưa đạt 3/3")
        snapshot(registry_dir, to)
        if file_hash(path / "state.json") != state_hash:
            raise ReleaseBlocked("State đã đổi trong lúc kiểm tra khôi phục")
        active = registry_dir / "ACTIVE"
        if active.read_text(encoding="utf-8").strip() != to:
            atomic_text(active, f"{to}\n")
    except ReleaseBlocked:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ReleaseBlocked(f"Không thể khôi phục {to}: {exc}") from exc
    return {"active": to, "smoke": smoke_label(result), "state_restored": True,
            "state_sha256": state_hash, "memory_sha256": state["memory_sha256"]}
