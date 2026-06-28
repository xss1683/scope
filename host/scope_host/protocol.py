"""协议层 —— 严格按 docx/需求.md 4.6 节实现

文本命令： <命令> <参数> ...\n
响应：    OK  /  ERR <code>
二进制波形帧（小端序）：
  magic         2 字节  0xA5 0x5A
  version       1 字节  0x01
  type          1 字节  0x01 = 示波器波形
  seq           2 字节
  flags         2 字节
  sample_rate   4 字节
  points        2 字节
  trigger_index 2 字节  无触发为 0xFFFF
  payload_len   2 字节
  payload       N 字节  uint16 ADC 原始数据，每点 2 字节
  checksum      2 字节  从 magic 到 payload 末尾的字节累加（模 65536）
"""

import struct
from dataclasses import dataclass
from typing import List, Optional, Tuple

FRAME_MAGIC = b"\xA5\x5A"
FRAME_VERSION = 0x01
FRAME_TYPE_SCOPE = 0x01

HEADER_FMT = "<2sBBHHIHHH"          # magic(2)+ver+type+seq+flags+rate+points+trig+plen
HEADER_LEN = struct.calcsize(HEADER_FMT)  # 2+1+1+2+2+4+2+2+2 = 18
CHECKSUM_LEN = 2

# 状态标志位
FLAG_RUNNING = 1 << 0
FLAG_TRIGGERED = 1 << 1
FLAG_SINGLE_DONE = 1 << 2
FLAG_ADC_OVERRUN = 1 << 3
FLAG_UART_BUSY = 1 << 4

# 触发模式
TRIG_AUTO = "AUTO"
TRIG_NORMAL = "NORMAL"
TRIG_SINGLE = "SINGLE"

# 错误码（与 4.6.1 文本响应一致）
ERR_BAD_PARAM = "BAD_PARAM"
ERR_BUSY = "BUSY"
ERR_UNSUPPORTED = "UNSUPPORTED"


# --------------------------- 校验 ---------------------------
def sum16(data: bytes) -> int:
    """简单累加校验，模 65536（low byte 优先序列化）"""
    s = 0
    for b in data:
        s = (s + b) & 0xFFFF
    return s


# --------------------------- 数据类 ---------------------------
@dataclass
class ScopeFrame:
    version: int
    seq: int
    flags: int
    sample_rate: int
    points: int
    trigger_index: int          # 0xFFFF 表示无触发
    samples: List[int]          # uint16 ADC raw

    @property
    def triggered(self) -> bool:
        return self.trigger_index != 0xFFFF

    @property
    def voltages(self) -> List[float]:
        # 12-bit ADC，参考电压 3.3V
        return [s * 3.3 / 4095.0 for s in self.samples]


# --------------------------- 编码 ---------------------------
def build_scope_frame(seq: int, flags: int, sample_rate: int,
                      samples: List[int], trigger_index: int = 0xFFFF) -> bytes:
    """打包一帧示波器波形数据，返回完整字节流（含校验）"""
    points = len(samples)
    payload = struct.pack(f"<{points}H", *samples)
    payload_len = len(payload)
    header = struct.pack(
        HEADER_FMT,
        FRAME_MAGIC,
        FRAME_VERSION,
        FRAME_TYPE_SCOPE,
        seq & 0xFFFF,
        flags & 0xFFFF,
        sample_rate & 0xFFFFFFFF,
        points & 0xFFFF,
        trigger_index & 0xFFFF,
        payload_len & 0xFFFF,
    )
    body = header + payload
    cs = sum16(body)
    return body + struct.pack("<H", cs)


# --------------------------- 解码（流式） ---------------------------
class FrameParser:
    """字节流式解析器：fed bytes，吐出 ScopeFrame 列表（如有）。

    丢弃任何非法帧（校验错误 / 未知 magic / 长度异常），通过 stats 暴露丢帧计数。
    """
    MAX_PAYLOAD = 8192

    def __init__(self):
        self._buf = bytearray()
        self.dropped = 0
        self.parsed = 0
        self.checksum_errors = 0

    def feed(self, data: bytes) -> List[ScopeFrame]:
        self._buf.extend(data)
        out: List[ScopeFrame] = []
        while True:
            frame = self._try_parse_one()
            if frame is None:
                break
            out.append(frame)
        return out

    # -----------------------------------------------------------------
    def _try_parse_one(self) -> Optional[ScopeFrame]:
        # 1. 同步到 magic
        idx = self._buf.find(FRAME_MAGIC)
        if idx < 0:
            # 保留最多 1 字节防止 magic 跨包断裂
            if len(self._buf) > 1:
                self.dropped += len(self._buf) - 1
                del self._buf[:-1]
            return None
        if idx > 0:
            self.dropped += idx
            del self._buf[:idx]
        # 2. 头是否完整
        if len(self._buf) < HEADER_LEN + CHECKSUM_LEN:
            return None
        try:
            (magic, ver, ftype, seq, flags, rate,
             points, trig, plen) = struct.unpack_from(HEADER_FMT, self._buf, 0)
        except struct.error:
            return None
        # 3. 合法性
        if magic != FRAME_MAGIC:
            del self._buf[:1]
            self.dropped += 1
            return None
        if plen > self.MAX_PAYLOAD or points * 2 != plen:
            # 头数据无效，丢一字节再尝试
            del self._buf[:1]
            self.dropped += 1
            return None
        total = HEADER_LEN + plen + CHECKSUM_LEN
        if len(self._buf) < total:
            return None
        # 4. 校验
        body = bytes(self._buf[: HEADER_LEN + plen])
        (cs_recv,) = struct.unpack_from("<H", self._buf, HEADER_LEN + plen)
        cs_calc = sum16(body)
        if cs_recv != cs_calc:
            self.checksum_errors += 1
            del self._buf[:1]
            return None
        # 5. payload
        if ftype != FRAME_TYPE_SCOPE:
            # 第一版只识别示波器帧，丢弃
            del self._buf[:total]
            return None
        samples = list(struct.unpack_from(f"<{points}H", self._buf, HEADER_LEN))
        del self._buf[:total]
        self.parsed += 1
        return ScopeFrame(
            version=ver, seq=seq, flags=flags,
            sample_rate=rate, points=points,
            trigger_index=trig, samples=samples,
        )


# --------------------------- 命令构造器 ---------------------------
def cmd_ping() -> str:
    return "PING\n"


def cmd_scope_start() -> str:
    return "SCOPE START\n"


def cmd_scope_stop() -> str:
    return "SCOPE STOP\n"


def cmd_scope_rate(rate_hz: int) -> str:
    return f"SCOPE RATE {int(rate_hz)}\n"


def cmd_scope_trig(mode: str, level_v: float) -> str:
    mode = mode.upper()
    if mode not in (TRIG_AUTO, TRIG_NORMAL, TRIG_SINGLE):
        raise ValueError(f"unknown trigger mode: {mode}")
    return f"SCOPE TRIG {mode} {level_v:.3f}\n"


def cmd_gen(wave: str, freq_hz: int, vpp_v: float) -> str:
    wave = wave.upper()
    if wave not in ("SINE", "SQUARE", "TRIANGLE"):
        raise ValueError(f"unknown wave: {wave}")
    return f"GEN {wave} {int(freq_hz)} {vpp_v:.3f}\n"


def cmd_gen_stop() -> str:
    return "GEN STOP\n"


# --------------------------- 命令解析（仿真器侧） ---------------------------
@dataclass
class ParsedCommand:
    name: str
    args: Tuple[str, ...]
    raw: str


def parse_command_line(line: str) -> Optional[ParsedCommand]:
    line = line.strip()
    if not line:
        return None
    parts = line.split()
    return ParsedCommand(name=parts[0].upper(),
                         args=tuple(parts[1:]),
                         raw=line)
