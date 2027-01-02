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
    # 8 definite + Caesar implicit (anchovy) = 9
    assert out.count("【海鲜") == 9
    assert "【海鲜·可能含凤尾鱼，请确认】" in out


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
    assert "PASS: 32 dishes, 9 annotations (海鲜 9), none removed" \
        in r.stdout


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


# --- review fixes (Call2Claude PR #1 review) ---

def test_expected_count_mismatch_errors():
    menu = base_menu()
    menu["expected_count"] = 2
    assert any("expected_count is 2 but there are 1" in e
               for e in validate(menu))
    menu = base_menu()
    menu["sections"][0]["expected_count"] = 5
    assert any("expected_count is 5" in e for e in validate(menu))
    menu = base_menu()
    menu["expected_count"] = "1"
    assert any("non-negative integer" in e for e in validate(menu))


def test_pass_line_none_removed_only_when_declared():
    lines = check_report(base_menu(), SEAFOOD)
    assert "none removed" not in lines[-1]
    menu = base_menu()
    menu["expected_count"] = 1
    assert validate(menu) == []
    assert "none removed (expected_count matched)" \
        in check_report(menu, SEAFOOD)[-1]


def test_zh_must_contain_chinese():
    # X1: zh copied from original / English-only must fail
    errors = validate(with_item({"original": "GRILLED OCTOPUS",
                                 "zh": "GRILLED OCTOPUS", "price": 20}))
    assert any("缺中文" in e for e in errors)
    errors = validate(with_item({"original": "LAMB", "zh": "lamb chops",
                                 "price": 20}))
    assert any("缺中文" in e for e in errors)


def test_zh_exempt_brand_name():
    menu = with_item({"original": "COCA-COLA", "zh": "COCA-COLA",
                      "price": 5, "zh_exempt": True})
    assert validate(menu) == []
    menu["sections"][0]["items"][0]["zh_exempt"] = "yes"
    assert any("zh_exempt must be" in e for e in validate(menu))


def test_title_zh_must_contain_chinese():
    menu = base_menu()
    menu["sections"][0]["title_zh"] = "MAINS"
    assert any("title_zh 缺中文" in e for e in validate(menu))
    menu["sections"][0]["title_zh_exempt"] = True
    assert validate(menu) == []


def test_preset_id_plus_keywords_adds_not_replaces():
    # X2: {"id": "seafood", "keywords": [...]} keeps the preset list
    cats = categories({"id": "seafood",
                       "keywords": [["jellyfish", "海蜇"]]})
    out = render(with_item({"original": "GRILLED OCTOPUS",
                            "zh": "烤八爪", "price": 20}), cats)
    assert "【海鲜·章鱼】" in out
    out = render(with_item({"original": "JELLYFISH", "zh": "凉拌海蜇",
                            "price": 16}), cats)
    assert "【海鲜·海蜇】" in out


def test_compound_keywords():
    cases = [
        ("seafood", "SHELLFISH PLATTER", "贝类拼盘", "【海鲜·贝类】"),
        ("seafood", "SWORDFISH", "剑鱼", "【海鲜·剑鱼】"),
        ("seafood", "MONKFISH", "鮟鱇鱼", "【海鲜·鮟鱇鱼】"),
        ("seafood", "CRAWFISH BOIL", "小龙虾", "【海鲜·小龙虾】"),
        ("seafood", "CALAMARI", "炸鱿鱼", "【海鲜·鱿鱼】"),
        ("seafood", "NOIX DE ST-JACQUES", "扇贝", "【海鲜·扇贝】"),
        ("seafood", "GRILLED BASS", "烤鲈鱼", "【海鲜·鲈鱼】"),
        ("seafood", "LANGOUSTE GRILLEE", "烤龙虾", "【海鲜·龙虾】"),
        ("seafood", "SCAMPI", "蒜香鳌虾", "【海鲜·鳌虾】"),
        ("seafood", "SNAPPER", "鲷鱼", "【海鲜·鲷鱼】"),
        ("seafood", "HAKE", "鳕鱼", "【海鲜·鳕鱼】"),
        ("seafood", "STEAMED SPECIAL", "清蒸带子", "【海鲜·扇贝】"),
        ("seafood", "SPECIAL", "炒花枝", "【海鲜·鱿鱼】"),
        ("seafood", "SPECIAL", "红烧海参", "【海鲜·海参】"),
        ("seafood", "SPECIAL", "鳝鱼饭", "【海鲜·鳝鱼】"),
        ("seafood", "SPECIAL", "辣炒螺", "【海鲜·螺】"),
        ("seafood", "SPECIAL", "白灼蚬", "【海鲜·蚬】"),
        ("lactose", "CHEESECAKE", "芝士蛋糕", "【乳糖·芝士】"),
        ("lactose", "CHEESEBURGER", "汉堡", "【乳糖·芝士】"),
        ("lactose", "MILKSHAKE", "奶昔", "【乳糖·奶昔】"),
        ("gluten", "BREADCRUMBS", "面包糠", "【麸质·面包糠】"),
        ("gluten", "FLATBREAD", "面饼", "【麸质·面饼】"),
        ("soy", "SOYBEAN SOUP", "大豆汤", "【大豆】"),
    ]
    for preset, original, zh, label in cases:
        out = render(with_item({"original": original, "zh": zh,
                                "price": 10}),
                     categories({"preset": preset}))
        assert label in out, (preset, original, out)


def test_implicit_seafood_maybe_annotation():
    for original, zh in [("CAESAR SALAD", "凯撒沙拉"),
                         ("SALADE NICOISE", "尼斯沙拉"),
                         ("PAELLA", "西班牙饭"),
                         ("SPAGHETTI PUTTANESCA", "意面"),
                         ("VITELLO TONNATO", "小牛肉"),
                         ("TOM YUM SOUP", "冬阴功汤"),
                         ("KIMCHI STEW", "泡菜锅")]:
        out = render(with_item({"original": original, "zh": zh,
                                "price": 15}), SEAFOOD)
        assert "可能含" in out and "请确认" in out, (original, out)
    # definite ingredient beats the implicit guess
    out = render(with_item({"original": "TUNA NICOISE", "zh": "金枪鱼沙拉",
                            "price": 18}), SEAFOOD)
    assert "【海鲜·金枪鱼】" in out and "可能含" not in out


def test_false_positives_tightened():
    # œuf à la coque is a soft egg, not a cockle
    out = render(with_item({"original": "ŒUF À LA COQUE", "zh": "溏心蛋",
                            "price": 8}), SEAFOOD)
    assert "【海鲜" not in out
    for zh in ("贝果", "贝壳面", "贝夏梅酱意面"):
        out = render(with_item({"original": "SPECIAL", "zh": zh,
                                "price": 10}), SEAFOOD)
        assert "【海鲜" not in out, zh
    out = render(with_item({"original": "SPECIAL", "zh": "蟹味菇炒饭",
                            "price": 12}), SEAFOOD)
    assert "【海鲜" not in out
    # noix de saint-jacques: scallop for seafood, not walnut for nuts
    item = {"original": "NOIX DE SAINT-JACQUES", "zh": "扇贝",
            "price": 24}
    assert "【海鲜·扇贝】" in render(with_item(item), SEAFOOD)
    nuts = categories({"preset": "nuts"})
    assert "【坚果" not in render(with_item(item), nuts)
    # pain d'épices is gingerbread, not spicy; Chilean is not chile
    spicy = categories({"preset": "spicy"})
    out = render(with_item({"original": "PAIN D'ÉPICES", "zh": "姜饼",
                            "price": 6}), spicy)
    assert "【辣" not in out
    out = render(with_item({"original": "CHILEAN SEA BASS", "zh": "海鲈鱼",
                            "price": 32}), spicy)
    assert "【辣" not in out


def test_ligature_folding_oeuf():
    egg = categories({"preset": "egg"})
    out = render(with_item({"original": "ŒUFS BROUILLÉS", "zh": "炒蛋",
                            "price": 12}), egg)
    assert "【蛋】" in out


def test_price_trailing_zero_kept(tmp_path):
    menu_file = tmp_path / "menu.json"
    menu_file.write_text(
        '{"currency": "€", "sections": [{"title_zh": "主菜",'
        ' "title_original": "MAINS", "items": [{"original": "SOUP",'
        ' "zh": "汤", "price": 12.50}]}]}', encoding="utf-8")
    r = subprocess.run([sys.executable, SCRIPT, "render",
                        str(menu_file)], capture_output=True, text=True)
    assert r.returncode == 0
    assert "汤 12.50" in r.stdout


def test_control_characters_rejected():
    for field, item in [
            ("original", {"original": "LAMB\nCHOPS", "zh": "羊排",
                          "price": 20}),
            ("zh", {"original": "LAMB", "zh": "羊\n排", "price": 20}),
            ("note", {"original": "LAMB", "zh": "羊排", "price": 20,
                      "note": "a\tb"})]:
        errors = validate(with_item(item))
        assert any("control character" in e for e in errors), field
    menu = base_menu()
    menu["restaurant"] = "Test\nInjected"
    assert any("control character" in e for e in validate(menu))
    menu = base_menu()
    menu["sections"][0]["title_zh"] = "主\n菜"
    assert any("control character" in e for e in validate(menu))


def test_generic_keyword_last_across_languages():
    # original says generic FISH, zh names the species: species wins
    out = render(with_item({"original": "FISH OF THE DAY",
                            "zh": "香煎三文鱼", "price": 28}), SEAFOOD)
    assert "【海鲜·三文鱼】" in out
    out = render(with_item({"original": "POISSON DU JOUR",
                            "zh": "烤章鱼", "price": 26}), SEAFOOD)
    assert "【海鲜·章鱼】" in out


def test_price_text_dual_and_market():
    menu = with_item({"original": "HOUSE WINE", "zh": "餐酒",
                      "price_text": "杯 8 / 瓶 40"})
    assert validate(menu) == []
    assert "- HOUSE WINE 餐酒 杯 8 / 瓶 40" in render(menu)
    menu = with_item({"original": "LOBSTER", "zh": "龙虾",
                      "price_text": "时价"})
    assert validate(menu) == []
    assert "龙虾 时价" in render(menu)


def test_price_and_price_text_mutually_exclusive():
    menu = with_item({"original": "WINE", "zh": "酒", "price": 8,
                      "price_text": "杯 8"})
    assert any("both price and price_text" in e for e in validate(menu))
    menu = with_item({"original": "WINE", "zh": "酒",
                      "price_text": "  "})
    assert any("price_text must be" in e for e in validate(menu))


def test_keyword_folding_to_empty_errors():
    _, errors = load_config({"categories": [
        {"id": "x", "label": "X", "keywords": ["́"]}]})
    assert any("folds to nothing" in e for e in errors)


def test_renamed_preset_annotate_old_id_errors():
    cats = categories({"preset": "seafood", "id": "water",
                       "label": "水产"})
    menu = with_item({"original": "POKÉ", "zh": "盖饭", "price": 29,
                      "annotate": {"seafood": True}})
    errors = validate(menu, cats)
    assert any("renamed to 'water'" in e for e in errors)
    menu["sections"][0]["items"][0]["annotate"] = {"water": True}
    assert validate(menu, cats) == []


def test_duplicate_json_key_rejected(tmp_path):
    menu_file = tmp_path / "dup.json"
    menu_file.write_text(
        '{"currency": "€", "currency": "$", "sections": []}',
        encoding="utf-8")
    r = subprocess.run([sys.executable, SCRIPT, "render",
                        str(menu_file)], capture_output=True, text=True)
    assert r.returncode == 3
    assert "duplicate JSON key" in r.stderr
    assert r.stdout == ""


def test_cli_zh_not_chinese_exit_3(tmp_path):
    # X1 at CLI level
    menu_file = tmp_path / "x1.json"
    menu_file.write_text(json.dumps(with_item(
        {"original": "GRILLED OCTOPUS", "zh": "GRILLED OCTOPUS",
         "price": 20})), encoding="utf-8")
    r = subprocess.run([sys.executable, SCRIPT, "render",
                        str(menu_file)], capture_output=True, text=True)
    assert r.returncode == 3
    assert "缺中文" in r.stderr
    assert r.stdout == ""


# --- final-review fixes (Call2Claude, head 50674aa) ---

def two_section_menu():
    menu = base_menu()
    menu["sections"].append(
        {"title_zh": "甜品", "title_original": "DESSERTS",
         "items": [{"original": "BROWNIE", "zh": "布朗尼", "price": 12}]})
    return menu


def test_pass_line_partial_expected_count_not_none_removed():
    # P1: only section 1 declares; a dish deleted from section 3/2
    # must not pass under a whole-menu "none removed" claim.
    menu = two_section_menu()
    menu["sections"][0]["expected_count"] = 1
    assert validate(menu) == []
    last = check_report(menu, SEAFOOD)[-1]
    assert "none removed" not in last
    assert "1/2 sections" in last and "1 section(s) undeclared" in last


def test_pass_line_all_sections_declared_only_within_sections():
    # Q1: per-section counts alone cannot prove a whole section was
    # not deleted -- only a top-level expected_count may claim the
    # whole-menu "none removed (expected_count matched)".
    menu = two_section_menu()
    menu["sections"][0]["expected_count"] = 1
    menu["sections"][1]["expected_count"] = 1
    assert validate(menu) == []
    last = check_report(menu, SEAFOOD)[-1]
    assert "none removed (expected_count matched)" not in last
    assert "none removed within declared sections" in last
    assert "section count itself not verified" in last
    # Deleting a whole section still passes the remaining counts,
    # but the PASS line must not claim whole-menu none removed.
    del menu["sections"][1]
    assert validate(menu) == []
    last = check_report(menu, SEAFOOD)[-1]
    assert "none removed (expected_count matched)" not in last
    assert "section count itself not verified" in last
    # Top-level declaration is the only whole-menu proof.
    menu["expected_count"] = 1
    assert "none removed (expected_count matched)" \
        in check_report(menu, SEAFOOD)[-1]


def test_venice_not_nicoise_and_bar_phrases_and_crustace():
    # Q2: 威尼斯 (Venice) must not hit the 尼斯 implicit tier,
    # while 尼斯沙拉 still does.
    out = render(with_item({"original": "VENICE STYLE PASTA",
                            "zh": "威尼斯风味意面", "price": 20}),
                 SEAFOOD)
    assert "【海鲜" not in out, out
    for zh in ["尼斯沙拉", "尼斯式沙拉", "尼斯色拉"]:
        out = render(with_item({"original": "GREEN SALAD",
                                "zh": zh, "price": 20}), SEAFOOD)
        assert "可能含" in out, (zh, out)
    # 威尼斯沙拉/威尼斯式沙拉/威尼斯色拉 contain the 尼斯 keywords
    # as substrings; per-keyword 威尼斯 scrub keeps them unannotated,
    # while a real 尼斯沙拉 beside one still matches.
    for zh in ["威尼斯沙拉", "威尼斯式沙拉", "威尼斯色拉"]:
        out = render(with_item({"original": "GREEN SALAD",
                                "zh": zh, "price": 20}), SEAFOOD)
        assert "【海鲜" not in out, (zh, out)
    out = render(with_item({"original": "GREEN SALAD",
                            "zh": "威尼斯沙拉配尼斯沙拉", "price": 20}),
                 SEAFOOD)
    assert "可能含" in out, out
    # Q3: common bar preparations annotate; bare bar does not.
    for original in ["BAR GRILLÉ", "BAR EN CROÛTE DE SEL",
                     "BAR SAUVAGE", "BAR VAPEUR"]:
        out = render(with_item({"original": original, "zh": "招牌菜",
                                "price": 32}), SEAFOOD)
        assert "【海鲜·海鲈鱼】" in out, (original, out)
    out = render(with_item({"original": "BAR SNACKS", "zh": "酒吧小吃",
                            "price": 10}), SEAFOOD)
    assert "【海鲜" not in out, out
    # Q4: singular crustacé hits, not only crustacés.
    out = render(with_item({"original": "CRUSTACÉ DU JOUR",
                            "zh": "今日甲壳类", "price": 28}), SEAFOOD)
    assert "【海鲜·甲壳类】" in out, out


def test_definite_beats_implicit():
    # Generic definite words rank above the "可能含" tier.
    out = render(with_item({"original": "SEAFOOD PAELLA",
                            "zh": "海鲜饭", "price": 30}), SEAFOOD)
    assert "【海鲜】" in out and "可能含" not in out
    out = render(with_item({"original": "CAESAR SALAD",
                            "zh": "凯撒沙拉配虾", "price": 25}), SEAFOOD)
    assert "【海鲜·虾】" in out and "可能含" not in out


def test_implicit_french_and_chinese_names():
    for original, zh in [("SALADE CÉSAR", "沙拉"),
                         ("GREEN SALAD", "凯撒沙拉"),
                         ("GREEN SALAD", "尼斯沙拉"),
                         ("SPICY SOUP", "冬阴功汤"),
                         ("STEW", "泡菜锅"),
                         ("TAPENADE", "橄榄酱"),
                         ("PISSALADIÈRE", "洋葱派"),
                         ("PAD THAI", "炒河粉"),
                         ("LAKSA", "叻沙")]:
        out = render(with_item({"original": original, "zh": zh,
                                "price": 15}), SEAFOOD)
        assert "可能含" in out and "请确认" in out, (original, zh, out)


def test_more_false_positives_tightened():
    # 卡芒贝尔 Camembert, 螺旋面 fusilli, roe deer venison: no seafood
    for original, zh in [("CAMEMBERT ROTI", "烤卡芒贝尔"),
                         ("FUSILLI", "螺旋面"),
                         ("ROE DEER STEAK", "鹿肉排")]:
        out = render(with_item({"original": original, "zh": zh,
                                "price": 20}), SEAFOOD)
        assert "【海鲜" not in out, (original, out)
    # ...but a real 螺/贝 next to the false friend still annotates
    out = render(with_item({"original": "SPECIAL", "zh": "螺旋面配田螺",
                            "price": 18}), SEAFOOD)
    assert "【海鲜·螺】" in out


def test_scrub_is_per_keyword_not_global():
    # pain d'épices: not spicy, but it IS flour -> gluten still hits
    item = {"original": "PAIN D'ÉPICES", "zh": "姜饼", "price": 6}
    spicy = categories({"preset": "spicy"})
    assert "【辣" not in render(with_item(item), spicy)
    gluten = categories({"preset": "gluten"})
    assert "【麸质·面包】" in render(with_item(item), gluten)


def test_french_seafood_words_added():
    for original in ("BAR DE LIGNE", "BAR RÔTI", "CRUSTACÉS",
                     "COQUILLAGES", "LOTTE", "RAIE", "ROUGET",
                     "ENCORNET", "ÉCREVISSE", "ESPADON", "CATFISH",
                     "TILAPIA", "NOIX DE ST. JACQUES"):
        out = render(with_item({"original": original, "zh": "主菜",
                                "price": 28}), SEAFOOD)
        assert "【海鲜" in out, (original, out)
    # bare BAR stays unannotated (ambiguous)
    out = render(with_item({"original": "BAR SNACKS", "zh": "小吃",
                            "price": 9}), SEAFOOD)
    assert "【海鲜" not in out


def test_zh_exempt_listed_and_counted_in_check():
    menu = with_item({"original": "COCA-COLA", "zh": "COCA-COLA",
                      "price": 5, "zh_exempt": True})
    lines = check_report(menu, SEAFOOD)
    assert any("zh_exempt: COCA-COLA" in line for line in lines)
    assert any("1 dish(es) zh_exempt" in line for line in lines)
    # no exemptions -> no noise
    lines = check_report(base_menu(), SEAFOOD)
    assert not any("zh_exempt" in line for line in lines)


def test_config_keyword_detail_control_char_errors():
    _, errors = load_config({"categories": [
        {"id": "x", "label": "X", "keywords": [["foo", "a\nb"]]}]})
    assert any("detail contains" in e for e in errors)
    _, errors = load_config({"categories": [
        {"id": "x", "label": "X", "keywords": [["fo\no", "y"]]}]})
    assert any("keyword contains" in e for e in errors)


def test_specific_before_generic_detail():
    lactose = categories({"preset": "lactose"})
    out = render(with_item({"original": "ICE CREAM", "zh": "冰淇淋",
                            "price": 8}), lactose)
    assert "【乳糖·冰淇淋】" in out
    egg = categories({"preset": "egg"})
    out = render(with_item({"original": "SALAD", "zh": "蛋黄酱沙拉",
                            "price": 12}), egg)
    assert "【蛋·蛋黄酱】" in out


def test_usage_goes_to_stderr():
    r = subprocess.run([sys.executable, SCRIPT, "bogus"],
                       capture_output=True, text=True)
    assert r.returncode == 3
    assert r.stdout == ""
    assert "Usage" in r.stderr


def test_price_exponent_capped(tmp_path):
    for price in ("1e400", "1e-400"):
        menu_file = tmp_path / "big.json"
        menu_file.write_text(
            '{"currency": "€", "sections": [{"title_zh": "主菜",'
            ' "title_original": "MAINS", "items": [{"original": "SOUP",'
            f' "zh": "汤", "price": {price}' + '}]}]}',
            encoding="utf-8")
        r = subprocess.run([sys.executable, SCRIPT, "render",
                            str(menu_file)], capture_output=True,
                           text=True)
        assert r.returncode == 3, price
        assert "out of range" in r.stderr
        assert r.stdout == ""


def test_lone_surrogate_rejected_no_traceback(tmp_path):
    menu_file = tmp_path / "surr.json"
    menu_file.write_text(
        '{"currency": "€", "sections": [{"title_zh": "主菜",'
        ' "title_original": "MAINS", "items": [{"original": "SOUP",'
        ' "zh": "\\ud800汤", "price": 9}]}]}', encoding="utf-8")
    r = subprocess.run([sys.executable, SCRIPT, "render",
                        str(menu_file)], capture_output=True, text=True)
    assert r.returncode == 3
    assert "control character" in r.stderr
    assert "Traceback" not in r.stderr
    assert r.stdout == ""


def test_unicode_line_separators_rejected():
    for ch in ("\u2028", "\u2029", "\u0085"):
        errors = validate(with_item({"original": "LAMB",
                                     "zh": f"羊{ch}排", "price": 20}))
        assert any("control character" in e for e in errors), repr(ch)


def test_id_preset_mismatch_errors():
    _, errors = load_config({"categories": [
        {"id": "seafood", "preset": "lactose"}]})
    assert any("different preset" in e for e in errors)
    # renaming a preset to a non-preset id still works
    cats = categories({"preset": "lactose", "id": "dairy",
                       "label": "乳制品"})
    assert cats[0]["id"] == "dairy"


def test_noix_veau_muscade_not_walnut():
    nuts = categories({"preset": "nuts"})
    for original, zh in [("NOIX DE VEAU", "小牛肉"),
                         ("NOIX DE MUSCADE", "肉豆蔻")]:
        out = render(with_item({"original": original, "zh": zh,
                                "price": 26}), nuts)
        assert "【坚果" not in out, (original, out)
    # plain noix still walnut, even beside an excluded phrase
    out = render(with_item({"original": "SALADE AUX NOIX",
                            "zh": "核桃沙拉", "price": 14}), nuts)
    assert "【坚果·核桃】" in out
    out = render(with_item({"original": "NOIX DE COCO ET NOIX",
                            "zh": "椰子核桃", "price": 14}), nuts)
    assert "【坚果·核桃】" in out

def test_render_html_labels():
    from menu_translate import render_html
    m=base_menu(); m["sections"][0]["items"][0].update(image_url="https://example.com/a.jpg",image_source="official")
    h=render_html(m); assert "官方图" in h and "无图" in h
