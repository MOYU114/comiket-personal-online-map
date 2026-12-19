---
phase: phase-m30
specs:
  - specs/m30-booth-region-annotation
branch: test/integration
reviewed_commit: e3f98926391e82fdcf69c6d3b6c75488147dd009
scope: editor
scope_exempt: "editor 新增独立路径：backend/regions.py 负责区域验证和存储，static/core/region_cells.js 负责真实格选择，static/core/region_editor.js 和 static/region_editor.css 负责编辑交互与样式，static/core/region_store.js 负责区域离线队列，避免侵入动线模块；offline: static/sw.js 仅预缓存区域模块和样式；venue: 未修改场馆文件，仅只读复用 MapViewport、booth_cells；共享 static/mobile.js 排除工具栏触摸。"
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: workbuddy
spec_partial: false
release_revision: ""
release_url: ""
updated_at: 2026-12-20T01:40:00+08:00
---

# M30 · 摊位网格自由框选、区域染色与备注

基线 deea372（已含 M26），分支 feat/m30-booth-region-annotation。独立整单，无未合入依赖。未包含并行 M29 代码。`route_editor_map.js` 只改网格绘制；路径、途经点控制及算法无改动。动线编辑期间关闭标记入口，标记中阻止进入动线编辑。M29 后续合并时需联测新入口。

正式数据按用户/届次/地图隔离，使用官方整格 key，灰格、浅色区域、个人半格依次绘制。断网先写 IDB，重连按 ID 重传，同一 ID 后到覆盖。未收到红字原图，依据文字场景验收；官方 C109 中カ/オ/エ归属東1。

#### 测试记录

- `python3 scripts/agent_guard.py run-tests`：最终特性 e3f9892、集成 64fa10f 各自 with-pymupdf 45/45（54s），without-pymupdf 45/45（70s）。集成于 494f1eb，仅总索引冲突，保留双方条目。
- [远端 CI 50518312253](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50518312253)：上述完整特性 SHA 的 verify (with-pymupdf) 与 verify (without-pymupdf) 均 success。
- `python3 tests/m30_preview.py <输出目录>`：临时示例库、真实页面，Chrome 桌面和触屏模拟。三次追加后扣除，12→28→27，撤销/重做后仅一条，双指中断不误选；半格覆盖与取消、属性回填、刷新、断网修改、重连、删除通过。标注前后 5 站 ID 与路径点一致。详见 [testing.md](../../specs/m30-booth-region-annotation/testing.md)。

#### 功能截图

手机端 375px 与桌面端 1440px，每组依次为手机和桌面。

1. 开启默认灰格，岛间过道留白。

![手机 375px 灰格](screenshots/phase-m30/mobile-375-01-grid.png)
![桌面 1440px 灰格](screenshots/phase-m30/desktop-1440-01-grid.png)

2. カ、オ、エ 多次框选扣除后的异形范围。

![手机 375px 框选](screenshots/phase-m30/mobile-375-02-selection.png)
![桌面 1440px 框选](screenshots/phase-m30/desktop-1440-02-selection.png)

3. 选色、透明度和多行备注。

![手机 375px 属性](screenshots/phase-m30/mobile-375-03-properties.png)
![桌面 1440px 属性](screenshots/phase-m30/desktop-1440-03-properties.png)

4. 保存后叠加当日目标半格。

![手机 375px 叠加](screenshots/phase-m30/mobile-375-04-saved.png)
![桌面 1440px 叠加](screenshots/phase-m30/desktop-1440-04-saved.png)

5. 管理列表中仅一条，查看范围与备注。

![手机 375px 管理](screenshots/phase-m30/mobile-375-05-manage.png)
![桌面 1440px 管理](screenshots/phase-m30/desktop-1440-05-manage.png)

6. 再次编辑已保存的区域。

![手机 375px 再编辑](screenshots/phase-m30/mobile-375-06-reedit.png)
![桌面 1440px 再编辑](screenshots/phase-m30/desktop-1440-06-reedit.png)
