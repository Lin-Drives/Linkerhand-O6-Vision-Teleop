# Linker Hand O6 Vision Teleop

中文 | [English](README.en.md)

用笔记本摄像头识别手势，实时控制 **Linker Hand O6（右手，6 主动自由度，RS485/Modbus RTU）** 的手势遥操作 demo。

数据流：`摄像头 → MediaPipe 手部关键点 → 6 个关节连续信号 → One-Euro 平滑 + 速率限制 → Modbus RTU / 内置仿真器 → 灵巧手`。

> 许可证：[MIT](LICENSE) · 第三方素材与依赖声明：[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)

![FOLLOW 模式](docs/images/dashboard-follow.png)

![PRESET 模式](docs/images/dashboard-preset.png)

> 截图来自内置仿真器 + 仓库里的样例图片压测；界面固定 1280×720，左侧摄像头、右侧状态面板、底部提示区。

## 已实现的功能

- 摄像头 / 视频文件 / 单张图片输入，MediaPipe Hands 手部关键点追踪
- 4 指 + 拇指弯曲 + 拇指侧摆的 6 维连续映射，带软限位
- FOLLOW（连续跟随）与 PRESET（手势触发预设姿态）两种模式
- VICTORY 长按切换模式；FIST / OPEN PALM / POINT / OK 长按触发预设
- One-Euro 滤波、6 关节斜率限制、心跳重发、最小发送间隔
- 真机目标写入后台线程（最新目标优先），串口写失败有界重试，避免一次串口超时冻结界面
- 内置 O6 RS485 Modbus RTU 驱动、只读设备探测、仿真器
- 开合手 + 捏合标定向导：`config/calibration.json` 持久化个人范围与 OK 捏合阈值，按 SPACE 才会真正发送
- 安全约束：仿真器默认解锁；真机默认预览不发送，必须按 SPACE 显式 arm；手丢失时保持最后目标，写失败时停止发送
- 清晰的界面提示、键盘截图、无窗口模式、快照输出
- 单元测试 + 假串口协议测试 + 样例图片端到端测试

## 环境与验证条件

本项目使用两套彼此隔离的 Python 环境，仿真的依赖不会安装到手势 demo 的共享环境里：

| 用途 | 环境 | 关键依赖 |
|---|---|---|
| 摄像头手势 demo | 本机共享 `common` | Python 3.12.16；MediaPipe 0.10.21；OpenCV 4.10；NumPy 1.26.4；PyYAML 6.0.5；pyserial 3.5；pytest 8.4.2 |
| MuJoCo 仿真学习 | 独立 `linker-sim-mujoco` venv | Python 3.12.16；MuJoCo 4.2.0；linker-sim-mujoco 2.2.0；linker-sim-assets v2.0.0 |

下文用 `$TOOLS_ROOT` 作为占位符，指本机存放工具和独立 venv 的根目录。首次使用先设置它，再运行命令：

```bash
export TOOLS_ROOT=/path/to/tools
PY="$TOOLS_ROOT/Python/venvs/common/bin/python"
$PY --version
$PY -c "import cv2, mediapipe, yaml, serial; print(cv2.__version__, mediapipe.__version__)"
```

手势 demo 使用共享环境（不在仓库内创建 `.venv`），不要安装仿真栈的依赖：

依赖见 [requirements.txt](requirements.txt)。如果共享环境缺少依赖：

```bash
$PY -m pip install -r requirements.txt
```

**当前验证主机**：macOS 15.7.4，arm64（Apple M3）。`$TOOLS_ROOT` 只是占位符；其他机器应使用自己的 tools 目录，并按 [requirements.txt](requirements.txt) 和 [sim/README.md](sim/README.md) 重建。内置 `SimulatedHand` 只是内存中的目标姿态记录，不是物理仿真。

## 仿真学习（MuJoCo，独立环境）

真正的 MuJoCo 学习环境放在单独的 tools 目录（下文仍用 `$TOOLS_ROOT` 表示），刻意不与上面的共享 `common` 环境混装：

```text
仓库：  $TOOLS_ROOT/Simulation/linker-sim-mujoco
资产：  $TOOLS_ROOT/Simulation/linker-sim-assets   (v2.0.0)
venv：  $TOOLS_ROOT/Python/venvs/linker-sim-mujoco
```

### 当前仿真条件

| 项目 | 当前值 / 说明 |
|---|---|
| 平台 | Apple Silicon Mac（本项目在 M3 上验证）；仿真栈不支持 Intel Mac |
| 物理引擎 | MuJoCo 4.2.0，CPU 运行，无需 GPU |
| Linker 仿真栈 | `linker-sim-mujoco` 2.2.0；官方 `linker-lw-v0` 2.0.0 资产 |
| 模型 | LW-v0 双臂工作站（两条 AR5 臂 + 两只 O6、桌面、相机安装位）；独立 O6 右手 MJCF |
| 已验证 | `doctor` 全部通过；`play` 浏览器 viewer 可操作（按 `2` 握拳后接触数从 4 变为 8）；`mujoco-studio --gfx web` 可打开独立 O6 |
| 当前阶段 | 只打通“摄像头 → 6 个 0..1 信号 → 仿真 O6 手本体”；暂不接双臂、MCP、Isaac、强化学习或真机 |
| 明确限制 | CPU 版不渲染相机传感器图像；纯 MuJoCo 最小脚本使用 MJCF 的 position actuator，不是官方自锁电机模型，也不是真机 0..255 语义；仿真结果不构成真机验证 |

- 环境路径、重建、`doctor` 和 `play` 命令见 [sim/README.md](sim/README.md) 与 `$TOOLS_ROOT/Simulation/README.md`。
- 最小“纯 MuJoCo + O6”脚本：[sim/o6_mujoco_standalone.py](sim/o6_mujoco_standalone.py)。
- 英文版仿真说明：[sim/README.en.md](sim/README.en.md)。
- 这部分的验证结果（`doctor`、`play`、O6 standalone viewer）记录在 [sim/README.md](sim/README.md) 中。

## 快速开始

### 1. 仿真器 + 摄像头（默认）

```bash
./scripts/run_demo.sh
```

默认 `hand.port: null`，所以即使没有接真灵巧手，也会启动仿真器；摄像头画面 + 识别 + 姿态计算 + UI 全部会工作，只是不发串口数据。

> 首次使用摄像头时，macOS 可能要求给终端/DeepSeek Harness 授权摄像头权限。授权后重新启动。当前命令行环境若报 `not authorized to capture video`，请到「系统设置 → 隐私与安全性 → 摄像头」勾选对应应用。

### 2. 用样例图片离线看效果（不需要摄像头）

```bash
./scripts/run_demo.sh \
  --sim --image .artifacts/samples/victory.jpg --any-hand \
  --no-calibration --no-display --max-frames 3 \
  --snapshot .artifacts/snapshots/victory.png
```

样例图片中的手不一定是「右手」，所以演示时加 `--any-hand`。正常摄像头使用配置的右手。

### 3. 接真实灵巧手（只读探测 → 预览 → arm）

```bash
# 1) 找到串口（USB-RS485 适配器）
./scripts/probe_hand.sh --list-ports

# 2) 只读探测：不发送任何关节/力矩/速度写指令
./scripts/probe_hand.sh --port /dev/cu.usbserial-XXXX

# 3) 启动 demo。真机默认预览（不发送），按 SPACE 才 arm
./scripts/run_demo.sh --port /dev/cu.usbserial-XXXX
```

也可以用环境变量：

```bash
export O6_PORT=/dev/cu.usbserial-XXXX
./scripts/run_demo.sh
```

或者把端口写进 `config/default.yaml` 的 `hand.port`。

端口优先级：`--sim`（强制仿真） > `--port` > `O6_PORT` > `hand.port` > 仿真器。

**安全建议**：第一次接真机时先把 `config/default.yaml` 中的 `hand.speed` / `hand.torque` 调低（例如 80 / 80），确认方向和幅度正确后再慢慢提高；先 `arm` 前确保手周围没有障碍。软件 `SPACE` 暂停只是停止发送新指令，关节会保持最后目标，不会自动断力；紧急情况请直接断电。

## 操作

| 按键 | 作用 |
|---|---|
| `SPACE` | arm / 暂停发送（真机默认暂停，需要显式 arm） |
| `C` | 开始或取消开合手/捏合标定（标定期间不发送指令） |
| `M` | 切换 FOLLOW / PRESET 模式 |
| `S` | 保存当前画面到 `.artifacts/snapshots/` |
| `ESC` / `Q` | 退出 |

标定完成后不会自动 arm，需要再按 `SPACE`。

### 连续模式（FOLLOW）

所有手指/拇指关键点实时映射到 6 个关节：

| 关节 | 信号 |
|---|---|
| `thumb_flex` | 拇指伸展度（CMC/MCP/IP 夹角） |
| `thumb_abd` | 拇指相对手掌中轴的外展角 |
| `index` | 食指 `chord(mcp→tip) / 各指节长度之和` |
| `middle` | 中指同指标 |
| `ring` | 无名指同指标 |
| `pinky` | 小指同指标 |

映射到 O6 原始寄存器：`0 = 弯曲`，`255 = 伸直`；`thumb_abd` 的 `0 = 收拢`，`1 = 张开`。每个关节经过 `hand.soft_limits` 的 `[flexed, extended]` 范围，避免撞机械限位。

### 离散手势与 PRESET

- **FOLLOW 模式**：VICTORY 长按 `hold_switch` 秒 → 切到 PRESET；其余手势只是连续姿态，不触发预设。
- **PRESET 模式**：FIST / OPEN PALM / POINT / OK 长按 `hold_preset` 秒 → 发送对应预设姿态；VICTORY 长按 → 切回 FOLLOW。
- 同一个手势必须在释放后重新做一次才能再次触发；VICTORY 切换模式后也需要释放再按，避免抖动导致来回切换。
- 默认预设：`open` / `fist` / `point` / `ok`，数值在 `config/default.yaml` 的 `hand.presets` 中。

## 标定

默认使用内置原始范围（成年人一般够用）。想提高个人手型适配：

1. 确保画面中只有你的右手（或使用 `--any-hand` / 修改 `tracker.hand`）。
2. 按 `C`，依次保持张开手、握拳、做 OK 捏合（拇指与食指指尖相触、其余手指张开），总时长约 9.6 秒（每阶段 1.2 秒准备 + 2 秒采样，共三阶段）。
3. 结束后把标定写入 `config/calibration.json`。输出仍保持暂停，按 `SPACE` arm。
4. 下次启动会自动加载 `config/calibration.json`（路径来自 `features.calibration_file`），并把保存的捏合阈值应用到 OK 手势。

一些约束：

- 某根手指在张开/握拳之间没有足够位移时，该关节退回默认范围，并在终端提示。
- 六个关节全部都没有明显位移时，标定失败，不会覆盖已有文件。
- 捏合阶段没有采集到足够样本、或 OK 明显不够接近时，不会覆盖已有捏合阈值（继续使用默认/上次值），终端会提示。
- 标定文件被 `.gitignore` 忽略，属于本机个人数据。
- `--no-calibration` 本次运行忽略已保存标定，使用内置范围；标定能力仍保留。
- `--calibrate` 启动时直接进入标定向导。

## 配置

主配置：[config/default.yaml](config/default.yaml)。所有键都有默认值，未知键会被明确拒绝。

常用项：

```yaml
camera:
  index: 0
  mirror: true        # 自拍镜像；同时让 MediaPipe 左右手标签与用户一致

tracker:
  hand: right         # right / left / any

gestures:
  switch_gesture: victory
  hold_switch: 0.80
  hold_preset: 0.35

hand:
  side: right
  port: null          # 真机串口；null = 仿真器
  slave_id: 0x27      # 右手；左手 0x28
  baudrate: 115200
  write_retries: 2       # 额外重试次数；写入在后台线程，不阻塞界面
  write_retry_delay: 0.05
  speed: 150
  torque: 100
  soft_limits: { ... }
  presets: { ... }
```

> **镜像与左右手**：MediaPipe Hands 的 handedness 默认假设输入是自拍镜像。本项目在 `camera.mirror: true` 时先水平翻转再送入模型，因此右手标签正确。若你用 `--no-mirror` 或输入未镜像视频，左右手标签可能相反；此时用 `--any-hand` 或把 `tracker.hand` 改成实际被标注的那一侧。

## 命令行参考

```text
python -m gesture_hand [--config PATH]
  [--camera INDEX | --image PATH | --video PATH]
  [--port DEVICE | --sim] [--mirror | --no-mirror]
  [--any-hand] [--start-mode follow|preset]
  [--no-calibration] [--calibrate] [--auto-arm]
  [--speed N] [--torque N]
  [--no-display] [--max-frames N] [--max-seconds SEC]
  [--snapshot PATH] [--list-ports] [--verbose]
```

- `--no-display` 配合摄像头时必须给 `--max-frames` 或 `--max-seconds`；无窗口模式下，单张图片默认处理 1 帧。
- `--auto-arm` 只对真机有意义（仿真器默认已 arm）。真机自动 arm 需要你显式承担风险。
- 只读探测：`python -m gesture_hand.probe --list-ports` / `--port ...`。
- 完整帮助：`./scripts/run_demo.sh --help`。

## 测试

```bash
./scripts/run_tests.sh
```

当前测试覆盖：

- Modbus RTU 已知 CRC、请求字节、CRC 校验、异常响应、长度/站号错误
- O6 驱动的假串口往返：身份读取、左右手校验、力矩/速度写入、目标写入、超时/异常
- 手势分类、VICTORY 切换锁、PRESET 释放后重触发、短时丢帧候选保持
- 平滑/斜率限制、心跳、未 arm 不写、disarm 停止写入
- 后台写入：最新目标覆盖、非阻塞入队、有界重试、失败锁存与清除
- 特征归一化、开合手 + 捏合标定、保存/加载、捏合阈值持久化、标定失败保护
- UI 渲染（摄像头帧、标定界面、无帧）
- MediaPipe + 样例图片的端到端运行与 PRESET 触发

## 验证状态

验证日期：2026-12-21。

在本机共享 `common` 环境中已验证：

- 完整测试套件通过（67 passed）
- 内置仿真器 + 样例图片（VICTORY / OPEN PALM / FIST 等）的端到端运行
- 标定状态、跟随/预设两套 UI 快照
- O6 驱动通过内存 Modbus 从站测试（包括读响应 CRC 的修复）

在独立的 `linker-sim-mujoco` 环境中已验证：

- `linker-sim-mujoco doctor` 全部通过；LW-v0 2.0.0，MuJoCo 4.2.0，1 秒仿真约 15× 实时（单线程 CPU）
- `play` 的浏览器 viewer 正常加载；按 `2` 后右手握拳，接触数从 4 变为 8
- `mujoco-studio --gfx web` 可打开独立 O6 MJCF
- 纯 MuJoCo + O6 最小脚本可执行 open / close / pinch；`close` 的拇指 yaw 因接触停在约 0.72 rad（指令 1.2），属于预期接触阻挡

**尚未在本环境验证**：

- 真实摄像头实时画面（当前命令行环境没有摄像头授权，OpenCV 报 `not authorized to capture video`）
- 真实 O6 串口通信（当前沙箱不允许打开 `/dev/cu.*`；机器上目前只看到一个 Espressif USB JTAG/串口调试设备，不确定是不是你的 RS485 适配器）
- 仿真到真机的一致性、纯 MuJoCo 位置驱动与官方自锁电机模型的一致性

接上灵巧手后请先执行：

```bash
./scripts/probe_hand.sh --list-ports
./scripts/probe_hand.sh --port /dev/cu.usbserial-XXXX
```

只读探测会确认站号 `0x27`、6 自由度、方向 `R` 以及版本信息，然后才建议用 `--port` 启动 demo。若探测报方向不符/无响应，先检查 USB-RS485 接线、A/B 线序、波特率 115200 8N1、站号和串口是否被其他程序占用。

## 项目结构

```text
README.md           中文说明
README.en.md        English README
gesture_hand/
  app.py            主程序：命令行、事件循环、按键、校准、状态机接线
  probe.py          真机只读探测入口
  camera.py         摄像头 / 视频 / 图片输入
  tracker.py        MediaPipe Hands 封装、左右手选择、骨架绘制
  features.py       6 维原始特征 + 归一化 + 标定持久化
  calibration.py    开合手/捏合标定时序
  gestures.py       静态手势分类 + FOLLOW/PRESET 事件状态机
  mapping.py        连续信号 → O6 原始 0..255 姿态
  filters.py        One-Euro 滤波、斜率限制
  controller.py     arm/发送节奏/心跳/失败保护
  ui.py             OpenCV 1280×720 仪表盘
  hand/
    base.py         关节顺序、姿态校验、传输接口
    simulator.py    仿真器
    background.py   真机后台写入线程、最新目标优先、有界重试
    o6_rs485.py     O6 RS485 Modbus RTU 驱动
  protocol/
    modbus_rtu.py   纯函数编解码、CRC、异常/响应校验
config/default.yaml
tests/
scripts/
docs/
  architecture.md   管线、状态机与安全设计
  o6-rs485.md       从官方 SDK 整理的寄存器/协议说明
sim/
  README.md                 独立 MuJoCo 仿真环境说明（中文）
  README.en.md              独立 MuJoCo 仿真环境说明（English）
  o6_mujoco_standalone.py   纯 MuJoCo + O6 最小脚本
third_party/        MediaPipe / MediaPipe Samples 的 Apache-2.0 许可证副本
THIRD_PARTY_NOTICES.md  第三方图片、依赖和协议来源声明
LICENSE             MIT 许可证
.artifacts/samples/ 样例手势图片（来自 MediaPipe 示例数据）
```

## 说明与限制

- 本项目只做了 **右手 6 自由度 O6** 的现场目标；配置里保留了左手（slave `0x28`）和方向校验，但未经实机验证。
- 采用 MediaPipe Hands 图像平面关键点，不是真三维手部重建；强背光、遮挡、极快运动、手指并拢会有抖动，已在控制层加滤波和软限位。
- 当前为开环控制：灵巧手没有把实际角度反馈回视觉/控制环，`read_angles` 仅用于探测/诊断。
- 真机目标写入已移到后台线程；arm 时的速度/力矩配置仍是同步的，所以按下 SPACE 时可能有短暂等待/失败提示。后台线程在退出时会等待在途写入完成（受 `hand.timeout` 约束）。
- 预设姿态是固定原始值，不经过软限位；调参时请确认机械安全。
- 因为需要实时运行，建议在笔记本电源模式、关闭其他占带宽/摄像头程序下使用。
- 厂商手册、官方 SDK、抓取 demo 和备用模型不随本仓库分发（留在本机并已加入 `.gitignore`）；协议细节整理见 [docs/o6-rs485.md](docs/o6-rs485.md)，原始 SDK 见 [linker-bot/linkerhand-python-sdk](https://github.com/linker-bot/linkerhand-python-sdk)。
- `.artifacts/samples/` 保留了 10 张 MediaPipe 官方样例图作为端到端测试夹具，体积约 2.3 MB；如不希望分发可在 `.gitignore` 中排除。
- 仿真学习环境是独立 venv、独立目录；仿真结果只用于开发和验证，不代表真机性能。真机仍需重新验证方向、限位、速度和力矩。

## 许可 / 来源

- 本项目自己编写的代码和文档以 **MIT License** 发布，详见 [LICENSE](LICENSE)。
- Linker Hand O6 协议和寄存器表根据 Linker Bot 官方资料与 Python SDK 整理；本仓库不包含官方 SDK、手册或驱动。协议细节见 [docs/o6-rs485.md](docs/o6-rs485.md)。
- 手部关键点由 Google MediaPipe Hands 提供（Apache-2.0）；项目只以依赖方式使用，未内嵌其代码。
- `.artifacts/samples/` 中的 10 张样例图片和 `docs/images/` 中引用这些图片的仪表盘截图来自 Google MediaPipe 官方示例资源，仅用作测试夹具和演示，**不在本项目的 MIT 许可覆盖范围内**。来源列表、许可证副本与注意事项见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- One-Euro filter 算法来自 Casiez、Roussel、Vogel 的 CHI 2012 论文；实现为原创代码，引用见 `THIRD_PARTY_NOTICES.md`。
