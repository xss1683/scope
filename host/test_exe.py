"""验证 dist/ 下两个 exe 是否能正常联调通信。
用法:  python test_exe.py
"""
import os, subprocess, socket, struct, time, sys, signal

HOST_DIR = os.path.dirname(os.path.abspath(__file__))
SIM_EXE = os.path.join(HOST_DIR, "dist", "McuSimulator.exe")
PORT = 5557

def main():
    if not os.path.isfile(SIM_EXE):
        print(f"ERROR: {SIM_EXE} not found")
        sys.exit(1)

    # 1) start simulator
    print("[1/4] Starting McuSimulator.exe ...")
    sim = subprocess.Popen(
        [SIM_EXE, "--tcp", f"127.0.0.1:{PORT}"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    time.sleep(2.0)

    # 2) TCP connect
    print("[2/4] Connecting TCP ...")
    try:
        s = socket.create_connection(("127.0.0.1", PORT), timeout=5)
    except Exception as e:
        print(f"FAIL: cannot connect to simulator: {e}")
        _kill(sim)
        sys.exit(1)
    s.settimeout(2)

    # 3) PING
    print("[3/4] PING ...")
    s.sendall(b"PING\n")
    time.sleep(0.3)
    try:
        data = s.recv(4096)
    except socket.timeout:
        data = b""
    assert b"OK" in data, f"PING failed, got: {data!r}"
    print("       PING -> OK")

    # 4) GEN + SCOPE
    print("[4/4] GEN SINE + SCOPE START ...")
    s.sendall(b"GEN SINE 1000 2.0\n")
    s.sendall(b"SCOPE RATE 10000\n")
    s.sendall(b"SCOPE TRIG AUTO 1.65\n")
    s.sendall(b"SCOPE START\n")
    time.sleep(2.0)

    s.settimeout(0.5)
    buf = b""
    while True:
        try:
            d = s.recv(16384)
        except socket.timeout:
            break
        if not d:
            break
        buf += d

    # count frames
    count = 0
    pos = 0
    while True:
        p = buf.find(b"\xA5\x5A", pos)
        if p < 0:
            break
        count += 1
        pos = p + 2

    print(f"       Received {len(buf)} bytes, {count} frame magics")

    if count >= 3:
        # parse first frame header
        idx = buf.find(b"\xA5\x5A")
        hdr = buf[idx:idx+18]
        (magic, ver, ftype, seq, flags, rate, points, trig, plen) = struct.unpack(
            "<2sBBHHIHHH", hdr)
        print(f"       Frame0: ver={ver} type=0x{ftype:02X} seq={seq} "
              f"flags=0x{flags:04X} rate={rate} points={points}")
        # checksum
        total_len = 18 + plen + 2
        if idx + total_len <= len(buf):
            body = buf[idx:idx+18+plen]
            cs_recv, = struct.unpack_from("<H", buf, idx + 18 + plen)
            cs_calc = sum(body) & 0xFFFF
            print(f"       Checksum: recv=0x{cs_recv:04X} calc=0x{cs_calc:04X} "
                  f"{'PASS' if cs_recv == cs_calc else 'FAIL'}")

    s.sendall(b"SCOPE STOP\n")
    time.sleep(0.2)
    s.close()
    _kill(sim)

    if count >= 3:
        print("\n=== EXE VERIFICATION PASS ===")
        sys.exit(0)
    else:
        print(f"\n=== EXE VERIFICATION FAIL (only {count} frames) ===")
        sys.exit(1)


def _kill(proc):
    try:
        proc.terminate()
        proc.wait(timeout=3)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


if __name__ == "__main__":
    main()
