---
name: comiket-x-research
description: 低成本慢速限量批量扫描用户 X 关注列表，用本地规则脚本筛选 Comiket 参展画师并导出标准 booths.csv
---

# Comiket 关注列表低成本批量导入 Skill (`comiket-x-research`)

> **风险提示**：自动操作 X 账号违反 X 条款，后果由账号本人承担；默认参数已尽量放慢。

> **定位**：本 Skill 运行在用户自己的本地 AI 环境（Antigravity / Claude Code / Cursor 等）中，配合附带脚本 `scripts/extract_following.js` 与 `scripts/filter_candidates.mjs`，**不问用户、低 token、慢速限量**完成 X 关注列表批量筛选，并导出 **100% 兼容 Comiket Planner 的标准 UTF-8 CSV**（`./comiket-import/booths.csv`）。网站本身不访问 X，只接收 CSV。

---

## 1. 账号安全硬约束（必须严格遵守，禁止调快或跳过）

| 约束维度 | 默认值 / 红线 | 说明 |
| :--- | :--- | :--- |
| **慢速滚动** | 每次滚动间隔 **3–6 秒随机** | 关注列表页按视口高度 `0.8x` 缓慢下拉，连续 3 次无新账号即停止 |
| **慢速主页** | 每次打开候选主页间隔 **8–15 秒随机** | 仅对规则未确定展位/日期的 `needs_profile` 候选打开主页 |
| **分段休息** | 每打开 **20 个主页**暂停 **60–120 秒** | 严禁连续高速打开大量主页 |
| **数量上限** | 单次最多读取 **2,000 个关注账号**、最多打开 **150 个主页** | 超出部分写入 `remaining.json`，提示用户下次（建议隔天）续跑 |
| **严格只读** | 禁止点赞、关注、发帖、私信、点击任何按钮 | 不调用 X 内部接口、不读取 Cookie / Token，只读取页面已显示的文字，不截图 |
| **异常即停** | 检测到限流/验证文字立即停止 | 页面出现 `Rate limit`、`Something went wrong`、`Try again`、`認証`、`制限`、验证码或登录验证时**立即停止、保存 `progress.json` 与 `remaining.json` 并告知用户，严禁重试** |

- **隐私与注入红线**：仅在用户本地处理，不向第三方上传凭据；`links` 仅允许 `http://` 或 `https://`；非 `handle` 列禁止以 `=`、`+`、`-` 开头以防表格公式注入。

---

## 2. 一个指令跑完：默认行为（不要先问用户问题）

收到用户指令（例如「帮我扫描关注列表导出 Comiket CSV」）后，**直接按默认值启动，不要反问用户届次、日程或偏好**：

- **目标届次**：取 Planner 当前 `event_code`（默认 `C109`）。
- **参展日程**：默认 **1 / 2 / 3 日目全查**。
- **输出路径**：默认 `./comiket-import/booths.csv`（进度文件为 `following.json`、`candidates.json`、`progress.json`、`remaining.json`）。
- **例外**：仅当用户在指令中主动写了限制条件（如「只要 1 日目」「只看原创」）时才套用该限制。

---

## 3. 执行流水线（脚本优先，最大限度节省 AI Token）

### 第一步：脚本提取关注列表（不让 AI 看页面、不截图）

1. 在用户已登录的 Chrome 中打开 `https://x.com/<自己>/following`（若当前已在关注列表页则直接使用）。
2. 在页面上下文执行 `scripts/extract_following.js`（或调用 `window.ComiketExtractFollowing.runExtraction()`）：
   - 优先读取 `[data-testid="UserCell"]`，选择器失效时自动回退到含 `@handle` 的卡片块；
   - 仅提取 `displayName`、`handle`、`bio` 纯文本并按 `@handle` 去重；
   - 默认参数 `scrollDelayMs: [3000, 6000]`、`maxAccounts: 2000`、遇到 `stopPatterns` 立即停；
   - 导出 `following.json`（若触发上限或异常停止，同时输出 `remaining.json` 与 `progress.json`）。

### 第二步：本地规则筛选候选（零 AI Token）

在终端运行本地 Node 脚本（直接复用 M18 规则解析器 `booth_text_parser.js`）：

```bash
node scripts/filter_candidates.mjs following.json \
  --out candidates.json \
  --csv comiket-import/booths.csv \
  --remaining remaining.json \
  --progress progress.json
```

脚本会对每个账号的 `displayName + "\n" + bio` 执行本地规则解析：
- 含 `C109` / `冬コミ` / `夏コミ` / `コミケ` / `日目` / 展位号写法的账号列为候选，其余直接跳过；
- **`confirmed`（已确定）**：直接解析出 `day` 与标准 `booth`（含 `a`/`b`/`ab` 半摊后缀），自动写入 `booths.csv` 并在 `notes` 标注 `来自昵称` 或 `来自简介`；
- **`needs_profile`（待深挖）**：有参展信号但缺少日期或展位号，进入第三步队列（单次上限 150 个，超出自动写入 `remaining.json`）。

### 第三步：仅深挖 `needs_profile` 候选（慢速限量、可续跑）

1. 读取 `candidates.json` 中 `status === "needs_profile"` 的账号（若存在上次 `progress.json`，跳过已处理账号续跑）。
2. 按以下节奏逐个打开 `https://x.com/<handle>`：
   - 每次打开间隔 **8–15 秒随机**；
   - 每处理 **20 个主页**强制暂停 **60–120 秒**；
   - 单次最多打开 **150 个主页**，剩余写入 `remaining.json` 建议隔天继续；
   - 任意页面出现限流/验证文字（`Rate limit`、`Something went wrong`、`Try again`、`認証`、`制限`、验证码）**立即停止、保存 `progress.json` 与 `remaining.json` 并报告用户，不重试**。
3. **文字优先、AI 兜底**：
   - 先只读取置顶推文与最近告知推文的**纯文本**，再次用规则解析器识别 `day` 与 `booth`；
   - 仅当规则仍无法识别（预计约一两成，例如展位仅写在告知图片中）时，才让 AI 阅读该页文字或识别告知图；
   - 每识别出一条，在 `notes` 标明 `来自置顶`（或 `来自告知图`），并更新 `progress.json`。

### 第四步：自动定级与导出标准 CSV

- **`priority` 自动分级**：默认按摊位热度自动给（门摊/壁摊且高人气 → `S`，壁摊/角摊或高粉丝 → `A`，其余 → `B`），用户导入 Planner 后可再按个人喜好微调。
- **热度与未知字段**：页面未展示的粉丝数/互动量/预算等字段**留空**，交由 Planner（M16）缺省规则处理。
- **来源标注**：每行 `notes` 必须写明来源（`来自昵称` / `来自简介` / `来自置顶`），便于复核。

---

## 4. 唯一标准 CSV 输出契约（严格对齐 `backend/db.py` `CSV_FIELDS`）

### 4.1 核心必含表头（推荐 17 列）

至少包含以下 17 个标准列名，Comiket Planner 导入时自动根据 `booth` 解析 `hall`、`map_id`、`x`、`y`、`ax`、`ay` 官方精确坐标：

```csv
day,priority,artist,handle,circle,booth,is_wall,is_r18,menu_ready,venue_only,genre,characters,budget,budget_confirmed,notes,memo,links
```

### 4.2 完整兼容表头（全部 35 列，与服务端 `CSV_FIELDS` 100% 一致）

如需同时写入粉丝数 / 互动量、手动热度或排队估算，可按以下完整表头输出（未知字段留空即可；旧版 CSV 仍可省略最后两列）：

```csv
id,day,priority,bought,route_order,artist,handle,circle,hall,map_id,booth,booth_tier,is_wall,is_r18,menu_ready,genre,characters,budget,budget_confirmed,followers,post_likes,post_retweets,post_bookmarks,venue_only,queue_mins_override,notes,memo,links,x,y,ax,ay,is_custom,heat_override,popularity_preset
```

### 4.3 关键字段约束

| 字段 | 类型 / 枚举 | 规范说明 |
| :--- | :--- | :--- |
| `day` | 整数 `1` / `2` / `3` | 必填，对应 Comiket 第 1/2/3 日 |
| `priority` | `S` / `A` / `B` / `C` / `NONE` | 必填，默认按热度自动分级 |
| `artist` | 字符串 | 必填（与 `booth` 至少填一项） |
| `handle` | `@username` | 建议填写，合并导入时按 `(handle, day)` 自动去重 |
| `circle` | 字符串 | 社团名，未知可留空 |
| `booth` | 字符串 | 必填，务必保留 `a`/`b`/`ab` 后缀，例如 `東1 ア-04ab`、`東7 I-13a`、`西1 ひ-04b` |
| `booth_tier` | `""` / `shutter` / `wall` / `corner` / `island` / `corporate` | 可选，留空由服务端按展位号自动识别 |
| `is_wall`, `is_r18`, `menu_ready`, `venue_only`, `budget_confirmed`, `bought`, `is_custom` | `true` / `false` | 统一小写布尔值 |
| `budget`, `followers`, `post_likes`, `post_retweets`, `post_bookmarks`, `queue_mins_override`, `route_order` | 非负整数或留空 | 纯数字，不加千分位逗号或货币符号；未知时留空 |
| `heat_override` | 0–100 的数字或留空 | 仅在用户指定手动热度分时填写。填 `0` 表示零分，留空才使用自动计算值 |
| `popularity_preset` | `cold` / `normal` / `hot` / `very_hot` 或留空 | 用户指定的冷门、一般、热门或超热门档位。未指定时留空，手动热度分优先 |
| `notes`, `memo` | 字符串 | `notes` 须标明 `来自昵称` / `来自简介` / `来自置顶`；含逗号、双引号或换行时按 RFC 4180 用双引号包裹并双写内部引号 |
| `links` | `标签\|https://...` | 多条以 ` ; ` 分隔，仅允许 `http://` 或 `https://` |

### 4.4 标准输出样例（纯虚构占位符，可直接用于导入验证）

```csv
day,priority,artist,handle,circle,booth,is_wall,is_r18,menu_ready,venue_only,genre,characters,budget,budget_confirmed,notes,memo,links
1,S,Sample Artist A,@sample_artist_a,Sample Circle A,東1 ア-04ab,true,false,true,true,原创插画,原创角色A,3000,true,"来自昵称｜新刊画集套组 ¥3,000，含会场限定纸袋",开场优先冲,お品書き|https://x.com/sample_artist_a/status/1000000000000000001
1,A,Sample Artist B,@sample_artist_b,Sample Circle B,東7 I-13a,false,false,true,false,游戏二创,示例角色B,2000,true,"来自简介｜新刊插画本 ¥1,500 + 亚克力立牌 ¥500",东7顺路,告知|https://x.com/sample_artist_b/status/1000000000000000002
3,B,Sample Artist C,@sample_artist_c,Sample Circle C,西1 ひ-04b,false,false,false,false,设计设定集,原创设计,,false,"来自置顶｜菜单未出，待后续确认",留意后续菜单,主页|https://x.com/sample_artist_c
```

---

## 5. 交付与导入说明

1. 写入 `./comiket-import/booths.csv`（UTF-8）后，用标准 CSV 解析器自检无错列、无空展位号、无非 HTTP(S) 链接。
2. 向用户汇报：已扫描关注数、规则直接确认数、主页深挖确认数、是否触发上限或限流停止（以及 `remaining.json` 剩余数量）。
3. 提示用户打开 Comiket Planner → 「📤 导入 CSV」→ 选择 `comiket-import/booths.csv` → 选择「➕ 合并追加」（保留已买勾选）或「♻️ 覆盖导入」即可完成导入，并在页面内微调优先级。
