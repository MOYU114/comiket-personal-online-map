# 设计：M19 `m19-skill-following-batch`

## 1. extract_following.js
- 配置：`{ scrollDelayMs: [3000, 6000], maxAccounts: 2000, stopPatterns: ["Rate limit", "Something went wrong", "Try again", "認証", "制限"] }`。
- 循环：读取当前可见的用户卡片（按 `[data-testid="UserCell"]`，选择器失效时退回到“含 `@` 账号的块”），抽取 displayName / handle / bio 文本 → 按 handle 去重 → `window.scrollBy(0, innerHeight * 0.8)` → 随机等待 → 连续 3 次没有新账号即结束。
- 检测到 `stopPatterns` 立即停止；结果通过下载 `following.json` 交付（或由 AI 的浏览器工具读取返回值）。

## 2. filter_candidates.mjs
- 输入 `following.json`，对 `displayName + "\n" + bio` 调用 M18 `booth_text_parser` 的解析函数；输出 `candidates.json`：`{handle, name, status: "confirmed"|"needs_profile", parsed}`。

## 3. 主页深挖（由 AI 执行，Skill 规定节奏）
- 仅对 `needs_profile`；打开主页后读取置顶推文文字 → 规则解析；仍失败才让 AI 阅读该页文字或识别告知图。
- 主页间隔 8–15 秒随机，每 20 个暂停 60–120 秒，最多 150 个；进度写 `progress.json`，可续跑。

## 4. 输出
- 复用 M10 的 CSV 契约；`notes` 写来源说明；不填的热度字段留空（由 M16 缺省规则处理）。
