# menu-translate

把结构化菜单 JSON 渲染成统一标准的中文对照菜单，并校验格式、海鲜标注与评分提醒项。

## 菜单翻译标准（用户 2027-01-01 逐条定）

1. **菜单全列，不剔除任何菜。** 用户不吃海鲜，海鲜菜在边上标注【海鲜】（含鱼/贝/虾/蟹/龙虾/鳟鱼等；能确定成分时标注具体成分，如【海鲜·三文鱼】），不删除。
2. **每道菜原文对照**：原文菜名 + 中文翻译 + 价格，格式如 `- FIRE-GRILLED LAMB 火烤羊排 29`。
3. **分组标题原文对照**，如 `前菜 STARTERS`、`主菜 MAIN COURSES`。
4. **格式好**：分组、逐行列表。
5. **问餐厅问题/拍餐厅照片时顺便查 Google 评分，小于 4 分提醒**（工具里是 `google_rating` 字段：<4 渲染 ⚠ 提醒行，未填渲染「未查（待补）」，不让这一项被漏掉）。
6. **价格用当地货币**（`currency` 字段必填，如 `€`）。

## 用法

```bash
menu-translate render menu.json   # 输出标准格式 Markdown
menu-translate check  menu.json   # 只校验，汇报海鲜标注与评分提醒
menu-translate render -           # 从 stdin 读 JSON
```

输入 JSON：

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

输出：

```
Montecito 菜单（€）
Google 评分 4.5

主菜 MAIN COURSES
- FIRE-GRILLED LAMB 火烤羊排 29
- LOBSTER ROLL 龙虾卷 29【海鲜·龙虾】
- FRENCH FRIES 薯条（未标价）
```

菜品字段：`original`（必填）、`zh`（必填）、`price`（必填，数字；菜单没标价的配菜用显式 `null`，渲染为「（未标价）」）、`note`（可选，渲染在价格后括号里，如「加培根+2」）、`ingredients`（可选，不渲染，只参与海鲜检测——菜名看不出海鲜时靠它，如 SILKY EGGS 的烟熏鳟鱼）、`seafood`（可选 true/false，人工覆盖自动检测）、`seafood_detail`（可选，如 `"三文鱼"` 渲染【海鲜·三文鱼】， implies 海鲜）。

校验（任一不过 exit 3、不输出半成品）：缺原文/缺中文/缺价格报错；未知字段报错（防 `prcie` 这类拼写错误被静默忽略）；缺 `currency` 报错；分组标题缺中文或原文报错；评分超出 0–5 报错。

海鲜自动检测：扫描 `original + zh + note + ingredients`，内置英/法/中常见海鲜词（lobster/saumon/saint-jacques/龙虾/扇贝/鳟鱼…），拉丁词按词边界匹配并折叠重音。检测是安全网不是真理：误报（如鱼香茄子）用 `"seafood": false` 纠正，漏检用 `"seafood": true` 或 `seafood_detail` 补上。

## 边界

- **工具不翻译、不查评分。** 翻译与 Google 评分由 agent 查好填入，工具只校验格式、自动标注海鲜、渲染标准输出。评分没填时渲染「未查（待补）」而不是装作查过。
- 海鲜词表不可能穷尽所有语言/菜名；`check` 会逐道列出标注依据（命中关键词或人工标签），方便人工复核漏检。

## 样例

`examples/montecito-paris.json` 是巴黎 Kimpton St Honoré 的 Montecito 餐厅公开菜单（2027-01-01 现场版），`menu-translate render examples/montecito-paris.json` 输出即标准格式。

## 测试

```bash
pytest tests/ -q
```

覆盖：海鲜自动标注（英/法/中、ingredients 隐藏成分、人工覆盖、词边界误报）、原文对照缺失报错、分组输出、价格缺失/null 标注、评分 <4 提醒与未查提示、真实样例与 CLI 退出码。

MIT License.
