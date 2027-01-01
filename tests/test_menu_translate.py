import copy
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from menu_translate import detect_seafood, render, validate, check_report

EXAMPLE = os.path.join(os.path.dirname(__file__), "..", "examples",
                       "montecito-paris.json")
SCRIPT = os.path.join(os.path.dirname(__file__), "..", "menu_translate.py")


def base_menu():
    return {
        "restaurant": "Test", "currency": "€", "google_rating": 4.5,
        "sections": [{"title_zh": "主菜", "title_original": "MAIN COURSES",
                      "items": [
                          {"original": "FIRE-GRILLED LAMB",
                           "zh": "火烤羊排", "price": 29},
                      ]}],
    }


def with_item(item):
    menu = base_menu()
    menu["sections"][0]["items"] = [item]
    return menu


# --- seafood auto-annotation ---

def test_seafood_english_keyword():
    out = render(with_item({"original": "LOBSTER ROLL", "zh": "龙虾卷",
                            "price": 29}))
    assert "- LOBSTER ROLL 龙虾卷 29【海鲜·龙虾】" in out


def test_seafood_french_keyword():
    out = render(with_item({"original": "TATAKI DE SAUMON",
                            "zh": "塔塔", "price": 19}))
    assert "【海鲜·三文鱼】" in out


def test_seafood_french_accent_folded():
    out = render(with_item({"original": "CEVICHE DE SAINT-JACQUES",
                            "zh": "酸橘汁腌制", "price": 24}))
    assert "【海鲜·扇贝】" in out


def test_seafood_chinese_keyword():
    out = render(with_item({"original": "STEAMED SPECIAL", "zh": "清蒸鲈鱼",
                            "price": 32}))
    assert "【海鲜·鲈鱼】" in out


def test_seafood_in_ingredients_only():
    # SILKY EGGS: name hides the smoked trout; ingredients must catch it
    out = render(with_item({"original": "SILKY EGGS", "zh": "慢煮蛋",
                            "price": 22, "ingredients": "smoked trout"}))
    assert "【海鲜·鳟鱼】" in out


def test_non_seafood_not_annotated():
    out = render(base_menu())
    assert "【海鲜" not in out
    assert "- FIRE-GRILLED LAMB 火烤羊排 29" in out


def test_manual_override_false_beats_keyword():
    # 鱼香茄子 contains 鱼 but no fish
    out = render(with_item({"original": "YU XIANG EGGPLANT",
                            "zh": "鱼香茄子", "price": 12,
                            "seafood": False}))
    assert "【海鲜" not in out


def test_manual_override_true_plain_label():
    out = render(with_item({"original": "CIOPPINO", "zh": "炖汤",
                            "price": 39, "seafood": True}))
    assert "【海鲜】" in out


def test_seafood_detail_label():
    out = render(with_item({"original": "POKÉ HAWAIEN", "zh": "夏威夷盖饭",
                            "price": 29, "seafood_detail": "三文鱼"}))
    assert "【海鲜·三文鱼】" in out


def test_keyword_word_boundary_no_false_positive():
    # "fish" inside another word must not trigger
    is_seafood, _, _ = detect_seafood(
        {"original": "SELFFISH PLATTER", "zh": "拼盘"})
    assert is_seafood is False


def test_nothing_removed():
    menu = base_menu()
    menu["sections"][0]["items"].append(
        {"original": "LOBSTER ROLL", "zh": "龙虾卷", "price": 29})
    out = render(menu)
    assert "FIRE-GRILLED LAMB" in out and "LOBSTER ROLL" in out


# --- original-name pairing / validation ---

def test_missing_original_errors():
    errors = validate(with_item({"zh": "火烤羊排", "price": 29}))
    assert any("original" in e for e in errors)


def test_missing_zh_errors():
    errors = validate(with_item({"original": "LAMB", "price": 29}))
    assert any(".zh" in e for e in errors)


def test_blank_original_errors():
    errors = validate(with_item({"original": "  ", "zh": "羊排",
                                 "price": 29}))
    assert errors


def test_missing_price_key_errors():
    errors = validate(with_item({"original": "LAMB", "zh": "羊排"}))
    assert any("price is required" in e for e in errors)


def test_null_price_allowed_and_annotated():
    menu = with_item({"original": "FRENCH FRIES", "zh": "薯条",
                      "price": None})
    assert validate(menu) == []
    assert "- FRENCH FRIES 薯条（未标价）" in render(menu)


def test_string_price_errors():
    errors = validate(with_item({"original": "LAMB", "zh": "羊排",
                                 "price": "29"}))
    assert any("not a number" in e for e in errors)


def test_unknown_key_typo_errors():
    errors = validate(with_item({"original": "LAMB", "zh": "羊排",
                                 "prcie": 29}))
    assert any("unknown key" in e for e in errors)


def test_missing_currency_errors():
    menu = base_menu()
    del menu["currency"]
    assert any("currency" in e for e in validate(menu))


def test_section_heading_pairing_required():
    menu = base_menu()
    del menu["sections"][0]["title_original"]
    assert any("title_original" in e for e in validate(menu))


def test_section_heading_rendered_paired():
    assert "主菜 MAIN COURSES" in render(base_menu())


def test_note_rendered_after_price():
    out = render(with_item({"original": "SMASH BURGER", "zh": "汉堡",
                            "price": 29, "note": "加培根+2"}))
    assert "- SMASH BURGER 汉堡 29（加培根+2）" in out


def test_decimal_price_trimmed():
    out = render(with_item({"original": "SOUP", "zh": "汤", "price": 9.5}))
    assert "汤 9.5" in out


# --- google rating checklist ---

def test_rating_below_4_warns_in_render():
    menu = base_menu()
    menu["google_rating"] = 3.9
    assert "⚠ Google 评分 3.9（<4，提醒）" in render(menu)


def test_rating_below_4_warns_in_check():
    menu = base_menu()
    menu["google_rating"] = 3.6
    assert any("WARN" in line and "< 4" in line
               for line in check_report(menu))


def test_rating_at_4_no_warning():
    menu = base_menu()
    menu["google_rating"] = 4.0
    assert "⚠" not in render(menu)


def test_rating_missing_shown_as_unchecked():
    menu = base_menu()
    del menu["google_rating"]
    assert "Google 评分：未查（待补）" in render(menu)
    assert any("google_rating missing" in line
               for line in check_report(menu))


def test_rating_out_of_range_errors():
    menu = base_menu()
    menu["google_rating"] = 7
    assert any("google_rating" in e for e in validate(menu))


# --- real example + CLI ---

def test_montecito_example():
    with open(EXAMPLE, encoding="utf-8") as f:
        menu = json.load(f)
    assert validate(menu) == []
    out = render(menu)
    assert out.startswith("Montecito 菜单（€）")
    assert "前菜 STARTERS" in out
    assert "- FIRE-GRILLED LAMB 火烤羊排 29" in out
    assert "- LOBSTER ROLL 龙虾卷 29【海鲜·龙虾】" in out
    assert "- POKÉ HAWAIEN 夏威夷盖饭 29【海鲜·三文鱼】" in out
    assert "- SILKY EGGS 慢煮蛋 22【海鲜·鳟鱼】" in out
    assert "- SAN FRANCISCO CIOPPINO 海鲜汤 39【海鲜】" in out
    assert "- FRENCH FRIES 薯条（未标价）" in out
    # every dish present, none removed: 7+4+10+5+6 = 32
    assert out.count("\n- ") == 32


def test_cli_render_and_check():
    r = subprocess.run([sys.executable, SCRIPT, "render", EXAMPLE],
                       capture_output=True, text=True)
    assert r.returncode == 0
    assert "火烤羊排" in r.stdout
    r = subprocess.run([sys.executable, SCRIPT, "check", EXAMPLE],
                       capture_output=True, text=True)
    assert r.returncode == 0
    assert "PASS: 32 dishes" in r.stdout


def test_cli_invalid_input_exit_3(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(with_item({"zh": "羊排", "price": 29})),
                   encoding="utf-8")
    r = subprocess.run([sys.executable, SCRIPT, "render", str(bad)],
                       capture_output=True, text=True)
    assert r.returncode == 3
    assert "FAIL" in r.stderr
    assert r.stdout == ""
