"""与运行中的仿真器（默认 5556 端口）做一次完整握手验证。"""
import socket
import struct
import time
import sys

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 5555

s = socket.create_connection(("127.0.0.1", PORT), timeout=3)
s.settimeout(2)
s.sendall(b"PING\n")
time.sleep(0.3)
data = s.recv(4096)
assert b"OK" in data, f"PING failed: {data!r}"
print("PING -> OK ({} bytes)".format(len(data)))

s.sendall(b"GEN SINE 1000 2.0\n")
s.sendall(b"SCOPE RATE 10000\n")
s.sendall(b"SCOPE TRIG AUTO 1.65\n")
s.sendall(b"SCOPE START\n")
time.sleep(2.0)

s.settimeout(0.4)
buf = b""
while True:
    try:
        d = s.recv(16384)
    except socket.timeout:
        break
    if not d:
        break
    buf += d

print("total recv: {} bytes".format(len(buf)))
count = 0
pos = 0
while True:
    p = buf.find(b"\xA5\x5A", pos)
    if p < 0:
        break
    count += 1
    pos = p + 2
print("magic occurrences:", count)
assert count >= 5, "expected at least 5 frame magics"

# 解析头部
idx = buf.find(b"\xA5\x5A")
hdr = buf[idx:idx+18]
(magic, ver, ftype, seq, flags, rate, points, trig, plen) = struct.unpack("<2sBBHHIHHH", hdr)
print(f"first frame: ver={ver}, type=0x{ftype:02X}, seq={seq}, flags=0x{flags:04X}, "
      f"rate={rate}, points={points}, trig=0x{trig:04X}, payload_len={plen}")
assert ver == 0x01 and ftype == 0x01 and points == 512 and rate == 10000

# 校验头校验和
total_len = 18 + plen + 2
body = buf[idx:idx+18+plen]
cs_recv, = struct.unpack_from("<H", buf, idx + 18 + plen)
cs_calc = sum(body) & 0xFFFF
print(f"checksum: recv=0x{cs_recv:04X}, calc=0x{cs_calc:04X}, match={cs_recv == cs_calc}")
assert cs_recv == cs_calc, "checksum mismatch"

s.sendall(b"SCOPE STOP\n")
time.sleep(0.2)
s.sendall(b"BAD CMD\n")
time.sleep(0.3)
try:
    rest = s.recv(8192)
    print("after BAD CMD:", rest[-32:])
except socket.timeout:
    pass

s.close()
print("=== exe simulator verification PASS ===")
