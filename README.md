# OpenWrt x86-64 / Linux 6.18

独立仓库：https://github.com/zsoyph/openwrt-x86

目标是采用 OpenWrt 官方 main 固定提交，制作 Linux 6.18.67 的 x86-64 定制固件。
这不是 OpenWrt 官方稳定发行版；官方 25.12.6 的 x86 内核为 6.12。

当前阶段：工程初始化及迁移输入归档。尚未完成插件、内核补丁迁移，尚未生成或测试本项目固件。

- [方案及验收要求](docs/方案.md)
- [42 个应用与迁移版本](migration/selected-packages.json)
- [旧工程选包参考](migration/selected-packages.config)
- [官方源码锁定](sources.lock.json)
- [上游引用与致谢](migration/reference-r12/ACKNOWLEDGEMENTS.md)

`migration/reference-r12` 仅保存旧 ImmortalWrt 配方、菜单、翻译及修复证据。
不能直接运行其中 prepare.py 或将旧 core.patch、完整 .config 应用到新源码。
旧工程脚本中的旧项目路径与软件源尚未迁移，不是新项目的构建入口。

当前 Actions 只验证迁移输入完整性，不编译固件。后续完成适配后再加入固件构建工作流。
保留 Netdata、EasyTier 冻结要求；Open-Box 沿用官方后安装方案。
源码及各组件遵循各自上游许可证；本仓库归档不改变许可证。
