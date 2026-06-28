"""自检：协议编解码 + 端到端环回测试

运行：
    python -m scope_host.selftest
"""

import logging
import socket
import struct
import sys
import threading
import time

from .protocol import (
    FLAG_RUNNING, FRAME_MAGIC, FRAME_TYPE_SCOPE, FRAME_VERSION,
    FrameParser, build_scope_frame, cmd_gen, cmd_ping, cmd_scope_rate,
    cmd_scope_start, cmd_scope_stop, cmd_scope_trig, parse_command_line,
    sum16,
)
from .session import DeviceSession
from .transport import TcpTransport, TcpServer


def case(label):
    def deco(fn):
        def wrap():
            print(f"  [{label}] ...", end=" ", flush=True)
            try:
                fn()
            except AssertionError as e:
                print(f"FAIL: {e}")
                raise
            except Exception as e:
                print(f"ERROR: {e!r}")
                raise
            print("OK")
        return wrap
    return deco


@case("frame roundtrip")
def t_frame_roundtrip():
    samples = [i & 0xFFF for i in range(512)]
    pkt = build_scope_frame(seq=42, flags=FLAG_RUNNING,
                            sample_rate=10000, samples=samples,
                            trigger_index=128)
    p = FrameParser()
    frames = p.feed(pkt)
    assert len(frames) == 1
    f = frames[0]
    assert f.seq == 42
    assert f.flags == FLAG_RUNNING
    assert f.sample_rate == 10000
    assert f.points == 512
    assert f.trigger_index == 128
    assert f.samples == samples
    assert f.triggered


@case("frame: corrupted checksum is dropped")
def t_frame_corrupt():
    samples = [100] * 64
    pkt = bytearray(build_scope_frame(1, 0, 1000, samples))
    pkt[-1] ^= 0xFF
    p = FrameParser()
    out = p.feed(bytes(pkt))
    assert out == []
    assert p.checksum_errors == 1


@case("frame: leading garbage is skipped")
def t_frame_garbage():
    samples = [200] * 32
    pkt = build_scope_frame(2, 0, 1000, samples)
    junk = b"hello world\xab\xcd"
    p = FrameParser()
    out = p.feed(junk + pkt)
    assert len(out) == 1
    assert out[0].seq == 2
    assert p.dropped >= len(junk)


@case("frame: split arrival across feeds")
def t_frame_split():
    samples = [i % 4096 for i in range(128)]
    pkt = build_scope_frame(3, 0, 50000, samples)
    p = FrameParser()
    # 一字节一字节喂
    found = []
    for b in pkt:
        found += p.feed(bytes([b]))
    assert len(found) == 1
    assert found[0].sample_rate == 50000
    assert found[0].samples == samples


@case("commands: encoding")
def t_cmd_encoding():
    assert cmd_ping() == "PING\n"
    assert cmd_scope_start() == "SCOPE START\n"
    assert cmd_scope_stop() == "SCOPE STOP\n"
    assert cmd_scope_rate(10000) == "SCOPE RATE 10000\n"
    assert cmd_scope_trig("AUTO", 1.65).startswith("SCOPE TRIG AUTO")
    assert cmd_gen("SINE", 1000, 2.0).startswith("GEN SINE 1000 2.0")


@case("command parser")
def t_cmd_parse():
    p = parse_command_line("  scope rate 10000  \r\n")
    assert p is not None and p.name == "SCOPE" and p.args == ("rate", "10000")
    assert parse_command_line("  ") is None


@case("end-to-end with simulator (TCP)")
def t_e2e():
    # 启动仿真器线程
    from mcu_sim.simulator import FakeMcu
    srv = TcpServer("127.0.0.1", 0)
    port = srv.port
    received_frames = []
    received_text = []

    def srv_loop():
        conn = srv.accept(timeout=5.0)
        if conn is None:
            return
        FakeMcu(conn).run()

    th = threading.Thread(target=srv_loop, daemon=True)
    th.start()

    time.sleep(0.1)
    cli = TcpTransport("127.0.0.1", port, timeout=2.0)
    sess = DeviceSession(cli,
                         on_frame=lambda f: received_frames.append(f),
                         on_text=lambda l: received_text.append(l))

    try:
        # PING -> OK
        r = sess.send_command(cmd_ping(), timeout=2.0)
        assert r and r.is_ok, f"ping resp={r}"

        # 配置示波器
        r = sess.send_command(cmd_scope_rate(10000), timeout=2.0)
        assert r and r.is_ok
        r = sess.send_command(cmd_scope_trig("AUTO", 1.65), timeout=2.0)
        assert r and r.is_ok
        # 配置信号发生器
        r = sess.send_command(cmd_gen("SINE", 1000, 2.0), timeout=2.0)
        assert r and r.is_ok
        # 启动采集
        r = sess.send_command(cmd_scope_start(), timeout=2.0)
        assert r and r.is_ok

        # 等几帧
        deadline = time.time() + 4.0
        while time.time() < deadline and len(received_frames) < 3:
            time.sleep(0.05)
        assert len(received_frames) >= 3, f"expected ≥3 frames, got {len(received_frames)}"

        f = received_frames[-1]
        assert f.points == 512
        assert f.sample_rate == 10000
        # 至少应在 2 帧中找到一次触发
        triggered_count = sum(1 for fr in received_frames if fr.triggered)
        assert triggered_count >= 1

        # 错误命令
        r = sess.send_command("FOO BAR\n", timeout=2.0)
        assert r and r.err_code == "UNSUPPORTED"

        # 范围越界
        r = sess.send_command("GEN SINE 1000 4.0\n", timeout=2.0)
        assert r and r.err_code == "BAD_PARAM"

        # 停止
        r = sess.send_command(cmd_scope_stop(), timeout=2.0)
        assert r and r.is_ok
    finally:
        sess.close()
        srv.close()
        th.join(timeout=2.0)


def main():
    logging.basicConfig(level=logging.WARNING)
    print("=== Scope Host self-test ===")
    tests = [
        t_frame_roundtrip, t_frame_corrupt, t_frame_garbage, t_frame_split,
        t_cmd_encoding, t_cmd_parse,
        t_e2e,
    ]
    failed = 0
    for t in tests:
        try:
            t()
        except Exception:
            failed += 1
    if failed:
        print(f"FAILED: {failed}/{len(tests)}")
        sys.exit(1)
    print(f"PASS  : {len(tests)}/{len(tests)}")


if __name__ == "__main__":
    main()
