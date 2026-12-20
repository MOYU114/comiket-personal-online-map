---
phase: phase-m30
specs:
  - specs/m30-booth-region-annotation
branch: test/integration
reviewed_commit: e3f98926391e82fdcf69c6d3b6c75488147dd009
scope: editor
scope_exempt: "editor 新增独立路径：backend/regions.py 负责区域验证和存储，static/core/region_cells.js 负责真实格选择，static/core/region_editor.js 和 static/region_editor.css 负责编辑交互与样式，static/core/region_store.js 负责区域离线队列，避免侵入动线模块；offline: static/sw.js 仅预缓存区域模块和样式；venue: 未修改场馆文件，仅只读复用 MapViewport、booth_cells；共享 static/mobile.js 排除工具栏触摸。"
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: workbuddy-review
implementer: workbuddy
spec_partial: false
release_revision: ""
release_url: ""
updated_at: 2026-12-20T02:21:53+08:00
review_override: "jing 2026-12-20T02:21:53+08:00 (owner override, no Claude approval; status was CHANGES_REQUESTED)"
---

# M30 · 摊位网格自由框选、区域染色与备注

## 独立代审 · Round 1 · WorkBuddy（受委托接手）

**请求修改。** 本轮只审 `e3f98926391e82fdcf69c6d3b6c75488147dd009`。已核实 [CI 50518312253](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50518312253) 两个 verify 均成功，`check-spec` 通过。对照了四件套、接口、架构、实现和测试。独立在临时库上抽查 Chrome 1440×900、375×812 触屏模拟：12→28→27 格、撤销重做、属性回填、半格覆盖、同页断网重连及删除通过，5 站 ID 与路径点一致。以下情况未被原回归覆盖。

### R1（高）另一标签页的离线保存会覆盖尚未上传的不同区域

`static/core/region_store.js:13–35,38–60`：每个实例只在首次 open 读一次快照，之后保存和网络回包都基于各自内存中的 rows/pending 整包覆盖同一 meta 键。实例内的 Promise 链不能串行化跨标签写入。

复现：Node 下用仓库 `ComiketIDBStore.getStore()` 的共享内存适配器创建两个独立 RegionStore，均离线、先后打开同一用户/届次/地图并等待读完。实例 A 保存 id=a，持久队列为 `[a]`；实例 B 保存 id=b，队列变成 `[b]`。丢弃两个实例，第三个实例联网重开原图，仅发送 b。两次保存均成功，a 无法恢复。与设计中的“异 ID 不覆盖”冲突。

请对同一作用域的持久化读改写做跨实例原子合并，或按 ID 存储并保证回包只确认已发送的对应修订。补两实例异 ID 离线写入、关闭重开、延迟回包与另一页新增/删除交错的回归；用真实共享 IndexedDB 再验，确认没有丢失或复活。

### R2（中）区域选格时仍可打开加摊表单，两个编辑流程同时生效

`static/app.js:557–563,2778–2810,2967,3236`、`static/core/region_cells.js:81–112`：仅拦截了模式按钮和部分地图入口。桌面 Chrome 开启网格 → 新建标记 → 框选，再调用「添加」按钮绑定的 `openXModal()`；实测 `[regionEditor.active(), !!boothSession]` 从 `[true,false]` 变为 `[true,true]`。此时表单还能发起地图选位，但区域手势仍优先截获选格，违反需求中的加摊互斥。

请在加摊、编辑摊位及外部选位共用入口统一互斥，保留已选格和历史，不要静默丢弃草稿。补桌面与移动端从按钮/粘贴进入、取消或保存区域后正常加摊、从摊位表单反向进入区域的回归。

### R3（中）冷启动后未重新打开原图网格时，离线队列不会自动重传

`static/core/region_editor.js:30–38`、`static/core/region_store.js:11–25,65–66`：refresh 只遍历本次已 open 的 states，而 open 依赖开启网格和当前地图。独立存储测试中，离线写入后销毁实例，新实例联网 refresh，再只打开另一张图并 refresh，待发 ID 均未发送；直到打开原图才发出。原浏览器用例在同一页重连，未覆盖这一情况。

请在恢复当前用户与届次后，主动发现其各图待发队列并在启动/联网/重新聚焦时处理，不依赖打开原图；补离线保存和删除后关闭页面、联网重启且网格关闭或停在其他图的回归，验证只同步当前账号与届次。

请逐项回复 R1–R3，补测并同步 testing.md，以最新特性 SHA 和双环境 CI 结果提交 `FIXED_READY_FOR_REVERIFY`。

## 开发方提审记录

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

### 主管 override 合入 · 2026-12-20 02:21（看板按钮）
jing 于 2026-12-20 02:21 (+0800) 在进度看板上点击「⚠ 跳过 Claude 审核，我已自审直接合入」。
本单**未经 Claude 审核通过**：override 时状态为 `CHANGES_REQUESTED`（第 1 轮），由 jing 本人审核后合入 `reviewed_commit` e3f9892。上面的状态与终止标记由合并脚本按 jing 的 override 写入，隐私检查照常执行；其他检查的结果只作提醒，见合入输出。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
