#!/usr/bin/env python3
"""menu-translate: render a translated menu to the agreed standard format.

The standard (set by the user, 2027-01-01):
  1. List every dish, remove nothing. Dishes matching a configured
     annotation category are annotated in place, e.g. 【海鲜】 or
     【海鲜·三文鱼】, never dropped. Which categories to annotate is a
     personal preference (seafood, lactose, gluten, nuts, egg, soy,
     spicy, ...), so it is configuration, not built into the tool:
     with no config, nothing is annotated. See --config below.
  2. Every dish shows the original name next to the Chinese translation
     and the price: "- FIRE-GRILLED LAMB 火烤羊排 29".
  3. Section headings also pair Chinese with the original:
     "前菜 STARTERS", "主菜 MAIN COURSES".
  4. Clean format: grouped sections, one dish per list line.
  5. When asked about a restaurant / sent a restaurant photo, also check
     its Google rating and warn when it is below 4.0 (the `google_rating`
     field; this tool renders the warning, it does not look the rating up).
  6. Prices in the local currency.

Boundary: this tool does NOT translate and does NOT look up ratings.
The agent fills in the translation and the rating; the tool validates
the structure, applies the configured annotations, and renders the
standard format. A missing original name, Chinese translation or price
is an error -- never silently rendered half-empty. A side dish with no
printed price must say so explicitly with "price": null and is
annotated （未标价）.

Usage:
  python3 menu_translate.py render menu.json [--config config.json]
  python3 menu_translate.py check  menu.json [--config config.json]
  python3 menu_translate.py render -    # read menu JSON from stdin

config.json -- which annotation categories to enable (personal config;
no config = no annotations):
{
  "categories": [
    {"preset": "seafood"},                 // built-in keyword list
    {"id": "lactose"},                     // preset by id also works
    {"id": "coriander", "label": "香菜",   // custom category
     "keywords": [["coriander", "香菜"], ["cilantro", "香菜"], "香菜"]}
  ]
}
Built-in presets: seafood, lactose, gluten, nuts, egg, soy, spicy.
A preset entry may override "label" and add "keywords" (tried before
the preset's own, so personal specifics win the detail); naming a
preset by "id" plus "keywords" means preset PLUS the extra keywords,
never a replacement. Keywords are
strings or [keyword, detail] pairs; detail is the specific ingredient
shown after the label, 【海鲜·三文鱼】, or null for a plain 【海鲜】.
Latin keywords match on word boundaries after accent folding (an
optional trailing "s" is allowed, so "egg" matches "eggs"); CJK
keywords match as substrings. Order matters within a category: more
specific keywords first (sea bass before fish, 龙虾 before 虾).

menu.json:
{
  "restaurant": "Montecito",        // optional
  "currency": "€",                  // required, local currency symbol/code
  "google_rating": 4.5,             // optional; <4 renders a warning,
                                    // absent renders 未查 (checklist item)
  "expected_count": 32,             // optional; dish count counted from
                                    // the source menu -- mismatch is an
                                    // error. check only claims "none
                                    // removed" when this is declared or
                                    // every section declares its own;
                                    // partial declaration is reported
                                    // as such, never upgraded
  "sections": [
    {"title_zh": "前菜", "title_original": "STARTERS",
     "expected_count": 7,           // optional, per section
     "items": [
      {"original": "LOBSTER ROLL", "zh": "龙虾卷", "price": 29},
      {"original": "FIRE-GRILLED LAMB", "zh": "火烤羊排", "price": 29,
       "note": "香草奶油酱"},
      {"original": "MINI MAC & CHEESE", "zh": "迷你芝士通心粉",
       "price": null}
    ]}
  ]
}

Item fields: original (required), zh (required, must contain Chinese
and differ from original unless "zh_exempt": true for brand names --
check lists and counts every exemption, so it cannot pass silently),
price (number or explicit null) or price_text (string rendered as-is,
for glass/bottle dual prices or market price; exactly one of the two),
note (optional, rendered after the price), ingredients (optional, not
rendered, used for annotation detection), annotate (optional manual
override per category id: true forces the annotation, false suppresses
it, a string forces it with that detail, e.g. {"seafood": "三文鱼"}
-> 【海鲜·三文鱼】). Section title_zh likewise must contain Chinese
unless "title_zh_exempt": true. Unknown keys are errors, never
silently ignored -- a typo like "prcie" must not render a menu with
the price missing. An annotate id that is neither a preset nor a
configured category is an error (typo protection); a preset id that is
simply not enabled in the config is ignored, so one menu file works
with different personal configs -- unless that preset was renamed in
the config, which is an error pointing at the new id. Duplicate JSON
keys are errors. Text fields may not contain newlines/control chars.

Auto-detection scans original + zh + note + ingredients against each
enabled category's English / French / Chinese keywords. It is a safety
net, not ground truth: a false positive (e.g. 鱼香茄子, no fish) is
corrected with "annotate": {"seafood": false}, a miss with true or a
detail string.

Exit codes: 0 ok, 3 usage/input/IO error.
"""
import difflib
import json
import math
import re
import sys
import unicodedata
from decimal import Decimal

KNOWN_TOP_KEYS = {"restaurant", "currency", "google_rating", "sections",
                  "expected_count"}
KNOWN_SECTION_KEYS = {"title_zh", "title_original", "items",
                      "expected_count", "title_zh_exempt"}
KNOWN_ITEM_KEYS = {"original", "zh", "price", "price_text", "note",
                   "ingredients", "annotate", "zh_exempt", "image_url", "image_source"}
KNOWN_CONFIG_KEYS = {"categories"}
KNOWN_CATEGORY_KEYS = {"id", "preset", "label", "keywords"}

# Built-in annotation presets: id -> (label, [(keyword, detail), ...]).
# These are starting points for personal config, not rules of the tool:
# a category only annotates when the user's config enables it.
# Latin keywords match on word boundaries (after accent folding, so
# "saumon" also matches "SAUMON"); CJK keywords match as substrings.
# Order matters: more specific first (sea bass before bass/fish,
# saint-jacques before jacques-less fallbacks, 龙虾 before 虾).
PRESETS = {
    "seafood": ("海鲜", [
        # English specifics (shellfish included; compounds like
        # shellfish/swordfish need their own entries -- word-boundary
        # matching will not find "fish" inside them)
        ("sea bass", "海鲈鱼"), ("seabass", "海鲈鱼"), ("bass", "鲈鱼"),
        ("swordfish", "剑鱼"), ("monkfish", "鮟鱇鱼"),
        ("shellfish", "贝类"), ("crawfish", "小龙虾"),
        ("calamari", "鱿鱼"), ("lobster", "龙虾"),
        ("langoustine", "鳌虾"), ("crayfish", "小龙虾"),
        ("scampi", "鳌虾"), ("shrimp", "虾"), ("prawn", "虾"),
        ("crab", "蟹"), ("scallop", "扇贝"), ("oyster", "牡蛎"),
        ("mussel", "贻贝"), ("clam", "蛤"), ("squid", "鱿鱼"),
        ("octopus", "章鱼"), ("cuttlefish", "墨鱼"),
        ("anchovy", "凤尾鱼"), ("anchovies", "凤尾鱼"),
        ("sardine", "沙丁鱼"), ("mackerel", "鲭鱼"), ("salmon", "三文鱼"),
        ("tuna", "金枪鱼"), ("trout", "鳟鱼"), ("cod", "鳕鱼"),
        ("haddock", "黑线鳕"), ("pollock", "鳕鱼"), ("halibut", "比目鱼"),
        ("turbot", "多宝鱼"), ("bream", "鲷鱼"), ("sole", "鳎鱼"),
        ("snapper", "鲷鱼"), ("hake", "鳕鱼"), ("eel", "鳗鱼"),
        ("herring", "鲱鱼"), ("abalone", "鲍鱼"), ("conch", "海螺"),
        ("catfish", "鲶鱼"), ("tilapia", "罗非鱼"),
        ("whelk", "海螺"), ("caviar", "鱼子酱"), ("uni", "海胆"),
        ("roe", "鱼子"), ("cioppino", None), ("bouillabaisse", None),
        # French specifics
        ("saint-jacques", "扇贝"), ("saint jacques", "扇贝"),
        ("st-jacques", "扇贝"), ("st jacques", "扇贝"),
        ("st. jacques", "扇贝"), ("crustaces", "甲壳类"),
        ("crustace", "甲壳类"),
        ("coquillages", "贝类"), ("lotte", "鮟鱇鱼"), ("raie", "鳐鱼"),
        ("rouget", "红鲻鱼"), ("encornet", "鱿鱼"),
        ("ecrevisse", "小龙虾"), ("espadon", "剑鱼"),
        ("homard", "龙虾"), ("langouste", "龙虾"),
        ("langoustine", "鳌虾"), ("crevette", "虾"), ("gambas", "虾"),
        ("crabe", "蟹"), ("tourteau", "蟹"), ("huitre", "牡蛎"),
        ("moule", "贻贝"), ("palourde", "蛤"), ("coque", "蛤"),
        ("bulot", "海螺"), ("oursin", "海胆"), ("saumon", "三文鱼"),
        ("thon", "金枪鱼"), ("truite", "鳟鱼"), ("cabillaud", "鳕鱼"),
        ("lieu jaune", "鳕鱼"), ("merlu", "鳕鱼"), ("turbot", "多宝鱼"),
        ("dorade", "鲷鱼"), ("daurade", "鲷鱼"),
        ("filet de bar", "海鲈鱼"), ("loup de mer", "海鲈鱼"),
        # bare "bar" is ambiguous (a bar / a counter), phrases only
        ("bar de ligne", "海鲈鱼"), ("bar roti", "海鲈鱼"),
        ("bar grille", "海鲈鱼"), ("bar en croute de sel", "海鲈鱼"),
        ("bar sauvage", "海鲈鱼"), ("bar vapeur", "海鲈鱼"),
        ("bar poele", "海鲈鱼"), ("bar entier", "海鲈鱼"),
        ("poulpe", "章鱼"), ("calamar", "鱿鱼"), ("seiche", "墨鱼"),
        ("anchois", "凤尾鱼"), ("sardine", "沙丁鱼"),
        ("maquereau", "鲭鱼"), ("anguille", "鳗鱼"),
        ("caviar", "鱼子酱"), ("tarama", "鱼子"),
        # Chinese specifics (substring)
        ("龙虾", "龙虾"), ("扇贝", "扇贝"), ("带子", "扇贝"),
        ("牡蛎", "牡蛎"), ("生蚝", "牡蛎"), ("贻贝", "贻贝"),
        ("青口", "贻贝"), ("鲍鱼", "鲍鱼"), ("海胆", "海胆"),
        ("海参", "海参"), ("三文鱼", "三文鱼"), ("金枪鱼", "金枪鱼"),
        ("吞拿", "金枪鱼"), ("鳟鱼", "鳟鱼"), ("鲈鱼", "鲈鱼"),
        ("鳕鱼", "鳕鱼"), ("鱿鱼", "鱿鱼"), ("花枝", "鱿鱼"),
        ("章鱼", "章鱼"), ("八爪", "章鱼"), ("墨鱼", "墨鱼"),
        ("沙丁鱼", "沙丁鱼"), ("凤尾鱼", "凤尾鱼"), ("鳗鱼", "鳗鱼"),
        ("鳝", "鳝鱼"), ("鱼子", "鱼子"), ("蛤蜊", "蛤"),
        ("蛏子", "蛏"), ("海螺", "海螺"), ("螃蟹", "蟹"),
        ("虾仁", "虾"), ("大虾", "虾"), ("明虾", "虾"),
        ("皮皮虾", "虾"), ("蚬", "蚬"), ("螺", "螺"),
        # Generic words after the specifics, across all languages, so
        # a specific ingredient in any language wins the detail over
        # fish/鱼 etc. -- but BEFORE the implicit tier below: a dish
        # that definitely says seafood/虾 (SEAFOOD PAELLA, 凯撒沙拉配虾)
        # must not be downgraded to "可能含…，请确认".
        ("fruits de mer", None), ("seafood", None), ("poisson", "鱼"),
        ("fish", "鱼"), ("海鲜", None), ("鱼", "鱼"), ("虾", "虾"),
        ("蟹", "蟹"), ("贝", "贝"), ("蚝", "牡蛎"), ("蛤", "蛤"),
        # Implicit LAST: classic dishes that usually contain seafood
        # even when the name does not say so -- annotated as
        # "可能含…，请确认", distinct from a definite match. Any
        # definite specific or generic word above wins over these.
        ("caesar", "可能含凤尾鱼，请确认"),
        ("cesar", "可能含凤尾鱼，请确认"),  # SALADE CÉSAR folds to cesar
        ("凯撒", "可能含凤尾鱼，请确认"),
        ("nicoise", "可能含金枪鱼/凤尾鱼，请确认"),
        # bare 尼斯 would hit 威尼斯 (Venice); require 沙拉
        ("尼斯沙拉", "可能含金枪鱼/凤尾鱼，请确认"),
        ("尼斯式沙拉", "可能含金枪鱼/凤尾鱼，请确认"),
        ("尼斯色拉", "可能含金枪鱼/凤尾鱼，请确认"),
        ("paella", "可能含海鲜，请确认"),
        ("puttanesca", "可能含凤尾鱼，请确认"),
        ("tonnato", "可能含金枪鱼，请确认"),
        ("tom yum", "可能含虾，请确认"),
        ("冬阴功", "可能含虾，请确认"),
        ("kimchi", "可能含虾酱，请确认"),
        ("泡菜", "可能含虾酱，请确认"),
        ("tapenade", "可能含凤尾鱼，请确认"),
        ("pissaladiere", "可能含凤尾鱼，请确认"),
        ("pad thai", "可能含虾，请确认"),
        ("laksa", "可能含虾，请确认"),
    ]),
    "lactose": ("乳糖", [
        # English (common cheeses included; "butter" also hits peanut
        # butter -- override per dish if that matters)
        ("lactose", None), ("ice cream", "冰淇淋"),
        ("buttermilk", "酪乳"), ("milk", "牛奶"),
        ("cream", "奶油"), ("butter", "黄油"), ("cheese", "芝士"),
        ("cheddar", "切达芝士"), ("mozzarella", "马苏里拉"),
        ("parmesan", "帕玛森"), ("burrata", "布拉塔"),
        ("ricotta", "乳清奶酪"), ("stracciatella", "丝翠奇亚特拉"),
        ("mascarpone", "马斯卡彭"), ("feta", "菲达芝士"),
        ("brie", "布里芝士"), ("camembert", "卡芒贝尔"),
        ("gruyere", "格鲁耶尔"), ("comte", "孔泰芝士"),
        ("paneer", "印度奶酪"), ("yogurt", "酸奶"), ("yoghurt", "酸奶"),
        ("whey", "乳清"), ("ghee", "酥油"), ("custard", "蛋奶冻"),
        ("cheesecake", "芝士"),
        ("cheeseburger", "芝士"), ("milkshake", "奶昔"),
        # French
        ("lactose", None), ("lait", "牛奶"), ("creme", "奶油"),
        ("beurre", "黄油"), ("fromage", "芝士"), ("yaourt", "酸奶"),
        ("lactoserum", "乳清"),
        # Chinese (compounds only: bare 奶/乳 would hit 椰奶/豆腐乳)
        ("乳糖", None), ("牛奶", "牛奶"), ("羊奶", "羊奶"),
        ("奶油", "奶油"), ("黄油", "黄油"), ("芝士", "芝士"),
        ("奶酪", "奶酪"), ("酸奶", "酸奶"), ("炼乳", "炼乳"),
        ("奶粉", "奶粉"), ("乳清", "乳清"), ("酥油", "酥油"),
        ("卡芒贝尔", "卡芒贝尔"),
        ("布拉塔", "布拉塔"), ("马苏里拉", "马苏里拉"),
        ("帕玛森", "帕玛森"),
    ]),
    "gluten": ("麸质", [
        # English (common pasta shapes included)
        ("gluten", None), ("wheat", "小麦"), ("flour", "面粉"),
        ("bread", "面包"), ("pasta", "意面"), ("spaghetti", "意面"),
        ("tagliatelle", "意面"), ("linguine", "意面"),
        ("fettuccine", "意面"), ("rigatoni", "意面"), ("penne", "意面"),
        ("fusilli", "意面"), ("macaroni", "通心粉"), ("gnocchi", "意式面疙瘩"),
        ("fagottini", "意式饺子"), ("ravioli", "意式饺子"),
        ("tortellini", "意式饺子"), ("lasagna", "千层面"),
        ("lasagne", "千层面"), ("pizza", "披萨"), ("noodle", "面条"),
        ("barley", "大麦"), ("rye", "黑麦"), ("semolina", "粗面粉"),
        ("couscous", "古斯米"), ("bulgur", "布格麦"), ("spelt", "斯佩耳特小麦"),
        ("bun", "面包"), ("baguette", "法棍"), ("croissant", "可颂"),
        ("breadcrumbs", "面包糠"), ("breadcrumb", "面包糠"),
        ("flatbread", "面饼"),
        # French
        ("gluten", None), ("ble", "小麦"), ("farine", "面粉"),
        ("pain", "面包"), ("pates", "意面"), ("orge", "大麦"),
        ("seigle", "黑麦"), ("semoule", "粗面粉"),
        # Chinese (compounds only: bare 面 would hit too much)
        ("麸质", None), ("小麦", "小麦"), ("面粉", "面粉"),
        ("面包", "面包"), ("面条", "面条"), ("拉面", "拉面"),
        ("意面", "意面"), ("拌面", "拌面"), ("汤面", "汤面"),
        ("炒面", "炒面"), ("面饼", "面饼"), ("面皮", "面皮"),
        ("通心粉", "通心粉"), ("饺子", "饺子"), ("馄饨", "馄饨"),
        ("馒头", "馒头"), ("包子", "包子"), ("披萨", "披萨"),
        ("大麦", "大麦"), ("黑麦", "黑麦"),
    ]),
    "nuts": ("坚果", [
        # English (peanut included -- commonly grouped with nuts for
        # avoidance; remove via custom config if unwanted)
        ("almond", "杏仁"), ("walnut", "核桃"), ("hazelnut", "榛子"),
        ("cashew", "腰果"), ("pistachio", "开心果"), ("pecan", "碧根果"),
        ("macadamia", "夏威夷果"), ("chestnut", "栗子"),
        ("peanut", "花生"), ("pine nut", "松子"), ("nut", None),
        # French ("noix" is walnut, but also in "noix de coco" coconut
        # and "noix de cajou" cashew -- cajou first so its detail wins)
        ("amande", "杏仁"), ("noisette", "榛子"), ("cajou", "腰果"),
        ("pistache", "开心果"), ("pecan", "碧根果"),
        ("chataigne", "栗子"), ("arachide", "花生"),
        ("cacahuete", "花生"), ("pignon", "松子"), ("noix", "核桃"),
        # Chinese
        ("坚果", None), ("杏仁", "杏仁"), ("核桃", "核桃"),
        ("榛子", "榛子"), ("腰果", "腰果"), ("开心果", "开心果"),
        ("碧根果", "碧根果"), ("夏威夷果", "夏威夷果"),
        ("板栗", "栗子"), ("栗子", "栗子"), ("花生", "花生"),
        ("松子", "松子"),
    ]),
    "egg": ("蛋", [
        ("mayonnaise", "蛋黄酱"), ("mayo", "蛋黄酱"),
        ("omelette", "煎蛋卷"), ("omelet", "煎蛋卷"),
        ("meringue", "蛋白霜"), ("aioli", "蒜泥蛋黄酱"),
        ("hollandaise", "荷兰酱"), ("egg", None),
        # French
        ("mayonnaise", "蛋黄酱"), ("omelette", "煎蛋卷"),
        ("meringue", "蛋白霜"), ("aioli", "蒜泥蛋黄酱"),
        ("oeuf", None),
        # Chinese (bare 蛋 last; 蛋糕/蛋挞 do contain egg; 蛋黄酱 before
        # 蛋黄 or the substring match never reaches the longer word)
        ("蛋黄酱", "蛋黄酱"), ("鸡蛋", "鸡蛋"), ("蛋黄", "蛋黄"),
        ("蛋白", "蛋白"), ("蛋液", "蛋液"), ("蛋", None),
    ]),
    "soy": ("大豆", [
        ("soybean", "大豆"), ("soy", None), ("soya", None),
        ("tofu", "豆腐"),
        ("edamame", "毛豆"), ("tempeh", "天贝"), ("miso", "味噌"),
        ("tamari", "酱油"),
        # French
        ("soja", None), ("tofu", "豆腐"), ("miso", "味噌"),
        # Chinese (compounds only: bare 豆 would hit 土豆/豆角/红豆)
        ("大豆", None), ("黄豆", "黄豆"), ("豆腐", "豆腐"),
        ("毛豆", "毛豆"), ("味噌", "味噌"), ("酱油", "酱油"),
        ("豆浆", "豆浆"), ("豆干", "豆干"), ("腐竹", "腐竹"),
        ("豆皮", "豆皮"), ("豆豉", "豆豉"),
    ]),
    "spicy": ("辣", [
        ("spicy", None), ("chili", "辣椒"), ("chilli", "辣椒"),
        ("chile", "辣椒"), ("jalapeno", "墨西哥辣椒"),
        ("habanero", "哈瓦那辣椒"), ("sriracha", "是拉差辣酱"),
        ("harissa", "哈里萨辣酱"), ("gochujang", "韩式辣酱"),
        ("kimchi", "泡菜"), ("wasabi", "芥末"),
        # French
        ("piment", "辣椒"), ("piquant", None), ("epice", None),
        # Chinese (胡椒 black pepper deliberately excluded)
        ("辣椒", "辣椒"), ("麻辣", "麻辣"), ("香辣", "香辣"),
        ("泡椒", "泡椒"), ("芥末", "芥末"), ("山葵", "山葵"),
        ("辣", None),
    ]),
}


def _fold(text):
    """Lowercase + strip accents for keyword matching.

    Ligatures fold to their letters (œ->oe, æ->ae) so "ŒUF" matches
    the keyword "oeuf"; curly apostrophes fold to straight ones.
    """
    text = text.casefold().replace("œ", "oe").replace("æ", "ae") \
        .replace("’", "'").replace("‘", "'")
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c))


# Keyword -> phrases scrubbed from the haystack for THAT keyword only
# (folded forms): they contain the keyword but are not that ingredient
# (蟹味菇 is a mushroom, 贝果 a bagel, 卡芒贝尔 Camembert, 螺旋面 fusilli,
# 威尼斯沙拉 Venice not Nice, roe deer is venison, pain d'épices
# gingerbread, œuf à la coque a
# soft egg, "noix de saint-jacques" a scallop not a walnut). Scrubbing
# per keyword -- not globally -- keeps other categories working on
# the same dish: pain d'épices still matches gluten's "pain" (it is
# flour), and noix de saint-jacques still matches seafood's scallop.
_KEYWORD_EXCLUSIONS = {
    "noix": ["noix de saint", "noix de st", "noix de coco",
             "noix de veau", "noix de muscade"],
    "coque": ["a la coque"],
    "epice": ["pain d'epice"],
    "roe": ["roe deer"],
    "蟹": ["蟹味菇"],
    "贝": ["贝果", "贝壳面", "贝夏梅酱", "贝夏梅", "卡芒贝尔"],
    "螺": ["螺旋面", "螺旋藻"],
    # 威尼斯沙拉/威尼斯式沙拉 contain 尼斯沙拉/尼斯式沙拉 as a
    # substring; scrubbing 威尼斯 for these keywords only leaves a
    # real 尼斯沙拉 elsewhere in the same dish still matching.
    "尼斯沙拉": ["威尼斯"],
    "尼斯式沙拉": ["威尼斯"],
    "尼斯色拉": ["威尼斯"],
}


def _unknown_key_errors(obj, known, where):
    errors = []
    for k in obj:
        if k in known:
            continue
        hint = ""
        if isinstance(k, str):
            close = difflib.get_close_matches(k, sorted(known), n=1,
                                              cutoff=0.6)
            if close:
                hint = f" -- did you mean {close[0]!r}?"
        errors.append(f"{where} has unknown key {k!r} "
                      f"(known: {', '.join(sorted(known))}){hint} "
                      f"refusing to ignore it")
    return errors


def _parse_keywords(raw, where, errors):
    """Config keywords -> [(keyword, detail)]; append problems to errors."""
    keywords = []
    if not isinstance(raw, list) or not raw:
        errors.append(f"{where}.keywords must be a non-empty list of "
                      f"strings or [keyword, detail] pairs, got {raw!r}")
        return keywords
    for i, entry in enumerate(raw):
        if isinstance(entry, str) and entry.strip():
            keyword, detail = entry.strip(), None
        elif (isinstance(entry, list) and len(entry) == 2
              and isinstance(entry[0], str) and entry[0].strip()
              and (entry[1] is None
                   or (isinstance(entry[1], str) and entry[1].strip()))):
            keyword = entry[0].strip()
            detail = entry[1].strip() if isinstance(entry[1], str) else None
        else:
            errors.append(f"{where}.keywords[{i}] must be a string or "
                          f"[keyword, detail-or-null], got {entry!r}")
            continue
        if not any(c.isalnum() for c in _fold(keyword)):
            # e.g. a lone combining accent folds to nothing; an empty
            # keyword would build a regex matching every dish.
            errors.append(f"{where}.keywords[{i}] {keyword!r} folds to "
                          f"nothing matchable (no letters/digits)")
            continue
        # Keyword/detail are rendered (detail inside 【label·detail】):
        # a newline in either would split one dish over two lines.
        bad = False
        for what, text in (("keyword", keyword), ("detail", detail)):
            if text is not None and _has_control(text):
                errors.append(f"{where}.keywords[{i}] {what} contains "
                              f"a newline/control character: {text!r}")
                bad = True
        if bad:
            continue
        keywords.append((keyword, detail))
    return keywords


def load_config(config):
    """Parse a config dict -> (categories, errors).

    Each category: {"id", "label", "keywords": [(keyword, detail)]}.
    config None means no config: no categories, nothing annotated.
    """
    if config is None:
        return [], []
    errors = []
    if not isinstance(config, dict):
        return [], [f"config must be a JSON object, "
                    f"got {type(config).__name__}"]
    errors.extend(_unknown_key_errors(config, KNOWN_CONFIG_KEYS, "config"))
    raw_categories = config.get("categories")
    if not isinstance(raw_categories, list):
        errors.append("config.categories must be a list (use [] or omit "
                      "--config entirely for no annotations)")
        return [], errors
    categories = []
    seen_ids = set()
    for ci, entry in enumerate(raw_categories):
        where = f"config.categories[{ci}]"
        if not isinstance(entry, dict):
            errors.append(f"{where} is not an object: {entry!r}")
            continue
        errors.extend(_unknown_key_errors(entry, KNOWN_CATEGORY_KEYS,
                                          where))
        preset_name = entry.get("preset")
        cat_id = entry.get("id")
        if preset_name is not None and not isinstance(preset_name, str):
            errors.append(f"{where}.preset is not a string: "
                          f"{preset_name!r}")
            continue
        if cat_id is not None and (not isinstance(cat_id, str)
                                   or not cat_id.strip()):
            errors.append(f"{where}.id must be a non-empty string, "
                          f"got {cat_id!r}")
            continue
        cat_id = cat_id.strip() if isinstance(cat_id, str) else None
        # {"preset": "seafood"} and {"id": "seafood"} both enable the
        # preset; an explicit id may rename it (e.g. two seafood-like
        # categories with different labels). {"id": "seafood",
        # "keywords": [...]} is the preset PLUS extra keywords, never
        # a silent replacement of the preset list.
        if preset_name is None and cat_id in PRESETS:
            preset_name = cat_id
        elif preset_name is not None and cat_id in PRESETS \
                and cat_id != preset_name:
            # {"id": "seafood", "preset": "lactose"} would build a
            # lactose category answering to "seafood" -- annotate
            # overrides and labels would silently mean the wrong thing.
            errors.append(f"{where}.id {cat_id!r} is a different preset "
                          f"than {where}.preset {preset_name!r} -- "
                          f"rename the category to a non-preset id or "
                          f"drop the preset")
            continue
        preset_label = preset_keywords = None
        if preset_name is not None:
            if preset_name not in PRESETS:
                errors.append(f"{where}.preset {preset_name!r} is not a "
                              f"built-in preset (presets: "
                              f"{', '.join(sorted(PRESETS))})")
                continue
            preset_label, preset_keywords = PRESETS[preset_name]
            if cat_id is None:
                cat_id = preset_name
        if cat_id is None:
            errors.append(f"{where} needs an \"id\" (custom category) or "
                          f"a \"preset\" (built-in: "
                          f"{', '.join(sorted(PRESETS))})")
            continue
        if cat_id in seen_ids:
            errors.append(f"{where}.id {cat_id!r} is duplicated in the "
                          f"config")
            continue
        label = entry.get("label", preset_label)
        _check_text(errors, f"{where}.label", label)
        if not isinstance(label, str) or not label.strip():
            errors.append(f"{where}.label is required for a custom "
                          f"category (the 【label】 text), got {label!r}")
            continue
        keywords = []
        if "keywords" in entry:
            # Personal keywords first: they win the detail over preset
            # keywords for the same dish.
            keywords.extend(_parse_keywords(entry["keywords"], where,
                                            errors))
        if preset_keywords:
            keywords.extend(preset_keywords)
        if not keywords:
            errors.append(f"{where} ({cat_id!r}) has no keywords: give "
                          f"\"keywords\" or use a preset (presets: "
                          f"{', '.join(sorted(PRESETS))})")
            continue
        seen_ids.add(cat_id)
        categories.append({"id": cat_id, "label": label.strip(),
                           "keywords": keywords, "preset": preset_name})
    return categories, errors


def detect_annotations(item, categories):
    """Return [(category, detail_or_None, matched_keyword_or_None)].

    One entry per enabled category the dish matches, in config order.
    Manual per-item overrides win over auto-detection:
    annotate {id: "三文鱼"} forces with that detail, {id: true} forces
    a plain label, {id: false} suppresses. Overrides for categories
    that are not enabled are ignored here (validate() rejects ids that
    are neither presets nor configured, as typo protection).
    """
    overrides = item.get("annotate") or {}
    haystack = None
    found = []
    for category in categories:
        override = overrides.get(category["id"])
        if isinstance(override, str) and override.strip():
            found.append((category, override.strip(), None))
            continue
        if override is True:
            found.append((category, None, None))
            continue
        if override is False:
            continue
        if haystack is None:
            haystack = _fold(" ".join(
                str(item.get(k, "")) for k in ("original", "zh", "note",
                                               "ingredients")))
        for keyword, kw_detail in category["keywords"]:
            kw = _fold(keyword).strip()
            if not kw:
                continue
            # Scrub this keyword's false-friend phrases from a copy,
            # so other keywords/categories still see the full text
            # (and a second, real occurrence still matches).
            hay = haystack
            for phrase in _KEYWORD_EXCLUSIONS.get(kw, ()):
                hay = hay.replace(phrase, " ")
            if kw.isascii():
                matched = re.search(
                    r"(?<![a-z])" + re.escape(kw) + r"s?(?![a-z])",
                    hay)
            else:
                matched = kw in hay
            if matched:
                found.append((category, kw_detail, keyword))
                break
    return found


def _annotation_label(category, detail):
    if detail and detail != category["label"]:
        return f"【{category['label']}·{detail}】"
    return f"【{category['label']}】"


_HAN_RE = re.compile(r"[一-鿿㐀-䶿]")


def _has_control(text):
    # C0/C1-ish controls, DEL, Unicode line/paragraph separators and
    # NEL (all render as line breaks), and lone surrogates (from JSON
    # "\ud800"), which would crash UTF-8 output with a traceback.
    return any(ord(c) < 32 or ord(c) == 127
               or ord(c) in (0x85, 0x2028, 0x2029)
               or 0xD800 <= ord(c) <= 0xDFFF for c in text)


def _check_text(errors, where, value):
    if isinstance(value, str) and _has_control(value):
        errors.append(f"{where} contains a newline/control character: "
                      f"{value!r}")


def _check_chinese(errors, where, zh, original, exempt):
    """zh must actually be Chinese, not a copy of the original."""
    if not isinstance(zh, str) or not zh.strip() or exempt:
        return
    if not _HAN_RE.search(zh):
        errors.append(f"{where} 缺中文 (no Chinese characters): {zh!r} "
                      f"-- translate it, or set the exempt flag for a "
                      f"brand name kept as-is")
    elif isinstance(original, str) \
            and zh.strip().casefold() == original.strip().casefold():
        errors.append(f"{where} is identical to the original: {zh!r} "
                      f"-- translate it, or set the exempt flag for a "
                      f"brand name kept as-is")


def _check_expected_count(errors, where, value, actual):
    if value is None:
        return
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        errors.append(f"{where}.expected_count must be a non-negative "
                      f"integer, got {value!r}")
    elif value != actual:
        errors.append(f"{where}.expected_count is {value} but there "
                      f"are {actual} dishes -- a dish was dropped or "
                      f"added vs the source menu")


def _is_number(v):
    return isinstance(v, (int, float, Decimal)) \
        and not isinstance(v, bool) \
        and (not isinstance(v, float) or math.isfinite(v)) \
        and (not isinstance(v, Decimal) or v.is_finite())


def validate(menu, categories=()):
    """Return list of error strings (empty = valid).

    categories is the enabled annotation categories from load_config;
    it only affects annotate-override id checking.
    """
    errors = []
    if not isinstance(menu, dict):
        return [f"menu must be a JSON object, got {type(menu).__name__}"]
    errors.extend(_unknown_key_errors(menu, KNOWN_TOP_KEYS, "menu"))
    if "restaurant" in menu and not isinstance(menu["restaurant"], str):
        errors.append(f"restaurant is not a string: {menu['restaurant']!r}")
    _check_text(errors, "restaurant", menu.get("restaurant"))
    currency = menu.get("currency")
    if not isinstance(currency, str) or not currency.strip():
        errors.append("currency is required (local currency symbol/code, "
                      f"e.g. '€' or 'EUR'), got {currency!r}")
    _check_text(errors, "currency", currency)
    if "google_rating" in menu and menu["google_rating"] is not None:
        r = menu["google_rating"]
        if not _is_number(r) or not (0 <= float(r) <= 5):
            errors.append(f"google_rating must be a number 0-5, got {r!r}")
    known_category_ids = set(PRESETS) | {c["id"] for c in categories}
    enabled_ids = {c["id"] for c in categories}
    renamed_from = {c["preset"]: c["id"] for c in categories
                    if c.get("preset") and c["preset"] != c["id"]}
    sections = menu.get("sections")
    if not isinstance(sections, list) or not sections:
        errors.append("sections must be a non-empty list")
        return errors
    total_items = sum(len(s["items"]) for s in sections
                      if isinstance(s, dict)
                      and isinstance(s.get("items"), list))
    _check_expected_count(errors, "menu", menu.get("expected_count"),
                          total_items)
    for si, section in enumerate(sections):
        where = f"sections[{si}]"
        if not isinstance(section, dict):
            errors.append(f"{where} is not an object: {section!r}")
            continue
        errors.extend(_unknown_key_errors(section, KNOWN_SECTION_KEYS,
                                          where))
        for field in ("title_zh", "title_original"):
            v = section.get(field)
            if not isinstance(v, str) or not v.strip():
                errors.append(f"{where}.{field} is required (section "
                              f"headings pair Chinese with the original), "
                              f"got {v!r}")
            _check_text(errors, f"{where}.{field}", v)
        title_exempt = section.get("title_zh_exempt", False)
        if not isinstance(title_exempt, bool):
            errors.append(f"{where}.title_zh_exempt must be true/false, "
                          f"got {title_exempt!r}")
            title_exempt = False
        _check_chinese(errors, f"{where}.title_zh",
                       section.get("title_zh"),
                       section.get("title_original"), title_exempt)
        items = section.get("items")
        if not isinstance(items, list) or not items:
            errors.append(f"{where}.items must be a non-empty list")
            continue
        _check_expected_count(errors, where,
                              section.get("expected_count"), len(items))
        for ii, item in enumerate(items):
            iwhere = f"{where}.items[{ii}]"
            if not isinstance(item, dict):
                errors.append(f"{iwhere} is not an object: {item!r}")
                continue
            errors.extend(_unknown_key_errors(item, KNOWN_ITEM_KEYS,
                                              iwhere))
            for field in ("original", "zh"):
                v = item.get(field)
                if not isinstance(v, str) or not v.strip():
                    errors.append(f"{iwhere}.{field} is required "
                                  f"(every dish shows original + Chinese), "
                                  f"got {v!r}")
                _check_text(errors, f"{iwhere}.{field}", v)
            zh_exempt = item.get("zh_exempt", False)
            if not isinstance(zh_exempt, bool):
                errors.append(f"{iwhere}.zh_exempt must be true/false, "
                              f"got {zh_exempt!r}")
                zh_exempt = False
            _check_chinese(errors, f"{iwhere}.zh", item.get("zh"),
                           item.get("original"), zh_exempt)
            if "price" in item and "price_text" in item:
                errors.append(f"{iwhere} has both price and price_text "
                              f"-- give exactly one")
            elif "price" not in item and "price_text" not in item:
                errors.append(f"{iwhere}.price is required (use explicit "
                              f"null for a dish with no printed price, or "
                              f"price_text for dual/market prices)")
            elif "price_text" in item:
                v = item["price_text"]
                if not isinstance(v, str) or not v.strip():
                    errors.append(f"{iwhere}.price_text must be a "
                                  f"non-empty string, got {v!r}")
                _check_text(errors, f"{iwhere}.price_text", v)
            elif item["price"] is not None:
                if not _is_number(item["price"]):
                    errors.append(f"{iwhere}.price is not a number: "
                                  f"{item['price']!r}")
                elif float(item["price"]) < 0:
                    errors.append(f"{iwhere}.price is negative: "
                                  f"{item['price']!r}")
                else:
                    # Cap the magnitude: 1e400 would render 401 digits
                    # (and a bigger exponent could exhaust memory);
                    # 1e-400 renders just as long after the point.
                    d = item["price"] if isinstance(item["price"],
                                                    Decimal) \
                        else Decimal(str(item["price"]))
                    if d and not -6 <= d.adjusted() <= 9:
                        errors.append(
                            f"{iwhere}.price {item['price']!r} is out "
                            f"of range for a menu price (exponent cap: "
                            f"under 10^10, no smaller than 10^-6)")
            for field in ("note", "ingredients"):
                if field in item and not isinstance(item[field], str):
                    errors.append(f"{iwhere}.{field} is not a string: "
                                  f"{item[field]!r}")
                _check_text(errors, f"{iwhere}.{field}", item.get(field))
            if "image_url" in item:
                v=item["image_url"]
                if not isinstance(v,str) or not v.startswith("https://") or any(c.isspace() for c in v) or len(v)<=8:
                    errors.append(f"{iwhere}.image_url must be http(s) URL")
                if item.get("image_source") not in ("official","restaurant","similar"):
                    errors.append(f"{iwhere}.image_source must be official/restaurant/similar when image_url given")
            elif "image_source" in item:
                errors.append(f"{iwhere}.image_source without image_url")
            if "annotate" in item:
                overrides = item["annotate"]
                if not isinstance(overrides, dict):
                    errors.append(f"{iwhere}.annotate must be an object "
                                  f"mapping category id to true/false/"
                                  f"detail string, got {overrides!r}")
                else:
                    for cat_id, value in overrides.items():
                        if cat_id in renamed_from \
                                and cat_id not in enabled_ids:
                            errors.append(
                                f"{iwhere}.annotate key {cat_id!r} is a "
                                f"preset renamed to "
                                f"{renamed_from[cat_id]!r} in the config "
                                f"-- use the new id, the old one would "
                                f"be silently ignored")
                        elif cat_id not in known_category_ids:
                            errors.append(
                                f"{iwhere}.annotate key {cat_id!r} is not "
                                f"a known category (presets: "
                                f"{', '.join(sorted(PRESETS))}; custom "
                                f"categories must be enabled via "
                                f"--config)")
                        if not (isinstance(value, bool)
                                or (isinstance(value, str)
                                    and value.strip())):
                            errors.append(
                                f"{iwhere}.annotate[{cat_id!r}] must be "
                                f"true, false, or a detail string, "
                                f"got {value!r}")
                        _check_text(errors,
                                    f"{iwhere}.annotate[{cat_id!r}]",
                                    value)
    return errors


def _fmt_price(price):
    # No normalize(): a printed 12.50 stays 12.50 (JSON numbers arrive
    # as Decimal, so the source's trailing zeros survive).
    d = price if isinstance(price, Decimal) else Decimal(str(price))
    return format(d, "f")


def render(menu, categories=()):
    """Standard-format Markdown. Assumes validate(menu, categories)==[]."""
    lines = []
    name = (menu.get("restaurant") or "").strip()
    currency = menu["currency"].strip()
    lines.append(f"{name} 菜单（{currency}）" if name
                 else f"菜单（{currency}）")
    rating = menu.get("google_rating")
    if rating is None:
        lines.append("Google 评分：未查（待补）")
    elif float(rating) < 4:
        lines.append(f"⚠ Google 评分 {_fmt_price(rating)}（<4，提醒）")
    else:
        lines.append(f"Google 评分 {_fmt_price(rating)}")
    for section in menu["sections"]:
        lines.append("")
        lines.append(f"{section['title_zh'].strip()} "
                     f"{section['title_original'].strip()}")
        for item in section["items"]:
            line = f"- {item['original'].strip()} {item['zh'].strip()}"
            if "price_text" in item:
                line += f" {item['price_text'].strip()}"
            elif item["price"] is None:
                line += "（未标价）"
            else:
                line += f" {_fmt_price(item['price'])}"
            note = (item.get("note") or "").strip()
            if note:
                line += f"（{note}）"
            for category, detail, _ in detect_annotations(item,
                                                          categories):
                line += _annotation_label(category, detail)
            lines.append(line)
    return "\n".join(lines) + "\n"


def check_report(menu, categories=()):
    """Validation + annotation summary lines. Assumes valid menu."""
    lines = []
    total = 0
    per_category = {c["id"]: 0 for c in categories}
    exempt_dishes = []
    exempt_sections = []
    for section in menu["sections"]:
        if section.get("title_zh_exempt"):
            exempt_sections.append(section["title_original"].strip())
        for item in section["items"]:
            total += 1
            if item.get("zh_exempt"):
                exempt_dishes.append(item["original"].strip())
            for category, detail, keyword in detect_annotations(
                    item, categories):
                per_category[category["id"]] += 1
                how = f"keyword {keyword!r}" if keyword else "manual tag"
                lines.append(
                    f"  {item['original'].strip()} -> "
                    f"{_annotation_label(category, detail)} ({how})")
    # Exemptions bypass the Chinese check: list and count them so a
    # menu full of zh_exempt cannot pass silently.
    for name in exempt_dishes:
        lines.append(f"  zh_exempt: {name} (zh kept as-is, Chinese "
                     f"check bypassed)")
    for name in exempt_sections:
        lines.append(f"  title_zh_exempt: {name} (title_zh kept "
                     f"as-is, Chinese check bypassed)")
    if exempt_dishes or exempt_sections:
        lines.append(f"WARN: {len(exempt_dishes)} dish(es) zh_exempt, "
                     f"{len(exempt_sections)} section(s) "
                     f"title_zh_exempt -- listed above")
    rating = menu.get("google_rating")
    if rating is None:
        lines.append("WARN: google_rating missing -- check the "
                     "restaurant's Google rating and fill it in")
    elif float(rating) < 4:
        lines.append(f"WARN: Google rating {_fmt_price(rating)} < 4 -- "
                     f"remind the user")
    annotated = sum(per_category.values())
    # Only claim "none removed" with a top-level expected_count:
    # per-section counts, even on every section present, cannot prove
    # a whole section was not deleted. All-sections-declared only
    # proves no dish was removed within the sections that remain.
    sections = menu["sections"]
    undeclared = sum(1 for s in sections
                     if s.get("expected_count") is None)
    if menu.get("expected_count") is not None:
        suffix = ", none removed (expected_count matched)."
    elif undeclared == 0:
        suffix = (", none removed within declared sections "
                  "(section count itself not verified -- declare a "
                  "top-level expected_count to prove no whole section "
                  "was removed).")
    elif undeclared < len(sections):
        suffix = (f", expected_count declared for "
                  f"{len(sections) - undeclared}/{len(sections)} "
                  f"sections ({undeclared} section(s) undeclared).")
    else:
        suffix = "."
    if categories:
        breakdown = ", ".join(
            f"{c['label']} {per_category[c['id']]}" for c in categories)
        lines.append(f"PASS: {total} dishes, {annotated} annotations "
                     f"({breakdown}){suffix}")
    else:
        lines.append(f"PASS: {total} dishes, 0 annotations (no "
                     f"categories configured){suffix}")
    return lines


def _reject_constant(value):
    raise ValueError(f"invalid JSON constant: {value}")


def _no_duplicate_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key: {key!r}")
        obj[key] = value
    return obj


def _read_json(path, what):
    kwargs = dict(parse_float=Decimal, parse_constant=_reject_constant,
                  object_pairs_hook=_no_duplicate_keys)
    if path == "-":
        return json.load(sys.stdin, **kwargs)
    with open(path, encoding="utf-8") as f:
        return json.load(f, **kwargs)


IMAGE_SOURCE_LABEL={"official":"真实图·官方","restaurant":"真实图·本店实拍","similar":"想象同类图·非本店"}
def render_html(menu,categories=()):
    import html as _h
    cur=menu["currency"].strip(); out=[]
    out.append("<style>.g{display:grid;grid-template-columns:1fr 1fr;gap:10px}.c img{width:100%;height:110px;object-fit:cover;border-radius:8px}.c{font-size:14px;line-height:1.4}.b{font-size:11px;border:1px solid var(--hatch-widget-border);border-radius:4px;padding:0 4px}h4{margin:14px 0 6px}</style>")
    out.append(f"<div style=\"box-sizing:border-box;color:var(--hatch-widget-text)\"><h3 style=\"margin:0\">{_h.escape(menu.get('restaurant',''))} 完整配图菜单</h3>")
    r=menu.get("google_rating"); out.append(f"<p>⚠ Google 评分 {_fmt_price(r)}（&lt;4，提醒）</p>" if r is not None and float(r)<4 else f"<p>Google 评分 {_fmt_price(r) if r is not None else '未查'}</p>")
    for sec in menu["sections"]:
        out.append(f"<h4>{_h.escape(sec['title_zh'])} {_h.escape(sec['title_original'])}</h4><div class=g>")
        for it in sec["items"]:
            price=_h.escape(it["price_text"]) if it.get("price_text") else (f"{_h.escape(cur)}{_fmt_price(it['price'])}" if it.get("price") is not None else "未标价")
            ann=_h.escape("".join(_annotation_label(c,d) for c,d,_ in detect_annotations(it,categories)))
            img=f"<img src=\"{_h.escape(it['image_url'],quote=True)}\">" if it.get("image_url") else ""
            badge=f" <span class=b>{IMAGE_SOURCE_LABEL[it['image_source']]}</span>" if it.get("image_url") else " <span class=b>无图</span>"
            note=f"（{_h.escape(it['note'].strip())}）" if it.get("note") else ""
            out.append(f"<div class=c>{img}{_h.escape(it['original'].strip())} {_h.escape(it['zh'].strip())} {price}{note}{ann}{badge}</div>")
        out.append("</div>")
    out.append("</div>"); return "\n".join(out)

def render_pdf(menu,categories,out):
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
        from reportlab.lib.colors import HexColor,white
        from reportlab.pdfgen import canvas
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        import urllib.request,tempfile,os,io
        from PIL import Image
    except ImportError:
        print("FAIL: render-pdf needs reportlab+Pillow",file=sys.stderr); return 3
    _fps=[os.environ.get("MENU_FONT",""),str(__import__("pathlib").Path.home()/"workspace/fonts/NotoSansSC-Regular.ttf"),"/usr/share/fonts/truetype/noto/NotoSansSC-Regular.ttf"]
    _fp=next((x for x in _fps if x and os.path.exists(x)),None)
    if not _fp: print("FAIL: Simplified Chinese TTF not found, set MENU_FONT",file=sys.stderr); return 3
    pdfmetrics.registerFont(TTFont("CJK",_fp))
    W,H=A4;c=canvas.Canvas(out,pagesize=A4)
    NAVY=HexColor("#1a2a4a");GOLD=HexColor("#c9a227");BG=HexColor("#faf7f0");GREY=HexColor("#666666")
    def bg():
        c.setFillColor(BG);c.rect(0,0,W,H,stroke=0,fill=1)
    bg();c.setFillColor(NAVY);c.rect(0,H-32*mm,W,32*mm,stroke=0,fill=1)
    c.setFillColor(white);c.setFont("CJK",20);c.drawCentredString(W/2,H-16*mm,menu.get("restaurant",""))
    c.setFillColor(GOLD);c.setFont("CJK",11)
    r=menu.get("google_rating");c.drawCentredString(W/2,H-24*mm,"完整配图菜单 · Google "+(_fmt_price(r) if r is not None else "未查")+(" ⚠<4提醒" if r is not None and float(r)<4 else ""))
    y=H-42*mm;cur=menu["currency"].strip();col=0
    def newpage():
        nonlocal y,col;c.showPage();bg();y=H-18*mm;col=0
    for sec in menu["sections"]:
        if col: y-=globals().pop("_rowh",52*mm)+6*mm;col=0
        if y<100*mm:newpage()
        c.setFillColor(NAVY);c.setFont("CJK",14);c.drawString(15*mm,y,f"{sec['title_zh']}  {sec['title_original']}")
        c.setStrokeColor(GOLD);c.setLineWidth(1.2);c.line(15*mm,y-2*mm,W-15*mm,y-2*mm);y-=8*mm
        for it in sec["items"]:
            x=15*mm+col*92*mm
            from reportlab.pdfbase.pdfmetrics import stringWidth as _sw
            _tx=x+41*mm if it.get("image_url") else x+4*mm;_tw=(x+84*mm)-_tx
            def _nl(t,sz):
                n=1;cur=""
                for ch in t:
                    if _sw(cur+ch,"CJK",sz)>_tw and cur:n+=1;cur=ch
                    else:cur+=ch
                return n
            _price=it.get("price_text") or "x";_ann="".join(_annotation_label(cc,d) for cc,d,_ in detect_annotations(it,categories))
            _badge=IMAGE_SOURCE_LABEL[it["image_source"]] if it.get("image_url") else "无图"
            _h=max(40*mm,10*mm+_nl(it["zh"],10)*4*mm+_nl(it["original"],7.5)*3.2*mm+_nl(_price,11)*5*mm+_nl(_badge+_ann+(it.get("note") or ""),7.5)*3.2*mm)
            globals()["_rowh"]=max(globals().get("_rowh",0),_h)
            if y-_h+2*mm<12*mm:
                newpage();x=15*mm
            c.setFillColor(white);c.roundRect(x,y-_h+2*mm,86*mm,_h,3*mm,stroke=0,fill=1)
            badge=IMAGE_SOURCE_LABEL[it["image_source"]] if it.get("image_url") else "无图"
            if it.get("image_url"):
                try:
                    req=urllib.request.Request(it["image_url"],headers={"User-Agent":"Mozilla/5.0"})
                    data=urllib.request.urlopen(req,timeout=15).read()
                    im=Image.open(io.BytesIO(data)).convert("RGB");im.thumbnail((500,500))
                    with tempfile.NamedTemporaryFile(delete=False,suffix=".jpg") as f:tmp=f.name
                    im.save(tmp,quality=72);c.drawImage(tmp,x+3*mm,y-30*mm,width=36*mm,height=28*mm,preserveAspectRatio=True,anchor="c",mask="auto");os.unlink(tmp)
                except Exception:badge="图片获取失败"
            tx=x+41*mm if it.get("image_url") else x+4*mm
            price=it.get("price_text") or (f"{cur}{_fmt_price(it['price'])}" if it.get("price") is not None else "未标价")
            ann="".join(_annotation_label(cc,d) for cc,d,_ in detect_annotations(it,categories))
            from reportlab.pdfbase.pdfmetrics import stringWidth
            tw=(x+84*mm)-tx
            def wrap(t,sz):
                lines=[];cur2=""
                for ch in t:
                    if stringWidth(cur2+ch,"CJK",sz)>tw and cur2:lines.append(cur2);cur2=ch
                    else:cur2+=ch
                if cur2:lines.append(cur2)
                return lines
            yy=y-6*mm
            c.setFillColor(NAVY)
            for ln in wrap(it["zh"],10):c.setFont("CJK",10);c.drawString(tx,yy,ln);yy-=4*mm
            c.setFillColor(GREY)
            for ln in wrap(it["original"],7.5):c.setFont("CJK",7.5);c.drawString(tx,yy,ln);yy-=3.2*mm
            c.setFillColor(GOLD)
            for ln in wrap(price,11):c.setFont("CJK",11);c.drawString(tx,yy-1*mm,ln);yy-=5*mm
            yy-=1*mm
            c.setFillColor(HexColor("#2e7d32") if "真实" in badge else HexColor("#b26a00"))
            for ln in wrap(badge+(" "+ann if ann else "")+(f" ({it['note']})" if it.get("note") else ""),7.5):
                c.setFont("CJK",7.5);c.drawString(tx,yy,ln);yy-=3.2*mm
            col+=1
            if col==2:col=0;y-=globals().pop("_rowh",52*mm)+6*mm
        if col:y-=globals().pop("_rowh",52*mm)+6*mm;col=0
        y-=4*mm
    c.save();print(out);return 0

def main(argv):
    args = argv[1:]
    if not args or args[0] not in ("render", "check", "render-html", "render-pdf"):
        print(__doc__, file=sys.stderr)
        return 3
    command, rest = args[0], args[1:]
    menu_path = config_path = None
    i = 0
    while i < len(rest):
        if rest[i] == "--config" and i + 1 < len(rest) \
                and config_path is None:
            config_path = rest[i + 1]
            i += 2
        elif rest[i] in ("-o","--output") and i+1 < len(rest):
            globals()["_OUT"]=rest[i+1]; i+=2
        elif menu_path is None and not rest[i].startswith("--"):
            menu_path = rest[i]
            i += 1
        else:
            print(__doc__, file=sys.stderr)
            return 3
    if menu_path is None:
        print(__doc__, file=sys.stderr)
        return 3
    try:
        menu = _read_json(menu_path, "menu")
    except Exception as e:
        print(f"FAIL: cannot read menu JSON: {e}", file=sys.stderr)
        return 3
    categories = []
    if config_path is not None:
        try:
            config = _read_json(config_path, "config")
        except Exception as e:
            print(f"FAIL: cannot read config JSON: {e}", file=sys.stderr)
            return 3
        categories, errors = load_config(config)
        if errors:
            for e in errors:
                print(f"FAIL: {e}", file=sys.stderr)
            return 3
    errors = validate(menu, categories)
    if errors:
        for e in errors:
            print(f"FAIL: {e}", file=sys.stderr)
        return 3
    try:
        if command in ("render-html","render-pdf") and menu.get("expected_count") is None:
            print("FAIL: render-html requires top-level expected_count",file=sys.stderr); return 3
        if command == "render-pdf":
            return render_pdf(menu,categories,globals().get("_OUT","menu.pdf"))
        if command == "render-html":
            sys.stdout.write(render_html(menu, categories))
        elif command == "render":
            sys.stdout.write(render(menu, categories))
        else:
            for line in check_report(menu, categories):
                print(line)
    except UnicodeEncodeError as e:
        # Belt and braces (validate rejects lone surrogates in text
        # fields): never die with a traceback on output encoding.
        print(f"FAIL: output is not encodable as UTF-8: {e}",
              file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
