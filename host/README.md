# STM32G474 数字示波器 / 信号发生器 上位机

按 `docx/系统架构设计.md` + `docx/需求.md`（v1.0）实现的 PC 端上位机软件，包含一个可独立运行的 **仿真 MCU** 用于离线联调。

## 1. 目录结构

```
host/
├─ scope_host/          # 上位机
│   ├─ protocol.py      # 文本命令 + 二进制波形帧编解码
│   ├─ transport.py     # 串口 / TCP 抽象传输层
│   ├─ session.py       # 设备会话（后台读线程、命令-响应）
│   └─ gui.py           # PyQt5 + pyqtgraph 图形界面
├─ mcu_sim/             # 仿真 MCU
│   └─ simulator.py     # 命令解析 + 模拟 ADC/DAC + 二进制帧上传
├─ requirements.txt
├─ run_simulator.bat
├─ run_host.bat
└─ run_all.bat          # 一键起仿真器 + GUI
```

## 2. 安装依赖

```bash
pip install -r requirements.txt
```

依赖：PyQt5、pyqtgraph、pyserial、numpy。

## 3. 快速验证（不需要硬件）

最简单：直接双击 `run_all.bat`，会启动两个窗口：
- 仿真 MCU（监听 `tcp://127.0.0.1:5555`）
- 上位机 GUI（默认连接同一地址）

在 GUI 中：
1. 点击 **连接** → 状态变为"已连接"。
2. 点击 **PING** → 弹出 `OK`。
3. 在【信号发生器】区设置 SINE / 1000 Hz / 2.0 Vpp，点 **输出**。
4. 在【示波器】区点 **开始采集** → 中间面板出现实时正弦波，FPS 显示 25 左右。
5. 切换 **触发模式** 到 NORMAL，调整 **触发电平**，红色虚线即触发点位置。

## 4. 与真实硬件联调

把上位机 GUI 的连接地址改成串口形式：

```
serial://COM3@921600
```

或直接填 `COM3`（默认 921600）。

如果你需要纯软件验证但又想走串口，安装 [com0com](https://com0com.sourceforge.net/) 创建一对虚拟串口（如 COM10/COM11），然后：
- 仿真器：`python -m mcu_sim.simulator --serial COM11 --baud 921600`
- 上位机 GUI：连接 `serial://COM10@921600`

## 5. 协议要点（与文档完全对齐）

- 文本命令：`PING`、`SCOPE START/STOP/RATE <hz>/TRIG <mode> <level_v>`、`GEN <wave> <freq> <vpp>`、`GEN STOP`，均以 `\n` 结尾。
- 响应：`OK\n` 或 `ERR <code>\n`，错误码 `BAD_PARAM / BUSY / UNSUPPORTED`。
- 二进制波形帧（小端序）：magic `0xA5 0x5A` + version + type + seq + flags + sample_rate + points + trigger_index + payload_len + payload(uint16 ADC 原始数据) + checksum(uint16 累加和)。
- 校验算法：从 `magic` 到 `payload` 末尾的所有字节求和，结果模 65536。

## 6. 打包 .exe（PyInstaller）

```bash
pip install pyinstaller
pyinstaller --noconsole --onefile -n ScopeHost scope_host\__main__.py
pyinstaller --console   --onefile -n McuSimulator mcu_sim\simulator.py
```

构建产物位于 `dist/ScopeHost.exe` 与 `dist/McuSimulator.exe`。
直接双击即可使用，无需 Python 环境。

## 7. 自检（不依赖 GUI）

`scope_host/selftest.py` 会跑一遍编解码 / 命令往返 / 帧丢失检测的回归测试：

```bash
python -m scope_host.selftest
```
