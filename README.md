# F12 截图工具

Windows 便携截图工具。[下载 Windows 64 位便携包](https://github.com/nullptr0xf/ScreenShot/raw/refs/heads/main/F12Shot-Windows-x64.zip)，完整解压到可写目录，保留 `_F12Runtime` 文件夹，双击 `F12截图.exe` 启动。按 **F12** 截图。右键系统托盘中的相机图标可以绑定其他按键，或选择输出质量：

| 选项 | 文件 | 适用场景 |
| --- | --- | --- |
| 原图 PNG（无损） | `.png` | 原始分辨率、逐像素保留 RGB，适合修图和存档 |
| 压缩 JPEG（质量 90，默认） | `.jpg` | 原始分辨率、4:4:4、渐进式编码，适合分享 |

每次只保存一张，路径为 `截图\程序名\`。选择立即生效，和按键一起保存在程序旁的 `hotkey.ini`。复制到 U 盘时可一并带上配置。已排队的截图仍使用按键触发时的格式；拔盘前请等待写入完成并安全弹出。

详见[使用说明](./使用说明.txt)。

## 从源码运行与打包

在 Windows x64、Python 3.12 的虚拟环境中执行：

```powershell
python -m pip install -r requirements.txt
python -m unittest -v test_quality
python -m PyInstaller --onedir --windowed --contents-directory _F12Runtime --name F12截图 --icon 图标.ico --add-data "shutter.wav;." --collect-submodules comtypes f12shot.py
```

运行 `python f12shot.py` 启动源码版。运行 `dist\F12截图\F12截图.exe --test-output` 按当前设置生成一张合成测试图，不读取屏幕。
