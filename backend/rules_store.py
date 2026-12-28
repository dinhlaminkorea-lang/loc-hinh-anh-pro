"""Persistent user-defined sorting rules ('Nhớ gu sắp xếp') stored in .app_data/user_rules.json."""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .app_paths import LEGACY_APP_DATA_DIR, get_persistent_data_dir, migrate_json_if_needed
from .models import UserRule

DEFAULT_APP_DATA_DIR = get_persistent_data_dir()
DEFAULT_RULES_FILE = DEFAULT_APP_DATA_DIR / "user_rules.json"
LEGACY_RULES_FILE = LEGACY_APP_DATA_DIR / "user_rules.json"
APP_DATA_DIR = DEFAULT_APP_DATA_DIR
RULES_FILE = DEFAULT_RULES_FILE


def _ensure_dir() -> None:
    RULES_FILE.parent.mkdir(parents=True, exist_ok=True)


def load_rules() -> list[UserRule]:
    if RULES_FILE == DEFAULT_RULES_FILE:
        migrate_json_if_needed(LEGACY_RULES_FILE, RULES_FILE)
    _ensure_dir()
    if not RULES_FILE.exists():
        return []
    try:
        raw = json.loads(RULES_FILE.read_text(encoding="utf-8"))
        return [UserRule.model_validate(item) for item in raw]
    except Exception:
        return []


def save_rules(rules: list[UserRule]) -> None:
    _ensure_dir()
    tmp = RULES_FILE.with_suffix(".tmp")
    payload = [r.model_dump(mode="json") for r in rules]
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, RULES_FILE)


def add_rule(
    field: str,
    value: str,
    target_folder: str,
    label: str = "",
) -> UserRule:
    clean_val = (value or "").strip()
    clean_target = (target_folder or "").strip()
    if not clean_val or not clean_target:
        raise ValueError("Giá trị điều kiện và tên thư mục đích không được để trống.")

    rules = load_rules()
    # Update existing identical rule instead of duplicating
    for existing in rules:
        if existing.field == field and existing.value.lower() == clean_val.lower():
            existing.target_folder = clean_target
            existing.enabled = True
            existing.label = label or existing.label
            save_rules(rules)
            return existing

    field_labels = {
        "keyword": "Tên tệp chứa",
        "lens_contains": "Ống kính chứa",
        "device_contains": "Thiết bị chứa",
        "category_equals": "Chủ đề AI là",
        "city_equals": "Địa điểm là",
        "ext_equals": "Định dạng là",
    }
    rule = UserRule(
        id=f"rule_{uuid.uuid4().hex[:8]}",
        field=field,  # type: ignore[arg-type]
        value=clean_val,
        target_folder=clean_target,
        label=label or f"{field_labels.get(field, field)}: \"{clean_val}\" → {clean_target}",
        enabled=True,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    rules.insert(0, rule)
    save_rules(rules)
    return rule


def delete_rule(rule_id: str) -> bool:
    rules = load_rules()
    new_rules = [r for r in rules if r.id != rule_id]
    if len(new_rules) == len(rules):
        return False
    save_rules(new_rules)
    return True


def toggle_rule(rule_id: str) -> Optional[UserRule]:
    rules = load_rules()
    for r in rules:
        if r.id == rule_id:
            r.enabled = not r.enabled
            save_rules(rules)
            return r
    return None


def match_item_rule(item, rules: list[UserRule]) -> Optional[UserRule]:
    """Return the first enabled rule matching the given MediaItem."""
    for rule in rules:
        if not rule.enabled:
            continue
        val_l = rule.value.lower()
        if rule.field == "keyword" and val_l in item.filename.lower():
            return rule
        if rule.field == "lens_contains" and val_l in (item.lens_model or "").lower():
            return rule
        if rule.field == "device_contains" and val_l in (
            f"{item.device_display} {item.camera_make} {item.camera_model}".lower()
        ):
            return rule
        if rule.field == "category_equals" and (item.content_category or "").lower() == val_l:
            return rule
        if rule.field == "city_equals" and (item.city or "").lower() == val_l:
            return rule
        if rule.field == "ext_equals":
            ext_clean = val_l.lstrip(".")
            if (item.ext or "").lower().lstrip(".") == ext_clean:
                return rule
    return None
