import json
import shutil
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from harness.contracts import atomic_text, canonical
# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record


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
    if any(cluster.get("split") != "dev" for cluster in clusters):
        raise ValueError("Proposer chỉ nhận cụm dev")
    cards = []
    for cluster in clusters[:max(0, min(3, max_cards))]:
        events = []
        for item in cluster["evidence"]:
            if item.get("split") != "dev":
                raise ValueError("Proposer chỉ nhận bằng chứng dev")
            event = item["event"]
            events.append({key: event[key] for key in ("suite", "passed", "attempt", "failed_tags") if key in event})
        cards.append({"key": cluster["key"], "count": len(cluster["task_ids"]), "events": events})

    paths = [config_dir / "system_prompt.md", config_dir / "memory.jsonl", *sorted(config_dir.glob("skills/*.md"))]
    config = {path.relative_to(config_dir).as_posix(): path.read_text(encoding="utf-8") for path in paths}
    return [
        {"role": "system", "content": (
            "Use the development evidence to propose one configuration change. Return one JSON object with "
            "change_type, target_file, content, target_cluster, hypothesis, predicted_delta_pp, and "
            "predicted_token_change_pct. Choose edit_prompt to replace system_prompt.md, add_skill to create "
            "one skills/*.md file, or add_memory to append one to five JSONL records to memory.jsonl."
        )},
        {"role": "user", "content": canonical({"split": "dev", "cards": cards, "config": config})},
    ]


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
    parse_proposal(json.dumps(asdict(proposal)))
    if out_dir.exists() or out_dir.is_symlink():
        raise ValueError("Thư mục ứng viên đã tồn tại")

    source = base_dir / proposal.target_file
    if proposal.change_type == "add_skill" and (source.exists() or source.is_symlink()):
        raise ValueError("Skill đã tồn tại")
    before = "" if proposal.change_type == "add_skill" else source.read_text(encoding="utf-8")
    after = proposal.content.replace("\r\n", "\n")
    if proposal.change_type == "add_memory":
        separator = "\n" if before and not before.endswith("\n") else ""
        after = before + separator + after.strip() + "\n"
    if before == after:
        raise ValueError("Đề xuất không làm thay đổi cấu hình")

    out_dir.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out_dir.parent) as folder:
        staged = Path(folder) / out_dir.name
        shutil.copytree(base_dir, staged, symlinks=True)
        target = staged / proposal.target_file
        if not target.resolve().is_relative_to(staged.resolve()):
            raise ValueError("Tệp đích nằm ngoài snapshot")
        atomic_text(target, after)
        staged.rename(out_dir)
    write_candidate_record(out_dir, proposal, before, after)
    return out_dir
