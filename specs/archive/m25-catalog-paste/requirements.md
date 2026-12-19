# M25 需求：Comiket Web カタログ粘贴导入

## 目标
在现有离线粘贴识别中识别 `classic-webcatalog.circle.ms` 复制文本，保持通用文本解析回退，并支持一次粘贴多个社团。

## 范围与规则
- Web Catalog 块首个非空行作为社团名。
- `サークルの詳細へ` 后出现的 circle.ms URL 作为社团链接；不联网、不抓取、不调用 AI。
- `配置情報` 下一条有效行解析 `曜日 馆区块编号半格`；曜日按 `event_config.days` 日期映射，馆、区块、编号、`ab/a/b` 映射到现有 `booth_cells`。
- `執筆者名` 下一条有效行作为画师。
- 忽略 `登録状況`、`お気に入り登録`、`頒布物` 及空的 `*` 列表项。
- 多社团按 circle.ms 链接或社团名块切分，批量返回；旧 `parseBoothText` 保持单条兼容并回退通用解析。
- 不确定字段留空并进入现有确认表格；不自动猜热度。
- Python 后端与浏览器 JS 同构，Web 与离线行为一致。

## 验收标准
- KS' Works 样例得到 `circle=KS' Works`、`artist=KS`、火曜日对应日、`booth=東1 ケ-30ab`（或按格库标准化结果）、东馆 a/b。
- 覆盖多社团连贴、缺执笔者、无半格、西/南馆、乱序空行；Python/JS 结果一致。
- 旧 M18 测试全部通过，`agent_guard.py run-tests` 与 `check-submit` 通过。
