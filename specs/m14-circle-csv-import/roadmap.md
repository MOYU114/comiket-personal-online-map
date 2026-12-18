# 路线图：M14

- [ ] 准备样例 fixtures：UTF-8 / Shift_JIS カタログ チェックリスト（a、b、a+b、UnKnown、Color），一份通用表格；**向 jing 要一份真实 Web カタログ导出文件核对第 23 列以后**
- [ ] `backend/catalog_csv.py`：格式识别、解码、カタログ解析、通用列名映射
- [ ] `/api/booths/import-preview` + 行级确认导入
- [ ] 前端导入预览表（可编辑、色号映射、届次提示），手机布局
- [ ] 添加摊位弹窗：X 链接改为选填，去重规则调整
- [ ] 离线 App 同构实现 `static/core/catalog_csv.js` + 黄金测试
- [ ] （可选）导出カタログ チェックリスト CSV
- [ ] 更新 testing.md，提审
