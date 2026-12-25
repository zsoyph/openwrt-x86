# OpenWrt main x86-64 · Linux 6.18.67
定制开发版。通过 Actions 的 Build OpenWrt 工作流构建。构建成功后下载四种镜像、manifest、配置及 SHA256，保存 14 天。日志保存 7 天。运行测试需另行验证。

官方 OpenWrt 主线与 feeds 固定在 sources.lock.json。使用 ImmortalWrt 6.18 的全锥形组件和连接跟踪补丁，按需引入旧工程的应用、后端、翻译与界面调整。保留官方软件源。网卡按 eth0 WAN、其余 eth 口 LAN，单口保留系统默认。

[迁移方案](docs/方案.md) · [42 个应用](migration/selected-packages.json) · [关键包](configs/required.list) · [上游致谢](migration/reference-r12/ACKNOWLEDGEMENTS.md)

在全新 Linux 工作目录运行 python3 scripts/check-inputs.py、python3 scripts/prepare.py、bash scripts/build.sh。依赖见工作流。配置检查列出旧符号差异并拦截缺少应用或关键包的构建。归档脚本仅供参考，请使用根目录 scripts 入口。

QuickStart 固定使用上游预编译后端 0.13.0-r1 和 LuCI 0.12.10-r1，保留提前启动与 OAF 入口修复，使用官方 OpenWrt 软件源。
