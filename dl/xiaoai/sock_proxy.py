import socket, threading, sys, os, time

LISTEN_PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 31940
UP_HOST = sys.argv[2] if len(sys.argv) > 2 else 'ai.duoqin.com'
UP_PORT = int(sys.argv[3]) if len(sys.argv) > 3 else 31940
OUT = sys.argv[4] if len(sys.argv) > 4 else 'sockcap'
MODE = sys.argv[5] if len(sys.argv) > 5 else 'capture'
os.makedirs(OUT, exist_ok=True)

try:
    up_ip = socket.gethostbyname(UP_HOST)
except Exception as e:
    up_ip = UP_HOST
print('upstream %s -> %s:%d' % (UP_HOST, up_ip, UP_PORT), flush=True)

lock = threading.Lock()
counter = [0]

def nextid():
    with lock:
        counter[0] += 1
        return counter[0]

def handle(conn, addr):
    n = nextid()
    path = os.path.join(OUT, 'conn_%03d.bin' % n)
    print('=== conn %d from %s:%d ===' % (n, addr[0], addr[1]), flush=True)
    up = None
    if MODE == 'proxy':
        try:
            up = socket.create_connection((up_ip, UP_PORT), timeout=20)
            print('  upstream connected', flush=True)
        except Exception as e:
            print('  upstream connect failed: %s' % e, flush=True)
    total = 0
    try:
        conn.settimeout(30)
        while True:
            b = conn.recv(65536)
            if not b:
                break
            total += len(b)
            with open(path, 'ab') as f:
                f.write(b)
            print('  +%d bytes (total %d)' % (len(b), total), flush=True)
            print('    hex: %s' % b[:64].hex(), flush=True)
            if up is not None:
                try:
                    up.sendall(b)
                except Exception as e:
                    print('  upstream send fail: %s' % e, flush=True)
                    break
    except Exception as e:
        print('  recv stop: %s' % e, flush=True)
    finally:
        print('=== conn %d closed, total %d bytes -> %s ===' % (n, total, path), flush=True)
        try:
            conn.close()
        except Exception:
            pass
        if up is not None:
            try:
                up.close()
            except Exception:
                pass

s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(('0.0.0.0', LISTEN_PORT))
s.listen(16)
print('listening on 0.0.0.0:%d mode=%s out=%s' % (LISTEN_PORT, MODE, OUT), flush=True)
while True:
    c, a = s.accept()
    threading.Thread(target=handle, args=(c, a), daemon=True).start()
