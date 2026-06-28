"""设备会话层 —— 后台线程读取串口/TCP，分发文本响应和波形帧。

线程模型：
    后台 reader 线程持续 read transport，把字节流喂给 FrameParser；
    剩余文本（OK/ERR）通过逐字节策略与帧并行从 _buf 中提取。

注意：本实现允许文本响应与二进制帧交错（仿真 / 真实 MCU 都可能这样）。
策略：
    1) 先尝试匹配 magic 截取一个完整帧（成功则减少缓冲）。
    2) 否则按 \n 切出文本行；若 magic 出现在中间，先把前面的当文本输出。
"""

import logging
import queue
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

from .protocol import (
    FRAME_MAGIC, HEADER_LEN, CHECKSUM_LEN, HEADER_FMT,
    FrameParser, ScopeFrame,
)

log = logging.getLogger("scope_host.session")


@dataclass
class TextResponse:
    line: str

    @property
    def is_ok(self) -> bool:
        return self.line.strip().upper() == "OK"

    @property
    def err_code(self) -> Optional[str]:
        s = self.line.strip()
        if s.upper().startswith("ERR"):
            parts = s.split(maxsplit=1)
            return parts[1] if len(parts) > 1 else ""
        return None


class DeviceSession:
    """设备会话：发送命令、接收文本响应与波形帧。

    on_frame(frame: ScopeFrame)  —— 收到一帧波形时回调（来自 reader 线程！）
    on_text(line: str)           —— 收到非帧文本行（OK / ERR / 调试输出）
    """

    def __init__(self, transport,
                 on_frame: Optional[Callable[[ScopeFrame], None]] = None,
                 on_text: Optional[Callable[[str], None]] = None):
        self._t = transport
        self._on_frame = on_frame
        self._on_text = on_text
        self._parser = FrameParser()
        self._buf = bytearray()
        self._stop = threading.Event()
        self._resp_q: "queue.Queue[TextResponse]" = queue.Queue()
        self._tx_lock = threading.Lock()
        self._reader = threading.Thread(target=self._loop, name="dev-reader", daemon=True)
        self._reader.start()

    # --------------------------------------------------------------
    @property
    def stats(self):
        return {
            "parsed": self._parser.parsed,
            "dropped": self._parser.dropped,
            "checksum_errors": self._parser.checksum_errors,
        }

    @property
    def is_open(self) -> bool:
        return self._t.is_open and not self._stop.is_set()

    # --------------------------------------------------------------
    def send_command(self, line: str, wait_resp: bool = True,
                     timeout: float = 1.5) -> Optional[TextResponse]:
        if not line.endswith("\n"):
            line += "\n"
        # 清空已有的"过期"响应
        if wait_resp:
            try:
                while True:
                    self._resp_q.get_nowait()
            except queue.Empty:
                pass
        with self._tx_lock:
            try:
                self._t.write(line.encode("ascii", errors="replace"))
            except Exception as e:
                log.warning("send_command write failed: %s", e)
                return None
        if not wait_resp:
            return None
        try:
            return self._resp_q.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self):
        self._stop.set()
        try:
            self._t.close()
        except Exception:
            pass

    # --------------------------------------------------------------
    def _loop(self):
        while not self._stop.is_set():
            try:
                chunk = self._t.read(4096)
            except Exception as e:
                log.warning("reader read err: %s", e)
                break
            if not chunk:
                if not self._t.is_open:
                    break
                continue
            self._buf.extend(chunk)
            self._drain_buffer()
        log.info("reader stopped")

    def _drain_buffer(self):
        """轮流尝试：截一个完整二进制帧 / 截一行文本，直到无进展为止。"""
        progress = True
        while progress:
            progress = False
            magic_idx = self._buf.find(FRAME_MAGIC)
            nl_idx = self._buf.find(b"\n")

            # 决策策略：谁靠前谁先处理
            if magic_idx >= 0 and (nl_idx < 0 or magic_idx <= nl_idx):
                # magic 之前有未消费的文本？先吐成文本
                if magic_idx > 0 and nl_idx >= 0 and nl_idx < magic_idx:
                    self._emit_text_line(nl_idx)
                    progress = True
                    continue
                # 尝试解析帧
                if self._try_parse_frame_at(magic_idx):
                    progress = True
                    continue
                # 帧不完整，等待更多数据
                return
            elif nl_idx >= 0:
                self._emit_text_line(nl_idx)
                progress = True
                continue
            else:
                return

    def _try_parse_frame_at(self, idx: int) -> bool:
        # idx 处是 magic。先丢弃 idx 之前作为文本（已在 caller 处理过 \n 分割）
        if idx > 0:
            # 没有 \n 但有杂项 —— 当文本碎片输出
            scrap = bytes(self._buf[:idx]).decode("ascii", errors="replace").strip()
            if scrap:
                self._dispatch_text(scrap)
            del self._buf[:idx]
        # 现在 self._buf 起点是 magic
        if len(self._buf) < HEADER_LEN + CHECKSUM_LEN:
            return False
        import struct
        try:
            (_magic, _ver, _ftype, _seq, _flags, _rate,
             points, _trig, plen) = struct.unpack_from(HEADER_FMT, self._buf, 0)
        except struct.error:
            del self._buf[:1]
            return True
        if plen != points * 2 or plen > FrameParser.MAX_PAYLOAD:
            del self._buf[:1]
            return True
        total = HEADER_LEN + plen + CHECKSUM_LEN
        if len(self._buf) < total:
            return False
        frames = self._parser.feed(bytes(self._buf[:total]))
        del self._buf[:total]
        for f in frames:
            if self._on_frame:
                try:
                    self._on_frame(f)
                except Exception as e:
                    log.exception("on_frame raised: %s", e)
        return True

    def _emit_text_line(self, nl_idx: int):
        line_bytes = bytes(self._buf[:nl_idx]).rstrip(b"\r")
        del self._buf[:nl_idx + 1]
        line = line_bytes.decode("ascii", errors="replace").strip()
        if line:
            self._dispatch_text(line)

    def _dispatch_text(self, line: str):
        resp = TextResponse(line=line)
        # 把 OK / ERR 入队作为命令响应；其他作为日志
        if resp.is_ok or resp.err_code is not None:
            self._resp_q.put(resp)
        if self._on_text:
            try:
                self._on_text(line)
            except Exception as e:
                log.exception("on_text raised: %s", e)
