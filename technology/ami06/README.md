# AMI06 单端口 SRAM 编译与验证

这是基于 VLSIDA/OpenRAM 1.2.50 的课程移植。以 AMI06 三层金属、5 V、27 ℃ 为目标，在官方入口下生成**包括存储位和外围电路的单个硬宏**。[TinyMIPS 接入分支](https://github.com/jiabingyu2024/TinyMIPS/tree/ami06-openram) 使用四颗 OR6_64x8。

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

## 哪些部分来自 OpenRAM

[compiler/sram.py](../../compiler/sram.py) 在工艺声明 bank_implementation 时选择专用实现。其余工艺保留原来的 sram_1bank 路径。配置解析、sram_config、factory、pattern 的阵列实例化、连接和排布仍由 OpenRAM 执行。[tech/tech.py](tech/tech.py) 提供层栈、单位、器件映射和所需的规则子集。完整几何检查使用课程 Diva 规则。

- [custom/bank.py](custom/bank.py) 和 [custom/geometry.py](custom/geometry.py) 实现三层金属的位单元、译码、寄存器、预充、读写和配线，直接生成 SPICE 和 GDS。没有引入第四层金属。位单元为 24 × 36.6 µm，访问管与下拉管宽度分别为 1.5 和 3 µm。
- 上升沿采样低有效的 csb0、web0 和地址、数据。高电平预充，低电平选行。读出靠差分位线和交叉耦合 NAND 锁存器，下降沿是读时序参考。此结构不需要上游的复制列和小摆幅灵敏放大器。
- [custom/views.py](custom/views.py) 输出边界、引脚、禁布区和数字模型。读延迟、转换时间和周期能量取自 [characterize.py](characterize.py) 的 Spectre 全宏晶体管瞬态。建立和保持约束 5/1 ns 是工程假设。采用估算的位线集总电容，不能替代完整寄生提取和多角表征。
- [test.py](test.py) 在 Incisive 中对行为模型遍历地址、检查数据覆盖和取消片选。Spectre 另测首尾地址、互补写读、覆写和空闲。Diva 从 GDS 提取晶体管，与从 SPICE 导入的原理图做 LVS。

## 已验证范围

| 深度 × 位宽 | LVS 器件数 | Spectre 点数 | 记录 |
|---|---:|---:|---|
| 16 × 8 | 1842 | 1 | [DRC、LVS、仿真及哈希](proof/OR6_16x8/) |
| 32 × 8 | 3300 | 1 | [DRC、LVS、仿真及哈希](proof/OR6_32x8/) |
| 64 × 8 | 6398 | 9 | [DRC、LVS、仿真及哈希](proof/OR6_64x8/) |
| 128 × 8 | 12960 | 1 | [DRC、LVS、仿真及哈希](proof/OR6_128x8/) |
| 256 × 8 | 26834 | 1 | [DRC、LVS、仿真及哈希](proof/OR6_256x8/) |

五组均为一行一个字、一个 1RW 端口、整字写入、单 bank，DRC 零错误且 LVS 匹配。64×8 采用输入转换时间 0.1、0.6、2.4 ns 和输出负载 0.01、0.08、0.5 pF 的九组组合，其他深度取中间一点。周期 100 ns。未验证 2/4 位实验选项，未覆盖多端口、写掩码、冗余、全 PVT、PEX 或通用编译器的全部模块测试。专用后端还依赖此分支的编译器扩展，单拷贝 technology/ami06 到原版不足以运行。
