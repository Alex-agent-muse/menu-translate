#!/usr/bin/env python3
"""menu-translate: render a translated menu to the agreed standard format.

The standard (set by the user, 2027-01-01):
  1. List every dish, remove nothing. The user does not eat seafood, so
     seafood dishes are annotated in place with 【海鲜】 (with the specific
     ingredient where known, e.g. 【海鲜·三文鱼】), never dropped.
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
the structure, auto-annotates seafood, and renders the standard format.
A missing original name, Chinese translation or price is an error --
never silently rendered half-empty. A side dish with no printed price
must say so explicitly with "price": null and is annotated （未标价）.

Usage:
  menu-translate render menu.json   # print standard-format Markdown
  menu-translate check  menu.json   # validate only, report annotations
  menu-translate render -           # read JSON from stdin

menu.json:
{
  "restaurant": "Montecito",        // optional
  "currency": "€",                  // required, local currency symbol/code
  "google_rating": 4.5,             // optional; <4 renders a warning,
                                    // absent renders 未查 (checklist item)
  "sections": [
    {"title_zh": "前菜", "title_original": "STARTERS", "items": [
      {"original": "LOBSTER ROLL", "zh": "龙虾卷", "price": 29},
      {"original": "FIRE-GRILLED LAMB", "zh": "火烤羊排", "price": 29,
       "note": "香草奶油酱"},
      {"original": "MINI MAC & CHEESE", "zh": "迷你芝士通心粉",
       "price": null}
    ]}
  ]
}

Item fields: original (required), zh (required), price (required,
number or explicit null), note (optional, rendered after the price),
ingredients (optional, not rendered, used for seafood detection),
seafood (optional true/false manual override of auto-detection),
seafood_detail (optional, e.g. "三文鱼" -> 【海鲜·三文鱼】; implies
seafood). Unknown keys are errors, never silently ignored -- a typo
like "prcie" must not render a menu with the price missing.

Seafood auto-detection scans original + zh + note + ingredients against
English / French / Chinese seafood keywords. It is a safety net, not
ground truth: a false positive (e.g. 鱼香茄子, no fish) is corrected
with "seafood": false, a miss with "seafood": true / seafood_detail.

Exit codes: 0 ok, 3 usage/input/IO error.
"""
import difflib
import json
import math
import re
import sys
import unicodedata
from decimal import Decimal

KNOWN_TOP_KEYS = {"restaurant", "currency", "google_rating", "sections"}
KNOWN_SECTION_KEYS = {"title_zh", "title_original", "items"}
KNOWN_ITEM_KEYS = {"original", "zh", "price", "note", "ingredients",
                   "seafood", "seafood_detail"}

# keyword -> Chinese detail for the 【海鲜·X】 annotation.
# Latin keywords match on word boundaries (after accent folding, so
# "saumon" also matches "SAUMON"); CJK keywords match as substrings.
# Order matters: more specific first (sea bass before bass/fish,
# saint-jacques before jacques-less fallbacks, 龙虾 before 虾).
SEAFOOD_KEYWORDS = [
    # English
    ("sea bass", "海鲈鱼"), ("seabass", "海鲈鱼"), ("lobster", "龙虾"),
    ("langoustine", "鳌虾"), ("crayfish", "小龙虾"), ("shrimp", "虾"),
    ("prawn", "虾"), ("crab", "蟹"), ("scallop", "扇贝"),
    ("oyster", "牡蛎"), ("mussel", "贻贝"), ("clam", "蛤"),
    ("squid", "鱿鱼"), ("octopus", "章鱼"), ("cuttlefish", "墨鱼"),
    ("anchovy", "凤尾鱼"), ("anchovies", "凤尾鱼"), ("sardine", "沙丁鱼"),
    ("mackerel", "鲭鱼"), ("salmon", "三文鱼"), ("tuna", "金枪鱼"),
    ("trout", "鳟鱼"), ("cod", "鳕鱼"), ("haddock", "黑线鳕"),
    ("pollock", "鳕鱼"), ("halibut", "比目鱼"), ("turbot", "多宝鱼"),
    ("bream", "鲷鱼"), ("sole", "鳎鱼"), ("eel", "鳗鱼"),
    ("herring", "鲱鱼"), ("abalone", "鲍鱼"), ("conch", "海螺"),
    ("whelk", "海螺"), ("caviar", "鱼子酱"), ("uni", "海胆"),
    ("roe", "鱼子"), ("cioppino", None), ("bouillabaisse", None),
    ("seafood", None), ("fish", "鱼"),
    # French
    ("saint-jacques", "扇贝"), ("saint jacques", "扇贝"),
    ("homard", "龙虾"), ("langoustine", "鳌虾"), ("crevette", "虾"),
    ("gambas", "虾"), ("crabe", "蟹"), ("tourteau", "蟹"),
    ("huitre", "牡蛎"), ("moule", "贻贝"), ("palourde", "蛤"),
    ("coque", "蛤"), ("bulot", "海螺"), ("oursin", "海胆"),
    ("saumon", "三文鱼"), ("thon", "金枪鱼"), ("truite", "鳟鱼"),
    ("cabillaud", "鳕鱼"), ("lieu jaune", "鳕鱼"), ("merlu", "鳕鱼"),
    ("turbot", "多宝鱼"), ("dorade", "鲷鱼"), ("daurade", "鲷鱼"),
    ("filet de bar", "海鲈鱼"), ("loup de mer", "海鲈鱼"),
    ("poulpe", "章鱼"), ("calamar", "鱿鱼"), ("seiche", "墨鱼"),
    ("anchois", "凤尾鱼"), ("sardine", "沙丁鱼"),
    ("maquereau", "鲭鱼"), ("anguille", "鳗鱼"), ("caviar", "鱼子酱"),
    ("tarama", "鱼子"), ("fruits de mer", None), ("poisson", "鱼"),
    # Chinese (substring match; 鱼/虾/蟹 last so specifics win the detail)
    ("海鲜", None), ("龙虾", "龙虾"), ("扇贝", "扇贝"),
    ("牡蛎", "牡蛎"), ("生蚝", "牡蛎"), ("贻贝", "贻贝"),
    ("青口", "贻贝"), ("鲍鱼", "鲍鱼"), ("海胆", "海胆"),
    ("三文鱼", "三文鱼"), ("金枪鱼", "金枪鱼"), ("吞拿", "金枪鱼"),
    ("鳟鱼", "鳟鱼"), ("鲈鱼", "鲈鱼"), ("鳕鱼", "鳕鱼"),
    ("鱿鱼", "鱿鱼"), ("章鱼", "章鱼"), ("墨鱼", "墨鱼"),
    ("沙丁鱼", "沙丁鱼"), ("凤尾鱼", "凤尾鱼"), ("鳗鱼", "鳗鱼"),
    ("鱼子", "鱼子"), ("蛤蜊", "蛤"), ("蛏子", "蛏"), ("海螺", "海螺"),
    ("螃蟹", "蟹"), ("虾仁", "虾"), ("大虾", "虾"), ("明虾", "虾"),
    ("皮皮虾", "虾"), ("鱼", "鱼"), ("虾", "虾"), ("蟹", "蟹"),
    ("贝", "贝"), ("蚝", "牡蛎"), ("蛤", "蛤"),
]


def _fold(text):
    """Lowercase + strip accents for keyword matching."""
    text = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in text if not unicodedata.combining(c))


def detect_seafood(item):
    """Return (is_seafood, detail_or_None, matched_keyword_or_None).

    Manual fields win over auto-detection: seafood_detail implies
    seafood with that detail; seafood true/false forces the verdict
    (true without a detail renders a plain 【海鲜】).
    """
    detail = item.get("seafood_detail")
    if isinstance(detail, str) and detail.strip():
        return True, detail.strip(), None
    if item.get("seafood") is True:
        return True, None, None
    if item.get("seafood") is False:
        return False, None, None
    haystack = _fold(" ".join(
        str(item.get(k, "")) for k in ("original", "zh", "note",
                                       "ingredients")))
    for keyword, kw_detail in SEAFOOD_KEYWORDS:
        kw = _fold(keyword)
        if kw.isascii():
            if re.search(r"(?<![a-z])" + re.escape(kw) + r"(?![a-z])",
                         haystack):
                return True, kw_detail, keyword
        elif kw in haystack:
            return True, kw_detail, keyword
    return False, None, None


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


def _is_number(v):
    return isinstance(v, (int, float, Decimal)) \
        and not isinstance(v, bool) \
        and (not isinstance(v, float) or math.isfinite(v)) \
        and (not isinstance(v, Decimal) or v.is_finite())


def validate(menu):
    """Return list of error strings (empty = valid)."""
    errors = []
    if not isinstance(menu, dict):
        return [f"menu must be a JSON object, got {type(menu).__name__}"]
    errors.extend(_unknown_key_errors(menu, KNOWN_TOP_KEYS, "menu"))
    if "restaurant" in menu and not isinstance(menu["restaurant"], str):
        errors.append(f"restaurant is not a string: {menu['restaurant']!r}")
    currency = menu.get("currency")
    if not isinstance(currency, str) or not currency.strip():
        errors.append("currency is required (local currency symbol/code, "
                      f"e.g. '€' or 'EUR'), got {currency!r}")
    if "google_rating" in menu and menu["google_rating"] is not None:
        r = menu["google_rating"]
        if not _is_number(r) or not (0 <= float(r) <= 5):
            errors.append(f"google_rating must be a number 0-5, got {r!r}")
    sections = menu.get("sections")
    if not isinstance(sections, list) or not sections:
        errors.append("sections must be a non-empty list")
        return errors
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
        items = section.get("items")
        if not isinstance(items, list) or not items:
            errors.append(f"{where}.items must be a non-empty list")
            continue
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
            if "price" not in item:
                errors.append(f"{iwhere}.price is required (use explicit "
                              f"null for a dish with no printed price)")
            elif item["price"] is not None:
                if not _is_number(item["price"]):
                    errors.append(f"{iwhere}.price is not a number: "
                                  f"{item['price']!r}")
                elif float(item["price"]) < 0:
                    errors.append(f"{iwhere}.price is negative: "
                                  f"{item['price']!r}")
            for field in ("note", "ingredients", "seafood_detail"):
                if field in item and not isinstance(item[field], str):
                    errors.append(f"{iwhere}.{field} is not a string: "
                                  f"{item[field]!r}")
            if "seafood" in item and not isinstance(item["seafood"], bool):
                errors.append(f"{iwhere}.seafood must be true/false, "
                              f"got {item['seafood']!r}")
    return errors


def _fmt_price(price):
    d = price if isinstance(price, Decimal) else Decimal(str(price))
    s = format(d.normalize(), "f")
    return s


def render(menu):
    """Standard-format Markdown. Assumes validate(menu) == []."""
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
            if item["price"] is None:
                line += "（未标价）"
            else:
                line += f" {_fmt_price(item['price'])}"
            note = (item.get("note") or "").strip()
            if note:
                line += f"（{note}）"
            is_seafood, detail, _ = detect_seafood(item)
            if is_seafood:
                line += f"【海鲜·{detail}】" if detail else "【海鲜】"
            lines.append(line)
    return "\n".join(lines) + "\n"


def check_report(menu):
    """Validation + annotation summary lines. Assumes valid menu."""
    lines = []
    total = seafood = 0
    for section in menu["sections"]:
        for item in section["items"]:
            total += 1
            is_seafood, detail, keyword = detect_seafood(item)
            if is_seafood:
                seafood += 1
                how = f"keyword {keyword!r}" if keyword else "manual tag"
                label = f"【海鲜·{detail}】" if detail else "【海鲜】"
                lines.append(f"  {item['original'].strip()} -> {label} "
                             f"({how})")
    rating = menu.get("google_rating")
    if rating is None:
        lines.append("WARN: google_rating missing -- check the "
                     "restaurant's Google rating and fill it in")
    elif float(rating) < 4:
        lines.append(f"WARN: Google rating {_fmt_price(rating)} < 4 -- "
                     f"remind the user")
    lines.append(f"PASS: {total} dishes, {seafood} annotated seafood, "
                 f"none removed.")
    return lines


def _reject_constant(value):
    raise ValueError(f"invalid JSON constant: {value}")


def main(argv):
    if len(argv) != 3 or argv[1] not in ("render", "check"):
        print(__doc__)
        return 3
    command, path = argv[1], argv[2]
    try:
        if path == "-":
            menu = json.load(sys.stdin, parse_float=Decimal,
                             parse_constant=_reject_constant)
        else:
            with open(path, encoding="utf-8") as f:
                menu = json.load(f, parse_float=Decimal,
                                 parse_constant=_reject_constant)
    except Exception as e:
        print(f"FAIL: cannot read menu JSON: {e}", file=sys.stderr)
        return 3
    errors = validate(menu)
    if errors:
        for e in errors:
            print(f"FAIL: {e}", file=sys.stderr)
        return 3
    if command == "render":
        sys.stdout.write(render(menu))
    else:
        for line in check_report(menu):
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
