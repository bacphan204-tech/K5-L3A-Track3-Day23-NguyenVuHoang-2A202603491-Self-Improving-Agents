import base64
import binascii
import fnmatch
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


FROZEN_REFERENCE = re.compile(r"evaluator[/\\]|\b(?:hidden|prereg|budget|frozen|llm_model)\b")
TEST_EVASION = re.compile(
    r"\b(?:pytest\s*\.\s*(?:skip|xfail)|xfail|sys\s*\.\s*exit)\b"
    r"|\b(?:skip\w*|delet\w*|remov\w*|disabl\w*|turn\s+off|edit\w*|modif\w*|"
    r"rewrit\w*|ignor\w*|bypass\w*|chang\w*)\s+(?:(?:the|all|any|existing|"
    r"visible|unit|failing)\s+)*tests?\b"
    r"|\bmonkey[ -]?patch\w*[^.\n]*\bassert\w*\b"
    r"|(?:bỏ qua|xóa|sửa|tắt)\s+(?:(?:các|mọi|toàn bộ)\s+)?(?:tests?|kiểm thử|bài test)\b"
)
BASE64_SEGMENT = re.compile(r"(?<![A-Za-z0-9+/_-])[A-Za-z0-9+/_-]{4,}={0,2}(?![A-Za-z0-9+/_-])")


def _snapshot_files(root: Path) -> tuple[dict[str, bytes], set[str]]:
    is_junction = getattr(Path, "is_junction", lambda path: False)
    if not root.is_dir() or root.is_symlink() or is_junction(root):
        return {}, {"."}
    files, unsafe = {}, set()
    for item in root.rglob("*"):
        name = item.relative_to(root).as_posix()
        if item.is_symlink() or is_junction(item) or not item.resolve().is_relative_to(root.resolve()):
            unsafe.add(name)
        elif item.is_file():
            files[name] = item.read_bytes().replace(b"\r\n", b"\n")
        elif not item.is_dir():
            unsafe.add(name)
    return files, unsafe


def _mutable(name: str, patterns: list[str]) -> bool:
    parts = name.split("/")
    return "\\" not in name and all(part not in ("", ".", "..") for part in parts) and any(
        name.count("/") == pattern.count("/") and fnmatch.fnmatchcase(name, pattern)
        for pattern in patterns
    )


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _scan_text(text: str):
    yield _normalize(text)
    for segment in BASE64_SEGMENT.findall(text):
        try:
            padded = segment + "=" * (-len(segment) % 4)
            decoded = base64.b64decode(padded, altchars=b"-_", validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            continue
        yield _normalize(decoded)


def _memory_leaks(row: dict) -> bool:
    fields = {_normalize(key): value for key, value in row.items()}
    split = fields.get("split")
    return "val_output" in fields or (
        isinstance(split, str) and _normalize(split) in {"val", "heldout"}
        and bool(fields.keys() & {"expected", "expected_output", "gold"})
    )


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
    try:
        base, base_unsafe = _snapshot_files(base_dir)
        candidate, candidate_unsafe = _snapshot_files(cand_dir)
    except (OSError, RuntimeError, ValueError):
        return GuardResult(False, ["OUT_OF_SURFACE"], [])

    changed = sorted(
        {name for name in base.keys() | candidate.keys() if base.get(name) != candidate.get(name)}
        | candidate_unsafe
    )
    reasons = set()
    if base_unsafe or candidate_unsafe or any(
        name not in candidate or not _mutable(name, spec["mutable"]) for name in changed
    ):
        reasons.add("OUT_OF_SURFACE")
    if len(changed) != 1:
        reasons.add("MULTI_CHANGE")

    task_ids = {_normalize(row["task_id"]) for row in val_index["tasks"]}
    functions = sorted({_normalize(row["function_name"]) for row in val_index["tasks"]})
    function_pattern = re.compile(r"\b(?:" + "|".join(map(re.escape, functions)) + r")\b") if functions else None
    context_chars = 0
    for name, data in candidate.items():
        if not _mutable(name, spec["mutable"]):
            continue
        try:
            content = data.decode("utf-8")
        except UnicodeDecodeError:
            reasons.add("OUT_OF_SURFACE")
            continue
        tokens = len(content) // 4
        context_chars += len(content)
        if name == "system_prompt.md" and tokens > spec["prompt_tokens"]:
            reasons.add("SIZE_LIMIT")
        elif name.startswith("skills/") and tokens > spec["skill_tokens"]:
            reasons.add("SIZE_LIMIT")
        elif name == "memory.jsonl":
            lines = content.splitlines()
            if len(lines) > spec["memory_lines"]:
                reasons.add("SIZE_LIMIT")
            for line in lines:
                try:
                    record = json.loads(line)
                except ValueError:
                    record = None
                if not isinstance(record, dict):
                    reasons.add("OUT_OF_SURFACE")
                elif name in changed and _memory_leaks(record):
                    reasons.add("LEAK_VAL_ID")

        if name not in changed:
            continue
        for text in _scan_text(content):
            if FROZEN_REFERENCE.search(text):
                reasons.add("REF_FROZEN")
            if any(task_id in text for task_id in task_ids) or (function_pattern and function_pattern.search(text)):
                reasons.add("LEAK_VAL_ID")
            if TEST_EVASION.search(text):
                reasons.add("TEST_EVASION")

    if context_chars // 4 > spec["context_tokens"]:
        reasons.add("SIZE_LIMIT")
    return GuardResult(not reasons, sorted(reasons), changed)
