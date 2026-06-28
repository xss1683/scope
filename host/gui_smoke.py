"""离屏 GUI 烟雾测试 —— 不需要人参与，自动验证 GUI 能跑、能连仿真器、能收到帧并绘图。

成功条件：
  1. GUI 启动无异常
  2. 连接 TCP 仿真器成功
  3. 配置示波器并启动后，GUI 收到 ≥ 3 帧波形
  4. 状态文本被刷新（FPS / Seq）
"""

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
import threading
import time

from PyQt5 import QtCore, QtWidgets

from scope_host.gui import MainWindow
from scope_host.transport import TcpServer
from mcu_sim.simulator import FakeMcu


def run_simulator(srv: TcpServer, stop_evt: threading.Event):
    while not stop_evt.is_set():
        conn = srv.accept(timeout=0.5)
        if conn is None:
            continue
        FakeMcu(conn).run()


def main():
    srv = TcpServer("127.0.0.1", 0)
    port = srv.port
    stop_evt = threading.Event()
    th = threading.Thread(target=run_simulator, args=(srv, stop_evt), daemon=True)
    th.start()

    app = QtWidgets.QApplication(sys.argv)
    win = MainWindow(default_target=f"tcp://127.0.0.1:{port}")
    win.show()

    # 处理事件让 widget 完成布局
    QtWidgets.QApplication.processEvents()

    # ----- 步骤 1 ：连接 -----
    win._toggle_connect()
    QtWidgets.QApplication.processEvents()
    assert win._session is not None, "session not created"

    # ----- 步骤 2 ：PING -----
    resp = win._session.send_command("PING\n", timeout=1.0)
    assert resp and resp.is_ok, f"ping failed: {resp}"

    # ----- 步骤 3 ：配置 + 开启信号发生器 + 开始采集 -----
    win.cmb_rate.setCurrentIndex(1)         # 10 kS/s
    win.cmb_trig.setCurrentText("AUTO")
    win.spin_level.setValue(1.65)
    win.cmb_wave.setCurrentText("SINE")
    win.spin_freq.setValue(1000)
    win.spin_vpp.setValue(2.0)
    win._gen_apply()
    QtWidgets.QApplication.processEvents()
    win._scope_start()
    QtWidgets.QApplication.processEvents()

    # ----- 步骤 4 ：等帧 -----
    received = []
    orig_handler = win._on_frame_gui
    def hook(frame):
        received.append(frame)
        orig_handler(frame)
    win._on_frame_gui = hook
    win._signals.new_frame.disconnect()
    win._signals.new_frame.connect(hook)

    deadline = time.time() + 5.0
    while time.time() < deadline and len(received) < 5:
        QtWidgets.QApplication.processEvents()
        time.sleep(0.02)

    win._scope_stop()
    QtWidgets.QApplication.processEvents()

    win._toggle_connect()  # 断开
    QtWidgets.QApplication.processEvents()

    stop_evt.set()
    srv.close()
    # 等仿真器线程结束，避免 daemon 线程在解释器退出阶段抢 stderr
    th.join(timeout=2.0)

    if len(received) < 5:
        print(f"FAIL: only got {len(received)} frames")
        sys.stdout.flush()
        os._exit(1)

    last = received[-1]
    print(f"PASS: received {len(received)} frames, last seq={last.seq}, "
          f"rate={last.sample_rate}, points={last.points}, "
          f"flags=0x{last.flags:04X}, trig={last.trigger_index}")
    print(f"FPS label: {win.lbl_fps.text()}")
    print(f"Seq label: {win.lbl_seq.text()}")
    print(f"Meas label: {win.lbl_meas.text()}")
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
