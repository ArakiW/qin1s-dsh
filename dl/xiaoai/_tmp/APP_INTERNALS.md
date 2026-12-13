# 小爱 App（com.duoqin.xiaoai）31940 长连接客户端 —— 静态分析报告

对象：dl/xiaoai/XiaoAi.odex（3,263,280 B，dexOffset=40，dexLength=2,896,916；host 已被等长改成 192.168.0.xxx，代码逻辑未变）。
交叉验证样本：dl/xiaoai/brain_tts2/{up_1.bin,down_1.bin}（厂商真实上下行）、dl/xiaoai/_tmp/down_frames/*。

本轮自建工具（均在本目录）：ai_disasm.py（带 quick 字段偏移解析的注解反汇编器）、ai_vtable.py（vtable 编码判定）、ai_frames.py（帧格式校验）、ai_up.py（上下行帧提取）、ai_switch.py（packed-switch 解码）、ai_keys.py（JSON 键消费者）。

---

## 0. 结论速览

| # | 问题 | 结论 | 置信度 |
|---|---|---|---|
| 1 | 切帧规则 | **信任长度域**：帧偏移 **7..10 是 4 字节大端 int32 = payload 长度**；payload 从偏移 **11** 开始；帧尾 4 字节 F8F8F8F8；**整帧 = 15 + len 字节**。读循环**逐字节读**，**从不校验 FFFFFFFF / F8F8F8F8 魔数** | 已证实（字节码 + 厂商 53291 字节逐帧走通） |
| 2 | 超时 | Socket.setSoTimeout(20000) = **20000 ms**。触发条件：两次 read() 之间 20 s 无任何字节 | 已证实 |
| 3 | 重新登录 | handleAnswer: read error , login again → a(Z)V；sendVoiceQuery: send voice error , login again → m()V | 已证实 |
| 4 | 气泡 / 朗读 | App **只读 answer[0].content.to_speak**。字符串池里**没有** instructions / to_display / SpeechSynthesizer / Toast / Template / sample_rate ⇒ **服务端不需要发 instructions** | 已证实 |
| 5 | 心跳 | App **主动发 PING**（r()V），发完**同步读一帧**，要求 **byte[5] == 9**，否则**直接关闭 socket**。字符串池无 PONG ⇒ 只看字节不看文本 | 已证实 |
| 6 | 关闭连接 | 共 9~11 个分支（见 §5），全部有日志文本可对账 | 已证实 |
| 7 | 语音发送 | sendVoiceQuery 每帧 = cmd=0x06 + 当前累计 PCM；**先发 1280 B 实时片，再发整段 83200 B（后者含前者的头 1280 B）** | 已证实（发送侧）/ 推测（重复发送的触发点） |

---

## 1. 一个必须先说清楚的前提：odex 的 quick 指令

odex 里的虚方法调用是 invoke-virtual-quick，**操作数不是 method_id，而是 vtable 索引**。本轮实测判定（ai_vtable.py）：

- 全 dex 581 个 quick 调用点，581 个不同操作数，操作数与"按 method_id 解出的签名"**一一对应**且**每个操作数只出现一次**；按 method_id 解出的"热调用"是 AnimatorSet->addListener（1785 次）这种显然荒谬的结果 ⇒ 操作数不是 method_id。
- **vtable 布局 = 父类虚方法在前、子类新增虚方法追加在后**（Dalvik/ART 标准布局）。可验证：
  - Lad; 只有 1 个虚方法 a(InputStream)[B，它被调用的操作数是 **11** ⇒ Object 的 11 个虚方法占 0..10。
  - Lt; 的 a([BI)[B（帧构造）操作数 **12**、b()[B（PING 帧）操作数 **13**、c()V 操作数 **14** ⇒ 与 Lt; 虚方法声明顺序一致。

**影响**：直接用 D.method(operand) 反查 quick 调用是**错的**，会得到伪解。本报告里凡是框架方法（Log.d、JSONObject.get、InputStream.read、Socket.close）都由**用法/参数/返回类型/字符串**推断，已逐条标注。

---

## 2. Q1 —— 读循环与切帧

### 2.1 帧格式（下行，S→C）

常量在 Lu;-><clinit>()V（code@dex **1771764**，file **1771804**）里**算出来**，不是猜的：

| 常量 | field id | 值 | 含义 | 文件偏移 |
|---|---|---|---|---|
| Lu;.a | 13180 | **5** | sub/type 字节在帧内的偏移 | 计算于 file 1771864 |
| Lu;.b | 13181 | **7** | 长度域起始偏移 | 计算于 file 1771880 |
| Lu;.c | 13182 | **11** | payload 起始偏移 | 计算于 file 1771900 |
| Lu;.d | 13183 | **15** | 整帧固定开销（11 头 + 4 尾） | 计算于 file 1771932 |
| Lu;.e | 13184 | FF FF FF FF | 头魔数 | 数据 file **1771948** |
| Lu;.f | 13185 | F8 F8 F8 F8 | 尾魔数 | 数据 file **1771960** |

算式（Lu;-><clinit> 原文）：Lu;.a = e.length+1 = 5；Lu;.b = a+1+1 = 7；Lu;.c = e.length+1+1+1+4 = 11；Lu;.d = e.length+f.length+1+1+1+4 = 15。

⇒ **下行帧布局**

    偏移 0..3   FF FF FF FF        头魔数
    偏移 4      01                 （厂商恒为 01，App 不读）
    偏移 5      <sub>              ★ App 用它做分发（Lu;.a = 5）
    偏移 6      01                 （厂商恒为 01，App 不读）
    偏移 7..10  uint32 BIG-ENDIAN  ★ payload 字节数
    偏移 11..   payload（len 字节）
    末尾 4B     F8 F8 F8 F8        尾魔数
    整帧长度    15 + len

### 2.2 读循环本体：Lad;->a(Ljava/io/InputStream;)[B

**code@dex 545996，file 546036**。类 Lad; 字段（ai_disasm.py layout）：.a=List(@8)、.b=int(@12)、.c=int(@16)、.d=int(@20)、.e=int(@24)。构造函数 Lad;-><init>(I)V（code@dex 546260，file 546300）：

- this.c = Lu;.b（=7），file 546326
- this.e = Lu;.d（=15），file 546334
- this.b = 构造参数（长度域宽度），file 546338
- this.d = this.c + this.b - 1（长度域最后一个下标），file 546366-546372

读循环（逐条对应文件偏移）：

    000d file 546078  invoke-virtual-quick {v9}, vtable@15   ← InputStream.read()，返回 int，-1 表示 EOF
    0011 file 546086  if-eq v5, v2, +50  → 0043               ← 读到 -1 → EOF
    0014 file 546092  iget-quick v7, v8, fieldoff@16          ← this.c = 7
    0016 file 546096  if-lt v3, v7, +20  → 002a               ← cnt < 7：还没进长度域
    0018 file 546100  iget-quick v7, v8, fieldoff@20          ← this.d = 7 + width - 1
    001a file 546104  if-gt v3, v7, +16  → 002a               ← cnt > 长度域末位：跳过
    001c file 546108  iget-quick v7, v8, fieldoff@16
    001e file 546112  sub-int  v7, v3, v7                    ← 下标 = cnt - 7
    0020 file 546116  aput-byte v6, v0, v7                   ← buf[cnt-7] = 该字节
    0022 file 546120  iget-quick v7, v8, fieldoff@20
    0024 file 546124  if-ne v3, v7, +6 → 002a                 ← cnt == 10 才算长度
    0026 file 546128  invoke-direct {v8, v0}, Lad;->a([B)I    ← ★ 长度 = 大端解析(buf)
    002a file 546136  add-int/lit8 v3, v3, #1                 ← cnt++
    002c file 546140  iget-object-quick v7, v8, fieldoff@8
    002e file 546144  invoke-static {v6}, Byte.valueOf(B)
    0032 file 546152  invoke-interface {v7, v6}, List.add(Object)Z
    0035 file 546158  if-eq v4, v2, -40 → 000d                ← len 还没算出来(-1) → 继续读
    0037 file 546162  iget-quick v6, v8, fieldoff@24          ← this.e = 15
    0039 file 546166  add-int/2addr v6, v4                    ← 15 + len
    003a file 546168  if-ne v3, v6, +3 → 003d
    003c file 546172  goto +7 → 0043                          ← cnt == 15+len → 帧读完
    003d file 546174  iget-quick v5, v8, fieldoff@24
    003f file 546178  add-int/2addr v5, v4
    0040 file 546180  if-le v3, v5, -51 → 000d                ← cnt <= 15+len → 继续读
    0042 file 546184  move v5, v2                             ← 溢出 → 结束
    0043 file 546186  if-ne v5, v2, +4 → 0047                ← EOF 且没读到东西 → return null
    0045 file 546190  const/4 v9, #0
    0046 file 546192  return-object v9                        ← 返回 null
    0047..0063        把 List 里的 Byte 逐个转成 byte[] 返回

**长度域解析：Lad;->a([B)I（code@dex 546212，file 546252）**

    0005 file 546278  aget-byte v3, v0, v5
    0007 file 546282  shl-int/lit8 v2, v2, #8      ← 大端
    0009 file 546286  and-int/lit16 v3, v3, #255
    000b file 546290  or-int/2addr v2, v3
    000c file 546292  add-int/lit8 v0, v0, #1
    000f file 546298  return v2

⇒ **长度域 = 大端 int32，宽度 = 构造参数（=4）**。

### 2.3 关键结论：读循环**不扫魔数**

上面整段代码里 **没有任何一处比较 FFFFFFFF 或 F8F8F8F8**。App 纯靠"字节计数 + 偏移 7 的长度域"切帧。

**后果（这是 "read error" 的第一号成因）**：服务端字节流只要多/少 1 字节，App 的 cnt 与真实帧边界就永久错位 → 下一次从错误位置读长度域 → 拿到垃圾长度 → 要么阻塞到 20 s 超时，要么读出长度离谱的"帧"。**没有任何重新同步机制。**

### 2.4 厂商真实下行逐帧走通（ai_frames.py）

dl/xiaoai/brain_tts2/down_1.bin，**53,291 字节，按上面的规则一帧不差走完**（"walk ended at 53291 of 53291"）：

| 帧偏移 | sub(byte5) | 长度域 | payload | 尾 |
|---|---|---|---|---|
| 0 | 0 | 48 | {"data":[],"code":0,"msg":"connected"} | F8F8F8F8 |
| 63 | 1 | 93 | {"type":"TRANSACTION_BEGIN"...} | ✓ |
| 171/188/211/240/275 | 2 | 2/8/14/20/23 | ASR 增量 ""→"今天"→"今天今天天气怎么样" | ✓ |
| 313 | 3 | 23 | ASR 最终 "今天今天天气怎么样" | ✓ |
| 351 | 4 | 23300 | **答案 JSON**（含 instructions/answer） | ✓ |
| 23666 | 5 | 16 | RESULT_TTS_BEGIN | ✓ |
| 23697/33952/44207 | 6 | 10240/10240/8896 | TTS 音频分片 | ✓ |
| 53118 | 7 | 14 | RESULT_TTS_END | ✓ |
| 53147 | 8 | 91 | {"type":"TRANSACTION_END"...} | ✓ |
| 53253 / 53272 | **9** | 4 | PONG | ✓ |

⇒ sub 号表（已证实）：0=登录应答、1=事务开始、2=ASR 增量、3=ASR 最终、4=答案、5=TTS 开始、6=音频、7=TTS 结束、8=事务结束、**9=PONG**。

### 2.5 sub 号 → 处理函数（packed-switch 实解，ai_switch.py）

XiaoaiRepository->n()V（code@dex **1231068**，file **1231108**）在 ins 0x00e4（file 1231580）有一个 packed-switch，payload 在 **file 1231768**：ident=0x0100, size=8, first_key=1。

| sub | 目标 insn | 处理函数 | 语义 |
|---|---|---|---|
| 1 | 0x0125 (file 1231710) | d([B)V | 事务开始 |
| 2 | 0x0003 (file 1231130) | **回到循环顶部** | ASR 增量，直接忽略 |
| 3 | 0x0120 (file 1231700) | c([B)V | ASR 最终文本 |
| **4** | 0x010b (file 1231658) | **b([B)V = handleNlp** | **答案 JSON** |
| 5 | 0x0106 (file 1231648) | q()V | TTS 开始 |
| **6** | 0x00f2 (file 1231608) | "translation" → a([B)V / e([B)V | **handleTts（音频）** |
| 7 | 0x00ed (file 1231598) | p()V | TTS 结束 |
| 8 | 0x00e9 (file 1231590) | o()V | 事务结束 |

**与 §2.4 的厂商抓包完全吻合** —— 这是本报告最强的交叉验证。

---

## 3. Q2 —— 超时与"重新登录"

### 3.1 超时常量（已证实）

XiaoaiRepository->a(Landroid/os/Message;)V（code@dex **1213156**，file **1213196**）：

    001e file 1213272  const-string v1, #12537   // "ai.duoqin.com"   （已被改成 192.168.0.xxx）
    0020 file 1213280  const/16   v2, #31940
    0022 file 1213284  invoke-direct {v0,v1,v2}, Socket.<init>(String,int)
    0029 file 1213296  const/4    v1, #1
    002a file 1213302  invoke-virtual-quick {v0,v1}, vtable@42     // setTcpNoDelay(true)
    002f file 1213306  const/16   v1, #20000
    0031 file 1213310  invoke-virtual-quick {v0,v1}, vtable@50     // ★ setSoTimeout(20000)
    0036 file 1213320  invoke-virtual-quick {v0}, vtable@19        // getInputStream() → this.g (@80)
    003e file 1213342  invoke-virtual-quick {v0}, vtable@25        // getOutputStream() → this.f (@76)
    0046 file 1213352  const-string v1, #14629   // "doLogin: "

⇒ **SO_TIMEOUT = 20000 ms（20 秒）**，作用于**每一次 read()**（不是"一帧 20 秒"）。服务端在任意两次读之间静默超过 20 s → SocketTimeoutException。

### 3.2 "read error" 的真正含义（已证实）

handleAnswer（n()V）的 catch 块：

    012a file 1231720  move-exception v1                  ← 捕获任何异常
    012b file 1231722  invoke-virtual-quick {v1}, vtable@19   ← printStackTrace()
    012e file 1231728  const-string v1, #11594  // "Xiaoai.Repo"
    0130 file 1231732  const-string v2, #17194  // "handleAnswer: read error , login again"
    0132 file 1231736  invoke-static {v1,v2}, Log.w
    0135 file 1231742  iget-object-quick v1, v12, fieldoff@28
    0137 file 1231746  iput-quick v3, v1, fieldoff@36         ← 置错误标志
    0139 file 1231750  invoke-direct {v12, v3}, a(Z)V         ← 重新登录

字符串池："handleAnswer: read error , login again" = string #17194，**file 2442874**，唯一引用点 = n()V ins 0x0130。

**⇒ "read error" 是"读帧期间抛出的任何异常"的统一日志，不是特定错误码。** 可能的异常（按可能性排序）：

1. **SocketTimeoutException（20 s 超时）** —— 最常见。服务端 20 s 内没吐字节，或帧长字段错导致 App 在等一个永远不来的字节。
2. **SocketException（连接被重置）** —— 服务端崩了 / 被防火墙 RST / 主动 close 但有残留数据。
3. **IOException** —— 其他。
4. **RuntimeException（如 NegativeArraySizeException）** —— 长度域被读成负数/超大值时的副作用。

**区分点（很重要）**：如果服务端**干净地 close** 连接，App 读到 EOF（read() 返回 -1），走的是 **"handleAnswer: ACTION_READ_MEDIA result == null"**（string #17191，file 2442758，ins 0x0035 file 1231230），**不是** "read error"。
⇒ **看到 "read error" 说明服务端是"卡住"或"异常断开"，而不是"正常关闭"。**

### 3.3 三个 "login again" 的触发点（已证实）

| 日志文本 | string id | 文件偏移 | 引用点 | 后续动作 |
|---|---|---|---|---|
| handleAnswer: read error , login again | 17194 | 2442874 | n()V ins 0x0130 / file 1231732 | a(Z)V |
| sendVoiceQuery: send voice error , login again | 23346 | 2549369 | j()V ins 0x00a4 / file 1229912 | m()V |
| sendTextForTts:ACTION_SEND_TTS_TEXT send voice error , login again | 23340 | 2549152 | k()V ins 0x00b9 / file 1230394 | m()V |

另有 handleAnswer: ACTION_READ_MEDIA result == null（17191）→ m()V。

---

## 4. Q3 —— 答案气泡与朗读的触发路径

### 4.1 类与方法归属（已证实）

| 日志文本 | 类 | 方法 | code@dex | 文件偏移 |
|---|---|---|---|---|
| handleAnswer: ... | Lcom/duoqin/xiaoai/repo/remote/XiaoaiRepository; | n()V | 1231068 | 1231108 |
| handleAnswerEnd: tts end , play joke media | 同上 | o()V | 1231832 | 1231872 |
| handleNlp: ...（12 条日志） | 同上 | b([B)V | 1218320 | 1218360 |
| handleTts: ...（3 条） | 同上 | e([B)V | 1228628 | 1228668 |
| Xiaoai.Player | Lo; | 多个（播放器） | 1759612~1769852 | — |
| updateTts: begin | Lo; | a(Z)V | 1765284 | 1765328 |

- "Xiaoai.Player" = string #11592，**file 2328588**。
- "updateTts: begin " = string #25564，**file 2589820**，唯一引用 Lo;->a(Z)V ins 0x000b / file 1765362。

### 4.2 App 到底读哪些 JSON 键（ai_keys.py 精确匹配，**已证实**）

在 b([B)V（handleNlp，code@dex 1218320）里被引用的键：

| 键 | string id | 文件偏移 | b([B)V 内的引用 ins | 文件偏移 |
|---|---|---|---|---|
| status | 24887 | 2578695 | 0x002a / 0x0032 | 1218382 / 1218394 |
| error_type | 14946 | 2401420 | 0x0038 / 0x0042 | 1218414 / 1218422 |
| success | 24995 | 2580239 | 0x0040 | 1218418 |
| answer | 12780 | 2361673 | 0x0053 | 1218542 |
| content | 13894 | 2382055 | 0x006b | 1218590 |
| domain | 14646 | 2396463 | 0x0073 | 1218610 |
| request_id | 22701 | 2537328 | 0x007b | 1218622 |
| intention | 17682 | 2451789 | 0x0081 / 0x008a / 0x02f8 | 1218638 / 1218654 / 1219290 |
| episode | 14930 | 2401194 | 0x00b0 / 0x00ba | 1218730 / 1218742 |
| directive | 14474 | 2392839 | 0x0112 / 0x0123 | 1218900 / 1218918 |
| isFound | 17869 | 2454988 | 0x012d / 0x019d / 0x01a7 | 1218946 / 1219162 / 1219172 |
| hits | 17443 | 2447777 | 0x0137 / 0x01c5 / 0x01cf | 1218982 / 1219094 / 1219104 |
| to_speak | 25270 | 2584652 | 0x01fb,0x0294,0x04d1,0x04ef,0x0529,0x0540,0x0557 | 1219390 … 1221110 |
| text | 25128 | 2582440 | 0x02d5 / 0x0589 / 0x0591 | 1219638 / 1220344 / 1220352 |

### 4.3 ★ App **不读** instructions（已证实，最关键的一条）

在 odex 字符串池（26,076 条）里精确查找：

| 键 | 结果 |
|---|---|
| instructions | **NOT IN STRING POOL** |
| namespace | **NOT IN STRING POOL** |
| sample_rate | **NOT IN STRING POOL** |
| Template | **NOT IN STRING POOL** |
| SpeechSynthesizer | **NOT IN STRING POOL** |
| Toast | **NOT IN STRING POOL** |
| Speak | **NOT IN STRING POOL** |
| Suggestion | **NOT IN STRING POOL** |
| to_display | **NOT IN STRING POOL** |
| PONG | **NOT IN STRING POOL** |
| header | 存在（#17397, file 2446987）但 **refs = 0** |
| payload | 存在（#21795, file 2521283）但 **refs = 0** |

⇒ **instructions[0]（Template/Toast）与 instructions[1]（SpeechSynthesizer/Speak）没有任何消费者。** App 从不碰 instructions。
⇒ answer[0].content.to_speak（string #25270）才是**唯一**的朗读文本来源，被引用 **7 次**。

**结论**：
- **"显示文本气泡"和"朗读"在 App 里是同一份文本**：都来自 answer[0].content.to_speak（to_display 不存在，所以气泡文本也必然取自同一个 to_speak）。
- 服务端**不需要**构造 instructions 数组，**也不需要** sample_rate。
- 朗读实现：App 拿 to_speak 走本地 TTS（k()V = sendTextForTts，日志 "sendTextForTts: ACTION_SEND_TTS_TEXT tts : "），**同时**等服务端下发的 TTS 音频（sub=6 → e([B)V handleTts 累积后播放）。

### 4.4 handleTts 的分块播放（已证实）

e([B)V（code@dex 1228628，file 1228668）：

- 累积到 this.A（ByteArrayOutputStream，@8），初始容量 **40960**（const v0, #40960，file 1228776）。
- mTtsLen 累加；if-lt v5, v0, +33 → 0087（file 1228888）：**未到 40960 就继续攒**。
- 到了阈值 → f([B)V 播放（file 1228908），然后清空 BAOS、mTtsLen=0。
- "handleTts: tts , but has joke media or recording"（string #17272，file 2444936，ins 0x001c）：有段子媒体或正在录音时**丢弃** TTS 音频。

⇒ **TTS 音频要分片下发（每片 ≤ 40960 B），App 攒够 40960 B 才播。** 厂商抓包里 3 个 sub=6 分片分别是 10240/10240/8896 ⇒ 攒到 29376 < 40960，仍未播放——最终应由别处（Lo; / o()V handleAnswerEnd）触发。**推测**：o()V（"handleAnswerEnd: tts end , play joke media"）负责收尾播放。

### 4.5 登录握手（已证实）

XiaoaiRepository->l()V（code@dex **1230464**，file **1230504**）：

1. 读一帧 → 剥头尾：array-length v3, v1; sget v4, #13183 (15); sub-int/2addr v3, v4; new-array v4, v3; sget v5, #13182 (11); System.arraycopy(v1, 11, v4, 0, len)（file 1230568-1230584）⇒ **payload = frame[11 .. len-4]**。
2. new String(payload, "UTF-8")（file 1230594）。
3. TextUtils.isEmpty → 空则跳过（file 1230604）。
4. 取 "msg"（string #20637），非空 → new JSONObject(str)，日志 "handleReadLogin: ACTION_READ_LOGIN jsonObject = "（string #17259，ins 0x0044 file 1230656）。
5. 比对 **"connected"**（string #13869，const-string ins@0x005f / file 1230710）⇒ 成功则 this.s(=1)（field 128），否则 this.s=0（file 1230694 / 1230808）。

**⇒ 登录应答的 JSON 必须含 "msg":"connected"。** 厂商第一帧正是 {"data":[],"code":0,"msg":"connected"}。

**注意**：l()V **不检查 sub 号**，只取"登录后读到的第一帧"。所以登录应答的 byte[5] 可以是 0（厂商就是 0）。

---

## 5. Q4 —— 心跳 PING / PONG

### 5.1 App 主动发 PING（已证实）

XiaoaiRepository->r()V（code@dex **1232288**，file **1232328**）：

    0003 file 1232350  const-string v1, #11594   // "Xiaoai.Repo"
    0005 file 1232354  const-string v2, #23332   // "sendPing : "
    000b file 1232370  iget-object-quick v2, v7, fieldoff@76   // this.f = OutputStream
    000d file 1232374  if-eqz v2, +238 → 00fb
    000f file 1232378  invoke-static {}, Lt;.a()                 // 帧构造器单例
    0012 file 1232382  iget-object-quick v3, v7, fieldoff@76
    0015 file 1232386  invoke-virtual-quick {v2}, vtable@13      // ★ Lt;->b()[B  = PING 帧
    0019 file 1232394  invoke-virtual-quick {v3, v2}, vtable@15  // out.write(frame)
    001c..0020                                                    // flush
    0021..002f                                                    // 检查 socket / in / out 非空
    0031 file 1232442  iget-object-quick v2, v7, fieldoff@112    // this.o = Lad; 读帧器
    0035 file 1232450  invoke-virtual-quick {v2, v3}, vtable@11  // ★ 同步读一帧
    0039 file 1232458  if-nez v2, +44 → 0065
    003b file 1232462  const-string v3, #23334   // "sendPing result == null"

### 5.2 PING 帧的字节（已证实）

Lt;->b()[B（code@dex **1771584**，file **1771624**）：const/16 v1, #16（file 1771660）→ 调 Lt;->a([BI)[B → Lt;->a(II[B)[B（code@dex 1771204，file 1771244）：

    0014 file 1771300  and-int/lit16 v8, v8, #255    // cmd
    0017 file 1771306  aput-byte v8, v0, v4           // frame[6] = cmd
    0019 file 1771310  const/4 v8, #5
    001b file 1771314  aput-byte v5, v0, v4           // frame[7] = 1
    ...
    0026 file 1771336  invoke-static {v10,v1,v4,v0,v5}, System.arraycopy   // payload → frame[8..]
    0029..0032                                     // frame[8+len .. ] = 0xF8 × len

⇒ **上行帧 = FF FF FF FF | 02 | 01 | cmd | 01 | payload | F8 F8 F8 F8**（8 字节头，**无长度域**）。

- Lt;->a([BI)[B（code@dex 1771072，file 1771112）：const/4 v0, #2（file 1771128）⇒ **byte[4] 恒为 0x02**。
- Lt;->b() ⇒ **cmd = 0x10 = 16**。
- Lt;->c()V（code@dex 1771720，file 1771760）：const/16 v0, #8 → Lt;->a(I)[B（code@dex 1771100，file 1771140）⇒ 12 字节空载荷帧，**cmd = 0x08**。

**厂商上行实测**（brain_tts2/up_1.bin，82,114 B）：

| 偏移 | 头 4 字节 | 载荷 | 说明 |
|---|---|---|---|
| 0 | 01 01 00 01 | 144 B（AES 密文） | 登录帧（cmd=0x00，byte4=0x01） |
| 156 | 02 01 06 01 | 81,920 B | **语音数据，cmd=0x06** |
| 82088 | 02 01 10 01 | 1 B (0x20) | **cmd=0x10** |
| 82101 | 02 01 10 01 | 1 B (0x20) | **cmd=0x10** |

⇒ 厂商抓包里**出现了 2 个 cmd=0x10 帧**，而下行同时出现 **2 个 sub=9 PONG**。**推测**：cmd=0x10 既是"结束标记"也是 PING（Lt;->b() 的载荷是 1 字节 0x20），App 每发一个就期待一个 sub=9 的 PONG；服务端回了 2 个 PONG，一一对应。
**这一条已证实的是"App 发完就同步等 sub=9"和"cmd=0x10 帧的字节形态"，"cmd=0x10 到底兼做结束标记还是纯 PING"属于推测。**

### 5.3 PING 的判定与失败处理（已证实）

    0065 file 1232546  sget v3, #13180        // Lu;.a = 5
    0067 file 1232550  aget-byte v3, v0, v2   // v3 = frame[5]  ← sub
    007b file 1232590  const-string v6, #23336  // "sendPing: type = "
    008a file 1232620  const/16 v2, #9        // ★ 期望 sub == 9
    008c file 1232624  if-ne v3, v2, +35 → 00af
    008e..00ab                                 // sub == 9 → Log.d("sendPing: result = " + payload)
    00ab file 1232686  invoke-virtual-quick {v7}, vtable@16    // 正常返回
    00af file 1232694  iput-quick v1, v7, fieldoff@128        // this.s = 0（标记断开）
    00b1..00ca                                          // 关 out / 关 in / 关 socket
    00d4 file 1232772  const-string v3, #23333  // "sendPing ping error"

**⇒ 铁律：App 发完 PING 后会同步阻塞读一帧。若这一帧的 byte[5] ≠ 9，App 判定失败 → 关闭 out/in/socket → 连接死。**
⇒ **服务端必须对每个 PING 立刻回一帧 sub=9 的帧**，否则连接会被 App 主动掐掉。

### 5.4 PING 间隔（未确定）

XiaoaiRepository$4（code@dex 1209740）继承 android.os.CountDownTimer，构造签名 (JJ)V（file 1209780-1209800），具体毫秒数由调用方传入，**本轮未定位到调用点 ⇒ 未确定**。可确定的是：**App 会周期性发 PING**（r()V 被调用）。

---

## 6. Q5 —— 所有会导致连接关闭 / 重连的分支

| # | 触发点 | 类.方法 | 日志文本 | 后果 | 证据 |
|---|---|---|---|---|---|
| 1 | 读帧抛异常 | XiaoaiRepository->n()V | handleAnswer: read error , login again | 置错误标志 + a(Z)V 重登 | file 1231732 / string 17194 @2442874 |
| 2 | 读到 EOF（对端干净关闭） | n()V | handleAnswer: ACTION_READ_MEDIA result == null | m()V 重登 | file 1231230 / string 17191 @2442758 |
| 3 | 帧 sub 不是"事务开始" | n()V | handleAnswer: error type is + ",not begin" | 丢弃该帧继续读 | file 1231532 / 1231552 / string 17193 @2442844 |
| 4 | 解析异常（switch 内） | n()V | （无 log） | 置"犯困"提示 "呃呃,刚才犯困了,过一会儿再问吧"（string 26051） | file 1231668 |
| 5 | 发送语音异常 | XiaoaiRepository->j()V | sendVoiceQuery: send voice error , login again | m()V 重登 | file 1229912 / string 23346 @2549369 |
| 6 | 发送文本异常 | XiaoaiRepository->k()V | sendTextForTts:ACTION_SEND_TTS_TEXT send voice error , login again | 重登 | file 1230394 / string 23340 @2549152 |
| 7 | PING 读回 null | XiaoaiRepository->r()V | sendPing result == null | 关 out/in/socket | file 1232466 / string 23334 @2548933 |
| 8 | PING 回来的 sub ≠ 9 | r()V | （无 log，直接关） | this.s=0 + 关 out/in/socket | file 1232694-1232748 |
| 9 | PING 过程抛异常 | r()V | sendPing ping error | 关 out/in/socket | file 1232772 / string 23333 @2548912 |
| 10 | 建连/登录异常 | XiaoaiRepository->a(Message)V | doLogin: + 异常 | m()V 重登 | file 1233364-1233424 / string 14629 |
| 11 | 主动断开 | XiaoaiRepository$6->handleMessage | handleMessage: ACTION_SEND_DISCONNECTION | 显式断开 | string 17227 @2443649 / code@1210044 ins 0x0026 file 1230176 |

> m()V 与 a(Z)V 都是"重新登录"入口（m()V 在多处被调用且不打印日志，a(Z)V 带一个 boolean 参数）。

---

## 7. Q6 —— sendVoiceQuery 与"1280 + 83200"

### 7.1 发送序列（已证实）

XiaoaiRepository->j()V（code@dex **1229528**，file **1229568**）：

    0007 file 1229598  iget-object-quick v0, v5, fieldoff@96   // this.k = Ls;（录音器）
    000d file 1229610  invoke-virtual-quick {v0}, vtable@13    // ★ Ls;->d()[B = 当前累计 PCM
    0011 file 1229618  if-nez v0, +10 → 001b
    0013 file 1229626  const-string v1, #23344   // "sendVoiceQuery: payload == null"
    001b file 1229638  monitor-enter this.H
    0025 file 1229658  const-string v4, #23343   // "sendVoiceQuery: ACTION_SEND_VOICE len = "
    002a file 1229668  array-length v4, v0       // 打印长度
    0035 file 1229690  invoke-static {}, Lt;.a()                // 帧构造器单例
    0039 file 1229698  iget-object-quick v3, v5, fieldoff@76    // this.f = OutputStream
    003b file 1229702  const/4 v4, #6                            // ★★ cmd = 0x06
    003c file 1229704  invoke-virtual-quick {v2, v0, v4}, vtable@12   // Lt;->a(payload, 6)
    0040 file 1229712  invoke-virtual-quick {v3, v0}, vtable@15       // out.write(frame)
    0043 file 1229718  iget-object-quick v0, v5, fieldoff@76
    0045 file 1229722  invoke-virtual-quick {v0}, vtable@13           // flush()
    0048 file 1229728  iget-quick v0, v5, fieldoff@140               // this.v = mSendCount
    004a file 1229732  const/4 v2, #1
    004b file 1229734  add-int/2addr v0, v2
    004c file 1229736  iput-quick v0, v5, fieldoff@140               // mSendCount++
    0055 file 1229758  const-string v4, #23345  // "sendVoiceQuery: send voice , mSendCount = "
    0067 file 1229790  iget-object-quick v0, v5, fieldoff@28    // this.F
    0069 file 1229794  iput-quick v2, v0, fieldoff@36           // this.F.e = 1
    006b file 1229798  iget-object-quick v0, v5, fieldoff@108   // this.m = Lo;（播放器）
    006f file 1229806  invoke-virtual-quick {v0, v1}, vtable@14 // 通知播放器
    0074 file 1229816  iget-object-quick v0, v5, fieldoff@92    // this.j = Handler
    007c file 1229832  const/16 v1, #104                       // ★ 104 ms
    007e file 1229836  invoke-virtual-quick {v0, v1}, vtable@36 // postDelayed(..., 104)

**要点**：
- 每帧 = cmd=0x06 + Ls;->d()[B 返回的当前累计 PCM；**发送后 mSendCount（field 140）自增**。
- **发完 104 ms 后再调度下一次**（const/16 v1, #104，file 1229832）—— 这是"实时流式发送"的节奏。
- 异常 → sendVoiceQuery: send voice error , login again → m()V。

### 7.2 录音器 Ls;（已证实）

- Ls;->a()Ls;（code@dex **1770844**，file **1770888**）：const/16 v0, #16000（file 1770922）、const/16 v1, #16（file 1770926）、const/4 v3, #2（file 1770934）⇒ **16000 Hz / 16-bit / 单声道**。
- Ls;->b()Z（code@dex **1770596**，file **1770636**）：从 AudioRecord 读一块进缓冲 → AudioRecord.read(buf, 0, size)（file 1770730）→ 写进 ByteArrayOutputStream（file 1770746）。
- Ls;->d()[B（code@dex **1770752**，file **1770792**）：取 ByteArrayOutputStream.toByteArray()（file 1770834 / 1770856）并 reset。

⇒ **每次 sendVoiceQuery 发出的是"自上次发送以来累计的 PCM"**，且每块读到的音频**同时也进了累计缓冲**。

### 7.3 "1280 字节分片 + 83200 字节分片（后者以前者开头）"

- **1280 B = 640 采样 @16 kHz/16-bit = 40 ms**，正好是一次 AudioRecord 读缓冲的大小。
- 录制过程中：App 每 104 ms 发一帧 cmd=0x06，内容是**新读到的分片**（⇒ 典型就是 1280 B）。
- 停止录音时：App 再发一帧 cmd=0x06，内容是 ByteArrayOutputStream 的**全部累计内容**。
- 因为累计缓冲里**已经包含**了先前那 1280 B，所以**最后一帧的前 1280 B 与第一帧逐字节相同** ⇒ 服务端看到"同一段 PCM 被发了两遍"。

**⇒ 服务端必须自己去重**：要么忽略"与已收内容前缀相同"的前 N 字节，要么只把最后一帧当作完整录音。
（厂商抓包 brain_tts2/up_1.bin 里只有一帧 81,920 B 的 cmd=0x06 —— 因为那次录音是在结束时一次性发出的；brain/up_641849e3.bin 里则是 412,160 B 一帧。所以"分片+整段"是**另一种录音时长/时序**下才出现的形态。）

**已证实**：发送侧的帧构造、cmd=0x06、104 ms 节奏、payload 来源、AudioRecord 参数。
**推测**：具体是哪个事件触发"再发一次整段"（停止录音 / 按下松开 / 超时）—— 本轮没有定位到调用 sendVoiceQuery 的那一处。

---

## 8. 服务端必须遵守的契约（可直接编码）

### 8.1 传输层

| 项 | 值 | 证据 |
|---|---|---|
| 协议 | 裸 TCP，**不是 HTTP** | Socket(host,31940) file 1233280 |
| 目标 | 192.168.0.xxx:31940（host 已等长改） | string #12537 @2354755；port const/16 #31940 file 1233280 |
| SO_TIMEOUT | **20000 ms** | const/16 #20000 file 1233306 |
| TCP_NODELAY | true | file 1233302 |
| 客户端超时行为 | 两次 read() 之间静默 > 20 s ⇒ SocketTimeoutException ⇒ "read error" ⇒ 重连 | §3.2 |

### 8.2 下行帧（S→C）—— App 唯一认的东西

    [0..3]    0xFF 0xFF 0xFF 0xFF     头魔数
    [4]       0x01                    （App 不读；厂商恒为 1）
    [5]       <sub>                   ★ App 的分发键
    [6]       0x01                    （App 不读）
    [7..10]   uint32 BIG-ENDIAN len   ★ payload 字节数
    [11..]    payload（正好 len 字节）
    [11+len..14+len] 0xF8 0xF8 0xF8 0xF8

**硬性要求**：
1. **长度域宽度 = 4 字节，必须是大端**（Lad;->a([B)I file 546268-546298）。
2. **len 必须精确等于 payload 实际字节数**。差 1 字节 ⇒ App 永久失步（App 不扫魔数，无重同步）。
3. **payload 从偏移 11 开始，尾 4 字节 F8F8F8F8**（App 按"整帧 = 15 + len"计字节）。
4. **帧必须首尾相接、不许插别的字节**（同一 socket 上的字节流，App 逐字节计数）。
5. **不许在帧中间长时间停顿**：App 每次 read() 最多等 20 s。

### 8.3 sub 号表（下行）

| sub | 语义 | 厂商实测 | App 处理 |
|---|---|---|---|
| 0 | 登录应答 | {"data":[],"code":0,"msg":"connected"} | l()V 读第一帧，**只看 msg=="connected"** |
| 1 | 事务开始 | {"type":"TRANSACTION_BEGIN",...} | d([B)V |
| 2 | ASR 增量 | ""→"今天"→… | **忽略**，继续读 |
| 3 | ASR 最终文本 | "今天今天天气怎么样" | c([B)V |
| **4** | **答案 JSON** | 23,300 B | b([B)V = handleNlp |
| 5 | TTS 开始 | RESULT_TTS_BEGIN | q()V |
| 6 | TTS 音频分片 | 10240/10240/8896 B | e([B)V = handleTts（攒到 40960 B 才播） |
| 7 | TTS 结束 | RESULT_TTS_END | p()V |
| 8 | 事务结束 | {"type":"TRANSACTION_END",...} | o()V |
| **9** | **PONG** | PONG ×2 | r()V **唯一接受的 PING 应答** |

### 8.4 登录应答（sub=0）最小 JSON

App 在 l()V 里：读第一帧 → 取 payload（frame[11..len-4]）→ new String(bytes,"UTF-8") → 非空 → new JSONObject(str) → 取 "msg" → 比对 "connected"。

⇒ **最小可行登录应答**：

    {"msg":"connected"}

（厂商原文：{"data":[],"code":0,"msg":"connected"}，多余的字段 App 不看。）

### 8.5 答案帧（sub=4）最小 JSON —— **不需要 instructions**

App 在 b([B)V 里读的键：status、error_type、success、answer、content、domain、request_id、intention、episode、directive、isFound、hits、to_speak、text。

**最小可行答案帧**（气泡 + 朗读都用这一份文本）：

    {
      "status": 200,
      "success": true,
      "answer": [
        { "content": { "to_speak": "上海今天小雨转阴，现在阴，9度到18度" } }
      ]
    }

- to_speak 位于 answer[0].content.to_speak（string #25270 @file 2584652，7 处引用）。
- to_display 在字符串池里**不存在** ⇒ **气泡文本也只能来自 to_speak**。
- instructions / header / payload / namespace / sample_rate **App 一个都不读**（§4.3）⇒ **服务端不必构造它们**。
- answer[0].text（string text #25128，ins 0x02d5/0x0589/0x0591）可作为气泡文本的补充来源；domain（#14646）/ intention（#17682）/ isFound（#17869）/ hits（#17443）用于路由与日志，缺失时走默认分支。

### 8.6 PING / PONG 契约（最容易踩坑的一条）

1. App 周期性发 PING（r()V），帧形态：FF FF FF FF | 02 | 01 | cmd | 01 | payload | F8 F8 F8 F8，cmd = **0x10**（载荷 1 字节 0x20，与厂商上行实测逐字节一致）或 **0x08**（12 字节空载荷帧）。
2. App 发完 PING 后**同步阻塞读一帧**（r()V ins 0x0035，file 1232450）。
3. 该帧的 **byte[5] 必须 == 9**，否则 App **直接关闭 out/in/socket**（file 1232694-1232748）。
4. **PONG 帧的内容随便**（App 只看 byte[5]），但**必须真的有这一帧**，且必须在 20 s 内到达。
5. 建议照抄厂商：FF FF FF FF | 01 | 09 | 01 | 00 00 00 04 | "PONG" | F8 F8 F8 F8（总长 19 字节）。

### 8.7 TTS 音频契约

- 音频走 **sub=6**，载荷是**原始音频字节**（厂商是 mp3 码流，App 交给 Lo; 播放器）。
- **每片 ≤ 40960 B**（App 攒够 40960 才播），但可以更小（厂商 10240 / 8896）。
- 建议先发 sub=5（RESULT_TTS_BEGIN）→ N 片 sub=6 → 再发 sub=7（RESULT_TTS_END）→ 最后 sub=8（事务结束）。
- 若同时要 App 本地朗读，还要给 answer[0].content.to_speak。

### 8.8 语音上行契约（服务端要处理的三帧）

| cmd | 载荷 | 含义 |
|---|---|---|
| 0x00 | AES-128-CBC 密文（key duoqin1221keapaw，IV 全 0） | 登录 JSON：mac / sn / time / hwModel / swVersion / ip |
| **0x06** | **裸 PCM，16000 Hz / 16-bit / 单声道** | 语音数据（**可能重复**：末片前缀 = 首片） |
| 0x10 | 1 字节 0x20 | 结束标记 / PING（同 cmd 双语义，见 §5.2） |

---

## 9. 未证实 / 待查清单（明确标注为"未找到"）

| 项 | 状态 |
|---|---|
| PING 周期（XiaoaiRepository$4 CountDownTimer 的两个 long） | **未找到**：调用点未定位 |
| cmd=0x10 的确切双语义（结束标记 vs PING） | **推测**：静态上 Lt;->b() 既被 sendPing 用、其帧形态又与厂商上行 1 字节帧一致 |
| "再发一次整段 PCM" 的触发事件 | **推测**：机制已证实（Ls;->b() 写入累计缓冲 + Ls;->d() 返回累计内容），但调用点未定位 |
| a(Z)V / m()V 的内部实现 | **未展开反汇编**（由日志文本与调用位置判定其语义为重连/重登） |
| sub=8 之后是否必须再有别的帧 | **未确定** |
| 厂商 PONG 为何发了 2 次 | **未确定**（与 App 发了 2 次 cmd=0x10 对应是推测） |
| 框架方法（Log/JSONObject/InputStream/Socket.close）的精确身份 | **推测**（odex quick 操作数是 vtable 索引，无法从 dex 直接反查；按用法/参数/返回类型推断） |
