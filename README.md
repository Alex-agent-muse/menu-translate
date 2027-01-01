# menu-translate

把结构化菜单 JSON 渲染成统一标准的中文对照菜单，并校验格式、个性化标注与评分提醒项。

## 菜单翻译标准（用户 2027-01-01 逐条定）

1. **菜单全列，不剔除任何菜。** 需要避开的成分在菜边上标注（如【海鲜】、能确定成分时【海鲜·三文鱼】），不删除。**标注哪些类别是个性化需求，不与工具绑定**：海鲜、乳糖、麸质、坚果、蛋、大豆、辣等过敏源/饮食限制都做成可配置项，默认不启用任何标注，用户在配置里启用哪些就标注哪些（见下「标注配置」）。
2. **每道菜原文对照**：原文菜名 + 中文翻译 + 价格，格式如 `- FIRE-GRILLED LAMB 火烤羊排 29`。
3. **分组标题原文对照**，如 `前菜 STARTERS`、`主菜 MAIN COURSES`。
4. **格式好**：分组、逐行列表。
5. **问餐厅问题/拍餐厅照片时顺便查 Google 评分，小于 4 分提醒**（工具里是 `google_rating` 字段：<4 渲染 ⚠ 提醒行，未填渲染「未查（待补）」，不让这一项被漏掉）。
6. **价格用当地货币**（`currency` 字段必填，如 `€`）。

## 用法

```bash
menu-translate render menu.json # 输出标准格式 Markdown（无标注）
menu-translate render menu.json --config config.json # 按个人配置标注
menu-translate check menu.json --config config.json # 只校验，汇报标注与评分提醒
menu-translate render - # 从 stdin 读菜单 JSON
```

输入菜单 JSON：

```json
{
"restaurant": "Montecito",
"currency": "€",
"google_rating": 4.5,
"sections": [
{"title_zh": "主菜", "title_original": "MAIN COURSES", "items": [
{"original": "FIRE-GRILLED LAMB", "zh": "火烤羊排", "price": 29},
{"original": "LOBSTER ROLL", "zh": "龙虾卷", "price": 29},
{"original": "FRENCH FRIES", "zh": "薯条", "price": null}
]}
]
}
```

配 `examples/config-seafood.json`（启用海鲜标注）输出：

```
Montecito 菜单（€）
Google 评分 4.5

主菜 MAIN COURSES
- FIRE-GRILLED LAMB 火烤羊排 29
- LOBSTER ROLL 龙虾卷 29【海鲜·龙虾】
- FRENCH FRIES 薯条（未标价）
```

不带 `--config` 时同一菜单不出现任何标注——标注与否、标注什么，完全由个人配置决定。

菜品字段：`original`（必填）、`zh`（必填）、`price`（必填，数字；菜单没标价的配菜用显式 `null`，渲染为「（未标价）」）、`note`（可选，渲染在价格后括号里，如「加培根+2」）、`ingredients`（可选，不渲染，只参与标注检测——菜名看不出成分时靠它，如 SILKY EGGS 的烟熏鳟鱼）、`annotate`（可选，人工覆盖，见下）。

校验（任一不过 exit 3、不输出半成品）：缺原文/缺中文/缺价格报错；未知字段报错（防 `prcie` 这类拼写错误被静默忽略）；缺 `currency` 报错；分组标题缺中文或原文报错；评分超出 0–5 报错；配置里未知预设、重复类别 id、自定义类别缺 label/keywords 报错。

## 标注配置（个性化）

配置文件定义要标注的类别，每类含标注文案与中/英/法关键词表。工具核心只是通用标注引擎，不写死任何类别。

```json
{
"categories": [
{"preset": "seafood"},
{"id": "lactose"},
{"id": "coriander", "label": "香菜",
"keywords": [["coriander", "香菜"], ["cilantro", "香菜"], "香菜"]}
]
}
```

- **内置预设**（`{"preset": "seafood"}` 或 `{"id": "seafood"}` 都可启用）：`seafood` 海鲜（贝类并入）、`lactose` 乳糖、`gluten` 麸质、`nuts` 坚果、`egg` 蛋、`soy` 大豆、`spicy` 辣。每个预设带中/英/法常见关键词表，标注具体成分（如【乳糖·奶油】）。
- **自定义类别**：给 `id` + `label`（里的文案）+ `keywords`。关键词是字符串或 `[关键词, 具体成分]` 对；具体成分填 `null` 或省略时只标【label】。加新过敏源/忌口就加一个类别，不用改工具。
- **预设微调**：预设条目可覆盖 `label`，也可加 `keywords`（排在预设词表前面，个人词优先决定具体成分）。
- **多类别**：一道菜命中多个已启用类别时按配置顺序连标，如【海鲜·龙虾】【乳糖·芝士】。
- **人工覆盖**：菜品上 `"annotate": {"seafood": false}` 取消该类标注（误报，如鱼香茄子），`true` 强制标注，字符串强制标注并指定成分（`{"seafood": "三文鱼"}` →【海鲜·三文鱼】，漏检时补）。覆盖的类别 id 既不是预设、也没在配置里启用 → 报错（防拼写错误静默失效）；是预设但本次配置没启用 → 忽略，同一菜单文件可配不同人的配置用。

自动检测扫描 `original + zh + note + ingredients`，拉丁词按词边界匹配并折叠重音（允许尾随 s，`egg` 命中 `eggs`），中文词子串匹配；同类别内具体词在前（sea bass 先于 fish、龙虾先于虾）。检测是安全网不是真理：词表不可能穷尽所有语言/菜名，`check` 会逐道列出标注依据（命中关键词或人工标签），方便人工复核漏检，误报/漏检用 `annotate` 纠正。已知取舍：坚果预设含花生（常与坚果一并忌口，不需要可在自定义配置里另建类别）；乳糖的 `butter` 会命中 peanut butter；法语 `noix`（核桃）也会命中 `noix de coco`（椰子）。

## 边界

- **工具不翻译、不查评分。** 翻译与 Google 评分由 agent 查好填入，工具只校验格式、按配置标注、渲染标准输出。评分没填时渲染「未查（待补）」而不是装作查过。
- 标注类别与词表是个人配置：工具不预设任何人该避开什么。默认无配置 = 无标注。

## 样例

`examples/montecito-paris.json` 是巴黎 Kimpton St Honoré 的 Montecito 餐厅公开菜单（2027-01-01 现场版）；`examples/config-seafood.json` 是启用海鲜标注的个人配置样例。`menu-translate render examples/montecito-paris.json --config examples/config-seafood.json` 输出即带海鲜标注的标准格式（32 道菜、8 道标注海鲜）；不带 `--config` 则无标注。

## 测试

```bash
pytest tests/ -q
```

覆盖：无配置不标注、启用海鲜标注与改版前一致、启用乳糖/麸质/坚果/蛋/大豆/辣预设、自定义类别、预设改 label/加词、多类别连标、人工覆盖（标/取消/指定成分/未启用预设忽略/未知类别报错）、配置校验（未知预设/重复 id/缺 label/缺 keywords）、海鲜检测（英/法/中、ingredients 隐藏成分、词边界误报）、原文对照缺失报错、分组输出、价格缺失/null 标注、评分 <4 提醒与未查提示、真实样例与 CLI 退出码。

MIT License.
