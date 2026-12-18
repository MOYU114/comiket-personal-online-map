# 跨模块整体架构设计（PC Web / Mobile Web / Android Offline App）

## 1. 多端共享核心架构

```mermaid
flowchart TB
    subgraph SharedCore["共享核心层（单仓库单一真源）"]
        UI["响应式 UI + 底部抽屉 + 手势引擎\n(static/index.html · styles.css · app.js)"]
        VecMap["真矢量地图引擎\n(官方 PDF→SVG + 原生 SVG viewBox 缩放)"]
        CoreEngine["同构业务核心（Python + JS 对齐测试向量）\n坐标解析 coords · 走廊 Dijkstra + 热度路由 router · 校准 Homography"]
        Adapter["统一 DataProvider 抽象接口"]
    end

    subgraph WebRuntime["PC / 手机 Web 端 (Cloud Run)"]
        WebProv["WebApiProvider (REST + HttpOnly Cookie)"]
        PyBackend["Python ThreadingHTTPServer + SQLite + GCS + Per-User Sheets"]
    end

    subgraph AndroidRuntime["Android 离线 App 端 (Capacitor APK)"]
        AndProv["AndroidSqliteProvider (@capacitor-community/sqlite)"]
        LocalIO["本地 CSV/JSON 导入导出 + 联网按需云端双向同步"]
        GPS["Android 原生 GPS + 罗盘朝向 + Big Sight 单应性校准"]
    end

    UI --> VecMap
    UI --> CoreEngine
    UI --> Adapter
    Adapter --> WebProv --> PyBackend
    Adapter --> AndProv
    AndProv --> LocalIO
    UI --> GPS
```

## 2. 模块边界与依赖关系

- **M0（治理与门禁）**：所有后续模块的前置底座，定义 `AGENTS.md`、Spec 目录规范、`agent_guard.py` 与 CI 流水线。
- **M1（移动端适配）与 M2（真矢量缩放）**：可并行开发；M1 专注布局/手势/底部抽屉/PWA，M2 专注 SVG 底图管线与 `viewBox` 渲染，两者在 `mapStageWrap` 交互层解耦对接。
- **M3（Android 离线端）**：依赖 M1 + M2 完成后的移动端矢量体验，引入同构 JS 寻路引擎、`DataProvider` 适配层与 Capacitor Android 工程 + GitHub Actions APK 自动打包。
- **M4（GPS 定位与保底路线跟随）**：基于 M2 的地图坐标空间与 M3 的 Android 定位能力，提供自由开关、Big Sight 坐标校准与蓝点跟随（不破坏既有路线）。
- **M5（实时动态路径重算）**：建立在 M4 实时位置与现有热度/时间路由模型之上，以实验性双模式开关形式提供非破坏性重算建议。
- **M15（以地图为主的编辑交互与点选添加）**：新增 `static/core/map_editor.js` 纯核心引擎（2×2% 空间网格索引、双级 LOD 合批 SVG 格线、`pan`/`add`/`select` 交互状态机、框选几何、平移惯性与路由调序辅助）及 `GET /api/booth-cells` 懒加载接口，与 M12 半格涂色、M1 移动端底部抽屉及 M18 粘贴识别无缝协同。
