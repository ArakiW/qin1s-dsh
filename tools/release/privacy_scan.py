#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发布前隐私自检。

用法（在仓库根目录）:
    python tools/release/privacy_scan.py [目录]

它只做「读」的事：不改任何文件，只把可能带隐私的写法列出来。
刻意不内置任何真实序列号 / IP / 路径字面量，所以这个脚本本身可以公开。
命中已知无害的写法会跳过（见 SAFE 列表），全部干净时退出码为 0。
"""
import os
import re
import sys

RULES = [
    ('windows user path', r'C:\\Users\\[^\\\s"\']+\\'),
    ('private ipv4',      r'\b(?:10\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.)\d{1,3}\.\d{1,3}\b'),
    ('public ipv4',       r'\b(?:\d{1,3}\.){3}\d{1,3}\b'),
    ('api key',           r'\bsk-[A-Za-z0-9_\-]{10,}\b'),
    ('mac address',       r'(?<![0-9a-fA-F])[0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5}(?![0-9a-fA-F])'),
    ('imei like',         r'(?<![0-9.\w])[0-9]{15,16}(?![0-9.\w])'),
    ('device serial',     r'\bQ1S3[0-9A-Z]{6,}\b'),
    ('private key block', r'BEGIN (?:RSA |EC |)PRIVATE KEY'),
    ('email',             r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'),
]

SAFE = [
    (re.compile(r'^192\.168\.0\.(?:xxx|yyy|zzz)$'), 'scrub placeholder'),
    (re.compile(r'^192\.168\.42\.\d+$'), 'Android RNDIS standard address'),
    (re.compile(r'^127\.0\.0\.1$'), 'loopback'),
    (re.compile(r'^0\.0\.0\.0$'), 'any address'),
    (re.compile(r'^0{16}$'), 'protocol IV constant'),
    (re.compile(r'^1\.2\.3\.4$'), 'documentation example'),
    (re.compile(r'^xx(?::xx){5}$'), 'scrub placeholder'),
    (re.compile(r'^test@gmail\.com$'), 'vendor app test account'),
    (re.compile(r'^(?:223\.5\.5\.5|119\.29\.29\.29|114\.114\.114\.114'
                      r'|8\.8\.8\.8|1\.1\.1\.1|9\.9\.9\.9)$'), 'public DNS'),
]

SKIP_NAMES = ('cacert.pem',)
SKIP_DIRS = ('.git', '__pycache__')
IPV4_RULES = ('private ipv4', 'public ipv4')


def is_safe(value):
    for rx, _ in SAFE:
        if rx.match(value):
            return True
    return False


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else '.'
    hits = {}
    scanned = 0
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in SKIP_DIRS]
        for fn in fns:
            if fn in SKIP_NAMES:
                continue
            fp = os.path.join(dp, fn)
            try:
                raw = open(fp, 'rb').read()
            except Exception:
                continue
            if b'\x00' in raw[:8192]:
                continue
            try:
                t = raw.decode('utf-8')
            except Exception:
                t = raw.decode('utf-8', 'ignore')
            scanned += 1
            for name, pat in RULES:
                if name in IPV4_RULES and fn.lower().endswith('.svg'):
                    continue
                for m in re.finditer(pat, t):
                    val = m.group(0)[:80]
                    if is_safe(val):
                        continue
                    hits.setdefault(name, []).append(
                        (os.path.relpath(fp, root), val))
    print('scanned %d text files under %s' % (scanned, root))
    if not hits:
        print('OK: no privacy pattern matched.')
        return 0
    for name, _ in RULES:
        lst = hits.get(name)
        if not lst:
            continue
        print('\n== %s : %d hits' % (name, len(lst)))
        seen = set()
        for rel, val in lst:
            key = (rel, val)
            if key in seen:
                continue
            seen.add(key)
            print('   %-62s %s' % (rel, val))
    return 1


if __name__ == '__main__':
    sys.exit(main())