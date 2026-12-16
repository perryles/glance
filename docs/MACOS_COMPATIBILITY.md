# Sonoma 与 Intel 发布验收

现有 v1.2.1 仍是开发证书签名、未公证的公开包。从 GitHub 下载同一 SHA-256 的 DMG 后离线提取核对：主程序、红外服务与探针只有 arm64，最低系统 15.0；内嵌描述文件仅列出一台设备，不含全设备授权。不要将源码修改或无签名构建当作已替换下载。此次把源码部署目标降至 macOS 14.0，保留 macOS 15+ 原有窗口与锁图标动画；Sonoma 用按需打开的系统设置场景和普通替换动画。未完成引导或未确认安全说明时，仍不得进入设置。Release 明确构建 arm64 + x86_64；签名构建中的相机帮助程序与宿主沿用同一部署版本和架构。

## 构建与检查

- GitHub Actions 的 macOS 兼容检查使用标准公开仓库 macOS runner，无需证书或私钥；它只编译无签名的 Universal App，省略红外帮助程序，检查 plist 与实际 Mach-O。该 CI 不是签名、安装或生物识别验收。
- 要用真实发布包复查，按[正式发版验收](PUBLIC_MACOS_RELEASE.md)签名、公证，再对挂载后的应用执行 `python3 tools/verify_macos_compatibility.py /path/to/Glance.app --require-infrared`（发布包含红外帮助程序时）。检查同时覆盖 App、Sparkle 和包内的原生帮助程序。
- 在没有开发配置文件的真实 Mac 上，从下载的同一 SHA-256 DMG 拖入「应用程序」。分别测试 Sonoma Apple Silicon、Sonoma Intel，再测 macOS 15+ 一台；Rosetta 不能代替 Intel 原生硬件。首次启动应出现菜单栏入口和引导；未确认安全说明不能直接打开设置，完成后设置可打开、关闭并从菜单重新打开。
- 各平台分别验证正常权限提示、已登记摄像头、脸部模型加载与锁屏回退；关闭应用后没有残留摄像头占用。发版升级还要验证旧钥匙串身份和更新签名不变。红外功能应有单独的 BRIO 实机记录。不得靠关闭 Gatekeeper 验收。

参考 Apple 的 [Universal 二进制说明](https://developer.apple.com/documentation/apple-silicon/building-a-universal-macos-binary)与[窗口版本兼容说明](https://developer.apple.com/documentation/swiftui/customizing-window-styles-and-state-restoration-behavior-in-macos)。
