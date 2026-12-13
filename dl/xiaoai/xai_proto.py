# -*- coding: utf-8 -*-
"""
xai_proto.py — 多亲 Qin 1s 小爱 App (com.duoqin.xiaoai) 的 31940 TCP 帧协议编解码模块

协议来源：dl/xiaoai/ 下的真实抓包（厂商服务端 <-> 小爱 App），并以 App 自身
odex 里的读帧代码交叉验证。详见 dl/xiaoai/_tmp/PROTO_SPEC.md。

======================================================================
一、下行帧（服务端 -> App）   已由抓包逐字节证实 + App 读帧代码证实
======================================================================
偏移  长度  含义
 0     4    魔数          FF FF FF FF
 4     1    常量          01   （实测全部 21 个下行帧恒为 01，含义推断：协议版本/消息类型位）
 5     1    sub           帧类型，见 SUB_* 表
 6     1    常量          01   （实测恒为 01，含义推断）
 7     4    长度域        大端无符号整数，值 = 载荷长度（只算载荷，不含头尾）
11     N    载荷
11+N   4    帧尾          F8 F8 F8 F8

帧总长 = 11 + N + 4 = 15 + N

长度域为什么是 4 字节（不是 2 / 3 字节）：
  * 抓包层面：全部下游帧的载荷都 < 65536，且偏移 7 的字节恒为 00，
    所以 "2B@9 / 3B@8 / 4B@7" 三种读法数值完全相同，纯靠抓包无法区分。
  * App 自身代码（XiaoAi.odex）给出了唯一答案：
      - 类 Lu; 的 <clinit> 给出常量
          Lu;.a = 5   -> 类型字节在帧内偏移 5
          Lu;.b = 7   -> 长度域起始偏移 7
          Lu;.c = 11  -> 载荷起点
          Lu;.d = 15  -> 帧总开销 = 载荷起点 11 + 帧尾 4
        并且 Lu;.e = {FF,FF,FF,FF}，Lu;.f = {F8,F8,F8,F8}。
      - 类 Lad; 是 App 的读帧器：
          <init>(I) 的入参在 XiaoaiRepository.<init> 里是 const/4 v3, #4
          -> 头缓冲数组长度 = 4
          a(InputStream)[B 逐字节读流，把流中偏移 i 的字节存进
              header[i - Lu;.b] = header[i - 7]
          也就是 header[0..3] 恰好是流偏移 7,8,9,10 这 4 个字节，
          读满后调用 a([B)I 把这 4 字节按 (r<<8)|byte 的大端方式解成整数，
          该整数就是载荷长度。
      - 同一读帧器用 Lu;.d(15) + 长度 决定一帧在哪里结束，
          即帧总长 = 15 + 载荷长度，与上表一致。
  * 结论：长度域 = 偏移 [7..10] 的 4 字节大端整数，值 = 载荷长度（不含头尾）。

======================================================================
二、上行帧（App -> 服务端）   已由抓包逐字节证实 + App 写帧代码证实
======================================================================
偏移  长度  含义
 0     4    魔数          FF FF FF FF
 4     1    cmd           01 = 登录/鉴权，02 = 音频流
 5     1    常量          01   （写帧代码里固定写 0x01）
 6     1    fmt           载荷格式，见 FMT_* 表
 7     1    常量          01   （写帧代码里固定写 0x01）
 8     N    载荷
 8+N   4    帧尾          F8 F8 F8 F8

帧总长 = 12 + N
上行【没有长度域】：载荷长度完全由帧尾 F8 F8 F8 F8 定界。

登录帧字节账目（实测 156 字节）：
    4 (魔数) + 4 (cmd/seq/fmt/flag = 01 01 00 01) + 144 (AES-128-CBC 密文) + 4 (帧尾) = 156
    144 = 9 * 16（AES 块）-> 明文 131 字节 + PKCS7 填充 13 字节(=144)

======================================================================
三、累积缓冲（重要）
======================================================================
上行 fmt=0x06 的载荷是【累积快照】，不是增量分片：
  brain/up_b7f81c26.bin  里第 2 帧(83200B) 的前 1280 字节与第 1 帧(1280B) 逐字节相同；
  sockcap/conn_001.bin    里第 2 帧(412160B) 的前 412160 字节与第 1 帧逐字节相同。
  => 服务端若要正确识别，必须把整段 PCM 重新累积后再比较，不能按增量拼接。

======================================================================
四、结束标记
======================================================================
上行：cmd=0x02, fmt=0x10(16), flag=0x01，载荷长度 = 1，载荷字节 = 0x20(ASCII 空格)。
     出现在 PCM 帧之后，用于结束/冲刷本轮录音。实测出现次数不固定
     （brain_tts2 出现 2 次，relay_full 出现 1 次），不能只靠"第 1 个 0x20 帧"判定结束，
     应以上行停止 / 下行 sub=7 (RESULT_TTS_END) 为准。
下行：sub=7 "RESULT_TTS_END" 表示 TTS 播放结束；sub=8 "TRANSACTION_END" 表示本轮问答结束。
"""

import os

__all__ = [
    "MAGIC", "TRAILER",
    "DOWN_LEN_OFF", "DOWN_LEN_SIZE", "DOWN_PAYLOAD_OFF", "DOWN_OVERHEAD",
    "UP_PAYLOAD_OFF", "UP_OVERHEAD",
    "encode_down", "encode_up", "split_down", "split_up",
    "parse_down", "parse_up", "decode_len_field",
    "SUB_NAMES", "FMT_NAMES", "selftest",
]

# ---------------------------------------------------------------- 常量
MAGIC = b"\xff\xff\xff\xff"
TRAILER = b"\xf8\xf8\xf8\xf8"

# 下行
DOWN_LEN_OFF = 7          # 长度域起始偏移
DOWN_LEN_SIZE = 4         # 长度域字节数（大端）
DOWN_TYPE_OFF = 5         # sub 字节偏移
DOWN_PAYLOAD_OFF = 11     # 载荷起点
DOWN_OVERHEAD = 15        # 帧总开销 = 11 前缀 + 4 帧尾
DOWN_CONST_4 = 0x01       # 偏移 4 的常量
DOWN_CONST_6 = 0x01       # 偏移 6 的常量

# 上行
UP_CMD_OFF = 4
UP_SEQ_OFF = 5
UP_FMT_OFF = 6
UP_FLAG_OFF = 7
UP_PAYLOAD_OFF = 8
UP_OVERHEAD = 12          # 8 前缀 + 4 帧尾
UP_CONST_5 = 0x01
UP_CONST_7 = 0x01

# 下行 sub 语义（实测）
SUB_NAMES = {
    0: "LOGIN_ACK           ({data:[],code:0,msg:connected})",
    1: "TRANSACTION_BEGIN   (JSON)",
    2: "QUERY_PARTIAL       (JSON 字符串，识别中的增量文本)",
    3: "QUERY_FINAL         (JSON 字符串，最终识别文本)",
    4: "NLP_ANSWER          (JSON，完整回答，厂商给的是 MP3 链接 + 结构化答案)",
    5: "RESULT_TTS_BEGIN",
    6: "TTS_AUDIO           (MP3 数据块)",
    7: "RESULT_TTS_END",
    8: "TRANSACTION_END     (JSON)",
    9: "PONG                (心跳应答)",
}

# 上行 fmt 语义（实测）
FMT_NAMES = {
    0x00: "AES_CBC",
    0x06: "PCM",
    0x10: "SPACE",
}

FMT_DESC = {
    0x00: "登录密文（AES-128-CBC/PKCS5，载荷必为 16 的倍数）",
    0x06: "录音 PCM，累积快照（不是增量分片）",
    0x10: "结束/冲刷标记，载荷固定 1 字节 0x20(ASCII 空格)",
}

_HERE = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------- 下行
def encode_down(sub, payload):
    """按已证实的下行帧格式编码一帧。

    帧 = FF FF FF FF | 01 | sub | 01 | len32_be | payload | F8 F8 F8 F8
    len32_be = len(payload)（只算载荷）
    """
    if not isinstance(sub, int) or not (0 <= sub <= 0xFF):
        raise ValueError("sub 必须是 0..255 的整数, got %r" % (sub,))
    payload = bytes(payload)
    if len(payload) > 0xFFFFFFFF:
        raise ValueError("载荷过大")
    head = (MAGIC
            + bytes([DOWN_CONST_4, sub & 0xFF, DOWN_CONST_6])
            + len(payload).to_bytes(DOWN_LEN_SIZE, "big"))
    return head + payload + TRAILER


def decode_len_field(frame):
    """从一帧下行帧里取出长度域（偏移 [7..10]，大端）= 载荷长度。"""
    if len(frame) < DOWN_PAYLOAD_OFF:
        raise ValueError("帧太短，无法读长度域: %d 字节" % len(frame))
    return int.from_bytes(frame[DOWN_LEN_OFF:DOWN_LEN_OFF + DOWN_LEN_SIZE], "big")


def parse_down(frame):
    """解析一帧下行帧 -> dict(sub=, length=, payload=)。"""
    if len(frame) < DOWN_PAYLOAD_OFF or not frame.startswith(MAGIC):
        raise ValueError("不是合法的下行帧")
    length = decode_len_field(frame)
    end = DOWN_PAYLOAD_OFF + length
    if len(frame) < end + len(TRAILER):
        raise ValueError("下行帧被截断")
    if frame[end:end + len(TRAILER)] != TRAILER:
        raise ValueError("帧尾不是 F8F8F8F8")
    return {
        "sub": frame[DOWN_TYPE_OFF],
        "length": length,
        "payload": frame[DOWN_PAYLOAD_OFF:end],
    }


def split_down(buf):
    """把下行字节流切成若干完整帧。

    返回 (frames, rest)：
      frames —— 完整帧的原始字节列表（每项含头、载荷、帧尾）
      rest   —— 不足以凑成整帧的尾部（下次收到数据后拼上再调）
    """
    frames = []
    off = 0
    tail = 0
    n = len(buf)
    while off < n:
        i = buf.find(MAGIC, off)
        if i < 0:
            break
        if n - i < DOWN_PAYLOAD_OFF:
            tail = i
            break
        length = int.from_bytes(
            buf[i + DOWN_LEN_OFF:i + DOWN_LEN_OFF + DOWN_LEN_SIZE], "big")
        total = DOWN_OVERHEAD + length
        if n - i < total:
            tail = i
            break
        frames.append(buf[i:i + total])
        off = tail = i + total
    return frames, buf[tail:]


# ---------------------------------------------------------------- 上行
def encode_up(cmd, seq, fmt, flag, payload):
    """按已证实的上行帧格式编码一帧（无长度域）。"""
    payload = bytes(payload)
    head = (MAGIC
            + bytes([cmd & 0xFF, seq & 0xFF, fmt & 0xFF, flag & 0xFF]))
    return head + payload + TRAILER


def parse_up(frame):
    """解析一帧上行帧 -> dict(cmd=, seq=, fmt=, flag=, payload=)。"""
    if len(frame) < UP_PAYLOAD_OFF + len(TRAILER) or not frame.startswith(MAGIC):
        raise ValueError("不是合法的上行帧")
    if frame[-len(TRAILER):] != TRAILER:
        raise ValueError("帧尾不是 F8F8F8F8")
    return {
        "cmd": frame[UP_CMD_OFF],
        "seq": frame[UP_SEQ_OFF],
        "fmt": frame[UP_FMT_OFF],
        "flag": frame[UP_FLAG_OFF],
        "payload": frame[UP_PAYLOAD_OFF:-len(TRAILER)],
    }


def split_up(buf):
    """把上行字节流切成若干完整帧。

    上行没有长度域，只能靠帧尾 F8F8F8F8 定界。
    注意：PCM 载荷理论上可能自身出现 F8F8F8F8 字节序列；
    实测 6 份上行抓包里都没有出现（帧尾出现次数 = 帧数），但这是运气，
    生产环境建议同时用 (cmd, fmt) 组合做合法性校验。
    返回 (frames, rest)。
    """
    frames = []
    off = 0
    tail = 0
    n = len(buf)
    while off < n:
        i = buf.find(MAGIC, off)
        if i < 0:
            break
        j = buf.find(TRAILER, i + len(MAGIC))
        if j < 0:
            tail = i
            break
        frames.append(buf[i:j + len(TRAILER)])
        off = tail = j + len(TRAILER)
    return frames, buf[tail:]


# ---------------------------------------------------------------- 自证
def _rel(*parts):
    return os.path.join(_HERE, *parts)


def _check_down_file(rel):
    path = _rel(*rel.split("/"))
    with open(path, "rb") as f:
        raw = f.read()
    frames, rest = split_down(raw)
    rebuilt = b"".join(frames)
    ok_file = rebuilt == raw and rest == b""
    print("=" * 78)
    print("下行 %s  (%d 字节)" % (rel, len(raw)))
    print("%-4s %-8s %-5s %-6s %-12s %-10s %-8s %s"
          % ("#", "offset", "sub", "b4", "len[7..10]", "BE长度", "载荷", "载荷语义"))
    bad = []
    for i, fr in enumerate(frames):
        p = parse_down(fr)
        enc = encode_down(p["sub"], p["payload"])
        same = enc == fr
        if not same:
            bad.append((i, fr.hex(), enc.hex()))
        head = p["payload"][:12]
        try:
            txt = head.decode("utf-8")
        except UnicodeDecodeError:
            txt = head.hex()
        print("%-4d %-8d %-5d 0x%02x   %-12s %-10d %-8d %s%s"
              % (i, sum(len(x) for x in frames[:i]), p["sub"], fr[4],
                 fr[DOWN_LEN_OFF:DOWN_LEN_OFF + DOWN_LEN_SIZE].hex(),
                 p["length"], len(p["payload"]), txt,
                 "" if same else "   <<< 重编码不一致"))
    print("  帧数 %d ；逐帧重编码一致 %d/%d ；整文件逐字节一致 %s"
          % (len(frames), len(frames) - len(bad), len(frames), ok_file))
    return len(frames), len(bad), ok_file


def _check_up_file(rel):
    path = _rel(*rel.split("/"))
    with open(path, "rb") as f:
        raw = f.read()
    frames, rest = split_up(raw)
    print("-" * 78)
    print("上行 %s  (%d 字节) -> %d 帧, 残留 %d 字节"
          % (rel, len(raw), len(frames), len(rest)))
    bad = []
    for i, fr in enumerate(frames):
        p = parse_up(fr)
        enc = encode_up(p["cmd"], p["seq"], p["fmt"], p["flag"], p["payload"])
        if enc != fr:
            bad.append(i)
        name = FMT_NAMES.get(p["fmt"], "?")
        print("   #%-2d cmd=0x%02x seq=0x%02x fmt=0x%02x(%-12s) flag=0x%02x 载荷=%-7d 头=%s%s"
              % (i, p["cmd"], p["seq"], p["fmt"], name, p["flag"], len(p["payload"]),
                 p["payload"][:6].hex(), "" if enc == fr else "  <<< 不一致"))
    return len(frames), len(bad)


def selftest():
    """自证：用本模块的编码器把抓包里的每一帧重新编码，断言与原文件逐字节一致。"""
    print("=" * 78)
    print("小爱 31940 帧协议 自证 (xai_proto.selftest)")
    print("=" * 78)

    total_frames = 0
    total_bad = 0
    all_ok = True

    n, bad, ok = _check_down_file("brain_tts2/down_1.bin")
    total_frames += n
    total_bad += bad
    all_ok = all_ok and ok and bad == 0

    for rel in ("relay_full/down_1.bin", "relay/down_1.bin",
                "relay/down_2.bin", "brain_tts/down_1.bin", "brain_tts/down_2.bin"):
        n, bad, ok = _check_down_file(rel)
        total_frames += n
        total_bad += bad
        all_ok = all_ok and ok and bad == 0

    print("-" * 78)
    print("上行抓包校验")
    up_bad = 0
    for rel in ("brain_tts2/up_1.bin", "relay_full/up_1.bin", "brain_tts/up_1.bin",
                "brain/up_b7f81c26.bin", "brain/up_c2d0e602.bin",
                "brain_tts/up_2.bin", "relay/up_2.bin"):
        n, bad = _check_up_file(rel)
        up_bad += bad
    all_ok = all_ok and up_bad == 0

    print()
    print("=" * 78)
    if total_bad == 0 and up_bad == 0 and all_ok:
        print("结果: 下行 %d/%d 帧逐字节重编码一致；上行全部帧重编码一致；"
              "抓包文件整字节还原一致。" % (total_frames, total_frames))
        print("=> 规格成立：下行长度域 = 偏移 [7..10] 的 4 字节大端整数（值=载荷长度）。")
        return True
    print("结果: 失败 —— 下行 %d 帧中有 %d 帧重编码不一致，上行 %d 帧不一致。"
          % (total_frames, total_bad, up_bad))
    return False


if __name__ == "__main__":
    ok = selftest()
    raise SystemExit(0 if ok else 1)
