"""传输层 —— 抽象掉串口 / TCP 差异，提供统一的 read/write/close

两种实现：
    SerialTransport  ：pyserial 串口（用于真实硬件 / com0com 虚拟串口对）
    TcpTransport     ：TCP 客户端（用于 Python 仿真，避免 com0com 安装）

仿真器使用 TcpServer 接收一路连接。
"""

import socket
import threading
import time
from typing import Optional

import serial


class _BaseTransport:
    def write(self, data: bytes) -> int:
        raise NotImplementedError

    def read(self, size: int = 4096, timeout: Optional[float] = None) -> bytes:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError

    @property
    def is_open(self) -> bool:
        raise NotImplementedError


# --------------------------------------------------------------------
class SerialTransport(_BaseTransport):
    def __init__(self, port: str, baudrate: int = 921600):
        self._ser = serial.Serial(port=port, baudrate=baudrate,
                                  bytesize=8, parity="N", stopbits=1,
                                  timeout=0.05, write_timeout=2.0)

    def write(self, data: bytes) -> int:
        return self._ser.write(data) or 0

    def read(self, size: int = 4096, timeout: Optional[float] = None) -> bytes:
        if timeout is not None:
            self._ser.timeout = timeout
        n = self._ser.in_waiting
        if n == 0:
            # 让出 CPU + 触发 timeout 等待少量字节
            return self._ser.read(1)
        return self._ser.read(min(n, size))

    def close(self) -> None:
        try:
            self._ser.close()
        except Exception:
            pass

    @property
    def is_open(self) -> bool:
        return bool(self._ser.is_open)


# --------------------------------------------------------------------
class TcpTransport(_BaseTransport):
    """TCP 客户端：连接到仿真器或实际服务端"""

    def __init__(self, host: str, port: int, timeout: float = 5.0):
        self._sock = socket.create_connection((host, port), timeout=timeout)
        self._sock.settimeout(0.05)
        self._closed = False

    def write(self, data: bytes) -> int:
        if self._closed:
            return 0
        try:
            self._sock.sendall(data)
            return len(data)
        except OSError:
            self._closed = True
            return 0

    def read(self, size: int = 4096, timeout: Optional[float] = None) -> bytes:
        if self._closed:
            return b""
        if timeout is not None:
            self._sock.settimeout(timeout)
        try:
            data = self._sock.recv(size)
            if not data:
                self._closed = True
            return data
        except socket.timeout:
            return b""
        except OSError:
            self._closed = True
            return b""

    def close(self) -> None:
        self._closed = True
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self._sock.close()
        except OSError:
            pass

    @property
    def is_open(self) -> bool:
        return not self._closed


# --------------------------------------------------------------------
class TcpServer:
    """单连接 TCP 服务端，仿真器使用。"""

    def __init__(self, host: str, port: int):
        self._srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind((host, port))
        self._srv.listen(1)
        self.host, self.port = self._srv.getsockname()

    def accept(self, timeout: Optional[float] = None) -> Optional[TcpTransport]:
        self._srv.settimeout(timeout)
        try:
            conn, _ = self._srv.accept()
        except socket.timeout:
            return None
        except OSError:
            # socket 已被 close()，避免 WinError 10038 噪声
            return None
        # 把已建立的连接包装成 TcpTransport（绕过 create_connection）
        wrapper = TcpTransport.__new__(TcpTransport)
        wrapper._sock = conn
        wrapper._sock.settimeout(0.05)
        wrapper._closed = False
        return wrapper

    def close(self) -> None:
        try:
            self._srv.close()
        except OSError:
            pass


# --------------------------------------------------------------------
def open_transport(spec: str) -> _BaseTransport:
    """根据字符串规格打开传输层。

    spec 形如：
        tcp://127.0.0.1:5555     -> TCP 客户端
        serial://COM3@921600     -> 串口
        COM3                     -> 默认串口 921600
    """
    if spec.startswith("tcp://"):
        rest = spec[len("tcp://"):]
        host, port = rest.split(":")
        return TcpTransport(host, int(port))
    if spec.startswith("serial://"):
        rest = spec[len("serial://"):]
        if "@" in rest:
            port, baud = rest.split("@")
            return SerialTransport(port, int(baud))
        return SerialTransport(rest, 921600)
    # 兜底：当作串口名
    return SerialTransport(spec, 921600)
