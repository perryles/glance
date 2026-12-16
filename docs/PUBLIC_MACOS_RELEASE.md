# Glance 对外 macOS 安装包验收

[#1](https://github.com/perryles/glance/issues/1) 报告 v1.2.1 的 Apple Development 签名和只含一台 Mac 的开发描述文件，导致其他设备在进程启动前被拒绝。旧发布说明也明确该包未作 Developer ID 公证。[#2](https://github.com/perryles/glance/issues/2) 是替换上游安装后打不开的报告；症状相近，但没有签名诊断，不能仅凭截图断定是同一原因。关闭 Issue 不代表制品已替换。

1. 在 macOS 上，用现有发行团队的 **Developer ID Application** 证书和匹配私钥做 Release 构建，启用 Hardened Runtime。先确认发行团队和现有安装的钥匙串访问组；不要通过丢弃钥匙串组或修改身份标识解决签名错误。不同 Team ID 的构建需要单独的升级与凭据迁移验证。
2. 核对公证前的 Developer ID macOS 描述文件：尚未过期，支持所有设备（`ProvisionsAllDevices`），且授权实际签名中的应用标识与保护的钥匙串组。参见 [Apple TN3125](https://developer.apple.com/documentation/technotes/tn3125-inside-code-signing-provisioning-profiles)。签名应用和最终 DMG，只公证最外层的 DMG，检查公证日志并附 DMG 票据。Apple 会为其中的已签名应用生成票据，无需单独公证或附应用票据。参见 [Apple 打包指南](https://developer.apple.com/documentation/xcode/packaging-mac-software-for-distribution)。
3. 对**最终、准备上传**的 DMG 执行：`python3 tools/verify_public_macos_release.py /path/to/Glance-<版本>.dmg --team <预期团队ID> --version <版本>`。它检查应用及 DMG 的发行身份、DMG 公证票据、嵌套应用签名、应用 Hardened Runtime、描述文件、Gatekeeper，以及兼容性工具定义的通用架构和 Sonoma 要求。再用现有 `tools/release_selftest.py` 检查版本与 Sparkle；对最终 DMG 生成签名后不要再改包。
4. 在非构建 Mac，使用浏览器下载带隔离标记的同一 DMG，由 Finder 安装并启动。实际测试首次安装以及从上游安装、从旧 Glance 版本迁移；记录系统版本、架构和结果。没有 Intel 或最低支持系统的实测，不在发布说明中声称已验证。最后对照上传文件的 SHA-256。

本验收工具不能代替签发证书、签名、公证或真实安装。开发包即使能在构建 Mac 上启动，也不得作为修复发布。

仅验证策略可运行 `python3 -m unittest discover -s tools -p test_verify_public_macos_release.py`。这些合成用例不执行 macOS 签名命令或安装应用。
