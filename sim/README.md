# 仿真学习：纯 MuJoCo + Linker Hand O6

中文 | [English](README.en.md)

这个目录是独立于真实灵巧手 demo 的仿真入口。仿真环境不装在项目的共享 `common`
venv 里，而是放在 tools 路径下：

```text
仓库：  /Users/hpp/Work/05_Tools/Simulation/linker-sim-mujoco
资产：  /Users/hpp/Work/05_Tools/Simulation/linker-sim-assets   (v2.0.0)
venv：  /Users/hpp/Work/05_Tools/Python/venvs/linker-sim-mujoco
```

完整的路径说明、安装和重建命令见
`/Users/hpp/Work/05_Tools/Simulation/README.md`。仓库与 venv 的对应关系也在
`05_Tools/Python/README.md` 里登记了。

## 1. 运行最小 O6 脚本

```bash
PY=/Users/hpp/Work/05_Tools/Python/venvs/linker-sim-mujoco/bin/python
$PY sim/o6_mujoco_standalone.py
```

默认读取：

```text
/Users/hpp/Work/05_Tools/Simulation/linker-sim-assets/hands/o6/o6_right.xml
```

也可以用 `--model`（或环境变量 `LINKER_O6_MJCF`）换成其他 MJCF：

```bash
$PY sim/o6_mujoco_standalone.py --model /path/to/o6_right.xml
```

脚本只导入 `mujoco`（不导入 `linker_sim_mujoco`），做的事是：

1. 加载 O6 MJCF；
2. 打印 `nq/nv/nu`、六个主动关节和对应的执行器；
3. 依次施加 open / close / pinch / open 四个官方轴的预设目标；
4. 每段推进 `--settle-seconds`（默认 1 秒），打印**指令值**和**实测关节角**。

预期输出类似（节选）：

```text
nq=11 nv=11 nu=6 ...
  thumb pitch: rh_thumb_cmc_pitch -> actuator 1 (range 0.000..0.580 rad)
  ...
 open command : thumb pitch=0.000 ... 
      measured: thumb pitch=0.000 ...
close command : thumb pitch=0.450 thumb yaw=1.200 ...
      measured: thumb pitch=0.440 thumb yaw=0.721 ...
```

注意：`close` 的拇指 yaw 没有完全到 1.2 rad 是正常的——手指之间发生了接触，
位置伺服被挡住。这个脚本展示的是“纯 MuJoCo 的位置驱动”，不是
`linker-sim-mujoco` 里的自锁电机模型，也不是真机的 0..255 RS485 语义。
它用于确认模型、关节、执行器和基本预设能跑起来；不要拿它直接推导真机行为。

## 2. 看模型

**只看 O6 单手（纯 MuJoCo Studio）：**

```bash
cd /Users/hpp/Work/05_Tools/Simulation/linker-sim-assets
/Users/hpp/Work/05_Tools/Python/venvs/linker-sim-mujoco/bin/mujoco-studio \
  --gfx web --model hands/o6/o6_right.xml --port 8091
```

**看完整 LW-v0 工作站（双臂 + 双手 + 桌面 + 盒子）：**

```bash
cd /Users/hpp/Work/05_Tools/Simulation/linker-sim-mujoco
export WARP_CACHE_PATH=/Users/hpp/Work/05_Tools/Simulation/.cache/warp
/Users/hpp/Work/05_Tools/Python/venvs/linker-sim-mujoco/bin/linker-sim-mujoco \
  play --port 8090
```

`play` 页面打开后先点击场景；`1/2/3/4` 是 open / close / pinch / thumb oppose，
`I/K/J/L/U/O` 移动当前手臂，`Tab` 换臂，`R` 复位。`Ctrl+C` 停止。

## 3. 已验证

- `linker-sim-mujoco doctor`：全部检查通过；MuJoCo 4.2.0、LW-v0 2.0.0；
  1 秒仿真约 15× 实时（单线程 CPU）。
- `play`：LW-v0 页面在浏览器正常加载；按 `2` 后右手握拳，接触数从 4 变成 8。
- `mujoco-studio --gfx web`：单独打开 O6 MJCF 正常。
- 测试截图在 `.artifacts/sim/`（已被 `.gitignore` 忽略）：
  `play-studio.png`、`play-close.png`、`o6-standalone.png`。

所有上述内容都是仿真；不涉及真实 O6，也不走 RS485。
