"""Export CSV (UTF-8 BOM for Vietnamese Excel) and styled HTML journal reports for completed sort jobs."""

from __future__ import annotations

import csv
import html
import io
from datetime import datetime

from .models import HistoryEntry


def _fmt_bytes(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.0f} KB"
    if n < 1024 * 1024 * 1024:
        return f"{n / (1024 * 1024):.1f} MB"
    return f"{n / (1024 * 1024 * 1024):.2f} GB"


def build_csv_report(entry: HistoryEntry) -> bytes:
    """Return UTF-8 BOM CSV bytes so Vietnamese characters open cleanly in Microsoft Excel."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "STT",
        "Tên gốc",
        "Tên sau khi xếp",
        "Thư mục đích",
        "Cấu trúc con",
        "Dung lượng",
        "Đổi tên",
        "Bỏ qua trùng",
        "Cặp khóa chung",
        "Sidecar XML",
        "Kiểm chứng SHA-256",
        "Fingerprint SHA-256",
        "Đường dẫn gốc",
        "Đường dẫn đích",
    ])
    for idx, rec in enumerate(entry.records, start=1):
        writer.writerow([
            idx,
            rec.filename,
            rec.final_filename,
            rec.folder_name,
            rec.subfolder_rel or "",
            _fmt_bytes(rec.size_bytes),
            "Có" if rec.renamed else "Không",
            "Có" if rec.skipped_duplicate else "Không",
            rec.pair_kind or "",
            rec.sidecar_dst or "",
            "Khớp" if rec.verified else "Chưa xác minh",
            rec.fingerprint,
            rec.src,
            rec.dst,
        ])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def build_html_report(entry: HistoryEntry) -> str:
    """Return a clean self-contained HTML audit journal report."""
    ver = entry.verification
    ver_badge = (
        f"✓ {ver.verified_ok}/{ver.total_records} khớp SHA-256"
        if ver and ver.all_passed
        else "Chưa kiểm chứng đầy đủ"
    )
    created_txt = entry.created_at
    try:
        created_txt = datetime.fromisoformat(entry.created_at.replace("Z", "+00:00")).strftime("%d/%m/%Y %H:%M:%S UTC")
    except Exception:
        pass

    rows_html = []
    for idx, rec in enumerate(entry.records, start=1):
        status = (
            '<span class="pill skip">Bỏ qua trùng</span>'
            if rec.skipped_duplicate
            else ('<span class="pill ok">✓ SHA-256</span>' if rec.verified else '<span class="pill warn">Cần kiểm tra</span>')
        )
        pair_txt = f" ({html.escape(rec.pair_kind)})" if rec.pair_kind else ""
        renamed_txt = ' <span class="pill info">Đã đổi tên</span>' if rec.renamed else ""
        folder_disp = f"{rec.folder_name}/{rec.subfolder_rel}" if rec.subfolder_rel else rec.folder_name
        rows_html.append(
            f"""<tr>
              <td class="mono">{idx}</td>
              <td class="mono">{html.escape(rec.filename)}{pair_txt}</td>
              <td class="mono">{html.escape(rec.final_filename)}{renamed_txt}</td>
              <td>{html.escape(folder_disp)}</td>
              <td class="mono">{_fmt_bytes(rec.size_bytes)}</td>
              <td>{status}</td>
              <td class="mono small">{html.escape(rec.fingerprint[:12])}…</td>
            </tr>"""
        )

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <title>Nhật ký phân loại — Lọc Hình Ảnh Pro ({html.escape(entry.job_id)})</title>
  <style>
    body {{ font-family: system-ui, -apple-system, "Segoe UI", sans-serif; background: #f6f4ef; color: #18181b; margin: 0; padding: 28px; }}
    .wrap {{ max-width: 1180px; margin: 0 auto; background: #fff; border: 1px solid #e2ddd3; border-radius: 16px; padding: 24px 28px; box-shadow: 0 8px 24px rgba(24,24,27,0.06); }}
    h1 {{ margin: 0 0 6px; font-size: 22px; }}
    .meta {{ color: #65625a; font-size: 13px; margin-bottom: 18px; line-height: 1.6; }}
    .stats {{ display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 20px; }}
    .stat {{ background: #f6f4ef; border: 1px solid #e2ddd3; border-radius: 10px; padding: 10px 14px; font-size: 13px; }}
    .stat strong {{ display: block; font-size: 18px; color: #18181b; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
    th, td {{ text-align: left; padding: 9px 10px; border-bottom: 1px solid #ece8df; vertical-align: top; }}
    th {{ background: #faf9f5; font-size: 11.5px; text-transform: uppercase; letter-spacing: 0.03em; color: #65625a; }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
    .small {{ font-size: 11px; color: #65625a; }}
    .pill {{ display: inline-block; font-size: 10.5px; font-weight: 700; padding: 2px 7px; border-radius: 6px; }}
    .pill.ok {{ background: #e6f2ec; color: #2a6f4e; }}
    .pill.warn {{ background: #fef3c7; color: #b45309; }}
    .pill.info {{ background: #e7f0f8; color: #235789; }}
    .pill.skip {{ background: #efece5; color: #4c4943; }}
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Nhật ký phân loại — Lọc Hình Ảnh Pro</h1>
    <div class="meta">
      Mã phiên: <span class="mono">{html.escape(entry.job_id)}</span> · Thời gian: {html.escape(created_txt)}<br />
      Thư mục nguồn: <span class="mono">{html.escape(entry.root_path)}</span><br />
      Chế độ: <strong>{'Di chuyển' if entry.mode == 'move' else 'Sao chép'}</strong> · Kiểu phân loại: <strong>{html.escape(entry.suggestion_mode)}</strong>
    </div>
    <div class="stats">
      <div class="stat"><strong>{entry.total_files}</strong>Tổng tệp xử lý</div>
      <div class="stat"><strong>{entry.folder_count}</strong>Thư mục đích</div>
      <div class="stat"><strong>{entry.renamed_count}</strong>Tệp đổi tên</div>
      <div class="stat"><strong>{entry.skipped_count}</strong>Bỏ qua trùng đích</div>
      <div class="stat"><strong>{html.escape(ver_badge)}</strong>Toàn vẹn dữ liệu</div>
    </div>
    <table>
      <thead>
        <tr>
          <th>#</th>
          <th>Tên gốc</th>
          <th>Tên sau khi xếp</th>
          <th>Thư mục đích</th>
          <th>Dung lượng</th>
          <th>Trạng thái</th>
          <th>SHA-256</th>
        </tr>
      </thead>
      <tbody>
        {"".join(rows_html)}
      </tbody>
    </table>
  </div>
</body>
</html>"""
