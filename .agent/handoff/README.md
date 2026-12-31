# OpenRAM · AMI06 与 TinyMIPS 交接

2026-12-31 同步。此仓库维护 SRAM 编译器和宏级验证。[TinyMIPS main](https://github.com/jiabingyu2024/TinyMIPS/tree/main) 维护宏视图、CPU、整片实现和课程报告。先读[整机交接入口](https://github.com/jiabingyu2024/TinyMIPS/blob/main/.agent/handoff/README.md)和[本仓库工艺说明](../../technology/ami06/README.md)。

## 版本对应

- OpenRAM 远程 `main` 与 `ami06-mux8-lp` 在本次发布时指向同一提交。宏生成代码来自 `a5accdec93cf93ca53a7acfab0bae331abc8ab5a`。发布补齐了此前被 `*.out` 忽略的 LVS 报告和交接说明。2026-12-31，OpenRAM 与 TinyMIPS 已统一使用 `main` 作为默认分支和开发主线。本机仅保留 `work/project/OpenRAM` 与 `work/project/TinyMIPS` 两个主工作树，各自跟踪 `origin/main`。从 OpenRAM 根目录访问整机工程用 `../TinyMIPS`。保留历史分支 `stable`、`ami06` 和 `ami06-mux8-lp`。复现本次发布请固定 `941cac356df83fa096f255d770a102a5fa3e1009`。
- TinyMIPS 设计基线 `525c088`，合并到主线的提交为 `1233977`。使用一颗 `OR6_256x8_LP_M8`，1RW，32 行 × 64 列，8:1 列复用，8 位局部字线。全对齐 `lanes` 指 CPU 物理布局，和宏编译参数分开管理。
- 历史对照有整行激活的 `f9f1a7e` 和每行一个字的 WPR=1 系列。仅把深度设成 256 会走 WPR=1。分段单宏需要显式设置 `AMI06_WPR=8`。

## 复核与重新生成

[证据目录](../../technology/ami06/proof/OR6_256x8_LP_M8/) 与 [TinyMIPS 宏级结果](https://github.com/jiabingyu2024/TinyMIPS/tree/525c088/results/openram) 共 27 个同名文件。按 [summary.json](../../technology/ami06/proof/OR6_256x8_LP_M8/summary.json) 核对 [TinyMIPS lib](https://github.com/jiabingyu2024/TinyMIPS/tree/525c088/lib) 中的视图，LVS SPICE 与 SPICE 内容相同，在整机库中共用 .sp。宏 GDS 的 SHA256 为 `9b1a06d071b243384ab9bb37c6ffbff5431b6fca06dac3b5a7ab27ca449dff61`。

在 OpenRAM 根目录、满足工艺说明列出的依赖和显示条件后执行以下命令，使用新输出目录。

```bash
AMI06_WPR=8 AMI06_OUT=release8 bash technology/ami06/regress.sh 256
```

核对 Diva 导入的非零矩形数、零 DRC 错误、LVS 两侧 16410 管、九点 Spectre、列选择和全地址测试。原始捕获和脉宽扫描保留边界失败样本。未做完整宏内 PEX 或多工艺角签核。

若改动生成器，按 [TinyMIPS 实验步骤](https://github.com/jiabingyu2024/TinyMIPS/blob/main/docs/05-lab.md) 重新审计宏、导入视图并复跑整机，更新两个仓库的证据和版本引用。旧补丁仅供从 `2b31e12` 恢复编译代码，当前主线无需再打补丁。本次同步未重新运行 Cadence。
