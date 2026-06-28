"""PyQt5 + pyqtgraph 上位机 GUI

主界面：
    - 左：实时波形（pyqtgraph PlotWidget）
    - 右：控制面板（连接 / 示波器 / 信号发生器 / 状态）
"""

import argparse
import logging
import sys
import threading
import time
from collections import deque
from typing import Optional

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets
import pyqtgraph as pg

from .protocol import (
    FLAG_RUNNING, FLAG_TRIGGERED, FLAG_SINGLE_DONE,
    FLAG_ADC_OVERRUN, FLAG_UART_BUSY,
    cmd_gen, cmd_gen_stop, cmd_ping,
    cmd_scope_rate, cmd_scope_start, cmd_scope_stop, cmd_scope_trig,
)
from .session import DeviceSession
from .transport import open_transport

log = logging.getLogger("scope_host.gui")


SAMPLE_RATES = [1000, 10000, 50000, 100000]
TRIGGER_MODES = ["AUTO", "NORMAL", "SINGLE"]
WAVES = ["SINE", "SQUARE", "TRIANGLE"]


class FrameSignal(QtCore.QObject):
    """跨线程信号桥（reader 线程 → GUI 线程）"""
    new_frame = QtCore.pyqtSignal(object)
    new_text = QtCore.pyqtSignal(str)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, default_target: Optional[str] = None):
        super().__init__()
        self.setWindowTitle("STM32G474 Scope & SigGen Host")
        self.resize(1280, 720)

        self._session: Optional[DeviceSession] = None
        self._signals = FrameSignal()
        self._signals.new_frame.connect(self._on_frame_gui)
        self._signals.new_text.connect(self._on_text_gui)

        self._fps_window = deque(maxlen=30)
        self._last_frame_t = time.time()

        self._build_ui(default_target or "tcp://127.0.0.1:5555")

        self._stats_timer = QtCore.QTimer(self)
        self._stats_timer.timeout.connect(self._refresh_stats)
        self._stats_timer.start(500)

    # ------------------------------------------------------------------
    def _build_ui(self, default_target: str):
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        layout = QtWidgets.QHBoxLayout(central)
        layout.setContentsMargins(6, 6, 6, 6)

        # ------- 左：绘图 -------
        pg.setConfigOptions(antialias=True, background="#101418", foreground="#d0d0d0")
        self.plot = pg.PlotWidget()
        self.plot.showGrid(x=True, y=True, alpha=0.3)
        self.plot.setLabel("bottom", "Time", units="s")
        self.plot.setLabel("left", "Voltage", units="V")
        self.plot.setYRange(0, 3.3)
        self.curve = self.plot.plot(pen=pg.mkPen("#5fd17a", width=1.6))
        self.trig_line = pg.InfiniteLine(angle=0, pen=pg.mkPen("#e2bf3f", style=QtCore.Qt.DashLine))
        self.trig_line.setValue(1.65)
        self.plot.addItem(self.trig_line)
        self.trig_marker = pg.InfiniteLine(angle=90, pen=pg.mkPen("#ff7373", style=QtCore.Qt.DotLine))
        self.trig_marker.hide()
        self.plot.addItem(self.trig_marker)
        layout.addWidget(self.plot, stretch=4)

        # ------- 右：控制面板 -------
        right = QtWidgets.QWidget()
        right.setFixedWidth(360)
        rlay = QtWidgets.QVBoxLayout(right)
        rlay.setSpacing(8)
        layout.addWidget(right, stretch=1)

        # ----- 连接 -----
        gconn = QtWidgets.QGroupBox("连接")
        f = QtWidgets.QFormLayout(gconn)
        self.ed_target = QtWidgets.QLineEdit(default_target)
        self.ed_target.setPlaceholderText("tcp://127.0.0.1:5555 或 serial://COM3@921600")
        self.btn_conn = QtWidgets.QPushButton("连接")
        self.btn_conn.clicked.connect(self._toggle_connect)
        self.btn_ping = QtWidgets.QPushButton("PING")
        self.btn_ping.clicked.connect(self._do_ping)
        self.btn_ping.setEnabled(False)
        f.addRow("地址：", self.ed_target)
        f.addRow(self.btn_conn, self.btn_ping)
        rlay.addWidget(gconn)

        # ----- 示波器 -----
        gscope = QtWidgets.QGroupBox("示波器")
        sf = QtWidgets.QFormLayout(gscope)
        self.cmb_rate = QtWidgets.QComboBox()
        for r in SAMPLE_RATES:
            self.cmb_rate.addItem(f"{r} S/s", r)
        self.cmb_rate.setCurrentIndex(1)  # 默认 10kS/s
        self.cmb_rate.currentIndexChanged.connect(self._apply_rate)

        self.cmb_trig = QtWidgets.QComboBox()
        self.cmb_trig.addItems(TRIGGER_MODES)
        self.cmb_trig.setCurrentText("AUTO")
        self.cmb_trig.currentIndexChanged.connect(self._apply_trig)

        self.spin_level = QtWidgets.QDoubleSpinBox()
        self.spin_level.setRange(0.0, 3.3)
        self.spin_level.setSingleStep(0.05)
        self.spin_level.setDecimals(3)
        self.spin_level.setValue(1.65)
        self.spin_level.setSuffix(" V")
        self.spin_level.valueChanged.connect(self._apply_trig)

        self.cmb_voltdiv = QtWidgets.QComboBox()
        for v in (0.1, 0.2, 0.5, 1.0):
            self.cmb_voltdiv.addItem(f"{v:g} V/Div", v)
        self.cmb_voltdiv.setCurrentIndex(3)
        self.cmb_voltdiv.currentIndexChanged.connect(self._apply_voltdiv)

        sf.addRow("采样率：", self.cmb_rate)
        sf.addRow("触发模式：", self.cmb_trig)
        sf.addRow("触发电平：", self.spin_level)
        sf.addRow("Volts/Div：", self.cmb_voltdiv)

        scope_btns = QtWidgets.QHBoxLayout()
        self.btn_start = QtWidgets.QPushButton("开始采集")
        self.btn_stop = QtWidgets.QPushButton("停止")
        self.btn_start.clicked.connect(self._scope_start)
        self.btn_stop.clicked.connect(self._scope_stop)
        scope_btns.addWidget(self.btn_start)
        scope_btns.addWidget(self.btn_stop)
        sf.addRow(scope_btns)
        rlay.addWidget(gscope)

        # ----- 信号发生器 -----
        ggen = QtWidgets.QGroupBox("信号发生器")
        gf = QtWidgets.QFormLayout(ggen)
        self.cmb_wave = QtWidgets.QComboBox()
        self.cmb_wave.addItems(WAVES)
        self.spin_freq = QtWidgets.QSpinBox()
        self.spin_freq.setRange(1, 100000)
        self.spin_freq.setValue(1000)
        self.spin_freq.setSuffix(" Hz")
        self.spin_vpp = QtWidgets.QDoubleSpinBox()
        self.spin_vpp.setRange(0.1, 3.3)
        self.spin_vpp.setSingleStep(0.1)
        self.spin_vpp.setDecimals(2)
        self.spin_vpp.setValue(2.0)
        self.spin_vpp.setSuffix(" Vpp")
        gf.addRow("波形：", self.cmb_wave)
        gf.addRow("频率：", self.spin_freq)
        gf.addRow("Vpp：", self.spin_vpp)
        gen_btns = QtWidgets.QHBoxLayout()
        self.btn_gen_start = QtWidgets.QPushButton("输出")
        self.btn_gen_stop = QtWidgets.QPushButton("停止")
        self.btn_gen_start.clicked.connect(self._gen_apply)
        self.btn_gen_stop.clicked.connect(self._gen_stop)
        gen_btns.addWidget(self.btn_gen_start)
        gen_btns.addWidget(self.btn_gen_stop)
        gf.addRow(gen_btns)
        rlay.addWidget(ggen)

        # ----- 状态 -----
        gstat = QtWidgets.QGroupBox("状态")
        sl = QtWidgets.QVBoxLayout(gstat)
        self.lbl_link = QtWidgets.QLabel("未连接")
        self.lbl_fps = QtWidgets.QLabel("FPS: -")
        self.lbl_seq = QtWidgets.QLabel("Seq: -")
        self.lbl_flag = QtWidgets.QLabel("Flags: -")
        self.lbl_meas = QtWidgets.QLabel("Vpp: -    Vavg: -    Freq: -")
        self.lbl_drop = QtWidgets.QLabel("丢字节: 0    校验错: 0")
        for w in (self.lbl_link, self.lbl_fps, self.lbl_seq,
                  self.lbl_flag, self.lbl_meas, self.lbl_drop):
            sl.addWidget(w)
        rlay.addWidget(gstat)

        # ----- 日志 -----
        glog = QtWidgets.QGroupBox("串口日志")
        ll = QtWidgets.QVBoxLayout(glog)
        self.txt_log = QtWidgets.QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumBlockCount(500)
        ll.addWidget(self.txt_log)
        rlay.addWidget(glog, stretch=1)

        self._set_controls_enabled(False)

    # ------------------------------------------------------------------
    def _set_controls_enabled(self, enabled: bool):
        for w in (self.btn_ping, self.btn_start, self.btn_stop,
                  self.cmb_rate, self.cmb_trig, self.spin_level,
                  self.cmb_wave, self.spin_freq, self.spin_vpp,
                  self.btn_gen_start, self.btn_gen_stop):
            w.setEnabled(enabled)

    # ------------------------------------------------------------------
    def _toggle_connect(self):
        if self._session is None:
            target = self.ed_target.text().strip()
            try:
                t = open_transport(target)
            except Exception as e:
                QtWidgets.QMessageBox.critical(self, "连接失败", str(e))
                return
            self._session = DeviceSession(
                t,
                on_frame=lambda f: self._signals.new_frame.emit(f),
                on_text=lambda l: self._signals.new_text.emit(l),
            )
            self.lbl_link.setText(f"已连接：{target}")
            self.btn_conn.setText("断开")
            self._set_controls_enabled(True)
        else:
            self._session.close()
            self._session = None
            self.lbl_link.setText("未连接")
            self.btn_conn.setText("连接")
            self._set_controls_enabled(False)

    def _do_ping(self):
        if not self._session:
            return
        resp = self._session.send_command(cmd_ping(), timeout=1.0)
        msg = "无响应" if resp is None else resp.line
        QtWidgets.QMessageBox.information(self, "PING", msg)

    # ------------------------------------------------------------------
    def _scope_start(self):
        if not self._session:
            return
        # 先发采样率与触发，再开始
        self._apply_rate()
        self._apply_trig()
        self._send(cmd_scope_start())

    def _scope_stop(self):
        self._send(cmd_scope_stop())

    def _apply_rate(self):
        rate = self.cmb_rate.currentData()
        self._send(cmd_scope_rate(rate))

    def _apply_trig(self):
        mode = self.cmb_trig.currentText()
        level = self.spin_level.value()
        self.trig_line.setValue(level)
        self._send(cmd_scope_trig(mode, level))

    def _apply_voltdiv(self):
        v = self.cmb_voltdiv.currentData()
        # Y 轴显示范围以触发电平为中心 ±4 div
        center = self.spin_level.value()
        self.plot.setYRange(max(0, center - 4 * v), min(3.3, center + 4 * v))

    def _gen_apply(self):
        if not self._session:
            return
        wave = self.cmb_wave.currentText()
        freq = self.spin_freq.value()
        vpp = self.spin_vpp.value()
        self._send(cmd_gen(wave, freq, vpp))

    def _gen_stop(self):
        self._send(cmd_gen_stop())

    def _send(self, line: str):
        if not self._session:
            return
        resp = self._session.send_command(line, timeout=1.0)
        if resp is None:
            self._append_log(f">> {line.strip()}    (无响应)")
        else:
            self._append_log(f">> {line.strip()}    << {resp.line}")

    # ------------------------------------------------------------------
    @QtCore.pyqtSlot(object)
    def _on_frame_gui(self, frame):
        # 更新波形
        rate = max(1, frame.sample_rate)
        n = frame.points
        x = np.arange(n) / rate
        y = np.array(frame.samples, dtype=np.float32) * (3.3 / 4095.0)
        self.curve.setData(x, y)

        # 触发标记
        if frame.triggered and 0 <= frame.trigger_index < n:
            self.trig_marker.setValue(frame.trigger_index / rate)
            self.trig_marker.show()
        else:
            self.trig_marker.hide()

        # 帧率
        now = time.time()
        self._fps_window.append(now - self._last_frame_t)
        self._last_frame_t = now
        if len(self._fps_window) > 1:
            avg = sum(self._fps_window) / len(self._fps_window)
            fps = 1.0 / avg if avg > 0 else 0
            self.lbl_fps.setText(f"FPS: {fps:.1f}")

        self.lbl_seq.setText(f"Seq: {frame.seq}    采样: {frame.sample_rate} Hz    点: {n}")
        self.lbl_flag.setText(self._flags_text(frame.flags))

        # 简单测量
        vpp = float(y.max() - y.min()) if n else 0
        vavg = float(y.mean()) if n else 0
        freq_est = self._estimate_freq(y, rate)
        self.lbl_meas.setText(f"Vpp: {vpp:.3f}V    Vavg: {vavg:.3f}V    Freq: "
                              + (f"{freq_est:.1f} Hz" if freq_est else "-"))

    @QtCore.pyqtSlot(str)
    def _on_text_gui(self, line: str):
        self._append_log(f"<< {line}")

    def _append_log(self, msg: str):
        ts = time.strftime("%H:%M:%S")
        self.txt_log.appendPlainText(f"[{ts}] {msg}")

    @staticmethod
    def _flags_text(flags: int) -> str:
        names = []
        for v, n in ((FLAG_RUNNING, "RUN"),
                     (FLAG_TRIGGERED, "TRIG"),
                     (FLAG_SINGLE_DONE, "SINGLE_DONE"),
                     (FLAG_ADC_OVERRUN, "OVR"),
                     (FLAG_UART_BUSY, "UART_BUSY")):
            if flags & v:
                names.append(n)
        return f"Flags: 0x{flags:04X}  [{','.join(names) or '-'}]"

    @staticmethod
    def _estimate_freq(y: np.ndarray, rate: int) -> Optional[float]:
        if len(y) < 16:
            return None
        # 用过零（相对均值）数法估算
        c = y - y.mean()
        zc = np.where(np.diff(np.sign(c)) != 0)[0]
        if len(zc) < 2:
            return None
        period = (zc[-1] - zc[0]) / max(1, (len(zc) - 1)) * 2 / rate
        if period <= 0:
            return None
        return 1.0 / period

    def _refresh_stats(self):
        if self._session:
            s = self._session.stats
            self.lbl_drop.setText(f"丢字节: {s['dropped']}    校验错: {s['checksum_errors']}")

    def closeEvent(self, ev):
        if self._session:
            self._session.close()
        super().closeEvent(ev)


def main():
    parser = argparse.ArgumentParser(description="STM32G474 Scope Host")
    parser.add_argument("--target", default="tcp://127.0.0.1:5555",
                        help="tcp://host:port 或 serial://COMx@baud")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(name)s %(levelname)s: %(message)s")

    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    win = MainWindow(default_target=args.target)
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
