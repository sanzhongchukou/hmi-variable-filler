# HMI 变量批量填写器

按可编辑的动作序列，向工控组态软件（海为 SCADA、Excel、任意表格类软件）批量填写变量名。

## 功能

- **动作序列可编辑**：`key:enter` / `paste` / `click:x,y` / `dclick:x,y` / `type:文字` / `wait:秒`，行尾 `@0.3` 指定该步后等待
- **多配置管理**：新建 / 重命名 / 复制 / 删除，每个配置独立保存清单+序列+窗口+起点
- **起点灵活**：从当前鼠标指针位置或当前光标处开始，程序不点鼠标
- **运行期热键**：暂停/继续、中止，任何前台程序下都响应，键可自定义
- **深浅主题**：跟随系统 / 浅色 / 深色
- **安全校验**：倒计时结束校验鼠标下的窗口，不匹配直接中止，绝不打到别的程序
- **倒计时提示**：屏幕右上角小窗，DPI 自适应

## 下载使用

到 [Releases](../../releases) 下载 `HMI变量批量填写器.exe`，放到任意目录双击运行。
配置存放在 exe 同目录的 `profiles\` 下，整个文件夹拷走即可迁移。

## 从源码运行

```bash
pip install openpyxl pillow pyinstaller
python hmi_filler.py
```

## 打包

```powershell
powershell -ExecutionPolicy Bypass -File build_release.ps1 -Version 2.1.0
```

## 作者

sanzhongchukou@gmail.com
