"""STM32G474 仿真 MCU —— 用 Python 模拟单片机的串口行为

模拟内容：
  - 接收文本命令并响应 OK / ERR
  - 启动/停止 ADC 采样（模拟 TIM3 + ADC + DMA 节拍）
  - 三种波形输出（正弦/方波/三角），DAC 输出与 ADC 自测短接
  - 上升沿触发 + AUTO/NORMAL/SINGLE 模式
  - 定时上传二进制波形帧（带递增 seq + 累加和校验）

支持两种通信通道：
  - TCP 服务端（默认） —— 上位机连 tcp://127.0.0.1:5555
  - 串口 —— 通过 com0com 等虚拟串口对的一端

使用：
  python -m mcu_sim.simulator                         # 默认 TCP 5555
  python -m mcu_sim.simulator --tcp 0.0.0.0:5555
  python -m mcu_sim.simulator --serial COM12 --baud 921600
"""

import argparse
import logging
import math
import random
import threading
import time
from dataclasses import dataclass
from typing import Optional

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scope_host.protocol import (
    FLAG_ADC_OVERRUN, FLAG_RUNNING, FLAG_SINGLE_DONE, FLAG_TRIGGERED,
    FLAG_UART_BUSY, build_scope_frame, parse_command_line,
)
from scope_host.transport import SerialTransport, TcpServer

log = logging.getLogger("mcu_sim")

# ----- 常量 -----
ADC_RES = 4095          # 12-bit
VREF = 3.3
DEFAULT_RATE = 10000
DEFAULT_LEVEL_V = 1.65
SCOPE_FRAME_POINTS = 512
DAC_OFFSET_V = 1.65

VALID_RATES = (1000, 10000, 50000, 100000)
VALID_WAVES = ("SINE", "SQUARE", "TRIANGLE")
VALID_TRIGS = ("AUTO", "NORMAL", "SINGLE")


# ============================================================
@dataclass
class ScopeState:
    running: bool = False
    sample_rate: int = DEFAULT_RATE
    trig_mode: str = "AUTO"
    trig_level_v: float = DEFAULT_LEVEL_V
    single_done: bool = False
    seq: int = 0


@dataclass
class GenState:
    running: bool = False
    wave: str = "SINE"
    freq_hz: int = 1000
    vpp_v: float = 2.0
    offset_v: float = DAC_OFFSET_V


# ============================================================
def voltage_to_adc(v: float) -> int:
    if v < 0:
        v = 0
    if v > VREF:
        v = VREF
    return int(round(v / VREF * ADC_RES))


def gen_sample(t_s: float, gen: GenState) -> float:
    """根据 DAC 当前参数计算 t 时刻输出电压（用于回环模拟 ADC 输入）。

    若 GenState 未运行，则模拟一个 1.65V 直流（带少量噪声）。
    """
    if not gen.running:
        return DAC_OFFSET_V + random.uniform(-0.005, 0.005)
    half = gen.vpp_v / 2.0
    phase = (gen.freq_hz * t_s) % 1.0
    if gen.wave == "SINE":
        v = gen.offset_v + half * math.sin(2 * math.pi * phase)
    elif gen.wave == "SQUARE":
        v = gen.offset_v + (half if phase < 0.5 else -half)
    else:  # TRIANGLE
        if phase < 0.5:
            v = gen.offset_v - half + 2 * half * (phase * 2)
        else:
            v = gen.offset_v + half - 2 * half * ((phase - 0.5) * 2)
    # 加微小噪声，更接近真实 ADC
    v += random.uniform(-0.003, 0.003)
    return v


def find_rising_edge(samples, level_adc: int) -> int:
    """返回上升沿点索引；找不到返回 -1。"""
    for i in range(1, len(samples)):
        if samples[i - 1] < level_adc <= samples[i]:
            return i
    return -1


# ============================================================
class FakeMcu:
    """串口端的固件状态机。"""

    def __init__(self, transport):
        self._t = transport
        self._stop = threading.Event()
        self._scope = ScopeState()
        self._gen = GenState()
        self._rx_buf = bytearray()
        self._tx_lock = threading.Lock()
        self._scope_thread: Optional[threading.Thread] = None
        # ADC 时间基准
        self._t0 = 0.0

    # --------------------- 主循环 ---------------------
    def run(self):
        log.info("FakeMCU online")
        last_recv = time.time()
        while not self._stop.is_set() and self._t.is_open:
            try:
                data = self._t.read(4096)
            except Exception as e:
                log.warning("read err: %s", e)
                break
            if data:
                last_recv = time.time()
                self._rx_buf.extend(data)
                self._consume_lines()
            else:
                # 心跳一下：让我们感知断开
                if not self._t.is_open:
                    break
                time.sleep(0.001)
        self._scope.running = False
        if self._scope_thread:
            self._scope_thread.join(timeout=1.0)
        log.info("FakeMCU offline")

    def stop(self):
        self._stop.set()
        try:
            self._t.close()
        except Exception:
            pass

    # --------------------- 命令解析 ---------------------
    def _consume_lines(self):
        while True:
            i = self._rx_buf.find(b"\n")
            if i < 0:
                # 防止恶意长行
                if len(self._rx_buf) > 256:
                    self._rx_buf.clear()
                    self._send_text("ERR BAD_PARAM")
                return
            line = bytes(self._rx_buf[:i]).decode("ascii", errors="replace")
            del self._rx_buf[:i + 1]
            self._handle_line(line)

    def _handle_line(self, raw: str):
        cmd = parse_command_line(raw)
        if cmd is None:
            return
        log.debug("cmd: %s", cmd.raw)
        try:
            if cmd.name == "PING":
                self._send_text("OK")
            elif cmd.name == "SCOPE":
                self._handle_scope(cmd.args)
            elif cmd.name == "GEN":
                self._handle_gen(cmd.args)
            else:
                self._send_text("ERR UNSUPPORTED")
        except _ProtoError as e:
            self._send_text(f"ERR {e.code}")

    def _handle_scope(self, args):
        if not args:
            raise _ProtoError("BAD_PARAM")
        sub = args[0].upper()
        if sub == "START":
            self._scope_start()
            self._send_text("OK")
        elif sub == "STOP":
            self._scope_stop()
            self._send_text("OK")
        elif sub == "RATE":
            if len(args) != 2:
                raise _ProtoError("BAD_PARAM")
            try:
                rate = int(args[1])
            except ValueError:
                raise _ProtoError("BAD_PARAM")
            if rate not in VALID_RATES:
                raise _ProtoError("UNSUPPORTED")
            self._scope.sample_rate = rate
            self._send_text("OK")
        elif sub == "TRIG":
            if len(args) != 3:
                raise _ProtoError("BAD_PARAM")
            mode = args[1].upper()
            if mode not in VALID_TRIGS:
                raise _ProtoError("BAD_PARAM")
            try:
                lv = float(args[2])
            except ValueError:
                raise _ProtoError("BAD_PARAM")
            if not (0.0 <= lv <= VREF):
                raise _ProtoError("BAD_PARAM")
            self._scope.trig_mode = mode
            self._scope.trig_level_v = lv
            self._scope.single_done = False
            self._send_text("OK")
        else:
            raise _ProtoError("UNSUPPORTED")

    def _handle_gen(self, args):
        if not args:
            raise _ProtoError("BAD_PARAM")
        sub = args[0].upper()
        if sub == "STOP":
            self._gen.running = False
            self._send_text("OK")
            return
        # GEN <wave> <freq> <vpp>
        if sub not in VALID_WAVES:
            raise _ProtoError("UNSUPPORTED")
        if len(args) != 3:
            raise _ProtoError("BAD_PARAM")
        try:
            freq = int(args[1])
            vpp = float(args[2])
        except ValueError:
            raise _ProtoError("BAD_PARAM")
        if freq <= 0 or freq > 100000:
            raise _ProtoError("BAD_PARAM")
        # 检查输出范围 0~3.3V
        half = vpp / 2.0
        if (DAC_OFFSET_V - half) < 0 or (DAC_OFFSET_V + half) > VREF:
            raise _ProtoError("BAD_PARAM")
        self._gen.wave = sub
        self._gen.freq_hz = freq
        self._gen.vpp_v = vpp
        self._gen.offset_v = DAC_OFFSET_V
        self._gen.running = True
        self._send_text("OK")

    # --------------------- 示波器线程 ---------------------
    def _scope_start(self):
        if self._scope.running:
            return
        self._scope.running = True
        self._scope.single_done = False
        self._t0 = time.perf_counter()
        self._scope_thread = threading.Thread(target=self._scope_loop,
                                              name="scope", daemon=True)
        self._scope_thread.start()

    def _scope_stop(self):
        self._scope.running = False

    def _scope_loop(self):
        # 限制刷新率 ~25 FPS
        target_fps = 25
        while self._scope.running and not self._stop.is_set():
            t_frame_start = time.perf_counter()
            samples, trig_idx = self._sample_one_frame()
            flags = FLAG_RUNNING
            if trig_idx >= 0:
                flags |= FLAG_TRIGGERED
            # NORMAL：未触发不上传
            if self._scope.trig_mode == "NORMAL" and trig_idx < 0:
                # 让出 CPU 一下，再扫一帧
                time.sleep(1.0 / target_fps / 4)
                continue
            # SINGLE：触发后停止
            if self._scope.trig_mode == "SINGLE":
                if trig_idx < 0:
                    time.sleep(1.0 / target_fps / 4)
                    continue
                flags |= FLAG_SINGLE_DONE
                self._scope.single_done = True
            self._scope.seq = (self._scope.seq + 1) & 0xFFFF
            frame = build_scope_frame(
                seq=self._scope.seq,
                flags=flags,
                sample_rate=self._scope.sample_rate,
                samples=samples,
                trigger_index=trig_idx if trig_idx >= 0 else 0xFFFF,
            )
            ok = self._send_bytes(frame)
            if not ok:
                break
            if self._scope.trig_mode == "SINGLE":
                self._scope.running = False
                break
            # FPS 限制
            elapsed = time.perf_counter() - t_frame_start
            sleep_left = (1.0 / target_fps) - elapsed
            if sleep_left > 0:
                time.sleep(sleep_left)

    def _sample_one_frame(self):
        rate = self._scope.sample_rate
        n = SCOPE_FRAME_POINTS
        # 用真实墙钟来推时间，模拟 ADC + DMA 完成事件
        # 帧时长不应超过 1/target_fps
        t_now = time.perf_counter() - self._t0
        dt = 1.0 / rate
        # 让相位连续；以 t_now 为帧起点
        samples = []
        for i in range(n):
            v = gen_sample(t_now + i * dt, self._gen)
            samples.append(voltage_to_adc(v))
        # 触发查找
        if self._scope.trig_mode in ("NORMAL", "SINGLE", "AUTO"):
            level_adc = voltage_to_adc(self._scope.trig_level_v)
            trig = find_rising_edge(samples, level_adc)
        else:
            trig = -1
        return samples, trig

    # --------------------- 写出 ---------------------
    def _send_text(self, line: str):
        data = (line + "\n").encode("ascii")
        self._send_bytes(data)

    def _send_bytes(self, data: bytes) -> bool:
        with self._tx_lock:
            try:
                self._t.write(data)
                return True
            except Exception as e:
                log.warning("write err: %s", e)
                return False


class _ProtoError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


# ============================================================
def serve_tcp(host: str, port: int):
    srv = TcpServer(host, port)
    log.info("FakeMCU listening on tcp://%s:%d", host, port)
    try:
        while True:
            conn = srv.accept(timeout=1.0)
            if conn is None:
                continue
            log.info("accepted client")
            mcu = FakeMcu(conn)
            mcu.run()
            log.info("client closed")
    except KeyboardInterrupt:
        log.info("shutting down")
    finally:
        srv.close()


def serve_serial(port: str, baud: int):
    log.info("FakeMCU on %s @ %d", port, baud)
    while True:
        try:
            t = SerialTransport(port, baud)
        except Exception as e:
            log.error("open serial failed: %s", e)
            time.sleep(2)
            continue
        mcu = FakeMcu(t)
        try:
            mcu.run()
        except KeyboardInterrupt:
            mcu.stop()
            return
        time.sleep(0.5)


def main():
    p = argparse.ArgumentParser(description="STM32G474 仿真 MCU")
    p.add_argument("--tcp", default="127.0.0.1:5555",
                   help="TCP 监听地址，例如 127.0.0.1:5555")
    p.add_argument("--serial", default=None,
                   help="使用串口（com0com 虚拟串口对的一端），例如 COM12")
    p.add_argument("--baud", type=int, default=921600)
    p.add_argument("-v", "--verbose", action="store_true")
    args = p.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(name)s %(levelname)s: %(message)s")
    if args.serial:
        serve_serial(args.serial, args.baud)
    else:
        host, port = args.tcp.split(":")
        serve_tcp(host, int(port))


if __name__ == "__main__":
    main()
