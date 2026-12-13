import socket, threading, sys, os, time, struct

OUT = sys.argv[1] if len(sys.argv) > 1 else 'capture'
MODE = sys.argv[2] if len(sys.argv) > 2 else 'capture'
REAL_HOST = 'ai.duoqin.com'
FAKE_IP = '192.168.0.xxx'
os.makedirs(OUT, exist_ok=True)

real_ip = socket.gethostbyname(REAL_HOST)
print('real ip for %s = %s' % (REAL_HOST, real_ip), flush=True)

lock = threading.Lock()
counter = [0]

def nextid():
    with lock:
        counter[0] += 1
        return counter[0]

def preview(body):
    if not body:
        return ''
    try:
        t = body.decode('utf-8')
        return t[:4000]
    except Exception:
        return '<binary %d bytes>' % len(body)

def handle_http(conn, addr):
    n = nextid()
    try:
        conn.settimeout(25)
        data = b''
        while b'\r\n\r\n' not in data:
            c = conn.recv(4096)
            if not c:
                break
            data += c
        head, _, rest = data.partition(b'\r\n\r\n')
        cl = 0
        chunked = False
        for line in head.split(b'\r\n'):
            low = line.lower()
            if low.startswith(b'content-length:'):
                cl = int(line.split(b':')[1].strip())
            if low.startswith(b'transfer-encoding:') and b'chunked' in low:
                chunked = True
        body = rest
        while len(body) < cl:
            c = conn.recv(4096)
            if not c:
                break
            body += c
        with open(os.path.join(OUT, 'req_%03d.bin' % n), 'wb') as f:
            f.write(head + b'\r\n\r\n' + body)
        with open(os.path.join(OUT, 'req_%03d.body' % n), 'wb') as f:
            f.write(body)
        print('=== REQ %d from %s (chunked=%s) ===' % (n, addr[0], chunked), flush=True)
        print(head.decode('utf-8', 'replace'), flush=True)
        print('[body %d bytes]' % len(body), flush=True)
        print(preview(body), flush=True)
        print('=== END REQ %d ===' % n, flush=True)

        if MODE == 'proxy':
            up = socket.create_connection((real_ip, 80), timeout=20)
            up.settimeout(20)
            up.sendall(head + b'\r\n\r\n' + body)
            resp = b''
            try:
                while True:
                    c = up.recv(8192)
                    if not c:
                        break
                    resp += c
                    conn.sendall(c)
            except Exception as e:
                print('proxy recv stop: %s' % e, flush=True)
            up.close()
            with open(os.path.join(OUT, 'resp_%03d.bin' % n), 'wb') as f:
                f.write(resp)
            print('--- RESP %d (%d bytes) forwarded ---' % (n, len(resp)), flush=True)
        else:
            conn.sendall(b'HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')
            print('--- capture mode: replied 502, not forwarded ---', flush=True)
    except Exception as e:
        print('handler %d error: %s' % (n, e), flush=True)
    finally:
        try:
            conn.close()
        except Exception:
            pass

def http_server():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(('0.0.0.0', 80))
    s.listen(32)
    print('http proxy listening on 0.0.0.0:80 mode=%s' % MODE, flush=True)
    while True:
        conn, addr = s.accept()
        threading.Thread(target=handle_http, args=(conn, addr), daemon=True).start()

def dns_response(q):
    tid = q[0:2]
    flags = struct.pack('>H', 0x8180)
    qd = struct.unpack('>H', q[4:6])[0]
    an = struct.unpack('>H', q[6:8])[0]
    ns = struct.unpack('>H', q[8:10])[0]
    ar = struct.unpack('>H', q[10:12])[0]
    i = 12
    for _ in range(qd):
        while q[i] != 0:
            if q[i] & 0xC0 == 0xC0:
                i += 2
                break
            i += 1 + q[i]
        else:
            i += 1
            break
        i += 4
    question = q[12:i]
    if qd == 0:
        return tid + flags + struct.pack('>HHHH', 0, 0, 0, 0)
    rdata = socket.inet_aton(FAKE_IP)
    answer = b'\xc0\x0c' + struct.pack('>HHIH', 1, 1, 60, 4) + rdata
    hdr = tid + flags + struct.pack('>HHHH', qd, an + 1, ns, ar)
    return hdr + question + answer

def dns_server():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(('0.0.0.0', 53))
    print('dns server listening on 0.0.0.0:53 -> %s' % FAKE_IP, flush=True)
    while True:
        try:
            data, addr = s.recvfrom(4096)
            s.sendto(dns_response(data), addr)
        except Exception as e:
            print('dns error: %s' % e, flush=True)

threading.Thread(target=dns_server, daemon=True).start()
http_server()
