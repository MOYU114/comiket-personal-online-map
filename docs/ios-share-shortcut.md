# iPhone 快捷指令：从 X 分享到 Comiket Planner 粘贴识别

iOS Safari 目前不支持 Web Share Target，可以通过系统自带的「快捷指令（Shortcuts）」实现一键把推文文字或链接分享到 Comiket Planner 的粘贴识别框。

> **隐私说明**：`share_text` / `share_url` 参数只在浏览器本地读取并填入粘贴识别框，页面加载后会立即通过 `history.replaceState` 从地址栏清除，不会写入服务器日志，也不会访问 X 接口。

## 配置步骤（约 1 分钟）

1. 打开 iPhone 自带的 **快捷指令** App，点击右上角 **+** 新建快捷指令，命名为 `添加到 Comiket`。
2. 点击顶部名称下拉菜单 → 打开 **在共享表单中显示**；接收类型选择 **文本** 和 **URL**。
3. 添加动作 1：**URL 编码**
   - 输入选择：`快捷指令输入`
4. 添加动作 2：**URL**
   - 填入你的 Comiket Planner 访问地址并拼接参数（将 `<your-comiket-host>` 替换为实际域名）：
     `https://<your-comiket-host>/?share_text=[URL 编码后的文本]`
5. 添加动作 3：**打开 URL**
   - 输入选择：上一步生成的 URL。
6. 点击完成保存。

## 使用方法

1. 在 X App 中看到画师配置告知或お品書き时，点 **分享**（或先用系统「实况文本」从图片复制文字）。
2. 在共享表单中选择 **添加到 Comiket**。
3. 浏览器打开 Comiket Planner 后会自动弹出「添加摊位」粘贴识别框并填入内容、本地识别展位与社团信息，地址栏参数随即自动清除。
4. 确认优先级（S/A/B/C）后点击保存即可。
