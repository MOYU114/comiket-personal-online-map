---
name: comiket-x-research
description: 调研用户 X 关注的 Comiket 参展画师并按偏好分级，导出 Comiket Planner 标准 booths.csv
---

# Comiket 参展画师 AI 调研与标准 CSV 导出 Skill (`comiket-x-research`)

> **定位**：本 Skill 是 Comiket Planner 的唯一标准本地 AI 参展调研规范。你在用户的本地 AI 环境（Antigravity / Claude Code / Cursor / ChatGPT 等）中运行，读取用户自己提供的 X（Twitter）关注列表、书签或画师线索，结合用户个人偏好完成调研与分级，并导出 **100% 兼容 Comiket Planner 的标准 UTF-8 CSV** 到本地文件夹，供用户在网页端一键导入。

---

## 1. 隐私与安全红线

- **本地处理原则**：仅使用用户在当前会话中主动提供的 X 账号线索、导出文件或书签内容，不向任何第三方服务上传用户凭据或私有数据。
- **链接协议白名单**：所有写入 `links` 列的 URL 必须为合法的 `http://` 或 `https://` 链接，严禁输出 `javascript:`、`data:` 等非 HTTP(S) 链接。
- **防公式注入**：禁止在单元格内容开头写入未转义的表格公式字符（`=`, `+`, `-`）；`handle` 列以 `@` 开头时按标准 CSV 字段输出即可（Comiket Planner 导入时会自动规范化）。

---

## 2. 第一步：收集用户输入

开始调研前，向用户确认以下信息（若用户已提供则直接进入第二步）：

1. **目标届次**：默认 `C109`（也可指定其他届次，如 `C108` / `C110`）。
2. **参展日程**：用户计划参加哪几天（`1` / `2` / `3` 日目，可多选）。
3. **画师候选来源**：用户提供的方式之一：
   - 本地的 X 关注列表 / 书签导出文件或链接清单；
   - 浏览器中已登录的 X 关注页 / 列表页；
   - 用户手动列出的画师名或 `@handle` 清单。
4. **个人偏好与约束**：
   - 喜爱作品 / 领域（如原创、游戏二创、VTuber 等）与本命角色；
   - R18 偏好（接受 / 跳过 / 仅标注）；
   - 单摊预算参考与总预算上限（日元）；
   - 输出目录路径（默认 `./comiket-import/booths.csv`，也可按日程拆分保存到同一目录下如 `day1.csv`、`day2.csv`）。

---

## 3. 第二步：逐一调研参展信息

对每位候选画师核实其**是否确认参加目标届次**（查看置顶推文、简介、Comiket 告知推文、お品書き / 新刊菜单）。仅收录已确认参展（或用户明确要求保留待核实）的画师，并尽量提取以下完整信息：

1. **参展日程 (`day`)**：统一输出纯数字 `1`、`2` 或 `3`（不要写「1日目」等文本，虽然服务端兼容但标准格式为纯数字）。
2. **精确展位号 (`booth`)**：
   - **务必保留半摊字母 `a` / `b` / `ab` 后缀**，这是 Comiket Planner 自动解析官方矢量地图 CAD 精准坐标的唯一依据；
   - 标准格式示例：`東1 ア-04ab`、`東2 ス-27ab`、`東7 I-13a`、`西1 ひ-04b`、`西3ホール No.1111`（企业摊）；
   - 馆号使用日文汉字 `東` / `西` / `南` + 数字，与区块/编号间保留一个空格。
3. **画师与社团信息**：
   - `artist`：画师常用名；
   - `handle`：X 账号，以 `@` 开头（占位示例：`@sample_artist_a`）；
   - `circle`：社团名（サークル名）。
4. **摊位属性标记**（全部使用小写 `true` 或 `false`）：
   - `is_wall`：是否为壁摊或门摊（シャッター前 / 壁配置）；
   - `is_r18`：是否含成年向（R18）刊物；
   - `menu_ready`：是否已发布正式菜单（お品書き）；
   - `venue_only`：是否有会场限定品或明确无通贩。
5. **内容与预算**：
   - `genre`：作品 / 领域分类（如 `原创`、`游戏二创`、`设计画集`）；
   - `characters`：涉及角色或内容关键词；
   - `budget`：纯数字日元整数（不含 `¥` 或逗号，例如 `3000`；未公布价格时给合理估算如 `2000` 并令 `budget_confirmed=false`）；
   - `budget_confirmed`：价格是否已由菜单确认（`true` / `false`）。
6. **备注与参考链接**：
   - `notes`：简洁中文备注，涵盖新刊套组、价格明细、会场限定、通贩计划与推荐理由；
   - `memo`：现场提醒（可留空，如「优先冲」「需早到」）；
   - `links`：格式为 `标签|https://x.com/...`，多条链接用 ` ; `（前后各一个空格加分号）分隔。示例：
     `お品書き|https://x.com/sample_artist_a/status/1000000000000000001 ; 告知|https://x.com/sample_artist_a/status/1000000000000000002`。

---

## 4. 第三步：按用户偏好分级 (`priority`)

结合用户口味、摊位热度、是否会场限定与预算上限，为每个摊位给出建议优先级：

| 级别 | 含义 | 判定建议 |
| :--- | :--- | :--- |
| `S` | **必去** | 本命画师、超高人气门摊/壁摊、明确会场限定且无通贩 |
| `A` | **优先** | 非常想购入的新刊 / 画集，或与用户偏好高度契合 |
| `B` | **顺路** | 有兴趣，在同馆或相邻动线上可顺带购买 |
| `C` | **备选** | 时间与预算充裕时再逛 |
| `NONE` | **暂不去 / 观望** | 仅留档记录，暂不纳入自动动线规划 |

---

## 5. 第四步：唯一标准 CSV 输出契约（严格对齐 `backend/db.py` `CSV_FIELDS`）

### 5.1 核心必含表头（推荐 17 列）

AI 调研导出时，**至少包含以下 17 个标准列名**（顺序可固定如下，Comiket Planner 服务端按列名读取，并自动根据 `booth` 解析 `hall`、`map_id`、`x`、`y`、`ax`、`ay` 官方精确坐标）：

```csv
day,priority,artist,handle,circle,booth,is_wall,is_r18,menu_ready,venue_only,genre,characters,budget,budget_confirmed,notes,memo,links
```

### 5.2 完整兼容表头（全部 35 列，与服务端 `CSV_FIELDS` 100% 一致）

如需同时写入热度互动量、摊位层级覆写或排队估算，可按以下完整表头输出。无需填写的坐标列与系统列留空，旧版 CSV 仍可省略最后两列。

```csv
id,day,priority,bought,route_order,artist,handle,circle,hall,map_id,booth,booth_tier,is_wall,is_r18,menu_ready,genre,characters,budget,budget_confirmed,followers,post_likes,post_retweets,post_bookmarks,venue_only,queue_mins_override,notes,memo,links,x,y,ax,ay,is_custom,heat_override,popularity_preset
```

### 5.3 关键字段约束

| 字段 | 类型 / 枚举 | 规范说明 |
| :--- | :--- | :--- |
| `day` | 整数 `1` / `2` / `3` | 必填，对应 Comiket 第 1/2/3 日 |
| `priority` | `S` / `A` / `B` / `C` / `NONE` | 必填，默认 `A` |
| `artist` | 字符串 | 必填（与 `booth` 至少填一项） |
| `handle` | `@username` | 建议填写，合并导入时用于按 `(handle, day)` 自动去重 |
| `circle` | 字符串 | 社团名，未知可留空 |
| `booth` | 字符串 | 必填，保留 `a`/`b`/`ab` 后缀，例如 `東1 ア-04ab`、`東7 I-13a`、`西1 ひ-04b` |
| `booth_tier` | `""` / `shutter` / `wall` / `corner` / `island` / `corporate` | 可选，留空由服务端按展位号自动识别 |
| `is_wall`, `is_r18`, `menu_ready`, `venue_only`, `budget_confirmed`, `bought`, `is_custom` | `true` / `false` | 统一小写布尔值 |
| `budget`, `followers`, `post_likes`, `post_retweets`, `post_bookmarks`, `queue_mins_override`, `route_order` | 非负整数 | 纯数字，不加千分位逗号或货币符号 |
| `heat_override` | 0–100 的数字或留空 | 仅在用户指定手动热度分时填写。填 `0` 表示零分，留空才使用自动计算值 |
| `popularity_preset` | `cold` / `normal` / `hot` / `very_hot` 或留空 | 用户指定的冷门、一般、热门或超热门档位。未指定时留空，手动热度分优先 |
| `notes`, `memo` | 字符串 | 含逗号、双引号或换行时按 RFC 4180 用双引号包裹并双写内部引号 |
| `links` | `标签\|https://...` | 多条以 ` ; ` 分隔，仅允许 `http://` 或 `https://` |
| `id`, `hall`, `map_id`, `x`, `y`, `ax`, `ay` | 可省略 / 留空 | 导入时由 Comiket Planner 自动生成 ID 并精确解析官方地图坐标 |

### 5.4 标准输出样例（纯占位符，可直接用于导入验证）

```csv
day,priority,artist,handle,circle,booth,is_wall,is_r18,menu_ready,venue_only,genre,characters,budget,budget_confirmed,notes,memo,links
1,S,Sample Artist A,@sample_artist_a,Sample Circle A,東1 ア-04ab,true,false,true,true,原创插画,原创角色A,3000,true,"新刊画集套组 ¥3,000，含会场限定纸袋",开场优先冲,お品書き|https://x.com/sample_artist_a/status/1000000000000000001
1,A,Sample Artist B,@sample_artist_b,Sample Circle B,東7 I-13a,false,false,true,false,游戏二创,示例角色B,2000,true,"新刊插画本 ¥1,500 + 亚克力立牌 ¥500",东7顺路,告知|https://x.com/sample_artist_b/status/1000000000000000002
3,A,Sample Artist C,@sample_artist_c,Sample Circle C,西1 ひ-04b,false,false,false,false,设计设定集,原创设计,2500,false,"菜单未出，按往届画集估价 ¥2,500",留意后续菜单,主页|https://x.com/sample_artist_c
```

---

## 6. 第五步：文件落盘与交付复核

1. 将结果以 **UTF-8** 编码写入用户指定的本地文件夹（默认 `./comiket-import/booths.csv`；若按天分文件，也请统一放在同一目录如 `./comiket-import/day1.csv`、`./comiket-import/day2.csv`）。
2. 写入完成后，先自检 CSV 能否被标准 CSV 解析器无错读取，确认无错列、无空展位号、无非 HTTP(S) 链接。
3. 向用户输出简明复核报告：
   - 按日程（Day 1 / 2 / 3）与优先级（S / A / B / C）统计摊位数与总预算估算；
   - 标出尚未公布展位号或菜单待确认的画师；
   - 提醒用户打开 Comiket Planner 网页端 → 点击「📤 导入 CSV」→ 选择导出的 `.csv` 文件或整个输出文件夹 → 选择「➕ 合并追加」（保留本地已打卡「已买」状态）或「♻️ 覆盖现有清单」即可完成导入并自动规划路线。
