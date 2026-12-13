import socket, threading, sys, os, time, json

LISTEN_PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 31940
UP_HOST = sys.argv[2] if len(sys.argv) > 2 else 'ai.duoqin.com'
UP_PORT = int(sys.argv[3]) if len(sys.argv) > 3 else 31940
OUT = sys.argv[4] if len(sys.argv) > 4 else 'relay'
MODE = sys.argv[5] if len(sys.argv) > 5 else 'login-only'
os.makedirs(OUT, exist_ok=True)

try:
    up_ip = socket.gethostbyname(UP_HOST)
except Exception:
    up_ip = UP_HOST
print('upstream %s -> %s:%d' % (UP_HOST, up_ip, UP_PORT), flush=True)
print('mode=%s out=%s' % (MODE, OUT), flush=True)

MAGIC = b'\xff\xff\xff\xff'
END   = b'\xf8\xf8\xf8\xf8'
lock = threading.Lock()
ctr = [0]

def hx(b, n=96):
    return b[:n].hex()

def read_frame(sock, buf):
    # returns (frame_bytes, leftover) ; frame = magic..END inclusive
    if len(buf) < 4:
        return None, buf
    i = buf.find(MAGIC)
    if i < 0:
        return None, b''
    buf = buf[i:]
    j = buf.find(END, 4)
    if j < 0:
        return None, buf
    frame = buf[:j+4]
    return frame, buf[j+4:]

def handle(conn, addr):
    with lock:
        ctr[0] += 1
        n = ctr[0]
    print('=== conn %d from %s:%d ===' % (n, addr[0], addr[1]), flush=True)
    up = None
    try:
        up = socket.create_connection((up_ip, UP_PORT), timeout=25)
        print('  upstream connected', flush=True)
    except Exception as e:
        print('  upstream connect failed: %s' % e, flush=True)

    ubuf = b''
    def uplink():
        nonlocal ubuf
        try:
            while True:
                d = conn.recv(65536)
                if not d:
                    break
                with open(os.path.join(OUT, 'up_%d.bin' % n), 'ab') as f:
                    f.write(d)
                if up is None:
                    continue
                if MODE == 'login-only':
                    ubuf += d
                    while True:
                        fr, ubuf = read_frame(up, ubuf)
                        if fr is None:
                            break
                        hdr = fr[4:8]
                        cmd = hdr[0] if len(hdr) > 0 else -1
                        print('  UP frame cmd=%s len=%d hdr=%s' % (cmd, len(fr), hx(hdr)), flush=True)
                        if cmd == 1:
                            up.sendall(fr)
                            print('    forwarded login frame upstream', flush=True)
                        else:
                            print('    DROPPED (mode=login-only)', flush=True)
                else:
                    up.sendall(d)
                    print('  UP +%d bytes' % len(d), flush=True)
        except Exception as e:
            print('  uplink stop: %s' % e, flush=True)

    def downlink():
        try:
            while True:
                d = up.recv(65536)
                if not d:
                    break
                with open(os.path.join(OUT, 'down_%d.bin' % n), 'ab') as f:
                    f.write(d)
                conn.sendall(d)
                print('  DOWN +%d bytes hex=%s' % (len(d), hx(d)), flush=True)
        except Exception as e:
            print('  downlink stop: %s' % e, flush=True)

    t1 = threading.Thread(target=uplink, daemon=True)
    t2 = threading.Thread(target=downlink, daemon=True)
    t1.start(); t2.start()
    t1.join(); t2.join()
    print('=== conn %d closed ===' % n, flush=True)
    for s in (conn, up):
        try:
            if s: s.close()
        except Exception:
            pass

s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(('0.0.0.0', LISTEN_PORT))
s.listen(16)
print('listening on 0.0.0.0:%d' % LISTEN_PORT, flush=True)
while True:
    c, a = s.accept()
    threading.Thread(target=handle, args=(c, a), daemon=True).start()
