# AMI06 单端口 SRAM 编译与验证

这是基于 VLSIDA/OpenRAM 1.2.50 的课程移植。以 AMI06 三层金属、5 V、27 ℃ 为目标，在官方入口下生成**包括存储位和外围电路的单个硬宏**。[TinyMIPS 接入分支](https://github.com/jiabingyu2024/TinyMIPS/tree/ami06-openram) 使用四颗 OR6_64x8。

## 单宏 256×8 列复用

在本分支根目录执行 `AMI06_WPR=8 AMI06_OUT=release8 bash technology/ami06/regress.sh 256`。使用空的输出目录和下述依赖。只支持单端口、8 位整字、256 字这一种 8:1 组织。默认 WPR=1 仍使用原来的流程。

[bank.py](custom/bank.py) 生成 OR6_256x8_M8。地址高五位选 32 行之一，低三位选一路传输门。每位对应八对局部位线，物理列号为 8 × 数据位号 + 列选值。A6_PRE64 预充局部位线，A6_MUX8 将其双向接到八对公共线。元数据 rows 沿用逻辑字数，array_rows 和 array_cols 表示物理阵列。

[mux8.py](mux8.py) 调度 Diva、九点 Spectre、输入边界、脉宽和 [同排行为测试](selection.py)。回归脚本随后执行全地址数字测试与证据收集。晶体管模型另给公共线和字线分别加 0.30 pF 与 0.214 pF 集总电容，不含完整寄生。当前[结果](proof/OR6_256x8_M8/)为 1944 × 2022.6 µm，DRC 0，LVS 匹配 14784 管。39 拍定向测试逐拍检查第 15 行 64 个节点、独热列选、相邻行切换及取消片选。低相缩至 8 ns 会读错，10 MHz 下每相为 50 ns。336 组捕获边界和 30 组脉宽包括越界失败。以下五档和 64×8 数据均指 WPR=1。

## 运行

在 OpenRAM 根目录下执行。需有课程服务器的 Cadence 许可、有效 X11 会话、tcsh、Python 3.6 和可执行的 python3。脚本使用课程的 NCSU CDK 1.6.0.beta 和 IC_Design_F26 环境，不随仓库分发。移到另一台服务器时同时检查 [verify.csh](verify.csh)、[regress.sh](regress.sh) 的工具路径，以及 AMI06_CDK 模型目录。

```bash
# 仅在缺少依赖时安装到 checkout 下的 deps
python3.6 -m pip install --target deps numpy==1.19.5 scipy==1.5.4 scikit-learn==0.24.2 joblib==1.1.1 threadpoolctl==3.1.0
bash technology/ami06/regress.sh 64
# 或省略 64，回归全部五种深度
```

若只想走一遍编译器，可在同样的环境下执行下列命令。不要用带 -O 的 Python 跑证据检查。

```bash
source technology/ami06/env.sh
export PATH=/opt/EDA/cadence/SPECTRE181/tools/bin:$PATH
DEPTH=64 BITS=8 AMI06_GRID=1 python3.6 sram_compiler.py technology/ami06/config.py
```

单次默认输出到 output/OR6_64x8，回归脚本默认写到 release/ 下。每颗宏包含 GDS、LEF、SPICE、LVS SPICE、Verilog、Liberty、几何元数据和 measurements.json。后两种 SPICE 用同一电路。config.py 关闭上游通用验证调度，独立的 Cadence Diva 阶段默认开启。设置 AMI06_DIVA=0 会跳过物理验证，不能据此认定通过。

### 检查 GDS 导入

从 Windows 传输到课程服务器时，确保 in.map 使用 LF 换行。旧版 Git 属性可能将它导出为 CRLF。该环境下 strmin 遇到无效映射时仍可能返回 0，Diva 也可能对没有有效几何的层级报告零错误。检查 import.log 中的 Rectangles 计数以及 XSTRM-25 和 XSTRM-36。当前 AMI06 生成器用矩形构建版图，验证和证据收集均拒绝零矩形或丢层的导入。再核对提取日志和 LVS 的两侧有效器件数。

## 哪些部分来自 OpenRAM

[compiler/sram.py](../../compiler/sram.py) 在工艺声明 bank_implementation 时选择专用实现。其余工艺保留原来的 sram_1bank 路径。配置解析、sram_config、factory、pattern 的阵列实例化、连接和排布仍由 OpenRAM 执行。[tech/tech.py](tech/tech.py) 提供层栈、单位、器件映射和所需的规则子集。完整几何检查使用课程 Diva 规则。

- [custom/bank.py](custom/bank.py) 和 [custom/geometry.py](custom/geometry.py) 实现三层金属的位单元、译码、寄存器、预充、读写和配线，直接生成 SPICE 和 GDS。没有引入第四层金属。位单元为 24 × 36.6 µm，访问管与下拉管宽度分别为 1.5 和 3 µm。
- 上升沿采样低有效的 csb0、web0 和地址、数据。高电平预充，低电平选行。读出靠差分位线和交叉耦合 NAND 锁存器，下降沿是读时序参考。此结构不需要上游的复制列和小摆幅灵敏放大器。
- [custom/views.py](custom/views.py) 输出边界、引脚、禁布区和数字模型。读延迟、转换时间和周期能量取自 [characterize.py](characterize.py) 的 Spectre 全宏晶体管瞬态。64×8 采用实测分组输入约束，其他深度暂用 5/3 ns 的建立和保持估计。采用估算的位线集总电容，不能替代完整寄生提取和多角表征。
- [test.py](test.py) 在 Incisive 中对行为模型遍历地址、检查数据覆盖和取消片选。Spectre 另测首尾地址、互补写读、覆写和空闲。Diva 从 GDS 提取晶体管，与从 SPICE 导入的原理图做 LVS。

## 64×8 的低功耗和时序验证

地址、数据和写使能使用低透明锁存器控制的门控时钟。片选寄存器仍用原始时钟，让空闲宏能及时响应下个请求。取消片选时持续预充，抑制无效时钟翻转。译码改为交替使用 NAND 和 NOR，利用地址正反相轨，减少中间反相器。M2 干线节距从 3.0 缩为 2.4 µm，写驱动并联数从三降为二。

### 如何读功耗

[原始周期能量](proof/OR6_64x8/measurements.json)按测试向量顺序保存。TT、0.6 ns、80 fF、100 ns 周期，读取后第一个空闲周期最大 98.67 pJ，连续空闲最大 7.29 pJ，静止输入末拍 0.80 pJ。Liberty 采用连续空闲最大值。读写各取活动周期最大值和孤立访问加恢复超额能量两者的较大值，结果为读取 396.07、写入 340.55 pJ。能量由宏 VDD 积分得到，包含测试负载，不能直接等同于独立测出的内部开关损耗。采用相同激励重测[旧网表](proof/baseline/metrics.json)的连续空闲最大值为 268.44 pJ。旧网表来自 TinyMIPS 的 08eecad 版本，SHA256 为 a378d091efa05b4a95c7da87edd86d043044e8a196c288a0786ddd380309aae5。

### 输入采样窗口

[aperture.py](aperture.py) 在完整晶体管宏内观察输入寄存器、片选和门控时钟。分为片选和字输入两组。后者同时切换地址、数据、写使能。每组扫描两种边沿、建立与保持两种方向、14 个相对时间、3 种等输入与时钟转换时间，合计 336 组。每次在时钟上升沿后 10 ns 读取内部节点，判定电平是否超过 4.5 V 或低于 0.5 V。取最后一次失败之后首个通过点，再取跨方向和转换时间的最大值，最小按零计，另加 0.5 ns 裕量。

| 引脚 | 扫描建立 / 保持边界（ns） | 写入 Liberty（ns） |
|---|---|---|
| 地址、数据、写使能 | 0 / 0.75 | 0.5 / 1.25 |
| 片选 | 1.5 / 0 | 2 / 0.5 |

这是有限步长的功能采样判据，未逐引脚独立扫描不同数据与时钟斜率的笛卡尔积，也没有以时钟到输出延迟劣化为判据。[pulses.py](pulses.py) 另测不同时钟高低脉宽下的互补写读，在[记录](proof/OR6_64x8/pulses.json)中保留极限点失败。脉宽试验只用于诊断，未将极限频率写入库。80 fF、0.6 ns 条件下，高电平固定 20 ns 时，低电平缩至 5 ns 出现错误。低电平固定 20 ns 时，高电平扫到 2 ns 仍通过。高低等宽时每相 7 ns 通过、6 ns 开始出错。每点仅覆盖两个地址的有限向量，不能据此宣布最高工作频率。

## 已验证范围

12 月 30 日重跑了下表五档，proof 中保留有效导入日志。与 2b31e12 的旧记录比较，256×8 的 Liberty 哈希已更新。旧库保持估计为 1 ns，当前源码输出 3 ns，建立估计维持 5 ns。该档 SPICE、GDS 与单点测量未变。64×8 的分组实测约束不受影响。

| 深度 × 位宽 | LVS 器件数 | 延迟表点数 | 记录 |
|---|---:|---:|---|
| 16 × 8 | 1682 | 1 | [DRC、LVS、仿真及哈希](proof/OR6_16x8/) |
| 32 × 8 | 3012 | 1 | [DRC、LVS、仿真及哈希](proof/OR6_32x8/) |
| 64 × 8 | 5598 | 9 | [DRC、LVS、仿真及哈希](proof/OR6_64x8/) |
| 128 × 8 | 11392 | 1 | [DRC、LVS、仿真及哈希](proof/OR6_128x8/) |
| 256 × 8 | 22706 | 1 | [DRC、LVS、仿真及哈希](proof/OR6_256x8/) |

五组均为一行一个字、一个 1RW 端口、整字写入、单 bank，DRC 零错误且 LVS 匹配。64×8 采用输入转换时间 0.1、0.6、2.4 ns 和输出负载 0.01、0.08、0.5 pF 的九组组合，其他深度取中间一点。周期 100 ns。未验证 2/4 位实验选项，未覆盖多端口、写掩码、冗余、全 PVT、PEX 或通用编译器的全部模块测试。专用后端还依赖此分支的编译器扩展，单拷贝 technology/ami06 到原版不足以运行。
