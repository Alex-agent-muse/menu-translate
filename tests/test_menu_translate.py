import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from menu_translate import (detect_annotations, load_config, render,
                            validate, check_report)

EXAMPLE = os.path.join(os.path.dirname(__file__), "..", "examples",
                       "montecito-paris.json")
EXAMPLE_CONFIG = os.path.join(os.path.dirname(__file__), "..",
                              "examples", "config-seafood.json")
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


def categories(*entries):
    cats, errors = load_config({"categories": list(entries)})
    assert errors == []
    return cats


SEAFOOD = categories({"preset": "seafood"})


# --- annotation is personal config, not built in ---

def test_no_config_no_annotations():
    # Default: nothing annotated, even an obvious seafood dish.
    out = render(with_item({"original": "LOBSTER ROLL", "zh": "龙虾卷",
                            "price": 29}))
    assert "【" not in out
    assert "- LOBSTER ROLL 龙虾卷 29" in out


def test_no_config_check_report():
    lines = check_report(with_item({"original": "LOBSTER ROLL",
                                    "zh": "龙虾卷", "price": 29}))
    assert any("0 annotations (no categories configured)" in line
               for line in lines)


def test_empty_config_no_annotations():
    cats, errors = load_config({"categories": []})
    assert errors == [] and cats == []
    out = render(with_item({"original": "LOBSTER ROLL", "zh": "龙虾卷",
                            "price": 29}), cats)
    assert "【" not in out


def test_preset_by_id_also_works():
    cats = categories({"id": "seafood"})
    out = render(with_item({"original": "LOBSTER ROLL", "zh": "龙虾卷",
                            "price": 29}), cats)
    assert "【海鲜·龙虾】" in out


def test_only_enabled_categories_annotate():
    # Lactose enabled, seafood not: cheese annotated, lobster not.
    cats = categories({"preset": "lactose"})
    menu = base_menu()
    menu["sections"][0]["items"] = [
        {"original": "MAC & CHEESE", "zh": "芝士通心粉", "price": 24},
        {"original": "LOBSTER ROLL", "zh": "龙虾卷", "price": 29},
    ]
    out = render(menu, cats)
    assert "- MAC & CHEESE 芝士通心粉 24【乳糖·芝士】" in out
    assert "- LOBSTER ROLL 龙虾卷 29\n" in out


def test_multiple_categories_both_annotate_in_config_order():
    cats = categories({"preset": "seafood"}, {"preset": "lactose"})
    out = render(with_item({"original": "LOBSTER MAC & CHEESE",
                            "zh": "龙虾芝士通心粉", "price": 34}), cats)
    assert "【海鲜·龙虾】【乳糖·芝士】" in out


def test_lactose_preset():
    cats = categories({"preset": "lactose"})
    out = render(with_item({"original": "POTATO GRATIN",
                            "zh": "奶油焗土豆", "price": 18}), cats)
    assert "【乳糖·奶油】" in out
    out = render(with_item({"original": "SALADE", "zh": "沙拉",
                            "price": 15,
                            "ingredients": "fromage de chèvre"}), cats)
    assert "【乳糖·芝士】" in out


def test_other_presets():
    cases = [
        ("gluten", {"original": "TAGLIATELLE", "zh": "意面", "price": 20},
         "【麸质·意面】"),
        ("nuts", {"original": "BROWNIE", "zh": "布朗尼", "price": 12,
                  "ingredients": "hazelnut, pecan"}, "【坚果·榛子】"),
        ("egg", {"original": "SILKY EGGS", "zh": "慢煮蛋", "price": 22},
         "【蛋】"),
        ("soy", {"original": "MISO SOUP", "zh": "味噌汤", "price": 8},
         "【大豆·味噌】"),
        ("spicy", {"original": "FRIED CHICKEN", "zh": "炸鸡", "price": 29,
                   "ingredients": "sweet gochujang"}, "【辣·韩式辣酱】"),
    ]
    for preset, item, label in cases:
        out = render(with_item(item), categories({"preset": preset}))
        assert label in out, (preset, out)


def test_custom_category():
    cats = categories({"id": "coriander", "label": "香菜",
                       "keywords": [["coriander", "香菜"],
                                    ["cilantro", "香菜"], "香菜"]})
    out = render(with_item({"original": "GUACAMOLE", "zh": "牛油果酱",
                            "price": 14,
                            "ingredients": "avocado, coriander"}), cats)
    assert "【香菜】" in out


def test_preset_label_override_and_extra_keywords():
    cats = categories({"preset": "seafood", "label": "水产",
                       "keywords": [["jellyfish", "海蜇"]]})
    out = render(with_item({"original": "JELLYFISH SALAD",
                            "zh": "凉拌海蜇", "price": 16}), cats)
    assert "【水产·海蜇】" in out
    out = render(with_item({"original": "LOBSTER ROLL", "zh": "龙虾卷",
                            "price": 29}), cats)
    assert "【水产·龙虾】" in out


# --- config validation ---

def test_unknown_preset_errors():
    _, errors = load_config({"categories": [{"preset": "seafoood"}]})
    assert any("not a built-in preset" in e for e in errors)


def test_custom_category_without_keywords_errors():
    _, errors = load_config({"categories": [{"id": "coriander",
                                             "label": "香菜"}]})
    assert any("no keywords" in e for e in errors)


def test_custom_category_without_label_errors():
    _, errors = load_config({"categories": [{"id": "coriander",
                                             "keywords": ["香菜"]}]})
    assert any("label is required" in e for e in errors)


def test_duplicate_category_id_errors():
    _, errors = load_config({"categories": [{"preset": "seafood"},
                                            {"id": "seafood"}]})
    assert any("duplicated" in e for e in errors)


def test_unknown_config_key_errors():
    _, errors = load_config({"categores": []})
    assert any("unknown key" in e for e in errors)


def test_bad_keyword_entry_errors():
    _, errors = load_config({"categories": [
        {"id": "x", "label": "X", "keywords": [[123, "y"]]}]})
    assert any("keywords[0]" in e for e in errors)


# --- seafood preset (enabled via config) ---

def test_seafood_english_keyword():
    out = render(with_item({"original": "LOBSTER ROLL", "zh": "龙虾卷",
                            "price": 29}), SEAFOOD)
    assert "- LOBSTER ROLL 龙虾卷 29【海鲜·龙虾】" in out


def test_seafood_french_keyword():
    out = render(with_item({"original": "TATAKI DE SAUMON",
                            "zh": "塔塔", "price": 19}), SEAFOOD)
    assert "【海鲜·三文鱼】" in out


def test_seafood_french_accent_folded():
    out = render(with_item({"original": "CEVICHE DE SAINT-JACQUES",
                            "zh": "酸橘汁腌制", "price": 24}), SEAFOOD)
    assert "【海鲜·扇贝】" in out


def test_seafood_chinese_keyword():
    out = render(with_item({"original": "STEAMED SPECIAL", "zh": "清蒸鲈鱼",
                            "price": 32}), SEAFOOD)
    assert "【海鲜·鲈鱼】" in out


def test_seafood_in_ingredients_only():
    # SILKY EGGS: name hides the smoked trout; ingredients must catch it
    out = render(with_item({"original": "SILKY EGGS", "zh": "慢煮蛋",
                            "price": 22, "ingredients": "smoked trout"}),
                 SEAFOOD)
    assert "【海鲜·鳟鱼】" in out


def test_non_seafood_not_annotated():
    out = render(base_menu(), SEAFOOD)
    assert "【海鲜" not in out
    assert "- FIRE-GRILLED LAMB 火烤羊排 29" in out


def test_keyword_word_boundary_no_false_positive():
    # "fish" inside another word must not trigger
    found = detect_annotations({"original": "SELFFISH PLATTER",
                                "zh": "拼盘"}, SEAFOOD)
    assert found == []


def test_nothing_removed():
    menu = base_menu()
    menu["sections"][0]["items"].append(
        {"original": "LOBSTER ROLL", "zh": "龙虾卷", "price": 29})
    out = render(menu, SEAFOOD)
    assert "FIRE-GRILLED LAMB" in out and "LOBSTER ROLL" in out


# --- manual per-category override ---

def test_manual_override_false_beats_keyword():
    # 鱼香茄子 contains 鱼 but no fish
    out = render(with_item({"original": "YU XIANG EGGPLANT",
                            "zh": "鱼香茄子", "price": 12,
                            "annotate": {"seafood": False}}), SEAFOOD)
    assert "【海鲜" not in out


def test_manual_override_true_plain_label():
    out = render(with_item({"original": "CIOPPINO", "zh": "炖汤",
                            "price": 39,
                            "annotate": {"seafood": True}}), SEAFOOD)
    assert "【海鲜】" in out


def test_manual_override_detail_string():
    out = render(with_item({"original": "POKÉ HAWAIEN", "zh": "夏威夷盖饭",
                            "price": 29,
                            "annotate": {"seafood": "三文鱼"}}), SEAFOOD)
    assert "【海鲜·三文鱼】" in out


def test_override_one_category_leaves_other():
    cats = categories({"preset": "seafood"}, {"preset": "lactose"})
    out = render(with_item({"original": "LOBSTER MAC & CHEESE",
                            "zh": "龙虾芝士通心粉", "price": 34,
                            "annotate": {"seafood": False}}), cats)
    assert "【海鲜" not in out
    assert "【乳糖·芝士】" in out


def test_override_for_disabled_preset_ignored_not_error():
    # Menu carries a seafood override; config enables only lactose.
    # The override is ignored (menu reusable across personal configs).
    cats = categories({"preset": "lactose"})
    menu = with_item({"original": "POKÉ", "zh": "盖饭", "price": 29,
                      "annotate": {"seafood": "三文鱼"}})
    assert validate(menu, cats) == []
    assert "【海鲜" not in render(menu, cats)


def test_override_unknown_category_errors():
    menu = with_item({"original": "POKÉ", "zh": "盖饭", "price": 29,
                      "annotate": {"seafoood": True}})
    assert any("not a known category" in e
               for e in validate(menu, SEAFOOD))


def test_override_custom_category_needs_config():
    menu = with_item({"original": "GUACAMOLE", "zh": "牛油果酱",
                      "price": 14, "annotate": {"coriander": True}})
    assert any("not a known category" in e for e in validate(menu))
    cats = categories({"id": "coriander", "label": "香菜",
                       "keywords": ["香菜"]})
    assert validate(menu, cats) == []


def test_override_bad_value_errors():
    menu = with_item({"original": "POKÉ", "zh": "盖饭", "price": 29,
                      "annotate": {"seafood": 1}})
    assert any("must be true, false" in e for e in validate(menu, SEAFOOD))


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


def test_legacy_seafood_field_now_unknown_key():
    # The old built-in seafood fields are gone; they must fail loudly,
    # not be silently ignored.
    errors = validate(with_item({"original": "LAMB", "zh": "羊排",
                                 "price": 29, "seafood": True}))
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

def test_montecito_example_with_seafood_config():
    with open(EXAMPLE, encoding="utf-8") as f:
        menu = json.load(f)
    with open(EXAMPLE_CONFIG, encoding="utf-8") as f:
        cats, errors = load_config(json.load(f))
    assert errors == []
    assert validate(menu, cats) == []
    out = render(menu, cats)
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
    assert out.count("【海鲜") == 8


def test_montecito_example_without_config_no_annotations():
    with open(EXAMPLE, encoding="utf-8") as f:
        menu = json.load(f)
    assert validate(menu) == []
    out = render(menu)
    assert "【" not in out
    assert out.count("\n- ") == 32


def test_cli_render_and_check_with_config():
    r = subprocess.run([sys.executable, SCRIPT, "render", EXAMPLE,
                        "--config", EXAMPLE_CONFIG],
                       capture_output=True, text=True)
    assert r.returncode == 0
    assert "【海鲜·龙虾】" in r.stdout
    r = subprocess.run([sys.executable, SCRIPT, "check", EXAMPLE,
                        "--config", EXAMPLE_CONFIG],
                       capture_output=True, text=True)
    assert r.returncode == 0
    assert "PASS: 32 dishes, 8 annotations (海鲜 8)" in r.stdout


def test_cli_without_config_no_annotations():
    r = subprocess.run([sys.executable, SCRIPT, "render", EXAMPLE],
                       capture_output=True, text=True)
    assert r.returncode == 0
    assert "火烤羊排" in r.stdout
    assert "【" not in r.stdout


def test_cli_bad_config_exit_3(tmp_path):
    bad = tmp_path / "bad-config.json"
    bad.write_text(json.dumps({"categories": [{"preset": "seafoood"}]}),
                   encoding="utf-8")
    r = subprocess.run([sys.executable, SCRIPT, "render", EXAMPLE,
                        "--config", str(bad)],
                       capture_output=True, text=True)
    assert r.returncode == 3
    assert "FAIL" in r.stderr
    assert r.stdout == ""


def test_cli_invalid_input_exit_3(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(with_item({"zh": "羊排", "price": 29})),
                   encoding="utf-8")
    r = subprocess.run([sys.executable, SCRIPT, "render", str(bad)],
                       capture_output=True, text=True)
    assert r.returncode == 3
    assert "FAIL" in r.stderr
    assert r.stdout == ""
