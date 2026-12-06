# UniXNU — Redmi Turbo 4 Pro（onyx）

[English](README.md) | 简体中文

**实验性重建项目。目前尚未实现可见的 UniXNU 菜单启动** —— 固件能在真机上运行，派发 DXE
驱动，从派发路径直接启动 UniXNU 应用并到达菜单的 10 秒自动引导倒计时；随后面板上并未出现
菜单，板子复位回到 Android。面板能看到的是几屏经平台 `SerialPortLib` 输出的 `DEBUG` 文本，
之后整屏变成纯浅蓝色，其来源仍在定位。全程未刷写任何分区，所有设备测试都只使用
`fastboot boot`。

## 当前范围

- 目标机型：Redmi Turbo 4 Pro，代号 `onyx`，SM8735，系统 `4.0.4.0.XOLCNXM`
  （fingerprint `Redmi/onyx/onyx:17/CP2A.260605.016/OS4.0.4.0.XOLCNXM:user/release-keys`）。
- 暂定 OS profile：上游 `ipados-17.7.11-21H461`。
- `board.example = false`：这是真机移植仓库，上游的 example 守卫已放行官方固件构建步骤。
- 所选用的通用组件**不构成**存储、触控、GPU、网络或电源已可用的证据。
- 最小 DTS 故意保留零尺寸 DRAM；不从其他 SM8735 机型推断内存区间。
- [porting.toml](porting.toml) 中的固件状态随移植推进更新；菜单与 OS 在真机上仍未验证。

## 固件当前进度

Mu-Silicium 的 DEBUG CLANGPDB 构建可以通过，产出的 3 MiB 固件卷通过离线的字节级验收
检查，打包出的镜像在真机上走得很远：`OnyxPreBootDxe` 交棒（补丁 `0016`–`0027`）连接块设备
与控制台输入、找到承载应用的固件卷、读出 PE32 段并调用 `StartImage`。菜单随后以 10 秒自动
引导倒计时运行（[`menu-payload` 配置](menu-payload/EFI/UniXNU/unixnu.toml) `timeout = 10`）；
无人按键时它引导默认条目，板子复位回到 Android。每次尝试离开 fastboot 的时长都与三条
control 记录（35.126 / 35.348 / 36.175 秒）对比，所以当前可读的通道是**时间线而不是面板**：
DEBUG 日志在开机早期就被整屏浅蓝盖住，补丁 0016–0027 把交棒的每一步都变成了工具本来就在
测量的秒数。
改动这里任何内容之前，请先阅读[接手记录](docs/TAKEOVER-UEFI.md)。

### 这块板子如何结束一次开机（2026-12-06 实测）

三种终端行为已实测，它们划定了任何时间线读数能声称的上限：

- scout 时段的 SError/总线故障会把板子复位回 Android，离开 fastboot 约 57 秒
  （0030 那次运行）——这是应用运行之前，固件挂起或探针唯一能依赖的复位机制；
- `ResetSystem(EfiResetCold)` 是无操作：onyx.dsc 链接的是
  `ArmPsciResetSystemLib`，PSCI SMC 调用返回但设备不复位，引导继续
  （由复位标定 control 实测，`ladder-20261206T055323Z.json`）；
- scout 时段的主动 `CpuDeadLoop` **不会**在 ~130 秒的阶梯观测窗内回来
  （由 control v2 实测，`ladder-20261206T060841Z.json`）。

推论：只有 SError 收尾时，stall 时长码才是可判读的；`no-return` 永远不能
证明固件到了菜单；面板灰屏单独存在时是不确定读数（stock dtbo 声明面板为
`dsi_cmd_mode`——它自刷新 ABL 留下的最后一帧）。

### onyx 的 bootloader 会把 `text_offset` 加到跳转地址上

这是目前发现的最关键的板级事实，它推翻了此前所有"被 fastboot 接受、随后黑屏"的观察：

| 字段 | stock `boot_a` | 上游打包器输出 |
| --- | --- | --- |
| `text_offset`（偏移 8） | `0x0` | `0xa7100000`（固件基址） |

ABL 按 `跳转地址 = 加载地址 + text_offset` 计算入口。把固件基址写进该字段，CPU 会被
送到 RAM 之外，于是镜像会报 `Booting OKAY`、**从不执行**，设备随即退回 fastboot。
用只做无条件自跳的探针 shim 验证：仅当该字段被置零后，设备才会真的卡死，机制由此确认。

任何打包流程都必须在打包器自检完成后把 `text_offset` 清零，并把原值记录进
`boot.json`。[scripts/make-menu-image.py](scripts/make-menu-image.py) 已实现这一处理：

```sh
python3 scripts/make-menu-image.py --fd <SILICIUM_UEFI.fd> --dtb <device.dtb> \
  --ramdisk <payload.img> --output out/onyx-menu-boot.img
```

签名不是障碍：把 stock 镜像改坏一个字节后，它依然能正常启动。

## 验证固件卷

验收脚本直接解析 FD 字节：外层 compact FV、GUID 定义的 LZMA 内层 FV，再从 UniXNU
与 Mu_Basecore 的源码中解析 FFS 模块 GUID 进行核对。它同时要求 SEC 交接守卫的诊断
字符串出现在 compact 卷中，因为 `Sec.inf` 位于该卷，而不是解压后的内层卷。

```sh
python3 scripts/accept-firmware.py \
  --fd ../Mu-Silicium/Build/onyxPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd \
  --unixnu ../UniXNU --uefi ../Mu-Silicium --json docs/firmware-acceptance.json
```

必需模块：UniXNU、UniXNUDxe、DarwinBoot、UniXNURamDiskDxe、DiskIoDxe、PartitionDxe、
FAT、英文 Unicode collation、AdvancedLogDxe。该检查只覆盖结构，**不证明**驱动分发、
内存安全或能否启动。

## 检查项

```sh
python3 -m unittest discover -s tests -p 'test_*.py'      # 342 项；依赖上游树的用例会跳过
UNIXNU_UEFI=../Mu-Silicium python3 scripts/check-firmware-inputs.py
python3 scripts/check-payload-config.py ../menu-payload/EFI/UniXNU/unixnu.toml --unixnu ../UniXNU --require-tools
python3 scripts/check-inputs.py --unixnu ../UniXNU       # 仅剩一条 PENDING（dts.memory）
python3 ../UniXNU/scripts/porting-record.py check --device . --base origin/main
```

`scripts/check-firmware-inputs.py` 是 board.toml 里的 `[firmware] preflight`，官方固件
构建步骤也会执行它。它把补丁序列涉及到的每个文件与该序列记录的 blob 逐一比对——因此
"少打一个补丁的源码树"、"手改过的文件"、"缺失文件"都会被拒——同时拒绝这些情况：
Mu-Silicium `onyx.toml` 的 `uefi_fd` 基址/尺寸、压缩设置或 header 版本漂移；`board.toml`
的压缩设置与固件侧不一致；`onyx.dsc`/`onyx.fdf` 丢失 PE 对齐、`FdtLib` 映射、
`-DONYX_FDT_HANDOFF=1` 开关或八个必需模块中的任何一个。没有 `UNIXNU_UEFI` 时它跳过并
说明原因，因为 `unixnu package --dry-run` 会在没有固件检出的机器上运行它。

移植记录检查由 CI 在每次推送时执行，且以 `origin/main` 为基准比较推送区间：改了受管路径
却没同步更新该领域的 findings 会直接失败。`tests/test_porting_record.py` 跑的就是同一条
命令，所以这类失败会先在本地暴露。

在示例门禁、DRAM 证据与 `inputs.toml` 来源证明补齐之前，`check-inputs.py` 失败是
**正确**的；不要为了得到一个绿灯结果而放宽它。

`check-payload-config.py` 的存在原因：一份看起来正确的载荷配置可能被固件静默忽略。
`[ui] tools = true` 不会被 `Config.c` 读取（`tools` 是入口 action），而未知键不产生
任何报错——菜单于是根本没有入口可以打开 QR 日志导出。

## 固件补丁

Mu-Silicium 侧的改动以补丁序列形式维护在 [patches/uefi](patches/uefi)：

| 补丁 | 内容 |
| --- | --- |
| `0001` | BootShim：保留运行时 FDT，header 描述 shim+卷 |
| `0007` | BootShim：header 描述 shim+FD、保留运行时 `x0`、用 `dc cvac`/`dsb`/`ic iallu`/`isb` 发布重定位后的指令、重叠拷贝改为反向复制 |
| `0008` | SEC：fail-closed 的 FDT/initrd 交接守卫，先判定归属再解引用 |
| `0009` | DSC/FDF：UniXNU 组件栈、Advanced Logger、`FdtLib`、PE 对齐 `0x1000`、`/Brepro` |
| `0010` | BootShim 与交接守卫的主机测试 |
| `0011` | bring-up 报告驱动：用 `DEBUG` 输出 DXE 检查点后停住板子 |
| `0012` | UniXNUDxe：BDS 无启动项时的直接启动兜底（保留其注册与标记；真正生效的是 `0014`） |
| `0013` | 上述启动路径的主机测试 |
| `0014` | `DeviceBootManagerLib`：交棒发生在 `DeviceBootManagerAfterConsole()`，早于 BDS 读取任何启动项，只要应用在卷里，`PlatformBootManagerUnableToBoot()` 就不可达 |
| `0015` | `OnyxBdsFallbackDxe`：排在 `Include/DXE.inc` 之前、depex 只依赖 PCD；`BdsDxe` 装上 `BdsArch` 时它原地退出，否则 30 秒后自己接管启动——因为被延迟调度的模块无法从面板上测量 |
| `0016` | `OnyxPreBootDxe`：排在 `Include/DXE.inc` 里 `GraphicsConsoleDxe` 正前方，入口处直接启动应用——因为 `BdsArch` 是 `BdsDxe` 驱动入口装的（不代表 `BdsEntry` 跑了），而模块卡在自己入口握着 TPL 时定时器回调根本不会送达 |
| `0017` | 把它挪到显示驱动（本板唯一的 GOP 生产者 `SimpleFbDxe`）之后，并让它打印该位置是否有 GOP——菜单用 GOP 绘制，原来的位置只能得到无头菜单 |
| `0018` | 把 `UniXNURamDiskDxe` 从 `onyx.fdf`（派发根本到不了）挪进 `Include/DXE.inc`、排在 `OnyxPreBootDxe` 正前方——菜单从文件系统读配置，而刚启动的板子上唯一的文件系统就是这个载荷 ramdisk |
| `0019` | 把启动点挪到 `ButtonsDxe` 之后——它是本卷里唯一发布键盘输入的模块，排在它之前菜单会画出来但按键全无反应 |
| `0020` | 关掉 boot policy 再重试一次应用加载，避免把「策略步骤被拒」误当成「镜像不可用」 |
| `0021` | 交棒结果经 GOP 整屏填色上报（绿/洋红/黄/红），因为 DEBUG 日志无法在控制台接管帧缓冲后存活 |
| `0022` | 在 `StartImage` 之前画青色，把「应用内部挂住」与「走到它之前就失败」分开 |
| `0023` | 每个完成的步骤一种颜色：卷扫描后蓝，PE32 段读出后灰 |
| `0024` | 每次 `LoadImage` 尝试之前各一种颜色：策略路径橙，直接重试紫 |
| `0025` | 模块入口处（一切之前）画白色、连接完成后画深蓝，并让卷扫描可计数——每探测一个固件卷停 3 秒 |
| `0026` | 每条失效的绘制链路按时间线计费（4 秒无 GOP、5 秒模式不可用、7 秒 Blt 被拒），结局色保持 20 秒 |
| `0027` | 结局停顿按长度编码（20/26/32/38 秒），`DeviceBootManagerUnableToBoot` 先停 30 秒让日志末页可拍照 |
| `0028` | 闪烁探针：向声明的显示区域直写两种交替灰阶——面板若闪，证明显示控制器仍在扫描固件写的内存（结果从未闪：两个区域都没被扫描） |
| `0029` | `Display_Reserved` 与 `Display_Demura` 按秒交替闪烁，闪的是哪几秒就指名被扫描的区域（结果全不闪：面板一直显示 ABL 留下的最后一帧） |
| `0030` | `OnyxDisplayScoutDxe`：只读侦察驱动排在最后一个有可见日志的派发位置，打印 MDSS 版本与全部 SSPP 源窗口寄存器；第一条读就触发故障并 ~22 秒复位——基址没错（stock DT `mdss_mdp@ae00000`），是显示 GDSC 电源域被塌缩了 |
| `0031` | 所有 MDSS 访问先过 DISP_CC GDSCR `POWER_ON` 位门控，并 dump stock DT 声明的七条 SSPP 管道；GDSCR 状态读在域塌缩时也安全 |
| `0032` | 碰 MDSS 之前先清 GDSCR `SW_COLLAPSE` 并按 Linux `gdsc.c` 的使能形状轮询 `POWER_ON` 2 毫秒；域被 rail 压住时原地停下、不碰 MDSS |

`0002`、`0003` 已撤回，内容并入 `0007`、`0008`、`0009`。其余序列可在全新的
`Firef1yfly/Mu-Silicium` 检出上按顺序干净应用，并精确重建出产出"已验收固件卷"的那棵树
——`scripts/check-firmware-inputs.py` 用 blob 校验这一点，`tests/test_uefi_patch_series.py`
固定每个补丁归属哪个检出（`0012` 作用于 UniXNU 树，`git apply` 必须带 `--directory=package`）。

## 推进顺序

1. 设备只使用 `fastboot boot`，**绝不 `fastboot flash`**。
2. 每次上机都走 [scripts/device-ladder.py](scripts/device-ladder.py)：
   `boot --image … --confirm-sha256 … --cold-restart` 会拒绝哈希不符或 `text_offset`
   不为零的镜像，写出记录，并根据轮询到的设备在位序列给出判定。单次 `Booting OKAY`
   **从不**算通过。
3. 用 `device-ladder.py attach --photo … --note …` 把面板照片绑到那条记录上，让"菜单出现"
   的画面与产出它的镜像哈希绑定，而不是与记忆中的某次运行绑定。
4. 进入可交互的 UniXNU 菜单，并导出一次 Advanced Logger 的二维码日志。
5. 之后才去质证固件设备树、载荷卷大小与内核路径。

如果镜像还没走到菜单就灰屏，定位靠计时而不是靠看画面：
[scripts/onyx-dispatch-probe.py](scripts/onyx-dispatch-probe.py) 在一次构建里给一段派发窗口的
每个模块前面都插一个标记，把一次 USB 离开时长换算成"派发停在了哪个模块"，且预测时间在开机
之前就已写死（[docs/bringup/dispatch-window-20261129.json](docs/bringup/dispatch-window-20261129.json)，
操作步骤见 [docs/bringup/ladder.md](docs/bringup/ladder.md)）。

在此之前要先回答 `BdsDxe` 是否派发过：它是**延迟**模块，按位置插标记根本采不到它。
`scripts/onyx-dispatch-probe.py gates` 放的是「依赖就是那个协议」的标记——包括只有 BdsDxe
自己安装的 `gEfiBdsArchProtocolGuid`——一次秒表读数就能说出到底哪几个跑过
（[docs/bringup/dispatch-gates-20261129.json](docs/bringup/dispatch-gates-20261129.json)）。

第一个里程碑的完成标准：同一镜像哈希连续三次冷启动进入可交互菜单，且每次都保存了
日志。

常用参考：[移植指南](https://unixnu.com/porting/)、[UEFI 固件](https://unixnu.com/porting/uefi-firmware)、
[设备仓库规范](https://unixnu.com/porting/device-repository)、[bring-up](https://unixnu.com/porting/bring-up)。

## 协作与许可证

`main` 已设为受保护分支：改动通过 Pull Request 提交，并要求
`porting-record / Porting record` 检查为绿。请先读 [CONTRIBUTING.md](CONTRIBUTING.md)——最容易被拒的
是 `porting.toml` 的受管路径规则（改到受管路径就要在同一提交更新对应领域的 findings）。

本仓库采用 BSD-2-Clause-Patent（`SPDX-License-Identifier: BSD-2-Clause-Patent`），与它协作的 UniXNU、Mu-Silicium 保持一致（[LICENSE](LICENSE)）。
[NOTICE](NOTICE) 说明了它**不覆盖**什么：设备厂商固件、Apple 源码、以及每台设备专属的平台种子都不因
这份许可而被重新授权；打包出来的启动镜像则继承它内含每一部分的义务。

