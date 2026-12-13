import socket
s = socket.create_connection(("127.0.0.1", 31940), timeout=10)
s.settimeout(10)
try:
    s.sendall(b"\x00\x00\x00\x00")
    d = s.recv(256)
    print("recv %d bytes: %s" % (len(d), d[:64].hex()))
except Exception as e:
    print("probe error: %s" % e)
s.close()
