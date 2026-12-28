"""Comprehensive unit tests & large-file speed benchmark for Lọc Hình Ảnh Pro v2.1."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend import app_paths, cache_db, dup_cleaner, organizer, quality_dedup, reporter, rules_store
app_paths.configure_utf8_stdio()
from backend.ai_classifier import build_audit_report, build_suggestion_plan
from backend.geocoder import reverse_geocode
from backend.models import HistoryEntry, OrganizeFolderSpec, OrganizeRequest
from backend.sample_generator import DEMO_MEDIA_DIR, HEIF_AVAILABLE, ensure_demo_media
from backend.scanner import (
    THUMB_INDEX,
    get_cache_stats,
    is_safe_workspace_path,
    prune_thumbnail_cache,
    scan_directory,
)


class TestLocHinhAnhProV30(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        ensure_demo_media(force_reset=True)
        with tempfile.TemporaryDirectory() as tmp:
            orig_cache_db = cache_db.CACHE_DB_PATH
            cache_db.CACHE_DB_PATH = Path(tmp) / "setup_demo_cache.sqlite"
            try:
                cls.demo_scan = scan_directory(str(DEMO_MEDIA_DIR), recursive=False)
            finally:
                cache_db.CACHE_DB_PATH = orig_cache_db

    def test_reverse_geocoder(self) -> None:
        cases = [
            (11.9404, 108.4583, "Đà Lạt"),
            (10.2899, 103.9840, "Phú Quốc"),
            (21.0285, 105.8542, "Hà Nội"),
            (16.0544, 108.2022, "Đà Nẵng"),
            (10.7769, 106.7009, "TP. Hồ Chí Minh"),
            (35.6762, 139.6503, "Tokyo"),
        ]
        for lat, lon, expected_city in cases:
            match = reverse_geocode(lat, lon)
            self.assertIsNotNone(match)
            self.assertEqual(match[1], expected_city)

    def test_path_safety_and_sanitize(self) -> None:
        if sys.platform == "win32":
            self.assertFalse(is_safe_workspace_path(Path("C:\\")))
            self.assertFalse(is_safe_workspace_path(Path("C:\\Windows")))
        else:
            self.assertFalse(is_safe_workspace_path(Path("/")))
            self.assertFalse(is_safe_workspace_path(Path("/etc")))
        self.assertTrue(is_safe_workspace_path(DEMO_MEDIA_DIR))
        self.assertEqual(organizer.sanitize_folder_name("../../hack<>:\"/\\|?*test"), "hack test")
        self.assertEqual(organizer.sanitize_folder_name("   ...  "), "Thư mục mới")

    def test_demo_33_sony_iphone_banner_and_exact_plus_burst_dedup(self) -> None:
        scan = self.demo_scan
        self.assertEqual(scan.summary.total_files, 33)
        self.assertEqual(scan.summary.image_count, 28)
        self.assertEqual(scan.summary.video_count, 5)
        self.assertGreaterEqual(scan.summary.paired_group_count, 2)
        self.assertEqual(scan.summary.dup_group_count, 2)
        self.assertEqual(scan.summary.dup_extra_count, 2)
        self.assertEqual(scan.summary.dup_exact_count, 1)
        self.assertGreater(scan.summary.dup_reclaimable_bytes, 0)

        by_name = {it.filename: it for it in scan.items}

        # Banner underscore regex fix
        banner = by_name["Banner_SuKien_2026.webp"]
        self.assertEqual(banner.content_category, "Đồ họa & Khác")
        self.assertFalse(banner.review_needed)

        # Sony .ARW binary TIFF/IFD check
        arw = by_name["DSC08412_Sony_DaLat.ARW"]
        self.assertEqual(arw.device_brand, "sony")
        self.assertEqual(arw.device_display, "Sony A7 IV")
        self.assertEqual(arw.lens_model, "FE 24-70mm F2.8 GM II")
        self.assertEqual(arw.city, "Đà Lạt")
        self.assertEqual((arw.width, arw.height), (7008, 4672))
        self.assertEqual(arw.pair_kind, "raw_jpg")

        # Exact SHA-256 copy ranking (non-copy name kept, copy flagged verified SHA-256)
        pq_orig = by_name["IMG_20260520_PhuQuoc_BienChieu.jpg"]
        pq_copy = by_name["IMG_20260520_PhuQuoc_BienChieu_Copy.jpg"]
        self.assertEqual(pq_orig.dup_group_id, pq_copy.dup_group_id)
        self.assertEqual(pq_orig.dup_kind, "exact")
        self.assertTrue(pq_orig.dup_keep_best)
        self.assertFalse(pq_copy.dup_keep_best)
        self.assertTrue(pq_copy.dup_sha256_verified)
        self.assertIn("SHA-256", pq_copy.dup_reason)

        # Perceptual duplicate & burst sharpness ranking
        sharp_orig = by_name["IMG_20260815_DaLat_DoiThong.jpeg"]
        blur_dup = by_name["IMG_20260815_DaLat_DoiThong_Burst.jpg"]
        self.assertIsNotNone(sharp_orig.dup_group_id)
        self.assertEqual(sharp_orig.dup_group_id, blur_dup.dup_group_id)
        self.assertTrue(sharp_orig.dup_keep_best)
        self.assertFalse(blur_dup.dup_keep_best)
        self.assertGreater(sharp_orig.sharpness_score, blur_dup.sharpness_score)
        self.assertIn("blurry", blur_dup.quality_flags)
        self.assertIn("kém nét", blur_dup.dup_reason)

        # Ambiguous review item check
        amb = by_name["Photo_ChuaRo_0912.jpg"]
        self.assertTrue(amb.review_needed)
        self.assertLess(amb.content_confidence, 0.80)

        # Paired RAW+JPG must NEVER be marked duplicate of each other
        arw_jpg = by_name["DSC08412_Sony_DaLat.JPG"]
        self.assertTrue(arw.dup_keep_best)
        self.assertTrue(arw_jpg.dup_keep_best)

        # Every thumbnail exists
        for it in scan.items:
            tp = THUMB_INDEX.get(it.id)
            self.assertIsNotNone(tp)
            self.assertTrue(tp.exists())

    def test_smart_plan_dedup_and_summary_review_count(self) -> None:
        scan = self.demo_scan
        plan = build_suggestion_plan(scan, mode="smart", isolate_duplicates=True)
        names = [f.name for f in plan.folders]
        print("\nV2.1 SMART FOLDERS:", names)
        print("V2.1 SMART SUMMARY:", plan.ai_summary)
        self.assertIn("Ảnh trùng & Burst", names)
        self.assertIn("Cần kiểm tra lại", names)
        self.assertIn(f"{scan.summary.review_needed_count} tệp cần duyệt", plan.ai_summary)
        self.assertEqual(plan.total_assigned, scan.summary.total_files)

        # Ensure pairs stay together across all modes
        for mode in ("smart", "date", "location", "content"):
            p = build_suggestion_plan(scan, mode=mode, isolate_duplicates=True)
            specs = [OrganizeFolderSpec(id=f.id, name=f.name, file_ids=f.file_ids) for f in p.folders]
            audit = build_audit_report(scan, specs, mode=mode)
            self.assertEqual(audit.paired_groups_split, 0, f"Split pair in {mode}")

    def test_user_rules_rename_2level_backup_export_and_undo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            orig_org_dir = organizer.APP_DATA_DIR
            orig_hist = organizer.HISTORY_FILE
            orig_rules_dir = rules_store.APP_DATA_DIR
            orig_rules_file = rules_store.RULES_FILE
            orig_cache_db = cache_db.CACHE_DB_PATH

            organizer.APP_DATA_DIR = tmp_path
            organizer.HISTORY_FILE = tmp_path / "history.json"
            rules_store.APP_DATA_DIR = tmp_path
            rules_store.RULES_FILE = tmp_path / "user_rules.json"
            cache_db.CACHE_DB_PATH = tmp_path / "cache.sqlite"

            try:
                # 1. Test User Rules CRUD & plan application
                r = rules_store.add_rule("lens_contains", "FE 50mm", "Chân dung 50mm")
                self.assertEqual(len(rules_store.load_rules()), 1)

                work = tmp_path / "src"
                work.mkdir()
                for name in (
                    "DSC08412_Sony_DaLat.ARW",
                    "DSC08412_Sony_DaLat.JPG",
                    "IMG_20261011_HaNoi_MuaThu.jpg",
                    "C0012.MP4",
                    "C0012M01.XML",
                ):
                    shutil.copy2(DEMO_MEDIA_DIR / name, work / name)

                scan = scan_directory(str(work), recursive=False)
                plan = build_suggestion_plan(scan, mode="smart")
                self.assertEqual(plan.applied_rules_count, 1)
                self.assertIn("Chân dung 50mm", [f.name for f in plan.folders])

                # 2. Test Smart Rename (pair-safe) + 2-level RAW/JPG/VIDEO split + Sony XML co-move
                req = OrganizeRequest(
                    scan_id=scan.scan_id,
                    mode="move",
                    suggestion_mode="smart",
                    rename_template="{date}_{location}_{device}_{seq}",
                    split_raw_jpg=True,
                    folders=[OrganizeFolderSpec(id=f.id, name=f.name, file_ids=f.file_ids) for f in plan.folders],
                )
                events = [json.loads(line) for line in organizer.organize_stream(scan, req)]
                done_evt = next(e for e in events if e["type"] == "done")
                ver = done_evt["verification"]
                self.assertTrue(ver["all_passed"])
                self.assertEqual(ver["sidecar_ok"], 1)
                self.assertEqual(ver["pairs_intact"], 1)

                # Check pair shared identical renamed stem inside RAW/ and JPG/ subfolders!
                dalat_dir = work / "2026-08_Chuyến đi Đà Lạt"
                self.assertTrue((dalat_dir / "RAW").is_dir())
                self.assertTrue((dalat_dir / "JPG").is_dir())
                raw_files = list((dalat_dir / "RAW").glob("*.ARW"))
                jpg_files = list((dalat_dir / "JPG").glob("*.JPG"))
                self.assertEqual(len(raw_files), 1)
                self.assertEqual(len(jpg_files), 1)
                self.assertEqual(raw_files[0].stem, jpg_files[0].stem)
                self.assertTrue(raw_files[0].stem.startswith("2026-08-15_DaLat_SonyA7IV_"))

                # 3. Test CSV & HTML journal exports
                entry = HistoryEntry.model_validate(done_evt["history_entry"])
                csv_bytes = reporter.build_csv_report(entry)
                self.assertTrue(csv_bytes.startswith(b"\xef\xbb\xbf"))
                self.assertIn("DSC08412_Sony_DaLat.ARW", csv_bytes.decode("utf-8"))
                html_doc = reporter.build_html_report(entry)
                self.assertIn("Nhật ký phân loại", html_doc)

                # 4. Undo restores original filenames AND deletes empty 2-level RAW/JPG/VIDEO dirs!
                undo_res = organizer.undo_job(done_evt["job_id"])
                self.assertEqual(undo_res["restored_count"], 4)
                self.assertFalse(dalat_dir.exists())
                for name in ("DSC08412_Sony_DaLat.ARW", "DSC08412_Sony_DaLat.JPG", "IMG_20261011_HaNoi_MuaThu.jpg", "C0012.MP4", "C0012M01.XML"):
                    self.assertTrue((work / name).exists(), f"Missing after undo: {name}")

                # 5. Test Backup/Merge skip_existing_in_target
                backup_dst = tmp_path / "backup"
                backup_dst.mkdir()
                (backup_dst / "Chân dung 50mm").mkdir()
                shutil.copy2(work / "IMG_20261011_HaNoi_MuaThu.jpg", backup_dst / "Chân dung 50mm" / "IMG_20261011_HaNoi_MuaThu.jpg")

                scan_b = scan_directory(str(work), recursive=False)
                plan_b = build_suggestion_plan(scan_b, mode="smart")
                req_b = OrganizeRequest(
                    scan_id=scan_b.scan_id,
                    mode="copy",
                    suggestion_mode="smart",
                    skip_existing_in_target=True,
                    target_root=str(backup_dst),
                    folders=[OrganizeFolderSpec(id=f.id, name=f.name, file_ids=f.file_ids) for f in plan_b.folders],
                )
                ev_b = [json.loads(line) for line in organizer.organize_stream(scan_b, req_b)]
                done_b = next(e for e in ev_b if e["type"] == "done")
                self.assertEqual(done_b["skipped_count"], 1)
                self.assertTrue(done_b["verification"]["all_passed"])

                # Cleanup rule toggle/delete
                toggled = rules_store.toggle_rule(r.id)
                self.assertFalse(toggled.enabled)
                self.assertTrue(rules_store.delete_rule(r.id))
            finally:
                organizer.APP_DATA_DIR = orig_org_dir
                organizer.HISTORY_FILE = orig_hist
                rules_store.APP_DATA_DIR = orig_rules_dir
                rules_store.RULES_FILE = orig_rules_file
                cache_db.CACHE_DB_PATH = orig_cache_db

    def test_large_file_parallel_and_sqlite_cache_benchmark(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            orig_cache_db = cache_db.CACHE_DB_PATH
            cache_db.CACHE_DB_PATH = tmp_path / "bench_cache.sqlite"
            try:
                lib = tmp_path / "big_photos"
                lib.mkdir()
                for i in range(8):
                    noise = os.urandom(1200 * 900 * 3)
                    im = Image.frombytes("RGB", (1200, 900), noise).resize((4000, 3000), Image.Resampling.NEAREST)
                    im.save(lib / f"SONY_BIG_{i:02d}.jpg", format="JPEG", quality=92)

                sizes_mb = sum(p.stat().st_size for p in lib.iterdir()) / (1024 * 1024)
                t0 = time.perf_counter()
                cold = scan_directory(str(lib), recursive=False)
                cold_ms = (time.perf_counter() - t0) * 1000
                self.assertEqual(cold.summary.total_files, 8)
                self.assertEqual(cold.summary.cache_hits, 0)

                t1 = time.perf_counter()
                warm = scan_directory(str(lib), recursive=False)
                warm_ms = (time.perf_counter() - t1) * 1000
                self.assertEqual(warm.summary.cache_hits, 8)
                self.assertLess(warm_ms, 300.0)
                print(f"\nBENCHMARK (8 x 4000x3000 JPEGs, {sizes_mb:.1f} MB): cold={cold_ms:.1f}ms -> warm={warm_ms:.1f}ms ({cold_ms / max(0.1, warm_ms):.1f}x faster!)")
            finally:
                cache_db.CACHE_DB_PATH = orig_cache_db

    def test_dup_sensitivity_modes(self) -> None:
        strict_scan = scan_directory(str(DEMO_MEDIA_DIR), recursive=False, dup_sensitivity="strict")
        bal_scan = scan_directory(str(DEMO_MEDIA_DIR), recursive=False, dup_sensitivity="balanced")
        broad_scan = scan_directory(str(DEMO_MEDIA_DIR), recursive=False, dup_sensitivity="broad")
        self.assertEqual(strict_scan.summary.dup_group_count, 1)
        self.assertEqual(strict_scan.summary.dup_exact_count, 1)
        self.assertEqual(bal_scan.summary.dup_group_count, 2)
        self.assertGreaterEqual(broad_scan.summary.dup_group_count, bal_scan.summary.dup_group_count)

    def test_dup_cleaner_quarantine_guardrails_restore_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            orig_dir = dup_cleaner.APP_DATA_DIR
            orig_hist = dup_cleaner.TRASH_HISTORY_FILE
            orig_cache_db = cache_db.CACHE_DB_PATH
            dup_cleaner.APP_DATA_DIR = tmp_path
            dup_cleaner.TRASH_HISTORY_FILE = tmp_path / "trash_history.json"
            cache_db.CACHE_DB_PATH = tmp_path / "cache.sqlite"
            try:
                work = tmp_path / "album"
                work.mkdir()
                for name in (
                    "IMG_20260520_PhuQuoc_BienChieu.jpg",
                    "IMG_20260520_PhuQuoc_BienChieu_Copy.jpg",
                    "IMG_20260815_DaLat_DoiThong.jpeg",
                    "IMG_20260815_DaLat_DoiThong_Burst.jpg",
                ):
                    shutil.copy2(DEMO_MEDIA_DIR / name, work / name)

                scan = scan_directory(str(work), recursive=False, dup_sensitivity="balanced")
                payload = dup_cleaner.build_duplicate_groups_payload(scan)
                self.assertEqual(payload["group_count"], 2)
                self.assertEqual(payload["exact_group_count"], 1)

                # Guardrail 1: cannot delete ALL members of a cluster
                exact_grp = next(g for g in payload["groups"] if g["dup_kind"] == "exact")
                with self.assertRaises(ValueError):
                    dup_cleaner.cleanup_duplicates(scan, [m["id"] for m in exact_grp["members"]], action="quarantine")

                # Guardrail 2: cannot permanently delete without confirm_permanent=True
                extras = [m["id"] for g in payload["groups"] for m in g["members"] if not m["dup_keep_best"]]
                self.assertEqual(len(extras), 2)
                with self.assertRaises(ValueError):
                    dup_cleaner.cleanup_duplicates(scan, extras, action="permanent", confirm_permanent=False)

                # Quarantine extras safely into _Trash_TrungLap/
                q_res = dup_cleaner.cleanup_duplicates(scan, extras, action="quarantine")
                self.assertEqual(q_res["processed_count"], 2)
                self.assertTrue((work / "_Trash_TrungLap").is_dir())
                self.assertEqual(scan.summary.total_files, 2)
                self.assertEqual(q_res["trash_status"]["file_count"], 2)

                # Recursive scan must skip _Trash_TrungLap
                rescan = scan_directory(str(work), recursive=True)
                self.assertEqual(rescan.summary.total_files, 2)

                # Restore back to original locations
                r_res = dup_cleaner.restore_trash_batch(q_res["batch_id"])
                self.assertEqual(r_res["restored_count"], 2)
                self.assertFalse((work / "_Trash_TrungLap").exists())
                self.assertTrue((work / "IMG_20260520_PhuQuoc_BienChieu_Copy.jpg").exists())
                self.assertTrue((work / "IMG_20260815_DaLat_DoiThong_Burst.jpg").exists())

                # Quarantine again and empty trash with confirm_permanent=True
                scan2 = scan_directory(str(work), recursive=False, dup_sensitivity="balanced")
                p2 = dup_cleaner.build_duplicate_groups_payload(scan2)
                ex2 = [m["id"] for g in p2["groups"] for m in g["members"] if not m["dup_keep_best"]]
                dup_cleaner.cleanup_duplicates(scan2, ex2, action="quarantine")
                with self.assertRaises(ValueError):
                    dup_cleaner.empty_trash(str(work), confirm_permanent=False)
                e_res = dup_cleaner.empty_trash(str(work), confirm_permanent=True)
                self.assertEqual(e_res["removed_count"], 2)
                self.assertFalse((work / "_Trash_TrungLap").exists())
            finally:
                dup_cleaner.APP_DATA_DIR = orig_dir
                dup_cleaner.TRASH_HISTORY_FILE = orig_hist
                cache_db.CACHE_DB_PATH = orig_cache_db

    def test_cache_stats_and_lru_prune(self) -> None:
        st = get_cache_stats()
        self.assertGreater(st["thumb_count"], 0)
        self.assertGreater(st["thumb_bytes"], 0)
        self.assertEqual(st["max_bytes"], 400 * 1024 * 1024)
        # Running LRU prune with large max_bytes leaves cache untouched
        res = prune_thumbnail_cache(max_bytes=450 * 1024 * 1024, clear_all=False)
        self.assertEqual(res["removed_thumbs"], 0)

    def test_dedup_7000_images_scale_and_accuracy(self) -> None:
        import hashlib
        from backend.models import MediaItem

        items = []
        for i in range(7000):
            h = hashlib.md5(f"scale_img_{i}".encode()).hexdigest()[:16]
            items.append(
                MediaItem(
                    id=f"s_{i:05d}",
                    filename=f"DSC{i:05d}.JPG",
                    path=f"/fake/lib/DSC{i:05d}.JPG",
                    relative_path=f"DSC{i:05d}.JPG",
                    ext=".jpg",
                    media_type="image",
                    format_label="JPG",
                    size_bytes=4_000_000,
                    width=6000,
                    height=4000,
                    taken_at="2026-08-15T10:00:00",
                    thumbnail_url="",
                    media_url="",
                    dhash=h,
                    sharpness_score=80.0,
                )
            )
        # Plant pair 1: exact dHash distance 0 (index 100 & 5500)
        items[5500].dhash = items[100].dhash
        # Plant pair 2: near-dup dHash distance 2 (index 200 & 6200)
        items[6200].dhash = f"{int(items[200].dhash, 16) ^ 0x3:016x}"
        # Plant pair 3: broad-only dHash distance 5 (index 300 & 6800)
        items[6800].dhash = f"{int(items[300].dhash, 16) ^ 0x1F:016x}"

        t0 = time.perf_counter()
        g_bal = quality_dedup.detect_duplicates_and_bursts(items, sensitivity="balanced")
        bal_ms = (time.perf_counter() - t0) * 1000
        self.assertLess(bal_ms, 2000.0)
        self.assertGreaterEqual(g_bal, 2)
        self.assertIsNotNone(items[100].dup_group_id)
        self.assertEqual(items[100].dup_group_id, items[5500].dup_group_id)
        self.assertIsNotNone(items[200].dup_group_id)
        self.assertEqual(items[200].dup_group_id, items[6200].dup_group_id)

        t1 = time.perf_counter()
        g_broad = quality_dedup.detect_duplicates_and_bursts(items, sensitivity="broad")
        broad_ms = (time.perf_counter() - t1) * 1000
        self.assertLess(broad_ms, 3000.0)
        self.assertGreaterEqual(g_broad, 3)
        self.assertIsNotNone(items[300].dup_group_id)
        self.assertEqual(items[300].dup_group_id, items[6800].dup_group_id)
        print(f"\nBAND_HASH_7000: balanced={bal_ms:.1f}ms ({g_bal} groups) | broad={broad_ms:.1f}ms ({g_broad} groups)")

    def test_verify_records_parallel_30_files(self) -> None:
        from backend.models import MovedFileRecord

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            records = []
            for i in range(30):
                p = tp / f"IMG_{i:03d}.jpg"
                p.write_bytes(b"hello world photo data " + str(i).encode())
                sz, fp = organizer.compute_fast_fingerprint(p)
                records.append(
                    MovedFileRecord(
                        file_id=f"f_{i}",
                        filename=p.name,
                        final_filename=p.name,
                        src=str(p),
                        dst=str(p),
                        folder_name="Album",
                        folder_id="fld_1",
                        size_bytes=sz,
                        fingerprint=fp,
                        verified=True,
                    )
                )
            report = organizer.verify_records("job_par_test", records)
            self.assertTrue(report.all_passed)
            self.assertEqual(report.verified_ok, 30)
            self.assertEqual(report.missing_count, 0)
            self.assertEqual(report.mismatch_count, 0)

    def test_nl_chat_filter_vietnamese_queries(self) -> None:
        from backend.nl_filter import _drop_chip_from_criteria, run_nl_filter

        scan = scan_directory(str(DEMO_MEDIA_DIR), recursive=False, dup_sensitivity="balanced")

        # 1. Exact user example: food in Sài Gòn on 1/1 -> 0 matches + relaxed hint suggesting dropping date (3 items)
        r1 = run_nl_filter(scan, "lọc ảnh đồ ăn được chụp ở sài gòn ngày 1/1")
        self.assertTrue(r1.understood)
        self.assertIn("Đồ ăn & Ẩm thực", r1.criteria.get("categories", []))
        self.assertIn("TP. Hồ Chí Minh", r1.criteria.get("cities", []))
        self.assertEqual(r1.criteria.get("day_month"), "01-01")
        self.assertEqual(r1.matched_count, 0)
        self.assertIsNone(r1.proposed_folder)
        self.assertIn("3 tệp", r1.relaxed_hint)

        # 2. Removing day_month chip via criteria_override -> matches all 3 Sài Gòn food/cafe items
        dm_chip = next(ch for ch in r1.criteria_chips if ch.key == "day_month")
        next_criteria = _drop_chip_from_criteria(r1.criteria, dm_chip)
        r2 = run_nl_filter(scan, r1.query, criteria_override=next_criteria)
        self.assertEqual(r2.matched_count, 3)
        self.assertIsNotNone(r2.proposed_folder)
        self.assertTrue(r2.proposed_folder.is_ai_chat)
        self.assertEqual(r2.proposed_folder.name, "Đồ ăn TP. Hồ Chí Minh")

        # 3. Food in Sài Gòn on 2/11 -> PhoBo only
        r3 = run_nl_filter(scan, "lọc ảnh đồ ăn ở sài gòn ngày 2/11")
        self.assertEqual(r3.matched_count, 1)
        by_id = {it.id: it.filename for it in scan.items}
        self.assertEqual(by_id[r3.file_ids[0]], "IMG_20261102_PhoBo_SaiGon.jpg")
        self.assertEqual(r3.proposed_folder.name, "02-11_Đồ ăn TP. Hồ Chí Minh")

        # 4. Sony photos in Đà Lạt in August -> keeps RAW+JPG pair intact
        r4 = run_nl_filter(scan, "lọc ảnh Sony chụp ở Đà Lạt tháng 8")
        self.assertGreaterEqual(r4.matched_count, 2)
        matched_names_4 = {by_id[fid] for fid in r4.file_ids}
        self.assertIn("DSC08412_Sony_DaLat.ARW", matched_names_4)
        self.assertIn("DSC08412_Sony_DaLat.JPG", matched_names_4)

        # 5. Video in Phú Quốc with custom folder name
        r5 = run_nl_filter(scan, "lọc video Phú Quốc vào thư mục Clip Biển PQ")
        self.assertEqual(r5.matched_count, 1)
        self.assertEqual(by_id[r5.file_ids[0]], "MOV_20260521_HoangHonPhuQuoc.mov")
        self.assertEqual(r5.proposed_folder.name, "Clip Biển PQ")

        # 6. Blurry and duplicate photos
        r6 = run_nl_filter(scan, "lọc ảnh bị mờ và ảnh trùng")
        self.assertGreaterEqual(r6.matched_count, 2)
        self.assertTrue(r6.criteria.get("dup_only"))
        self.assertIn("blurry", r6.criteria.get("quality_flags", []))

    def test_vision_cache_sqlite_and_dhash_reuse(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "vision_test.sqlite"
            cache_db.put_vision_batch(
                [
                    {
                        "cache_key": "k_001",
                        "dhash": "abcd1234abcd1234",
                        "model": "gemini-3.5-flash-lite",
                        "category": "Đồ ăn & Ẩm thực",
                        "confidence": 0.94,
                        "caption_vi": "Ly cà phê sữa đá đặt trên bàn gỗ cạnh cửa sổ",
                        "tags_vi": ["cà phê", "bàn gỗ", "đồ uống"],
                        "ocr_text": "HIGHLANDS",
                    }
                ],
                db_path=db_path,
            )
            self.assertEqual(cache_db.count_vision_rows(db_path=db_path), 1)
            by_key, by_dhash = cache_db.get_vision_batch(["k_001"], ["abcd1234abcd1234"], db_path=db_path)
            self.assertIn("k_001", by_key)
            self.assertIn("abcd1234abcd1234", by_dhash)
            self.assertEqual(by_key["k_001"]["category"], "Đồ ăn & Ẩm thực")
            self.assertIn("cà phê", by_dhash["abcd1234abcd1234"]["tags_vi"])
            self.assertEqual(by_key["k_001"]["ocr_text"], "HIGHLANDS")
            removed = cache_db.clear_vision_cache(db_path=db_path)
            self.assertEqual(removed, 1)
            self.assertEqual(cache_db.count_vision_rows(db_path=db_path), 0)

    def test_vision_config_masking_and_clear(self) -> None:
        from backend import vision_ai

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            orig_dir = vision_ai.APP_DATA_DIR
            orig_file = vision_ai.VISION_CONFIG_FILE
            orig_v_key = os.environ.pop("GEMINI_VISION_KEY", None)
            orig_g_key = os.environ.pop("GEMINI_API_KEY", None)
            orig_gg_key = os.environ.pop("GOOGLE_API_KEY", None)
            vision_ai.APP_DATA_DIR = tp
            vision_ai.VISION_CONFIG_FILE = tp / "vision_config.json"
            try:
                st0 = vision_ai.get_vision_status()
                self.assertFalse(st0["configured"])
                self.assertEqual(st0["key_masked"], "")
                self.assertTrue(st0["sdk_installed"])

                fake_key = "AIzaTestFakeKeySecret1234567890"
                st1 = vision_ai.save_vision_config(
                    api_key=fake_key,
                    model="gemini-helium",
                    max_candidates=160,
                )
                self.assertTrue(st1["configured"])
                self.assertEqual(st1["model"], "gemini-helium")
                self.assertEqual(st1["max_candidates"], 160)
                self.assertEqual(st1["key_source"], "config")
                self.assertEqual(st1["key_masked"], "AIza••••7890")
                self.assertNotIn(fake_key, json.dumps(st1))

                # Invalid model rejected
                with self.assertRaises(ValueError):
                    vision_ai.save_vision_config(model="gemini-2.5-flash")

                st2 = vision_ai.save_vision_config(clear_key=True)
                self.assertFalse(st2["configured"])
                self.assertFalse(st2["has_key"])
                self.assertEqual(st2["key_masked"], "")
            finally:
                vision_ai.APP_DATA_DIR = orig_dir
                vision_ai.VISION_CONFIG_FILE = orig_file
                if orig_v_key is not None:
                    os.environ["GEMINI_VISION_KEY"] = orig_v_key
                if orig_g_key is not None:
                    os.environ["GEMINI_API_KEY"] = orig_g_key
                if orig_gg_key is not None:
                    os.environ["GOOGLE_API_KEY"] = orig_gg_key

    def test_vision_layer2_batch_index_and_blind_filename_chat(self) -> None:
        from types import SimpleNamespace
        from backend import vision_ai

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            orig_cache_db = cache_db.CACHE_DB_PATH
            orig_dir = vision_ai.APP_DATA_DIR
            orig_file = vision_ai.VISION_CONFIG_FILE
            cache_db.CACHE_DB_PATH = tp / "cache.sqlite"
            vision_ai.APP_DATA_DIR = tp
            vision_ai.VISION_CONFIG_FILE = tp / "vision_config.json"
            try:
                album = tp / "blind_album"
                album.mkdir()
                # Blind filenames with zero semantic clues!
                shutil.copy2(DEMO_MEDIA_DIR / "IMG_20261103_CaPheSuaDa.webp", album / "DSC09999.webp")
                shutil.copy2(DEMO_MEDIA_DIR / "IMG_20260520_PhuQuoc_BienChieu.jpg", album / "DSC09998.jpg")
                # Paired Sony RAW+JPG to verify 1 thumbnail sent per pair
                shutil.copy2(DEMO_MEDIA_DIR / "DSC08412_Sony_DaLat.ARW", album / "DSC08412.ARW")
                shutil.copy2(DEMO_MEDIA_DIR / "DSC08412_Sony_DaLat.JPG", album / "DSC08412.JPG")

                scan = scan_directory(str(album), recursive=False)
                self.assertEqual(scan.summary.total_files, 4)
                self.assertEqual(scan.summary.paired_group_count, 1)

                by_name = {it.filename: it for it in scan.items}
                coffee_id = by_name["DSC09999.webp"].id
                beach_id = by_name["DSC09998.jpg"].id
                raw_pair_jpg_id = by_name["DSC08412.JPG"].id
                raw_pair_arw_id = by_name["DSC08412.ARW"].id

                calls: list[dict] = []

                class _FakeInteractions:
                    def create(self, **kwargs):
                        calls.append(kwargs)
                        # Verify Interactions API contract
                        self.assert_req(kwargs)
                        schema_props = kwargs["response_format"]["schema"]["properties"]
                        if "suggested_folder_name" in schema_props:
                            out = {
                                "suggested_folder_name": "Cà phê bàn gỗ",
                                "items": [
                                    {
                                        "id": coffee_id,
                                        "matches_query": True,
                                        "match_score": 0.96,
                                        "match_reason_vi": "Thấy rõ ly cà phê đặt trên mặt bàn gỗ",
                                        "category": "Đồ ăn & Ẩm thực",
                                        "confidence": 0.95,
                                        "caption_vi": "Ly cà phê sữa đá trên bàn gỗ",
                                        "tags_vi": ["cà phê", "bàn gỗ"],
                                        "ocr_text": "",
                                    },
                                    {
                                        "id": beach_id,
                                        "matches_query": False,
                                        "match_score": 0.05,
                                        "match_reason_vi": "Ảnh hoàng hôn trên biển",
                                        "category": "Phong cảnh & Du lịch",
                                        "confidence": 0.92,
                                        "caption_vi": "Biển chiều hoàng hôn",
                                        "tags_vi": ["biển", "hoàng hôn"],
                                        "ocr_text": "",
                                    },
                                    {
                                        "id": raw_pair_jpg_id,
                                        "matches_query": False,
                                        "match_score": 0.1,
                                        "match_reason_vi": "Phong cảnh đồi thông",
                                        "category": "Phong cảnh & Du lịch",
                                        "confidence": 0.94,
                                        "caption_vi": "Đồi thông xanh ở cao nguyên",
                                        "tags_vi": ["đồi thông", "phong cảnh"],
                                        "ocr_text": "",
                                    },
                                ],
                            }
                        else:
                            out = {
                                "items": [
                                    {
                                        "id": coffee_id,
                                        "category": "Đồ ăn & Ẩm thực",
                                        "confidence": 0.95,
                                        "caption_vi": "Ly cà phê sữa đá trên bàn gỗ",
                                        "tags_vi": ["cà phê", "bàn gỗ"],
                                        "ocr_text": "",
                                    },
                                    {
                                        "id": beach_id,
                                        "category": "Phong cảnh & Du lịch",
                                        "confidence": 0.92,
                                        "caption_vi": "Biển chiều hoàng hôn",
                                        "tags_vi": ["biển", "hoàng hôn"],
                                        "ocr_text": "",
                                    },
                                    {
                                        "id": raw_pair_jpg_id,
                                        "category": "Phong cảnh & Du lịch",
                                        "confidence": 0.94,
                                        "caption_vi": "Đồi thông xanh ở cao nguyên",
                                        "tags_vi": ["đồi thông", "phong cảnh"],
                                        "ocr_text": "",
                                    },
                                ]
                            }
                        return SimpleNamespace(output_text=json.dumps(out, ensure_ascii=False))

                    def assert_req(self_inner, kw):
                        self.assertFalse(kw["store"])
                        self.assertEqual(kw["response_format"]["type"], "text")
                        self.assertEqual(kw["response_format"]["mime_type"], "application/json")
                        img_blocks = [b for b in kw["input"] if b.get("type") == "image"]
                        # Only 3 images sent for 4 files (RAW+JPG pair deduplicated!)
                        self.assertEqual(len(img_blocks), 3)
                        for b in img_blocks:
                            self.assertEqual(b["resolution"], "low")
                            self.assertEqual(b["mime_type"], "image/jpeg")
                            self.assertTrue(len(b["data"]) > 100)

                fake_client = SimpleNamespace(interactions=_FakeInteractions())

                # 1. Batch index stream hydrates both pair members while sending only 3 images
                idx_evts = [
                    json.loads(line)
                    for line in vision_ai.index_scan_vision_stream(
                        scan, force=True, client_factory=lambda _k: fake_client
                    )
                ]
                done_evt = next(e for e in idx_evts if e["type"] == "done")
                self.assertEqual(done_evt["total_reps"], 3)
                self.assertEqual(done_evt["analyzed_count"], 4)
                self.assertEqual(scan.summary.vision_analyzed_count, 4)
                self.assertTrue(by_name["DSC08412.ARW"].vision_analyzed)
                self.assertEqual(by_name["DSC08412.ARW"].vision_caption, "Đồi thông xanh ở cao nguyên")

                # 2. Rescan auto-hydrates from SQLite vision_cache with zero API calls
                scan_reload = scan_directory(str(album), recursive=False)
                self.assertEqual(scan_reload.summary.vision_analyzed_count, 4)
                re_coffee = next(it for it in scan_reload.items if it.filename == "DSC09999.webp")
                self.assertEqual(re_coffee.vision_caption, "Ly cà phê sữa đá trên bàn gỗ")

                # 3. Blind-filename chat query matches DSC09999.webp via Layer 2 Vision
                chat_evts = [
                    json.loads(line)
                    for line in vision_ai.run_vision_chat_filter_stream(
                        scan,
                        query="lọc ảnh có ly cà phê đặt trên bàn gỗ",
                        use_vision=True,
                        client_factory=lambda _k: fake_client,
                    )
                ]
                res_evt = next(e for e in chat_evts if e["type"] == "result")
                resp = res_evt["response"]
                self.assertTrue(resp["vision_used"])
                self.assertEqual(resp["matched_count"], 1)
                self.assertEqual(resp["file_ids"], [coffee_id])
                self.assertEqual(resp["proposed_folder"]["name"], "Cà phê bàn gỗ")
                self.assertIn(coffee_id, resp["match_reasons"])

                # 4. Short-circuit: 0 metadata candidates -> 0 API calls!
                prev_calls = len(calls)
                sc_evts = [
                    json.loads(line)
                    for line in vision_ai.run_vision_chat_filter_stream(
                        scan,
                        query="lọc ảnh có ly cà phê ở Hà Nội năm 1999",
                        use_vision=True,
                        client_factory=lambda _k: fake_client,
                    )
                ]
                sc_res = next(e for e in sc_evts if e["type"] == "result")["response"]
                self.assertFalse(sc_res["vision_used"])
                self.assertEqual(sc_res["matched_count"], 0)
                self.assertEqual(len(calls), prev_calls)
            finally:
                cache_db.CACHE_DB_PATH = orig_cache_db
                vision_ai.APP_DATA_DIR = orig_dir
                vision_ai.VISION_CONFIG_FILE = orig_file

    def test_payslip_and_gps_landscape_anti_mistake(self) -> None:
        from PIL import ImageDraw
        from backend.ai_classifier import classify_media_item, evaluate_review_flag, extract_visual_features
        from backend.nl_filter import parse_vietnamese_query

        # 1. Filename keyword cues for payslips, salary slips, bank statements
        for fname in (
            "IMG_202612_PhieuLuong.jpg",
            "bang_luong_T12.jpg",
            "payslip_december.jpg",
            "salary_2026.png",
            "sao_ke_nganhang.jpg",
        ):
            cat, conf, _tags, _reason = classify_media_item(
                fname, Path(fname).suffix, "image", 1600, 1200, True, "TP. Hồ Chí Minh", "TP. Hồ Chí Minh", {}
            )
            self.assertEqual(cat, "Tài liệu & Hóa đơn", fname)
            self.assertGreaterEqual(conf, 0.90, fname)

        # Layer 1 NL query recognizes "phiếu lương"
        parsed = parse_vietnamese_query("lọc ảnh phiếu lương tháng 12")
        self.assertIn("Tài liệu & Hóa đơn", parsed["categories"])
        self.assertEqual(parsed["month"], 12)

        # 2. Blind-filename digital payslip with BLUE HEADER BANNER at top (previously mistaken for sky!)
        img_blue_hdr = Image.new("RGB", (800, 600), (245, 246, 248))
        draw = ImageDraw.Draw(img_blue_hdr)
        draw.rectangle((0, 0, 800, 185), fill=(36, 110, 198))  # big blue banner in upper 42/96
        for row_y in range(215, 560, 26):
            draw.line((40, row_y, 760, row_y), fill=(175, 182, 192), width=2)
            for col_x in (60, 210, 410, 560, 680):
                draw.rectangle((col_x, row_y + 6, col_x + 70, row_y + 15), fill=(35, 38, 44))
        feats_blue = extract_visual_features(img_blue_hdr)
        cat_b, conf_b, _tb, _rb = classify_media_item(
            "IMG_9901.JPG", ".jpg", "image", 800, 600, True, "TP. Hồ Chí Minh", "TP. Hồ Chí Minh", feats_blue
        )
        self.assertEqual(cat_b, "Tài liệu & Hóa đơn", f"Blue-header payslip misclassified! feats={feats_blue}")

        # 3. Blind-filename warm-lit indoor phone photo of paper payslip on desk (landscape + GPS)
        img_warm_doc = Image.new("RGB", (800, 600), (120, 88, 60))  # warm wood desk border
        dw = ImageDraw.Draw(img_warm_doc)
        dw.rectangle((110, 55, 690, 555), fill=(224, 217, 198))  # slightly warm off-white paper
        for row_y in range(95, 520, 24):
            for col_x in (145, 275, 420, 560):
                dw.rectangle((col_x, row_y, col_x + 68, row_y + 8), fill=(52, 48, 44))
        feats_warm = extract_visual_features(img_warm_doc)
        cat_w, _cw, _tw, _rw = classify_media_item(
            "IMG_9902.JPG", ".jpg", "image", 800, 600, True, "Hà Nội", "Hà Nội", feats_warm
        )
        self.assertNotEqual(cat_w, "Phong cảnh & Du lịch", f"Warm indoor payslip became Travel! feats={feats_warm}")
        self.assertEqual(cat_w, "Tài liệu & Hóa đơn", f"Warm indoor payslip feats={feats_warm}")

        # 4. Ambiguous landscape photo with GPS must NOT be forced into Travel; must flag review!
        amb_feats = {
            "white_ratio": 0.1,
            "low_sat_ratio": 0.25,
            "paper_like_ratio": 0.15,
            "center_paper_ratio": 0.15,
            "lower_paper_ratio": 0.15,
            "text_row_ratio": 0.05,
            "warm_food_ratio": 0.08,
            "upper_sky_ratio": 0.05,
            "green_ratio": 0.05,
            "sunset_ratio": 0.05,
            "mean_sat": 45.0,
            "edge_mean": 8.0,
        }
        cat_a, conf_a, _ta, reason_a = classify_media_item(
            "IMG_9903.JPG", ".jpg", "image", 4000, 3000, True, "TP. Hồ Chí Minh", "TP. Hồ Chí Minh", amb_feats
        )
        rev_a, _ = evaluate_review_flag(cat_a, conf_a, "exif", "image", "TP. Hồ Chí Minh")
        self.assertNotEqual(cat_a, "Phong cảnh & Du lịch")
        self.assertLess(conf_a, 0.80)
        self.assertTrue(rev_a)
        self.assertIn("TP. Hồ Chí Minh", reason_a)

        # 5. Pure color-only sky guess must have confidence < 0.80 so it triggers Cần duyệt
        sky_feats = dict(amb_feats, upper_sky_ratio=0.40)
        cat_s, conf_s, _ts, _rs = classify_media_item(
            "IMG_9904.JPG", ".jpg", "image", 4000, 3000, True, "", "", sky_feats
        )
        rev_s, _ = evaluate_review_flag(cat_s, conf_s, "exif", "image", "")
        self.assertEqual(cat_s, "Phong cảnh & Du lịch")
        self.assertLess(conf_s, 0.80)
        self.assertTrue(rev_s)

        # 6. Real photorealistic landscape assets must NOT be misclassified as documents
        assets_dir = PROJECT_ROOT / "backend" / "assets"
        for asset_name in ("sample_phuquoc_beach.jpg", "sample_dalat_landscape.jpg"):
            with Image.open(assets_dir / asset_name) as im:
                f_real = extract_visual_features(im)
            cat_r, _cr, _tr, _rr = classify_media_item(
                "IMG_BLIND.JPG", ".jpg", "image", 1600, 1066, True, "", "", f_real
            )
            self.assertNotEqual(cat_r, "Tài liệu & Hóa đơn", asset_name)

    def test_v40_learning_memory_dhash_tags_fewshot_and_video_storyboard(self) -> None:
        from types import SimpleNamespace
        from backend import cache_db, learning_memory, vision_ai
        from backend.ai_classifier import build_suggestion_plan
        from backend.models import MediaItem, ScanResult, ScanSummary

        # 1. Default auto_vision_on_scan is True with limit 40
        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            orig_cache_db = cache_db.CACHE_DB_PATH
            orig_dir = vision_ai.APP_DATA_DIR
            orig_file = vision_ai.VISION_CONFIG_FILE
            cache_db.CACHE_DB_PATH = tp / "v4_cache.sqlite"
            vision_ai.APP_DATA_DIR = tp
            vision_ai.VISION_CONFIG_FILE = tp / "vision_config.json"
            try:
                cfg = vision_ai.load_vision_config()
                self.assertTrue(cfg["auto_vision_on_scan"])
                self.assertEqual(cfg["auto_vision_limit"], 96)

                # 2. Record a user correction on a payslip item
                src_item = MediaItem(
                    id="f_pay_1",
                    filename="IMG_1001.JPG",
                    path=str(tp / "IMG_1001.JPG"),
                    relative_path="IMG_1001.JPG",
                    media_type="image",
                    ext=".jpg",
                    format_label="JPG",
                    size_bytes=500000,
                    taken_at="2026-12-01T10:00:00+00:00",
                    width=1600,
                    height=1200,
                    content_category="Phong cảnh & Du lịch",
                    content_confidence=0.65,
                    dhash="aabbccddeeff0011",
                    vision_analyzed=True,
                    vision_caption="Phiếu lương tháng 11 công ty ABC",
                    vision_tags=["phiếu lương", "chứng từ"],
                    vision_ocr="PHIEU LUONG THANG 11",
                    thumbnail_url="/api/thumbnail/f_pay_1",
                    media_url="/api/media/f_pay_1",
                )
                saved = learning_memory.record_correction(src_item, "Giấy tờ lương")
                self.assertEqual(saved["target_folder"], "Giấy tờ lương")
                self.assertEqual(saved["target_category"], "Tài liệu & Hóa đơn")
                self.assertEqual(learning_memory.count_learning_entries(), 1)

                # 3. Match future items by (a) dHash Hamming <= 8 and (b) Vietnamese OCR/tag bigram overlap
                twin_dhash = MediaItem(
                    id="f_pay_2",
                    filename="DSC09999.JPG",
                    path=str(tp / "DSC09999.JPG"),
                    relative_path="DSC09999.JPG",
                    media_type="image",
                    ext=".jpg",
                    format_label="JPG",
                    size_bytes=500000,
                    taken_at="2026-12-02T10:00:00+00:00",
                    width=1600,
                    height=1200,
                    content_category="Đồ họa & Khác",
                    content_confidence=0.55,
                    dhash="aabbccddeeff0013",  # Hamming distance = 1
                    review_needed=True,
                    review_reason="Độ tin cậy thấp",
                    thumbnail_url="/api/thumbnail/f_pay_2",
                    media_url="/api/media/f_pay_2",
                )
                bigram_item = MediaItem(
                    id="f_pay_3",
                    filename="IMG_2026_12_new.JPG",
                    path=str(tp / "IMG_2026_12_new.JPG"),
                    relative_path="IMG_2026_12_new.JPG",
                    media_type="image",
                    ext=".jpg",
                    format_label="JPG",
                    size_bytes=500000,
                    taken_at="2026-12-03T10:00:00+00:00",
                    width=1600,
                    height=1200,
                    content_category="Đồ họa & Khác",
                    content_confidence=0.55,
                    dhash="0011223344556677",
                    vision_caption="Ảnh chụp bảng số liệu phiếu lương",
                    vision_ocr="Tong thu nhap",
                    thumbnail_url="/api/thumbnail/f_pay_3",
                    media_url="/api/media/f_pay_3",
                )
                matched = learning_memory.apply_learned_memory_to_items([twin_dhash, bigram_item])
                self.assertEqual(matched, 2)
                self.assertEqual(twin_dhash.learned_target_folder, "Giấy tờ lương")
                self.assertEqual(twin_dhash.content_category, "Tài liệu & Hóa đơn")
                self.assertFalse(twin_dhash.review_needed)
                self.assertEqual(bigram_item.learned_target_folder, "Giấy tờ lương")

                # 4. Planner routes learned items into dedicated 'learned' bucket
                scan_fake = ScanResult(
                    scan_id="scan_v4_test",
                    root_path=str(tp),
                    recursive=False,
                    scanned_at="2026-12-03T10:00:00+00:00",
                    items=[twin_dhash, bigram_item],
                    summary=ScanSummary(total_files=2, image_count=2, learned_matched_count=2),
                )
                plan = build_suggestion_plan(scan_fake, mode="smart")
                learned_folder = next((f for f in plan.folders if f.name == "Giấy tờ lương"), None)
                self.assertIsNotNone(learned_folder)
                self.assertEqual(learned_folder.category_type, "learned")
                self.assertEqual(set(learned_folder.file_ids), {"f_pay_2", "f_pay_3"})

                # 5. Few-shot prompt contains learned preference and is injected into Gemini Vision prompt
                fewshot = learning_memory.build_few_shot_memory_prompt()
                self.assertIn("Giấy tờ lương", fewshot)
                blocks = vision_ai._build_index_input([(twin_dhash, "ZmFrZQ==")])
                self.assertIn("Gu đã học", blocks[0]["text"])
                self.assertIn("Giấy tờ lương", blocks[0]["text"])

                # 6. 3-frame video storyboard generation on real demo MP4
                demo_scan = scan_directory(str(DEMO_MEDIA_DIR), recursive=False)
                vid_item = next(
                    (it for it in demo_scan.items if it.filename == "VID_20260815_DaLat_DoiThong.mp4"),
                    None,
                )
                self.assertIsNotNone(vid_item)
                sb_b64 = vision_ai._load_video_storyboard_b64(vid_item)
                if sb_b64 is not None:
                    self.assertTrue(len(sb_b64) > 200)
                payload_b64, _is_sb = vision_ai._load_visual_payload_b64(vid_item)
                self.assertTrue(payload_b64 and len(payload_b64) > 200)

                # 7. index_scan_vision_stream respects limit and emits remaining_unanalyzed
                def _fake_factory(_k):
                    def _create(**kwargs):
                        return SimpleNamespace(output_text=json.dumps({"items": []}))
                    return SimpleNamespace(interactions=SimpleNamespace(create=_create))

                evts = [
                    json.loads(line)
                    for line in vision_ai.index_scan_vision_stream(
                        demo_scan, force=True, limit=2, client_factory=_fake_factory
                    )
                ]
                done_evt = next(e for e in evts if e["type"] == "done")
                self.assertLessEqual(done_evt["total_reps"], 2)
                self.assertGreater(done_evt["remaining_unanalyzed"], 0)
            finally:
                cache_db.CACHE_DB_PATH = orig_cache_db
                vision_ai.APP_DATA_DIR = orig_dir
                vision_ai.VISION_CONFIG_FILE = orig_file

    def test_v401_persistent_config_migration_precedence_and_validation(self) -> None:
        from types import SimpleNamespace
        from backend import app_paths, cache_db, learning_memory, vision_ai

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            orig_dir = vision_ai.APP_DATA_DIR
            orig_file = vision_ai.VISION_CONFIG_FILE
            orig_v = os.environ.pop("GEMINI_VISION_KEY", None)
            orig_g = os.environ.pop("GEMINI_API_KEY", None)
            orig_gg = os.environ.pop("GOOGLE_API_KEY", None)
            vision_ai.APP_DATA_DIR = tp / "persist"
            vision_ai.VISION_CONFIG_FILE = vision_ai.APP_DATA_DIR / "vision_config.json"
            try:
                # 1. Short / whitespace key rejected
                with self.assertRaises(ValueError):
                    vision_ai.save_vision_config(api_key="1234567890")
                with self.assertRaises(ValueError):
                    vision_ai.save_vision_config(api_key="AIzaHasSpace InKey1234567890")

                # 2. UI-saved config key overrides stale env var; clearing falls back to env
                os.environ["GEMINI_API_KEY"] = "AIzaStaleEnvPlaceholderKey999999"
                saved_key = "AIzaValidSavedConfigKey1234567890"
                st_saved = vision_ai.save_vision_config(api_key=f'  "{saved_key}"  ')
                self.assertTrue(st_saved["configured"])
                self.assertTrue(st_saved["has_saved_config_key"])
                self.assertEqual(st_saved["key_source"], "config")
                self.assertEqual(st_saved["key_masked"], "AIza••••7890")
                self.assertEqual(st_saved["config_path"], str(vision_ai.VISION_CONFIG_FILE))
                resolved_k, resolved_src = vision_ai.resolve_api_key()
                self.assertEqual(resolved_k, saved_key)
                self.assertEqual(resolved_src, "config")

                st_cleared = vision_ai.save_vision_config(clear_key=True)
                self.assertFalse(st_cleared["has_saved_config_key"])
                self.assertEqual(st_cleared["key_source"], "env")

                # 3. migrate_json_if_needed migrates missing key even when target JSON exists with empty api_key
                leg_json = tp / "legacy_vision_config.json"
                tgt_json = tp / "target_vision_config.json"
                leg_json.write_text(json.dumps({"api_key": saved_key, "model": "gemini-helium"}), encoding="utf-8")
                tgt_json.write_text(json.dumps({"api_key": "", "model": "gemini-3.5-flash-lite"}), encoding="utf-8")
                migrated = app_paths.migrate_json_if_needed(leg_json, tgt_json, prefer_non_empty_key="api_key", chmod_secret=True)
                self.assertTrue(migrated)
                tgt_data = json.loads(tgt_json.read_text(encoding="utf-8"))
                self.assertEqual(tgt_data["api_key"], saved_key)
                self.assertEqual(tgt_data["model"], "gemini-3.5-flash-lite")

                # 4. migrate_sqlite_if_needed backs up WAL SQLite DB with vision_cache & learning_memory intact
                leg_db = tp / "legacy_media.sqlite"
                tgt_db = tp / "persistent_media.sqlite"
                cache_db.put_vision_batch(
                    [{"cache_key": "k_mig", "dhash": "1111222233334444", "model": "gemini-3.5-flash-lite", "category": "Tài liệu & Hóa đơn", "confidence": 0.96, "caption_vi": "Phiếu lương mẫu", "tags_vi": ["phiếu lương"], "ocr_text": "LUONG"}],
                    db_path=leg_db,
                )
                cache_db.upsert_learning_entry(
                    {"dhash": "1111222233334444", "target_folder": "Giấy tờ lương", "target_category": "Tài liệu & Hóa đơn", "caption_vi": "Phiếu lương mẫu", "tags_vi": ["phiếu lương"]},
                    db_path=leg_db,
                )
                self.assertTrue(app_paths.migrate_sqlite_if_needed(leg_db, tgt_db))
                self.assertEqual(cache_db.count_vision_rows(db_path=tgt_db), 1)
                self.assertEqual(learning_memory.count_learning_entries(db_path=tgt_db), 1)

                # 5. test_vision_connection works cleanly with fake client
                vision_ai.save_vision_config(api_key=saved_key)
                ping = vision_ai.test_vision_connection(
                    client_factory=lambda _k: SimpleNamespace(
                        interactions=SimpleNamespace(create=lambda **kw: SimpleNamespace(output_text="OK"))
                    )
                )
                self.assertTrue(ping["ok"])
                self.assertEqual(ping["key_source"], "config")
                self.assertEqual(ping["key_masked"], "AIza••••7890")
            finally:
                vision_ai.APP_DATA_DIR = orig_dir
                vision_ai.VISION_CONFIG_FILE = orig_file
                if orig_v is not None:
                    os.environ["GEMINI_VISION_KEY"] = orig_v
                if orig_g is not None:
                    os.environ["GEMINI_API_KEY"] = orig_g
                if orig_gg is not None:
                    os.environ["GOOGLE_API_KEY"] = orig_gg

    def test_v41_strict_layer2_vision_gate_blocks_organize_and_chat(self) -> None:
        from fastapi import HTTPException
        from fastapi.responses import StreamingResponse
        import app as main_app
        from backend import vision_ai
        from backend.models import MediaItem, NLFilterRequest, OrganizeFolderSpec, OrganizeRequest, ScanResult, ScanSummary
        from backend.scanner import SCANS

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            orig_dir = vision_ai.APP_DATA_DIR
            orig_file = vision_ai.VISION_CONFIG_FILE
            orig_v = os.environ.pop("GEMINI_VISION_KEY", None)
            orig_g = os.environ.pop("GEMINI_API_KEY", None)
            orig_gg = os.environ.pop("GOOGLE_API_KEY", None)
            vision_ai.APP_DATA_DIR = tp
            vision_ai.VISION_CONFIG_FILE = tp / "vision_config.json"
            scan_id = "scan_v41_gate_test"
            try:
                it_unseen = MediaItem(
                    id="g1",
                    filename="DSC00001.JPG",
                    path=str(tp / "DSC00001.JPG"),
                    relative_path="DSC00001.JPG",
                    media_type="image",
                    ext=".jpg",
                    format_label="JPG",
                    size_bytes=1234,
                    taken_at="2026-12-01T10:00:00+00:00",
                    thumbnail_url="/api/thumbnail/g1",
                    media_url="/api/media/g1",
                    vision_analyzed=False,
                )
                SCANS[scan_id] = ScanResult(
                    scan_id=scan_id,
                    root_path=str(tp),
                    recursive=False,
                    scanned_at="2026-12-01T10:00:00+00:00",
                    items=[it_unseen],
                    summary=ScanSummary(total_files=1, image_count=1, vision_analyzed_count=0),
                )
                org_req = OrganizeRequest(
                    scan_id=scan_id,
                    mode="copy",
                    folders=[OrganizeFolderSpec(id="f1", name="Test", file_ids=["g1"])],
                )
                # 1. No key -> organize & chat-filter MUST fail with HTTP 400
                with self.assertRaises(HTTPException) as ctx_org:
                    main_app.api_organize_stream(org_req)
                self.assertEqual(ctx_org.exception.status_code, 400)

                with self.assertRaises(HTTPException) as ctx_chat:
                    main_app.api_chat_filter(NLFilterRequest(scan_id=scan_id, query="lọc ảnh đồ ăn"))
                self.assertEqual(ctx_chat.exception.status_code, 400)

                # 2. Key configured, item NOT analyzed yet -> organize MUST still fail with HTTP 400
                vision_ai.save_vision_config(api_key="AIzaValidGateTestKey1234567890")
                with self.assertRaises(HTTPException) as ctx_unseen:
                    main_app.api_organize_stream(org_req)
                self.assertEqual(ctx_unseen.exception.status_code, 400)
                self.assertIn("1/1", str(ctx_unseen.exception.detail))

                # 3. Item analyzed by Layer 2 -> gate passes & organize returns StreamingResponse
                it_unseen.vision_analyzed = True
                ok, reason, an, mn = vision_ai.check_vision_organize_gate(SCANS[scan_id], org_req.folders)
                self.assertTrue(ok)
                self.assertEqual(reason, "")
                self.assertEqual((an, mn), (1, 0))
                resp = main_app.api_organize_stream(org_req)
                self.assertIsInstance(resp, StreamingResponse)
            finally:
                SCANS.pop(scan_id, None)
                vision_ai.APP_DATA_DIR = orig_dir
                vision_ai.VISION_CONFIG_FILE = orig_file
                if orig_v is not None:
                    os.environ["GEMINI_VISION_KEY"] = orig_v
                if orig_g is not None:
                    os.environ["GEMINI_API_KEY"] = orig_g
                if orig_gg is not None:
                    os.environ["GOOGLE_API_KEY"] = orig_gg

    def test_v42_app_paths_frozen_and_windows_reserved_names(self) -> None:
        from backend import app_paths

        with tempfile.TemporaryDirectory() as tmp:
            fake_meipass = Path(tmp) / "bundle"
            fake_data = Path(tmp) / "appdata"
            orig_frozen = getattr(sys, "frozen", None)
            orig_meipass = getattr(sys, "_MEIPASS", None)
            orig_data_env = os.environ.get("LOC_HINH_ANH_DATA_DIR")
            orig_demo_env = os.environ.get("LOC_HINH_ANH_DEMO_DIR")
            try:
                os.environ["LOC_HINH_ANH_DATA_DIR"] = str(fake_data)
                os.environ.pop("LOC_HINH_ANH_DEMO_DIR", None)
                sys.frozen = True  # type: ignore[attr-defined]
                sys._MEIPASS = str(fake_meipass)  # type: ignore[attr-defined]

                self.assertTrue(app_paths.is_frozen())
                self.assertEqual(app_paths.get_bundle_root(), fake_meipass.resolve())
                self.assertEqual(app_paths.get_frontend_dir(), fake_meipass.resolve() / "frontend")
                self.assertEqual(app_paths.get_assets_dir(), fake_meipass.resolve() / "backend" / "assets")
                self.assertEqual(app_paths.get_demo_media_dir(), fake_data.resolve() / "demo_media")
            finally:
                if orig_frozen is None:
                    if hasattr(sys, "frozen"):
                        delattr(sys, "frozen")
                else:
                    sys.frozen = orig_frozen  # type: ignore[attr-defined]
                if orig_meipass is None:
                    if hasattr(sys, "_MEIPASS"):
                        delattr(sys, "_MEIPASS")
                else:
                    sys._MEIPASS = orig_meipass  # type: ignore[attr-defined]
                if orig_data_env is None:
                    os.environ.pop("LOC_HINH_ANH_DATA_DIR", None)
                else:
                    os.environ["LOC_HINH_ANH_DATA_DIR"] = orig_data_env
                if orig_demo_env is None:
                    os.environ.pop("LOC_HINH_ANH_DEMO_DIR", None)
                else:
                    os.environ["LOC_HINH_ANH_DEMO_DIR"] = orig_demo_env

        icon_path = app_paths.get_app_icon_path()
        self.assertTrue(icon_path.is_file(), f"Missing generated icon at {icon_path}")

        self.assertEqual(organizer.sanitize_folder_name("CON"), "CON_folder")
        self.assertEqual(organizer.sanitize_folder_name("NUL"), "NUL_folder")
        self.assertEqual(organizer.sanitize_folder_name("aux"), "aux_folder")
        self.assertEqual(organizer.sanitize_folder_name("COM1"), "COM1_folder")

    def test_v42_health_desktop_metadata_and_reveal_safety(self) -> None:
        from starlette.requests import Request
        from fastapi import HTTPException
        import app as main_app
        from backend.models import RevealPathRequest

        health = main_app.health()
        self.assertEqual(health["version"], "4.4.1")
        self.assertIn("desktop_mode", health)
        self.assertIn("frozen", health)
        self.assertIn("platform", health)

        def _make_req(host: str = "127.0.0.1") -> Request:
            scope = {
                "type": "http",
                "method": "POST",
                "path": "/api/fs/reveal",
                "headers": [],
                "client": (host, 50000),
            }
            return Request(scope)

        # Remote host rejected
        with self.assertRaises(HTTPException) as ctx_remote:
            main_app.fs_reveal(RevealPathRequest(path=str(DEMO_MEDIA_DIR)), _make_req("192.168.1.9"))
        self.assertEqual(ctx_remote.exception.status_code, 403)

        # System path rejected
        sys_path = "C:\\Windows" if sys.platform == "win32" else "/etc"
        with self.assertRaises(HTTPException) as ctx_sys:
            main_app.fs_reveal(RevealPathRequest(path=sys_path), _make_req("127.0.0.1"))
        self.assertEqual(ctx_sys.exception.status_code, 403)

        # Missing path returns 404
        with self.assertRaises(HTTPException) as ctx_missing:
            main_app.fs_reveal(RevealPathRequest(path=str(DEMO_MEDIA_DIR / "__nope_dir__")), _make_req("127.0.0.1"))
        self.assertEqual(ctx_missing.exception.status_code, 404)

        # Safe path simulated cleanly
        orig_no_open = os.environ.get("LOC_HINH_ANH_NO_OPEN")
        try:
            os.environ["LOC_HINH_ANH_NO_OPEN"] = "1"
            res = main_app.fs_reveal(RevealPathRequest(path=str(DEMO_MEDIA_DIR)), _make_req("127.0.0.1"))
            self.assertTrue(res["ok"])
            self.assertTrue(res["simulated"])
            self.assertEqual(Path(res["path"]), DEMO_MEDIA_DIR.resolve())
        finally:
            if orig_no_open is None:
                os.environ.pop("LOC_HINH_ANH_NO_OPEN", None)
            else:
                os.environ["LOC_HINH_ANH_NO_OPEN"] = orig_no_open

    def test_v42_desktop_app_smoke_test_cli(self) -> None:
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            out_json = Path(tmp) / "smoke.json"
            data_dir = Path(tmp) / "appdata"
            env = dict(os.environ)
            env["LOC_HINH_ANH_DATA_DIR"] = str(data_dir)
            env["LOC_HINH_ANH_DEMO_DIR"] = str(DEMO_MEDIA_DIR)
            proc = subprocess.run(
                [sys.executable, str(PROJECT_ROOT / "desktop_app.py"), "--smoke-test", "--smoke-test-out", str(out_json)],
                cwd=str(PROJECT_ROOT),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
            )
            self.assertEqual(proc.returncode, 0, msg=f"stderr={proc.stderr}\nstdout={proc.stdout}")
            self.assertTrue(out_json.is_file())
            report = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertTrue(report["ok"], msg=f"Smoke report errors: {report.get('errors')}")
            self.assertEqual(report["version"], "4.4.1")
            self.assertTrue(report["checks"]["api_health"])
            self.assertTrue(report["checks"]["index_html_served"])
            self.assertTrue(report["checks"]["frontend_index_exists"])
            self.assertTrue(report["checks"]["app_icon_exists"])

    def test_v43_vision_turbo_speedup_dedupe_and_cancel_resume(self) -> None:
        import base64
        import types
        from backend import vision_ai
        from backend.models import MediaItem, ScanResult, ScanSummary
        from backend.scanner import CACHE_KEY_INDEX, THUMB_INDEX

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            orig_cache_db = cache_db.CACHE_DB_PATH
            orig_cfg = vision_ai.VISION_CONFIG_FILE
            orig_dir = vision_ai.APP_DATA_DIR
            cache_db.CACHE_DB_PATH = tp / "v43_vision.sqlite"
            vision_ai.APP_DATA_DIR = tp
            vision_ai.VISION_CONFIG_FILE = tp / "vision_config.json"
            added_ids: list[str] = []
            try:
                vision_ai.save_vision_config(speed_profile="turbo", batch_size=2, concurrency=4)

                # Create 8 synthetic MediaItems: 1 RAW+JPG pair + 1 dup cluster + 4 unique = 6 unique reps?
                # Better: 4 batches x 2 reps = 8 unique items (plus 2 extra companions for pair + dup = 10 total items)
                thumbs: list[Path] = []
                for i in range(10):
                    im_path = tp / f"thumb_{i}.jpg"
                    Image.new("RGB", (120, 90), (40 + i * 15, 100, 140)).save(im_path, format="JPEG", quality=80)
                    thumbs.append(im_path)

                def _mk_item(idx: int, name: str, ext: str = ".jpg", pair_gid=None, dup_gid=None, dup_best=False) -> MediaItem:
                    fid = f"v43_{idx}"
                    THUMB_INDEX[fid] = thumbs[idx]
                    CACHE_KEY_INDEX[fid] = f"v43_key_{idx}"
                    added_ids.append(fid)
                    return MediaItem(
                        id=fid,
                        filename=name,
                        path=str(tp / name),
                        relative_path=name,
                        media_type="image",
                        ext=ext,
                        format_label=ext.lstrip(".").upper(),
                        size_bytes=2048,
                        taken_at="2026-12-01T10:00:00+00:00",
                        thumbnail_url=f"/api/thumbnail/{fid}",
                        media_url=f"/api/media/{fid}",
                        pair_group_id=pair_gid,
                        dup_group_id=dup_gid,
                        dup_keep_best=dup_best,
                    )

                items = [
                    _mk_item(0, "P0.JPG", pair_gid="pairA"),
                    _mk_item(1, "P0.ARW", ext=".arw", pair_gid="pairA"),
                    _mk_item(2, "D0_best.jpg", dup_gid="dupA", dup_best=True),
                    _mk_item(3, "D0_copy.jpg", dup_gid="dupA", dup_best=False),
                    _mk_item(4, "U1.jpg"),
                    _mk_item(5, "U2.jpg"),
                    _mk_item(6, "U3.jpg"),
                    _mk_item(7, "U4.jpg"),
                    _mk_item(8, "U5.jpg"),
                    _mk_item(9, "U6.jpg"),
                ]

                # 1. Verify raw JPEG thumbnail passthrough matches disk bytes exactly
                raw_b64 = vision_ai._load_thumbnail_b64(items[0])
                self.assertIsNotNone(raw_b64)
                self.assertEqual(base64.b64decode(raw_b64 or ""), thumbs[0].read_bytes())

                # 2. Verify pair + dup visual dedupe (10 items -> 8 unique reps, saving 2 calls)
                reps, rep_map, saved = vision_ai._dedupe_visual_representatives(items)
                self.assertEqual(len(reps), 8)
                self.assertEqual(saved, 2)
                self.assertEqual(len(rep_map["v43_0"]), 2)
                self.assertEqual(len(rep_map["v43_2"]), 2)

                # 3. Estimate check
                scan_est = ScanResult(
                    scan_id="s_est",
                    root_path=str(tp),
                    recursive=False,
                    scanned_at="2026-12-01T10:00:00+00:00",
                    items=items,
                    summary=ScanSummary(total_files=10, image_count=10),
                )
                est = vision_ai.estimate_vision_index(scan_est)
                self.assertEqual(est["unique_reps"], 8)
                self.assertEqual(est["dedup_saved"], 2)
                self.assertEqual(est["batches"], 4)
                self.assertEqual(est["concurrency"], 4)

                # 4. Benchmark 4-worker parallel vs 1-worker sequential (80ms per simulated API call, 4 batches)
                class _SlowMockInteractions:
                    def create(self, model, store, input, response_format, generation_config=None):
                        time.sleep(0.08)
                        ids = []
                        for blk in input:
                            if blk.get("type") == "text" and str(blk.get("text", "")).startswith("ID="):
                                ids.append(str(blk["text"]).split()[0].replace("ID=", ""))
                        out_items = [
                            {
                                "id": fid,
                                "category": "Đồ ăn & Ẩm thực",
                                "confidence": 0.92,
                                "caption_vi": "Món ăn ngon",
                                "tags_vi": ["ẩm thực"],
                                "ocr_text": "",
                            }
                            for fid in ids
                        ]
                        return types.SimpleNamespace(output_text=json.dumps({"items": out_items}, ensure_ascii=False))

                class _SlowMockClient:
                    def __init__(self):
                        self.interactions = _SlowMockInteractions()

                t_seq0 = time.perf_counter()
                seq_scan = scan_est.model_copy(deep=True)
                list(vision_ai.index_scan_vision_stream(seq_scan, force=True, client_factory=lambda _k: _SlowMockClient(), concurrency_override=1))
                seq_ms = (time.perf_counter() - t_seq0) * 1000.0

                t_par0 = time.perf_counter()
                par_scan = scan_est.model_copy(deep=True)
                par_events = [json.loads(line) for line in vision_ai.index_scan_vision_stream(par_scan, force=True, client_factory=lambda _k: _SlowMockClient(), concurrency_override=4)]
                par_ms = (time.perf_counter() - t_par0) * 1000.0

                self.assertEqual(par_events[-1]["type"], "done")
                self.assertEqual(par_events[-1]["analyzed_count"], 10)
                self.assertLess(par_ms, seq_ms * 0.55, msg=f"Expected parallel speedup: par={par_ms:.1f}ms vs seq={seq_ms:.1f}ms")
                print(f"\nTURBO_VISION_BENCH (4 batches x 80ms): seq={seq_ms:.1f}ms -> par4={par_ms:.1f}ms ({seq_ms / max(1.0, par_ms):.2f}x faster!)")

                # 5. Verify cooperative cancel stops mid-run & resume handles remaining items only
                cancel_scan = scan_est.model_copy(deep=True)
                seen_events = []
                job_id = "test_cancel_job"
                for line in vision_ai.index_scan_vision_stream(
                    cancel_scan,
                    force=True,
                    client_factory=lambda _k: _SlowMockClient(),
                    job_id=job_id,
                    concurrency_override=1,
                ):
                    evt = json.loads(line)
                    seen_events.append(evt)
                    if evt["type"] == "progress":
                        vision_ai.cancel_vision_job(job_id)
                self.assertEqual(seen_events[-1]["type"], "cancelled")
                self.assertGreater(seen_events[-1]["analyzed_count"], 0)
                self.assertLess(seen_events[-1]["analyzed_count"], 10)
                rem_before = sum(1 for it in cancel_scan.items if not it.vision_analyzed)
                self.assertGreater(rem_before, 0)

                resume_events = [
                    json.loads(line)
                    for line in vision_ai.index_scan_vision_stream(
                        cancel_scan,
                        force=False,
                        client_factory=lambda _k: _SlowMockClient(),
                        concurrency_override=4,
                    )
                ]
                self.assertEqual(resume_events[-1]["type"], "done")
                self.assertEqual(sum(1 for it in cancel_scan.items if not it.vision_analyzed), 0)
            finally:
                for fid in added_ids:
                    THUMB_INDEX.pop(fid, None)
                    CACHE_KEY_INDEX.pop(fid, None)
                cache_db.CACHE_DB_PATH = orig_cache_db
                vision_ai.VISION_CONFIG_FILE = orig_cfg
                vision_ai.APP_DATA_DIR = orig_dir

    def test_v43_desktop_prefs_profiles_recent_pins_and_update_check(self) -> None:
        from backend import desktop_prefs

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            f1 = tp / "Sony_DaLat"
            f2 = tp / "iPhone_2026"
            f1.mkdir()
            f2.mkdir()
            orig_prefs = desktop_prefs.PREFS_FILE
            desktop_prefs.PREFS_FILE = tp / "desktop_prefs.json"
            try:
                desktop_prefs.record_recent_folder(str(f1), demo_dir=DEMO_MEDIA_DIR)
                desktop_prefs.record_recent_folder(str(f2), demo_dir=DEMO_MEDIA_DIR)
                desktop_prefs.record_recent_folder(str(DEMO_MEDIA_DIR), demo_dir=DEMO_MEDIA_DIR)
                recent, pinned = desktop_prefs.get_recent_and_pinned_folders()
                self.assertEqual([r["name"] for r in recent], ["iPhone_2026", "Sony_DaLat"])
                self.assertEqual(pinned, [])

                pin_res = desktop_prefs.toggle_pin_folder(str(f1))
                self.assertTrue(pin_res["pinned"])
                self.assertEqual(len(pin_res["pinned_folders"]), 1)
                unpin_res = desktop_prefs.toggle_pin_folder(str(f1))
                self.assertFalse(unpin_res["pinned"])

                profiles = desktop_prefs.list_workflow_profiles()
                self.assertGreaterEqual(len(profiles), 3)
                created = desktop_prefs.save_custom_profile(
                    "Chụp cưới RAW",
                    {"op_mode": "copy", "strategy_mode": "date", "split_raw_jpg": True, "skip_existing": True},
                )
                self.assertFalse(created["builtin"])
                self.assertTrue(any(p["id"] == created["id"] for p in desktop_prefs.list_workflow_profiles()))
                self.assertTrue(desktop_prefs.delete_custom_profile(created["id"]))
                self.assertFalse(any(p["id"] == created["id"] for p in desktop_prefs.list_workflow_profiles()))

                self.assertGreater(desktop_prefs.parse_semver("v4.4.0"), desktop_prefs.parse_semver("4.3.0"))
                self.assertEqual(desktop_prefs.parse_semver("v4.3"), (4, 3, 0))

                calls = {"n": 0}

                def _mock_fetch(_url: str) -> dict:
                    calls["n"] += 1
                    return {
                        "tag_name": "v4.4.0",
                        "html_url": "https://github.com/dinhlaminkorea-lang/loc-hinh-anh-pro/releases/tag/v4.4.0",
                        "assets": [{"name": "LocHinhAnhPro-Windows-x64.zip", "browser_download_url": "https://example.com/app.zip"}],
                    }

                u1 = desktop_prefs.check_github_update(current_version="4.3.0", force=True, fetcher=_mock_fetch)
                self.assertTrue(u1["update_available"])
                self.assertEqual(u1["latest_version"], "4.4.0")
                self.assertEqual(calls["n"], 1)

                # Cached call within 24h should NOT hit network fetcher again
                u2 = desktop_prefs.check_github_update(current_version="4.3.0", force=False, fetcher=_mock_fetch)
                self.assertTrue(u2["cached"])
                self.assertEqual(calls["n"], 1)

                # Already on latest version -> update_available=False
                u3 = desktop_prefs.check_github_update(current_version="4.4.0", force=False, fetcher=_mock_fetch)
                self.assertFalse(u3["update_available"])
            finally:
                desktop_prefs.PREFS_FILE = orig_prefs

    def test_v43_desktop_single_instance_activation_endpoint(self) -> None:
        from starlette.requests import Request
        from fastapi import HTTPException
        import app as main_app
        from backend.models import DesktopActivateRequest

        orig_tok = main_app.DESKTOP_INSTANCE_TOKEN
        orig_hook = main_app.DESKTOP_ACTIVATION_HOOK
        received: list[str] = []
        try:
            main_app.DESKTOP_INSTANCE_TOKEN = "secret-instance-tok"
            main_app.DESKTOP_ACTIVATION_HOOK = lambda p: received.append(p)

            def _req(host: str) -> Request:
                return Request({"type": "http", "method": "POST", "path": "/api/desktop/activate", "headers": [], "client": (host, 50001)})

            with self.assertRaises(HTTPException) as ctx_remote:
                main_app.api_desktop_activate(DesktopActivateRequest(token="secret-instance-tok", open_path="D:\\Photos"), _req("10.0.0.5"))
            self.assertEqual(ctx_remote.exception.status_code, 403)

            with self.assertRaises(HTTPException) as ctx_bad_tok:
                main_app.api_desktop_activate(DesktopActivateRequest(token="wrong", open_path="D:\\Photos"), _req("127.0.0.1"))
            self.assertEqual(ctx_bad_tok.exception.status_code, 403)

            res = main_app.api_desktop_activate(DesktopActivateRequest(token="secret-instance-tok", open_path="D:\\Photos"), _req("127.0.0.1"))
            self.assertTrue(res["ok"])
            self.assertEqual(received, ["D:\\Photos"])
        finally:
            main_app.DESKTOP_INSTANCE_TOKEN = orig_tok
            main_app.DESKTOP_ACTIVATION_HOOK = orig_hook

    def test_v44_hyperspeed_mosaic_autoverify_migration_and_cache_chat(self) -> None:
        import base64
        import io
        import types
        from unittest.mock import patch
        from backend import vision_ai
        from backend.models import MediaItem, ScanResult, ScanSummary
        from backend.scanner import CACHE_KEY_INDEX, THUMB_INDEX

        self.assertEqual(vision_ai.DEFAULT_VISION_MODEL, "gemini-3.1-flash-lite")
        self.assertEqual(vision_ai.DEFAULT_SPEED_PROFILE, "hyper")
        self.assertEqual(vision_ai.DEFAULT_AUTO_VISION_LIMIT, 96)

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            orig_cache_db = cache_db.CACHE_DB_PATH
            orig_cfg = vision_ai.VISION_CONFIG_FILE
            orig_dir = vision_ai.APP_DATA_DIR
            cache_db.CACHE_DB_PATH = tp / "v44_vision.sqlite"
            vision_ai.APP_DATA_DIR = tp
            vision_ai.VISION_CONFIG_FILE = tp / "vision_config.json"
            added_ids: list[str] = []
            try:
                # 1. Legacy unpinned config auto-migrates from slow 3.5-flash-lite/turbo to 3.1-flash-lite/hyper
                vision_ai.VISION_CONFIG_FILE.write_text(
                    json.dumps(
                        {
                            "api_key": "AIzaLegacyTestKey1234567890",
                            "model": "gemini-3.5-flash-lite",
                            "speed_profile": "turbo",
                            "batch_size": 8,
                            "concurrency": 2,
                            "auto_vision_limit": 40,
                        }
                    ),
                    encoding="utf-8",
                )
                mig_cfg = vision_ai.load_vision_config()
                self.assertEqual(mig_cfg["model"], "gemini-3.1-flash-lite")
                self.assertFalse(mig_cfg["model_pinned"])
                self.assertEqual(mig_cfg["speed_profile"], "hyper")
                self.assertEqual(mig_cfg["batch_size"], 16)
                self.assertEqual(mig_cfg["concurrency"], 4)
                self.assertEqual(mig_cfg["auto_vision_limit"], 96)

                # Explicit model selection pins it and persists across reload
                st_pin = vision_ai.save_vision_config(model="gemini-3.5-flash-lite")
                self.assertEqual(st_pin["model"], "gemini-3.5-flash-lite")
                self.assertTrue(st_pin["model_pinned"])
                self.assertEqual(vision_ai.load_vision_config()["model"], "gemini-3.5-flash-lite")

                # Switch back to hyper + 3.1-flash-lite for mosaic tests
                st_hyper = vision_ai.save_vision_config(model="gemini-3.1-flash-lite", speed_profile="hyper")
                self.assertTrue(st_hyper["use_mosaic"])
                self.assertTrue(st_hyper["fast_video_thumb"])

                # 2. Build 16 synthetic images & verify 4x4 contact sheet dimensions (1024x1024 JPEG)
                items: list[MediaItem] = []
                for i in range(16):
                    fid = f"v44_{i}"
                    im_path = tp / f"t_{i}.jpg"
                    Image.new("RGB", (160, 120), ((i * 15) % 255, 110, 160)).save(im_path, format="JPEG", quality=80)
                    THUMB_INDEX[fid] = im_path
                    CACHE_KEY_INDEX[fid] = f"v44_k_{i}"
                    added_ids.append(fid)
                    items.append(
                        MediaItem(
                            id=fid,
                            filename=f"DSC_{i:04d}.JPG",
                            path=str(tp / f"DSC_{i:04d}.JPG"),
                            relative_path=f"DSC_{i:04d}.JPG",
                            media_type="image",
                            ext=".jpg",
                            format_label="JPG",
                            size_bytes=4096,
                            taken_at="2026-12-01T10:00:00+00:00",
                            thumbnail_url=f"/api/thumbnail/{fid}",
                            media_url=f"/api/media/{fid}",
                        )
                    )

                enc16 = vision_ai._encode_batch_parallel(items)
                sheet_b64, sheet_bytes = vision_ai._build_contact_sheet_b64(enc16, cols=4, cell=256)
                self.assertGreater(sheet_bytes, 1000)
                with Image.open(io.BytesIO(base64.b64decode(sheet_b64))) as sheet_img:
                    self.assertEqual(sheet_img.size, (1024, 1024))

                # 3. Hyper mode index sends 1 mosaic image (res=high) & triggers Pass-2 Auto-Verify ONLY on low-conf (#2) and doc (#5)
                recorded_calls: list[dict] = []

                class _MosaicMockInteractions:
                    def create(self, model, store, input, response_format, generation_config=None):
                        recorded_calls.append({"model": model, "input": input, "schema": response_format["schema"]})
                        props = response_format["schema"]["properties"]
                        if "matches" in props:
                            # Cache-first text semantic rerank mock
                            return types.SimpleNamespace(
                                output_text=json.dumps(
                                    {
                                        "suggested_folder_name": "Hóa đơn đã lưu",
                                        "matches": [
                                            {"id": "v44_5", "match_score": 0.93, "match_reason_vi": "Khớp hóa đơn tiền điện OCR"}
                                        ],
                                    },
                                    ensure_ascii=False,
                                )
                            )
                        if "n" in props["items"]["items"]["properties"]:
                            # Pass 1 mosaic response: #3 (idx 2) low conf=0.62, #6 (idx 5) doc=4
                            out_items = []
                            for n in range(1, 17):
                                if n == 3:
                                    out_items.append({"n": n, "c": 5, "cf": 0.62, "cap": "Ảnh mờ khó xác định", "tags": ["mờ"]})
                                elif n == 6:
                                    out_items.append({"n": n, "c": 4, "cf": 0.90, "cap": "Hóa đơn thanh toán", "tags": ["hóa đơn"]})
                                else:
                                    out_items.append({"n": n, "c": 2, "cf": 0.94, "cap": "Phong cảnh đồi núi", "tags": ["núi"]})
                            return types.SimpleNamespace(output_text=json.dumps({"items": out_items}, ensure_ascii=False))
                        # Pass 2 single-image verify response
                        ids = [
                            str(b["text"]).split()[0].replace("ID=", "")
                            for b in input
                            if b.get("type") == "text" and str(b.get("text", "")).startswith("ID=")
                        ]
                        out_items = []
                        for fid in ids:
                            if fid == "v44_5":
                                out_items.append({
                                    "id": fid,
                                    "category": "Tài liệu & Hóa đơn",
                                    "confidence": 0.97,
                                    "caption_vi": "Biên lai tiền điện EVN",
                                    "tags_vi": ["hóa đơn", "tiền điện"],
                                    "ocr_text": "EVN 450000 VND",
                                })
                            else:
                                out_items.append({
                                    "id": fid,
                                    "category": "Đồ ăn & Ẩm thực",
                                    "confidence": 0.91,
                                    "caption_vi": "Tô phở bò nóng hổi",
                                    "tags_vi": ["phở bò", "ẩm thực"],
                                    "ocr_text": "",
                                })
                        return types.SimpleNamespace(output_text=json.dumps({"items": out_items}, ensure_ascii=False))

                mock_client = types.SimpleNamespace(interactions=_MosaicMockInteractions())
                scan16 = ScanResult(
                    scan_id="s_v44",
                    root_path=str(tp),
                    recursive=False,
                    scanned_at="2026-12-01T10:00:00+00:00",
                    items=items,
                    summary=ScanSummary(total_files=16, image_count=16),
                )
                evts = [
                    json.loads(line)
                    for line in vision_ai.index_scan_vision_stream(
                        scan16,
                        force=True,
                        client_factory=lambda _k: mock_client,
                    )
                ]
                start_evt = next(e for e in evts if e["type"] == "start")
                done_evt = next(e for e in evts if e["type"] == "done")
                self.assertEqual(start_evt["mode"], "mosaic")
                self.assertEqual(done_evt["mode"], "mosaic")
                self.assertEqual(done_evt["analyzed_count"], 16)
                self.assertEqual(done_evt["verified_count"], 2)
                self.assertEqual(len(recorded_calls), 2)  # 1 mosaic + 1 verify batch

                pass1_imgs = [b for b in recorded_calls[0]["input"] if b.get("type") == "image"]
                self.assertEqual(len(pass1_imgs), 1)
                self.assertEqual(pass1_imgs[0]["resolution"], "high")
                pass2_imgs = [b for b in recorded_calls[1]["input"] if b.get("type") == "image"]
                self.assertEqual(len(pass2_imgs), 2)

                by_id = {it.id: it for it in scan16.items}
                self.assertEqual(by_id["v44_2"].content_category, "Đồ ăn & Ẩm thực")
                self.assertEqual(by_id["v44_5"].vision_ocr, "EVN 450000 VND")

                # 4. fast_video_thumb=True skips _load_video_storyboard_b64
                vid_item = MediaItem(
                    id="v44_vid",
                    filename="CLIP.MP4",
                    path=str(tp / "CLIP.MP4"),
                    relative_path="CLIP.MP4",
                    media_type="video",
                    ext=".mp4",
                    format_label="MP4",
                    size_bytes=50000,
                    taken_at="2026-12-01T10:00:00+00:00",
                    thumbnail_url="/api/thumbnail/v44_vid",
                    media_url="/api/media/v44_vid",
                )
                THUMB_INDEX["v44_vid"] = THUMB_INDEX["v44_0"]
                added_ids.append("v44_vid")
                with patch.object(vision_ai, "_load_video_storyboard_b64", side_effect=AssertionError("Should not extract storyboard in fast mode")):
                    b64_v, is_sb = vision_ai._load_visual_payload_b64(vid_item, use_video_storyboard=False)
                self.assertTrue(b64_v)
                self.assertFalse(is_sb)

                # 5. Cache-first chat filter with >=4 cached items sends ZERO images
                recorded_calls.clear()
                chat_scan = scan16.model_copy(deep=True)
                chat_scan.items = chat_scan.items[:6]
                chat_evts = [
                    json.loads(line)
                    for line in vision_ai.run_vision_chat_filter_stream(
                        chat_scan,
                        query="lọc hóa đơn tiền điện EVN",
                        use_vision=True,
                        client_factory=lambda _k: mock_client,
                    )
                ]
                stage_evt = next(e for e in chat_evts if e["type"] == "stage")
                res_evt = next(e for e in chat_evts if e["type"] == "result")["response"]
                self.assertTrue(stage_evt["cache_fast_path"])
                self.assertEqual(len(recorded_calls), 1)
                chat_imgs = [b for b in recorded_calls[0]["input"] if b.get("type") == "image"]
                self.assertEqual(len(chat_imgs), 0)
                self.assertTrue(res_evt["vision_used"])
                self.assertEqual(res_evt["vision_cached_hits"], 6)
                self.assertEqual(res_evt["file_ids"], ["v44_5"])
            finally:
                for fid in added_ids:
                    THUMB_INDEX.pop(fid, None)
                    CACHE_KEY_INDEX.pop(fid, None)
                cache_db.CACHE_DB_PATH = orig_cache_db
                vision_ai.VISION_CONFIG_FILE = orig_cfg
                vision_ai.APP_DATA_DIR = orig_dir

    def test_v441_timeout_retry_and_thread_local_client_pool(self) -> None:
        import concurrent.futures
        import types
        from unittest.mock import patch
        from backend import vision_ai

        # 1. TimeoutError triggers on_reset_client and succeeds on retry
        resets = {"n": 0}
        calls = {"n": 0}

        class _FlakyInteractions:
            def create(self, **kwargs):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise TimeoutError("Request timed out")
                self.last_kwargs = kwargs
                return types.SimpleNamespace(output_text='{"items":[]}')

        flaky_inst = _FlakyInteractions()
        c1 = types.SimpleNamespace(interactions=flaky_inst)
        c2 = types.SimpleNamespace(interactions=flaky_inst)

        def _reset():
            resets["n"] += 1
            return c2

        out = vision_ai._call_interactions_json(
            c1,
            "gemini-3.1-flash-lite",
            [{"type": "text", "text": "ping"}],
            {"type": "object", "properties": {"items": {"type": "array"}}},
            request_timeout_s=5.0,
            max_output_tokens=1024,
            on_reset_client=_reset,
        )
        self.assertEqual(out, {"items": []})
        self.assertEqual(calls["n"], 2)
        self.assertEqual(resets["n"], 1)
        self.assertEqual(flaky_inst.last_kwargs["timeout"], 5.0)
        self.assertFalse(flaky_inst.last_kwargs["automatic_continuation"])
        self.assertEqual(flaky_inst.last_kwargs["generation_config"]["max_output_tokens"], 1024)

        # 2. Older mock client without timeout/automatic_continuation kwargs falls back cleanly on TypeError
        def _strict_create(model, store, input, response_format, generation_config=None):
            return types.SimpleNamespace(output_text='{"ok": true}')

        strict_client = types.SimpleNamespace(interactions=types.SimpleNamespace(create=_strict_create))
        out2 = vision_ai._call_interactions_json(
            strict_client,
            "gemini-3.1-flash-lite",
            [{"type": "text", "text": "ping"}],
            {"type": "object"},
        )
        self.assertEqual(out2, {"ok": True})

        # 3. _ThreadClientPool creates distinct real client instances per worker thread and refreshes on reset_current()
        created_ids: list[int] = []

        def _fake_create(api_key: str, timeout_ms: int = 22_000):
            obj = types.SimpleNamespace(api_key=api_key, timeout_ms=timeout_ms, closed=False)
            obj.close = lambda: setattr(obj, "closed", True)
            created_ids.append(id(obj))
            return obj

        with patch.object(vision_ai, "_create_genai_client", side_effect=_fake_create):
            import threading
            barrier = threading.Barrier(2, timeout=5.0)
            pool = vision_ai._ThreadClientPool("fake-key", client_factory=None, timeout_ms=15_000)

            def _worker(_i: int) -> tuple[int, int]:
                first = pool.get()
                same = pool.get()
                self.assertIs(first, same)
                self.assertEqual(first.timeout_ms, 15_000)
                barrier.wait()
                refreshed = pool.reset_current()
                self.assertTrue(first.closed)
                self.assertIsNot(first, refreshed)
                return id(first), id(refreshed)

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
                res_pairs = list(ex.map(_worker, range(2)))
            self.assertEqual(len({p[0] for p in res_pairs}), 2)
            self.assertEqual(len(created_ids), 4)

        # 4. HTTP 429 in Pass-2 Auto-Verify is non-fatal: Pass-1 results stay saved & done event emits warning
        from backend.models import MediaItem, ScanResult, ScanSummary
        from backend.scanner import CACHE_KEY_INDEX, THUMB_INDEX

        with tempfile.TemporaryDirectory() as tmp:
            tp = Path(tmp)
            orig_cache_db = cache_db.CACHE_DB_PATH
            orig_cfg = vision_ai.VISION_CONFIG_FILE
            orig_dir = vision_ai.APP_DATA_DIR
            cache_db.CACHE_DB_PATH = tp / "v441_429.sqlite"
            vision_ai.APP_DATA_DIR = tp
            vision_ai.VISION_CONFIG_FILE = tp / "vision_config.json"
            added: list[str] = []
            try:
                vision_ai.save_vision_config(model="gemini-3.1-flash-lite", speed_profile="hyper")
                items = []
                for i in range(6):
                    fid = f"r429_{i}"
                    p = tp / f"{fid}.jpg"
                    Image.new("RGB", (80, 60), (50 + i * 20, 90, 130)).save(p, format="JPEG")
                    THUMB_INDEX[fid] = p
                    CACHE_KEY_INDEX[fid] = f"rk_{i}"
                    added.append(fid)
                    items.append(
                        MediaItem(
                            id=fid,
                            filename=f"IMG_{i}.JPG",
                            path=str(tp / f"IMG_{i}.JPG"),
                            relative_path=f"IMG_{i}.JPG",
                            media_type="image",
                            ext=".jpg",
                            format_label="JPG",
                            size_bytes=1024,
                            taken_at="2026-12-01T10:00:00+00:00",
                            thumbnail_url=f"/api/thumbnail/{fid}",
                            media_url=f"/api/media/{fid}",
                        )
                    )
                scan = ScanResult(
                    scan_id="s_429",
                    root_path=str(tp),
                    recursive=False,
                    scanned_at="2026-12-01T10:00:00+00:00",
                    items=items,
                    summary=ScanSummary(total_files=6, image_count=6),
                )

                class _Pass2RateLimitInteractions:
                    def create(self, **kwargs):
                        props = kwargs["response_format"]["schema"]["properties"]
                        if "n" in props["items"]["items"]["properties"]:
                            out_items = [
                                {"n": n, "c": 4 if n == 1 else 2, "cf": 0.90, "cap": "Hóa đơn" if n == 1 else "Biển", "tags": []}
                                for n in range(1, 7)
                            ]
                            return types.SimpleNamespace(output_text=json.dumps({"items": out_items}, ensure_ascii=False))
                        raise RuntimeError("HTTP 429 resource_exhausted rate limit")

                fake_429 = types.SimpleNamespace(interactions=_Pass2RateLimitInteractions())
                with patch.object(vision_ai, "_sleep_cancelable", return_value=False):
                    evts = [
                        json.loads(line)
                        for line in vision_ai.index_scan_vision_stream(scan, force=True, client_factory=lambda _k: fake_429)
                    ]
                done_evt = evts[-1]
                self.assertEqual(done_evt["type"], "done")
                self.assertEqual(done_evt["analyzed_count"], 6)
                self.assertEqual(done_evt["verified_count"], 0)
                self.assertTrue(done_evt["errors"])
                self.assertIn("Free Tier", done_evt["errors"][0])
            finally:
                for fid in added:
                    THUMB_INDEX.pop(fid, None)
                    CACHE_KEY_INDEX.pop(fid, None)
                cache_db.CACHE_DB_PATH = orig_cache_db
                vision_ai.VISION_CONFIG_FILE = orig_cfg
                vision_ai.APP_DATA_DIR = orig_dir


if __name__ == "__main__":
    unittest.main()



