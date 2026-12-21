# 架构与安全设计

## 1. 总体数据流

```text
CameraSource / VideoSource / ImageSource
        │ BGR frame
        ▼
   mirror (optional)
        │
        ├─ resize to process_width ──► MediaPipe Hands
        │                                  │ 21 landmarks
        │                                  ▼
        │                         extract_raw_features
        │                                  │ 6 raw + pinch
        │                                  ▼
        │                         FeatureNormalizer
        │                                  │ 6 × [0,1]
        │                                  ▼
        │                         classify_gesture
        │                                  │ gesture label
        │                                  ▼
        │                         GestureEngine
        │                       (FOLLOW/PRESET, hold timers, lock)
        │                                  │ events
        │                                  ▼
        │                    signals_to_raw_pose / preset_pose
        │                                  │ 6 × 0..255
        │                                  ▼
        │                    HandController
        │              One-Euro filter → slew limiter → heartbeat
        │                                  │
        │                                  ▼
        │       O6RS485Driver (background latest-wins writer) / SimulatedHand
        ▼
  ui.render(frame) ──► OpenCV window / headless snapshot
```

## 2. 模块职责

| 模块 | 职责 |
|---|---|
| `camera.py` | 实时摄像头、视频文件、单张图片的帧源；统一 `open/read/close` |
| `tracker.py` | MediaPipe Hands 封装；左右手选择；骨架绘制 |
| `features.py` | 6 维原始特征、归一化、标定向导采样和 JSON 持久化 |
| `calibration.py` | 1.2 s 准备 + 2.0 s 采样的开/握/捏合三个阶段，带进度 |
| `gestures.py` | 静态手势分类 + 事件状态机（模式切换、预设触发、锁和释放） |
| `mapping.py` | 6 个 0..1 信号按软限位映射到 6 个 0..255 目标；预设直出 |
| `filters.py` | One-Euro 向量滤波、斜率限制器 |
| `controller.py` | arm/disarm、发送节奏、最小命令间隔、心跳、失败保护 |
| `hand/o6_rs485.py` | Modbus RTU 串口传输；身份/方向校验；读遥测和写姿态 |
| `hand/background.py` | 真机写入包装：后台线程、最新目标优先、有界重试、失败锁存 |
| `hand/simulator.py` | 无硬件替代：记录目标、命令计数、可打印调试 |
| `protocol/modbus_rtu.py` | 纯函数 CRC、帧编解码、异常/长度校验 |
| `ui.py` | 固定 1280×720 仪表盘的绘制，不持有业务状态 |
| `app.py` | CLI、事件循环、键盘、单帧编排、校准接线、错误恢复 |
| `probe.py` | 只读真机探测（不写指令） |

## 3. 单帧控制流程

主循环仍是单线程：`while running: read frame → process → render → imshow → waitKey`。真机目标写入交给一个**单写者后台线程**：只保留最新目标、按 `hand.write_retries` 有限重试，失败后锁存并由主线程停发；身份读取、遥测读取和 arm 时的速度/力矩配置仍是同步调用，避免串口读和写并发交错。

每帧：

1. 读取一帧；必要时镜像、缩放检测输入。
2. MediaPipe 返回所有手；`select_hand` 按配置选择目标手。配置为 `right` 时只接受标注为 `Right` 的手，不会偷偷把左手当右手。
3. 为选中手算 6 维原始特征，归一化得到 `NormalizedPose`，再分类出手势（`open_palm/fist/point/victory/ok/None`）。
4. 若标定向导正在运行：只采样，不更新模式、不发送。完成后切换到新归一化参数，但保持未 arm。
5. 否则：
   - 若已 arm：`GestureEngine.update()` 生成模式切换/预设事件；按当前模式选目标。
   - 若未 arm：`GestureEngine.update(None)` 清空候选；FOLLOW 模式仍更新内部目标（用于预览显示），但 `allow_send=False`，不会写串口。
6. `HandController.update(now)` 执行 One-Euro 滤波、斜率限制，决定本帧是否实际发送。
7. 更新 UI 状态字段（手标签、手势、关节输出、保持进度、提示），渲染。

## 4. 模式状态机

```text
              VICTORY held ≥ hold_switch
  FOLLOW ───────────────────────────────► PRESET
     ▲                                      │
     └──────────────────────────────────────┘
              VICTORY held ≥ hold_switch

PRESET:
  FIST / OPEN PALM / POINT / OK held ≥ hold_preset
        → send hand.presets[gesture]
```

关键细节：

- `candidate` + `candidate_since` 记录正在持续的手势；分类结果短暂掉帧不超过 `candidate_grace` 不重置计时。
- 静止手势切换后锁住 `switch_locked`，必须检测到手势释放（或无手）达到 `release_absent` 才再次允许切换，避免 30 fps 下反复切换。
- 同一个预设手势触发后记录 `last_preset`，必须释放它才能再次触发，避免按住时每帧都重发同一预设。
- 手丢失/追踪失败时，引擎只收到 `None`；连续跟随模式下目标保持最后值，模式不改变。
- 进入 PRESET 时目标保持上一帧的 FOLLOW 目标（不会跳到启动姿态）；进入 FOLLOW 时当前帧立即使用当前手姿。
- `M` 键可在预览/运行中切换模式；切换会清空候选计时。

## 5. 平滑与速率限制

两层叠加：

1. **One-Euro**（`controller.py` / `filters.py`）：静止时低截止频率抑制抖动，运动时根据导数提高截止频率保持响应。参数 `min_cutoff`、`beta`、`d_cutoff` 在 `controller` 配置节。
2. **Slew rate limiter**：每个关节每秒最多变化 `max_rate`（1.0 = 整个 0..255 范围）。默认 4.0/s，即约 0.25 s 从一端到另一端。

`allow_send=False` 时内部输出仍然前进，这样预览时关节条能看到“将要发送”的值；真正的串口写只在 `armed=True` 且 `allow_send=True` 时发生。每次 arm 会把目标、滤波器和限幅器重置到启动姿态，第一帧发送启动姿态，避免上电立刻跳到旧相机目标。

发送策略：

- 目标 raw 变化才发；
- 即使不变，每 `heartbeat` 秒重发一次（防止从站丢帧/保持）；
- 两次发送至少间隔 `min_command_interval`；
- O6 侧的帧间隔由驱动的 `frame_gap`（默认 30 ms）保证；
- 真机目标写入在后台线程执行；若上一次写尚未返回，新的目标只覆盖待发槽位，不排队，也不阻塞采集/渲染；
- 单次写失败按 `hand.write_retries`（默认额外 2 次）和 `hand.write_retry_delay` 重试，重试仍失败后锁存错误、主线程解除 arm 并提示；
- 实际控制频率仍受串口往返和 MediaPipe 推理时间限制，但串口抖动主要影响目标到达时间，不再直接冻结界面。

## 6. 标定

- 归一化输入是 6 个原始特征，默认范围见 `features.py`（或配置）。归一化把张开/握拳之间的变化压缩到 0..1。
- 标定的每个姿态阶段在 2 秒窗口内逐帧采样；只有至少 3 个有效样本时才允许构建。开手/握拳各关节取中位数作为 high/low。
- 第三个“捏合”阶段采集 OK 手势（拇指与食指指尖相触、其余手指张开）的拇指-食指距离；阈值放在该距离与开手距离之间 35% 处，并用 `MIN_PINCH_SEPARATION` 拒绝区分度不足的采集。
- 某关节幅度不足（`MIN_CALIBRATION_SPAN`）时只回退该关节的默认范围；六个都回退则整体失败，不保存。捏合区分度不足时保留当前阈值并在终端提示，不影响归一化范围。
- 标定期间强制 `allow_send=False` 并且解除 arm；完成后不自动 arm。
- 保存到 `config/calibration.json`，内容是原始端点、可选捏合阈值、关节顺序、单位、采集时间、样本计数，方便审计；旧文件没有捏合阈值时使用配置默认值。

## 7. 安全设计

- 真机启动默认未 arm；仿真器默认 arm（安全，不驱动物理设备）。真机 `--auto-arm` 需要用户显式传入。
- `probe` 只读。
- 身份校验：自由度必须为 6，方向必须与配置一致，否则拒绝启动真机。
- 串口写失败先在后台按有界次数重试；重试耗尽后锁存错误，自动停发送并保留窗口，UI 提示错误，用户重新 arm 时清除错误。暂停/失败会丢弃尚未发出的待发目标。
- 软件暂停不发送新目标，也不会主动改变最后一个目标。**它不等同于断电或断力矩**；紧急情况必须切断电源。
- `soft_limits` 只作用于 FOLLOW 连续映射，PRESET 姿态按配置直出；修改预设时请先人工确认机械范围。
- `hand.side` 和 `tracker.hand` 不一致时应用会打印告警，因为左右手数据语义不同。

## 8. 扩展点

- 新硬件：实现 `hand/base.py` 的 `HandDriver`，在 `app._make_driver` 中选择。`HandController` 和上层不关心串口细节。
- 新手势：`features.py` 加特征，`gestures.py` 加分类与事件，`config/default.yaml` 加阈值和预设。
- 新输入源：`camera.py` 增加 source，满足 `open/read/close/name` 即可。
- 新控制器：替换 `HandController`；注意保留 arm、速率限制和写失败停止输出的语义。

## 9. 测试策略

- 纯逻辑：CRC/帧、手势状态机、映射、滤波/限速、归一化/标定，不依赖真实硬件。
- 假串口：在内存中模拟 Modbus 从站，验证 O6 驱动完整请求/响应路径、异常、超时、方向校验。
- 后台写入：用可控阻塞/失败的假驱动验证最新目标覆盖、非阻塞入队、有界重试、失败锁存与清除、配置重试。
- UI：对离屏画布渲染，检查尺寸/不抛异常。
- 端到端：MediaPipe 加载样例图片，跑 `python -m gesture_hand` 的无窗口路径，确认快照和 PRESET 事件真实触发。

因为没有在真实灵巧手上做闭环/运动验证，所有“上机”结论都需要先跑 `probe` 并降低速度/力矩后人工确认。
