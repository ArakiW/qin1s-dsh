
---

## 11. 活体抓包定案 + 「小爱换脑」落地（2026-11-23 追加）

本章是在第 1~10 章静态分析的基础上，通过**真机活体抓包**把协议钉死，并落地了「小爱换脑」的完整闭环。第 9 章列的多数未解项在本章都有答案。

### 11.1 抓包方法与样本

做法：PC 上监听 `0.0.0.0:31940` 扮演小爱协议服务端。设备侧 odex 已把 `ai.duoqin.com` 等长替换成 `192.168.0.xxx`（第 1、6 章），所以小爱 App 的每一次连接都打到 PC，可以完整看到双向字节流。

| 样本 | 路径 | 内容 |
|---|---|---|
| 厂商完整应答 | `brain_tts2/down_1.bin` | 53291 B / 17 帧，对「今天天气怎么样」的真实回答（天气卡片 + 厂商 TTS 音频） |
| 厂商短应答 | `relay_full/down_1.bin` | 311 B / 5 帧 |
| 上行样本 | `brain/up_*.bin`、`brain_tts2/up_1.bin` | 登录帧 + PCM 分片 + 结束/PING 帧 |
| 逐帧原始载荷 | `_tmp/down_frames/f00..f14_*.bin` | 厂商每帧剥掉帧头帧尾后的纯载荷 |
| 换脑会话 | `brain2/`、`brain3/`、`brain4/`、`brain5/` | 本代理的完整会话，含 App 侧对账日志 |

### 11.2 上行帧格式（定案）

```
FFFFFFFF | cmd(1) seq(1) fmt(1) flag(1) | payload | F8F8F8F8
```

**上行没有长度域**，载荷直接到帧尾定界，整帧 = 12 + len。

- `cmd=1` 登录：载荷 = AES-128-CBC 密文。key = `duoqin1221keapaw`，IV = ASCII `"0000000000000000"`（16 个字符 '0'，不是 16 个零字节），PKCS7 填充。明文 131 B → 密文 144 B（pad 13），整帧 156 B。
- `cmd=2` 且 `fmt=6`：PCM 分片（16 kHz / mono / 16-bit）。
- `cmd=2` 且 `fmt=16`（0x10）：结束标记 / PING，载荷 1 字节 `0x20`。
- `cmd=2` 且 `fmt=8`（0x08）：另一种 PING 形态（12 B 空载荷帧）。

**累积缓冲（最容易踩的坑）**：App 发的是**累计快照**不是分片。`brain/up_b7f81c26.bin` 里第 2 帧（83200 B）的前 1280 B 与第 1 帧（1280 B）**逐字节相同**；`sockcap/` 的 412160 B 样本同样如此（两处独立互证）。⇒ **服务端只取最长的那一帧当完整录音**，拼接会重复。

### 11.3 下行帧格式（定案）

```
FFFFFFFF | type(1)=01 sub(1) flag(1)=01 | len(4 BE) | payload | F8F8F8F8
```

**len 只算载荷字节数。** 这一点用两种互相独立的方法各证明一次：

1. **字节账目**：对厂商 17 帧逐帧核算，L=2/3/5/6 全部不成立，只有 L=4 让「len == 载荷长度」在 17/17 帧同时成立。
2. **App 自己的读帧代码**（odex 静态逆向）：常量类给出「长度域起点 = 7」「载荷起点 = 11」「总开销 = 15」，读帧器构造入参是 `const/4 v3, #4`，逐字节把流偏移 7/8/9/10 存进 4 字节缓冲再大端解成长度，用 `15 + length` 收帧。

⇒ **App 是逐字节读、从不扫魔数**。长度域差 1 字节，后面所有字节都是垃圾。

sub 号表（厂商 17 帧逐帧对账，`xai_proto.py` selftest 可逐字节重编码一致）：

| sub | 语义 | 载荷 |
|---|---|---|
| 0 | 登录应答 | `{"data":[],"code":0,"msg":"connected"}`（48 B） |
| 1 | TRANSACTION_BEGIN | `{"type":"TRANSACTION_BEGIN","transaction_id":...,"timestamp":...}` |
| 2 | ASR 增量 | JSON 字符串：`""` → `"今天"` → `"今天天气"` → … |
| 3 | ASR 最终 | JSON 字符串 |
| 4 | 答案载荷 | JSON 对象（厂商天气回答 23300 B） |
| 5 | RESULT_TTS_BEGIN | 16 B ASCII |
| 6 | TTS 音频块 | 厂商 10240 / 10240 / 8896 B |
| 7 | RESULT_TTS_END | 14 B ASCII |
| 8 | TRANSACTION_END | JSON 对象 |
| 9 | **PONG** | `"PONG"`（4 B） |

### 11.4 App 侧契约（odex 静态逆向，已证实）

| 契约 | 内容 |
|---|---|
| 读帧 | 逐字节读，信任长度域；**不校验魔数** |
| 读超时 | `setSoTimeout(20000)`，作用于每一次 read；两次 read 之间静默超 20 s 即 `SocketTimeoutException` |
| 心跳 | App 主动发 PING 后**同步阻塞读一帧**，要求该帧 **byte[5] == 9**，否则**直接关 out/in/socket**（无日志） |
| 显示与朗读 | 同源于 **`answer[0].content.to_speak`**。`instructions` / `to_display` / `Toast` / `SpeechSynthesizer` / `Template` 在 odex 字符串池里**根本不存在** ⇒ 服务端不必构造 |
| TTS 分块 | 每片 ≤ 40960 B（App 攒够 40960 才播），厂商用 10240 |
| 语音上行 | 每帧 = `cmd=0x06` + 当前累计 PCM；先发 1280 B 实时片，再发整段（后者含前者的头） |

⇒ **最小可行答案帧**：`{"status":200,"success":true,"answer":[{"content":{"to_speak":"..."}}]}`。实践中用厂商载荷做模板、只替换文本字段更稳（`xai_brain.py` 的 `build_answer`）。

### 11.5 换脑代理

`dl/xiaoai/xai_brain.py`：监听 `0.0.0.0:31940`，扮演小爱协议服务端。

```
设备麦克风 → MiniMax ASR(asr-1.0) → MiniMax chat → MiniMax TTS(speech-02-turbo) → 小爱协议回帧
```

**完全不连多亲服务器**，设备录音只到 MiniMax。

```powershell
$mp = '<MARVIS_HOME>\MarvisAgent\1.60.3400.795\runtime\python311\python.exe'
& $mp -u 'dl\xiaoai\xai_brain.py' 31940 ai.duoqin.com 31940 'dl\xiaoai\brain' brain
```

mode：`brain`（换脑）/ `brain-tts`（用 wav 替换上行音频做确定性验收）/ `brain-tpl`（保留厂商载荷形状）/ `relay` / `tts` / `replay`（协议学习）。模型可用 `XAI_MODEL` 环境变量或输出目录下的 `model.txt` 覆盖。

### 11.6 真机验收证据

**换脑闭环已跑通，App 显示 + 朗读双证据齐。**

App 界面（`uiautomator dump` 实测文本，上行是用户原话，下行是 MiniMax 的回答）：

```
好吧，行吧，那场比赛确实。
没问题，你把具体对手或相关数据发我，我再帮你分析一下。
小爱同学
```

App 自己的 logcat 逐帧对账（说明这些字节确实被 App 解析并播放了）：

```
handleAnswer: type = 1   (TRANSACTION_BEGIN)
handleAnswer: type = 2   (ASR 增量)
handleAnswer: type = 3   (ASR 最终)
handleAnswer: type = 4   (答案载荷)
handleNlp: domain = chat
handleNlp default the domain is chat
onEvent, event_id = XIAOAI_NLP, label = chat
handleAnswer: type = 5   (RESULT_TTS_BEGIN)
handleTts: mTtsLen = 10240 → 20480 → 30720 → 40960 → …
Xiaoai.Player: updateTts: begin true      ← 播放器加载了我们自己的 MP3
handleAnswer: type = 7 / type = 8          (TTS 结束 / 事务结束)
Xiaoai.Player: updateTts: begin false     ← 播完
```

截图：`dl/xiaoai/_tmp/shot.png`。会话原始字节：`dl/xiaoai/brain5/up_*.bin`。

### 11.7 延迟

PC 侧实测（n=5 中位数，`_tmp/LATENCY.md`）：

| 链路 | 端到端首字节 |
|---|---|
| 现状：ASR → LLM 非流式 → TTS 非流式 → 一次性发 | 3.967 s |
| LLM 流式 + TTS 流式（保持 M3.1-Flash） | 2.535 s |
| 同上，换 MiniMax-M2.7 | 2.058 s |
| 同上，换 MiniMax-M2.5 | 1.756 s |

真机实测（代理时钟，从收到 PCM 到首块音频）：

| 模型 | ASR | LLM | TTS 首块 | 合计 |
|---|---|---|---|---|
| MiniMax-M3.1-Flash | 0.68 s | 4.06 s | 0.32 s | 5.39 s |
| MiniMax-M2.7 | 0.94 s | 1.67 s | 0.67 s | **3.28 s** |

瓶颈是 **M3.1-Flash 的 reasoning token**（实测 `reasoning_tokens` 77~121 个，占掉大半首字节时间）。`thinking:{"type":"disabled"}` 与 `reasoning_effort:"none"` 都被接口 400 拒，`enable_thinking:false` 被接受但无效。

其它实测结论：TTS 换模型（hd / 2.5 / 2.6）首段都在 0.23~0.40 s，没意义，继续用 `speech-02-turbo`；ASR 只有 `asr-1.0` + wav 容器可用，裸 PCM 直接 POST 会 400；连接复用省不到 0.2 s，不值得做。

### 11.8 踩过的坑（按踩坑顺序）

1. **帧长度域是 4 字节不是 3 字节**。曾因厂商帧偏移 7 恒为 `0x00` 而怀疑是 3 字节，用 17 帧字节账目 + App 读帧代码双重定案。
2. **App 逐字节读、信任长度域**，长度差 1 字节就永久失步。
3. **PING 必回 sub=9**，否则 App 静默关 socket（没有任何日志）。
4. **上行是累积快照**，取最长帧，别拼接。
5. **App 只读 `answer[0].content.to_speak`**，`instructions` 那一套是给服务端自己看的，App 一个字段都不读。
6. **触发必须用 `sendevent` 造真长按**：`input keyevent` 的 down/up 间隔是 0 ms，起不了录音；实体 OK 键在 `/dev/input/event0`，内核码 28（KEY_ENTER）。
7. **锁屏用 `input keyevent 18`（# 键）解锁**（4.4 dreaming lockscreen），且这台机**没有触摸屏输入设备**，不能靠 tap/swipe。
8. **重启代理会让 App 手上的旧 TCP 连接 ECONNRESET** → App 报 `send voice error , login again`，语音没发出去。测试要等 App 自动重登，或重启代理后先跑一次热身。
9. **Python 会读 Windows 系统代理**（clash-verge `127.0.0.1:7897`），每个请求多耗约 10 s。必须 `build_opener(ProxyHandler({}))` 强制直连。
10. **TTS 流式的最后一个事件会把整段音频重发一遍**，客户端必须丢掉（规则：`data.audio` 为空即停，或带 `extra_info` 即停），否则播两遍。

### 11.9 本章未证实的项

1. App 的 PING 周期（抓包窗口内没看到规律）。
2. `cmd=0x10` 到底**只是** PING 还是**兼做**结束标记（厂商抓包里它既出现在音频之后，也出现在事务之后）。
3. App 为什么有时发 `fmt=16` 有时不发（与录音时长/停止路径的关系未查清）。
4. App 重发整段 PCM 的触发条件。
5. odex 与 apk 在 dexopt 层的完整交互（本地无 AOSP 4.4 `dexopt.cc`）。
6. `/data/dalvik-cache` 读不到，无法直接证明 dalvik 不会重新 dexopt 覆盖 patched odex（目前只能靠端到端连通性反证）。
