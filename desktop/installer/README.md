# Windows 安装包

从仓库根目录用 PowerShell 执行以下命令。先准备好完整的 `.artifacts/desktop/stage`，其中必须有 `PukeyDesk.exe` 及其运行所需文件。打包时会递归纳入所有文件，包括隐藏文件，请使用专门的发布目录，切勿混入本地日志、存档或测试数据。

```powershell
.\desktop\installer\build.ps1
.\desktop\installer\smoke.ps1
```

首个命令下载 NSIS 3.13 到 `.artifacts/installer`，校验 ZIP 的 SHA-256 后私有解压编译，无需将 NSIS 加入系统路径。离线构建可预放同一份 [NSIS 3.13 ZIP](https://downloads.sourceforge.net/project/nsis/NSIS%203/3.13/nsis-3.13.zip) 到 `.artifacts/installer/nsis-3.13.zip`。输出 `output/PukeyDesk-0.1.11-Setup.exe` 和文件摘要。此构建不提供代码签名。

第二个命令会在当前用户下短暂注册安装并创建开始菜单入口，已有安装或同名快捷方式时退出。它验证自定义路径、安装文件摘要和快捷方式，运行客户端离线自检，再卸载、原位置重装、复测并比对历史回放摘要。测试数据保留在 .artifacts/installer 下，不连接游戏。

默认位置是 `%LOCALAPPDATA%\Programs\PukeyDesk`，只为当前用户注册，不要求管理员权限。中文向导可以选择任意有写入权限的空目录和是否创建桌面快捷方式。也可以静默安装，`/D=` 必须在末尾，值使用绝对路径，不加引号。

```powershell
Start-Process -FilePath '.\output\PukeyDesk-0.1.11-Setup.exe' -ArgumentList "/S /D=$env:LOCALAPPDATA\Programs\Pukey Desk" -Wait
```

卸载前关闭客户端，在 Windows 设置的“已安装的应用”中选择 Pukey Desk，或运行安装目录里的 Uninstall.exe。静默卸载可加 /S。卸载器按打包清单删文件，保留安装目录下的 data。仅含带 .pukey-desk-v1 标记的普通 data 目录时允许原路径重装。打包脚本拒绝包含 data 的发布目录。
