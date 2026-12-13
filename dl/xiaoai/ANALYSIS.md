# 小爱（com.duoqin.xiaoai）odex 离线分析报告

对象：
- \`dl/xiaoai/XiaoAi.odex\` — 3,263,280 B，MD5 \`7915f4dd896aae7b0ca84e9b7cd41326\`，SHA-1 \`43242275a1cb3be98dd106ebff2b82f62b120230\`
- \`dl/xiaoai/XiaoAi.apk\` — 845,562 B，MD5 \`a58369cd3a171343f89d991f3f14af4e\`

本机证据工具：\`exploit/androidapp/icon-lab/odex_tools/dexparse.py\`（复用，未重写）
本机 AOSP 源码：\`exploit/androidapp/icon-lab/_my/DvmDex.cpp\`（AOSP 4.4 dalvik）
上游 AOSP 源码（联网取，仅作依据）：\`vm/analysis/DexPrepare.cpp\` @ android-4.4.4_r1

---

## 0. 结论速览

| 问题 | 结论 | 置信度 |
|---|---|---|
| endpoint 字符串 | 裸 host \`ai.duoqin.com\`，**文件偏移 2354755**，13 字节，string idx 12537 | 已确认（实测） |
| 有没有 \`http://ai.duoqin.com\` | **没有**。全文件字节搜索 0 命中；字符串池 26,076 条里没有任何一条含这个串 | 已确认（实测） |
| 传输层 | **不是 HTTP**，是裸 TCP \`new Socket("ai.duoqin.com", 31940)\` + 自定义二进制帧 | 已确认（反汇编） |
| 问答请求走 80 端口吗 | **不走**。odex 里唯一的 HTTP 目标是 \`service.duoqin.com\`（4 个固定 URL），与问答无关 | 已确认（反汇编） |
| 端口能不能改 | 能。端口是代码里的 \`const/16 #31940\`，字面量在 **文件偏移 1213278**，2 字节等长可改 | 已确认（实测） |
| odex 内 dex 数量 | 1 个（dexOffset 40，dexLength 2,896,916） | 已确认 |
| 校验链 | dex adler32 ✓、odex header adler32 ✓、dex SHA-1 **原厂就是陈旧的**、deps 区不含本 app 自身 dex 的校验 | 已确认（实测 + AOSP 源码） |
| APK 里有没有 dex 要同步 | **没有**。APK 454 个条目、0 个 \`*.dex\` —— 不存在"odex 与 apk 内 dex 必须一致"的问题 | 已确认（实测） |

> **对当前方案影响最大的一条**：把 host 换成 \`192.168.0.xxx\` 之后，设备会去连 **192.168.0.xxx:31940**，
> 而不是 \`192.168.0.xxx:80\`。PC 上的服务要监听 **31940**；或者额外再改 2 字节端口字面量到 80。

---

## 1. endpoint 精确定位

### 1.1 字节搜索（脚本运行时打印，不硬编码）

\`\`\`
byte search b'ai.duoqin.com' in XiaoAi.odex : 1 hit(s) at offset(s) 2354755
\`\`\`

### 1.2 周边字节（实测）

\`\`\`
file 2354749  00        file 2354757  2e  '.'
file 2354750  02        file 2354758  64  'd'
file 2354751  61  'a'  file 2354759  75  'u'
file 2354752  69  'i'  file 2354760  6f  'o'
file 2354753  00        file 2354761  71  'q'
file 2354754  0d        file 2354762  69  'i'
file 2354755  61  'a'  file 2354763  6e  'n'
file 2354756  69  'i'  file 2354764  2e  '.'
                        file 2354765  63  'c'
                        file 2354766  6f  'o'
                        file 2354767  6d  'm'
                        file 2354768  00  NUL
file 2354769  1c        <- 下一条 "aidl.IInfraredCommandService" 的前缀
\`\`\`

**更正现场的一处读数**：现场提到 2354755 前一个字节是 \`0x72\`(\`r\`)。实测是 **\`0x0d\`**，也就是 13 的 ULEB128。
所以它就是一条**标准 \`string_data_item\`**，不是"被内联进某个更大结构"：

- \`string_data_item\` 起始于文件偏移 **2354754**（dex 内相对偏移 2354714）
- 第 1 字节 = ULEB128 的 \`utf16_size\` = 0x0D = 13 ✓
- 字符本体 2354755..2354767（13 字节）= \`ai.duoqin.com\`
- 2354768 = NUL 终止符

结论对现场是一样的（等长覆盖 13 字节安全），而且比现场假设的更干净：**uleb 前缀声明的就是 13，
换成 \`192.168.0.xxx\`（同为 13 字符）之后前缀依然合法，字符串池结构完全不变。**

### 1.3 字符串池索引

\`\`\`
string index        : 12537
string_data_item    : file 2354754
chars               : file 2354755 .. 2354767
byte_len / utf16_len: 13 / 13
prefix bytes        : 1 (值 0x0D)
被 const-string 引用 : 是（唯一一处）
\`\`\`

### 1.4 base url 是怎么拼出来的 —— **不拼**

不是"代码里写完整 URL"，也不是"scheme/host 分开再拼"。实测反汇编（\`XiaoaiRepository->a(Landroid/os/Message;)V\`，code@dex 1213156）：

\`\`\`
001c  new-instance v0, Ljava/net/Socket;
001e  const-string v1, #12537          // "ai.duoqin.com"
0020  const/16  v2, #31940            // 端口
0022  invoke-direct {v0, v1, v2}, Ljava/net/Socket;-><init>(Ljava/lang/String;I)V
002a  invoke-virtual-quick {v0, #1}, ...     // setTcpNoDelay(true)
002f  const/16  v1, #20000
0031  invoke-virtual-quick {v0, v1}, ...     // setSoTimeout(20000)
0036  invoke-virtual-quick {v0}, ...         // getInputStream()  -> fieldoff@80
003e  invoke-virtual-quick {v0}, ...         // getOutputStream() -> fieldoff@76
0046  const-string v1, #14629               // "doLogin: "
\`\`\`

- 字符串池里 \`http://\` 只有 1 处引用，引用者是 \`android/support/v4/text/util/LinkifyCompat\`（support 库），**与本 app 无关**。
- 26,076 条字符串里，含 \`duoqin.com\` 的只有 5 条：\`ai.duoqin.com\` + 4 条 \`http://service.duoqin.com/...\`。
- 所以：**小爱对 ai.duoqin.com 不发 HTTP 请求。**它是裸 TCP。

---

## 2. 传输层真相（对方案影响最大）

### 2.1 一条 TCP 长连接承担全部 AI 流量

| 阶段 | 代码位置（code@dex） | 方向 | 载荷 |
|---|---|---|---|
| 建连 | \`a(Message)V\` 1213156 | — | \`Socket(ai.duoqin.com, 31940)\` |
| 登录上行 | \`a(DeviceInfo)V\` 1213668 | C→S | AES 密文帧 |
| 登录下行 | \`l()V\` 1230464 | S→C | 明文 JSON |
| 心跳 ping | \`r()V\` 1232288 | C→S | 帧 |
| **语音提问** | \`j()V\` 1229528 | C→S | 帧（写 fieldoff@76 = OutputStream） |
| **文字/转 TTS** | \`k()V\` 1229968 | C→S | 帧（写 fieldoff@76 = OutputStream） |
| NLP 响应 | \`b([B)V\` 1218320 | S→C | 明文 JSON |

关键反汇编证据（\`j()V\` = sendVoiceQuery）：

\`\`\`
0039  iget-object-quick v3, v5, fieldoff@76   // OutputStream（不是 HttpURLConnection）
0043  iget-object-quick v0, v5, fieldoff@76
      ... write(bytes) ...
      const-string "sendVoiceQuery: send voice , mSendCount = "
\`\`\`

### 2.2 帧格式（客户端 → 服务端）

由 \`Lt;->a(II[B)[B\`（code@dex 1771204）与 \`Lt;->a(I)[B\`（1771100）反推：

\`\`\`
偏移 0..3 : FF FF FF FF
偏移 4    : b4   (第一个 int 参数 & 0xFF)
偏移 5    : 01   (消息类型位)
偏移 6    : b6   (第二个 int 参数 & 0xFF)
偏移 7    : 01
偏移 8..  : payload
末尾 4B   : F8 F8 F8 F8
───────────
固定开销 12 字节 = 前 8 + 后 4
\`\`\`

服务端 → 客户端（读路径，\`Lu;\` 静态常量，code@dex 1771764 实测）：

\`\`\`
Lu;.a = 5   -> 类型字节在帧内偏移 5
Lu;.c = 11  -> payload 起点
Lu;.d = 15  -> 头部总长 15（= 11 前缀 + 4 尾）
读法: in.read(buf); type = buf[5]; payload = buf[11 .. len-4]
\`\`\`

即 **两个方向的头部长度不一样**（C→S 是 8+4，S→C 是 11+4）。

### 2.3 加密

\`Ly;->a([B)[B\`（code@dex 1775328）+ \`Ly;->a()Ljavax/crypto/spec/SecretKeySpec;\`（1775408）：

\`\`\`
Cipher : AES/CBC/PKCS5Padding
Key    : new SecretKeySpec("duoqin1221keapaw".getBytes("UTF-8"), "AES")   -> 16B, AES-128
IV     : new IvParameterSpec("0000000000000000".getBytes("UTF-8"))        -> 16B 全 0
Mode   : ENCRYPT_MODE(1)，doFinal()
\`\`\`

- **上行（请求）加密**：是。
- **下行（响应）不加密**：读路径直接 \`new String(bytes,"UTF-8")\` → \`new JSONObject(str)\`，
  没有解密调用（\`Ly;\` 只有加密函数，没有解密函数）。

### 2.4 与并行工作的交叉验证（重要，避免走弯路）

同目录下另一个 worker 的 \`sock_proxy.py\` 已经把监听端口写成 **31940**、上游也是
\`ai.duoqin.com:31940\` —— 与本报告独立得出的结论一致，互为印证。

但同目录的 \`mitm.py\`（DNS 劫持 ai.duoqin.com → 192.168.0.xxx + **80 端口** HTTP 代理）
**抓不到问答流量**，原因有二：

1. 小爱对 ai.duoqin.com 走的是 **31940 的裸 TCP**，不是 80 的 HTTP；
   DNS 劫持只会把它引到 \`192.168.0.xxx:31940\`，不会命中 80 端口的监听。
2. 该目录下 \`capture/req_001.bin\` 那 154 字节**不是设备流量**，是 PC 自己
   PowerShell 的健康检查（\`User-Agent: ...WindowsPowerShell/5.1.26100.7462\`、\`Host: 127.0.0.1\`），
   与小爱无关。

⇒ 要抓问答流量，必须用 31940 的 TCP 抓包/代理（现有 \`sock_proxy.py\` 是对的形态），
或者先做 odex 补丁把端口改成 80。

### 2.5 鉴权 —— 没有签名

登录 JSON（\`Lt;->a(String x6)[B\`，code@dex 1771324）字段就是 6 个：
\`mac\`、\`sn\`、\`time\`、\`hwModel\`、\`swVersion\`、\`ip\`。

与现场 logcat **逐字段吻合**：

\`\`\`
设备: {"hwModel":"C6","time":"1795432565107","sn":"<SERIAL>",
       "mac":"xx:xx:xx:xx:xx:xx","ip":"<PUBLIC_IP>","swVersion":"Qin 1s"}
代码: mac / sn / time / hwModel / swVersion / ip
\`\`\`

没有 sign / md5 / token / nonce / appkey 字段。唯一的"凭证"就是这个硬编码 AES 密钥。
⇒ **伪造请求不需要任何密钥学**；我们的 PC 服务只要能解密上行密文、就能直接构造下行明文 JSON。

---

## 3. 问答协议：PC 端要伪造出小爱期望的响应，需要什么

### 3.1 下行明文 JSON 的字段（\`XiaoaiRepository->b([B)V\`，code@dex 1218320）

解析入口 \`new JSONObject(new String(bytes,"UTF-8"))\`，逐字段读：

\`\`\`
status        int    整体状态
error_type    str    错误类型
success       bool   是否成功
answer        array  答案列表（每个元素是 JSONObject）
  ├ content   str    答案正文        <- TTS 播的就是它
  ├ domain    str    意图域
  └ intention str    子意图
request_id    str
intention     str
episode       str
isFound       bool
hits          int
to_speak      str    需要朗读的文本
directive     obj -> items[]
\`\`\`

domain 取值（同一方法里的分支）：\`soundboxControl\`、\`openplatform\`、\`internal-platform\`、\`joke\`、\`ancientPoem\`、\`soundboxnews\`、\`voice\`。

路由 key：\`XIAOAI_NLP\`（string idx 11567, file 2328219）；日志 tag 体系：\`Xiaoai.Repo\` / \`Xiaoai.RawMessage\` / \`Xiaoai.NLP\` 等。

### 3.2 登录响应（现场 logcat 已给出真实样例）

\`\`\`
{"data":[],"msg":"connected","code":0}
\`\`\`
代码侧对应 \`l()V\`：读 \`msg\` 字段，比对字符串 \`"connected"\`（string idx 13869）。

### 3.3 最小可行的"换脑"服务端要做的事

1. listen TCP **31940**（不是 80），接受设备连接；
2. 读帧：8 字节前缀 + payload + 4 字节 \`F8\` 尾；payload = AES-128-CBC 解密（key/IV 见 2.3）；
3. 解出上行 JSON（登录阶段是 2.4 那 6 个字段；提问阶段是语音字节或 UTF-8 文本）；
4. 回帧：**11 字节前缀 + 明文 JSON + 4 字节尾**，类型字节放偏移 5；
5. JSON 至少给 \`status\` / \`success\` / \`answer[0].content\` / \`to_speak\`。

> ⚠️ **未确定**：11 字节前缀里 0..4 和 6..10 的确切取值（我只测出类型字节在偏移 5、payload 从 11 开始）。
> 最稳的做法是**抓一次真机与服务端的完整回包**，原样重放前缀、只替换 payload——见 §9。

---

## 4. 业务路径与类清单（只列与问答请求直接相关的）

### 4.1 HTTP 路径（**都与问答无关**，走 \`service.duoqin.com\`，用 HttpURLConnection）

| 用途 | 完整 URL（字符串池原文） | idx | 文件偏移 |
|---|---|---|---|
| 查公网 IP | \`http://service.duoqin.com/location/ip\` | 17469 | 2448217 |
| 资源 URL | \`http://service.duoqin.com/resource/url?cp=\` | 17470 | 2448256 |
| 音乐加载更多 | \`http://service.duoqin.com/rest/loadMore?sid=\` | 17471 | 2448300 |
| 埋点上报 | \`http://service.duoqin.com/rest/track?did=\` | 17472 | 2448346 |

POST 辅助函数：\`XiaoaiRepository->b(String,int,String)V\`（code@dex 1226652），
请求头 \`POST\` / \`Content-Type: application/octet-stream\` / \`Content-length\`，body 是 AES 密文。

### 4.2 问答相关类

| 类 | 作用 |
|---|---|
| \`Lcom/duoqin/xiaoai/repo/remote/XiaoaiRepository;\` | **全部网络收发**；建连、登录、发问、收答、HTTP 辅助 |
| \`Lcom/duoqin/xiaoai/repo/remote/XiaoaiRepository$7;\` | socket 生命周期 Handler（\`handleMessage\`） |
| \`Lcom/duoqin/xiaoai/repo/remote/XiaoaiRepository$1;$5;$6;\` | 收发 Handler |
| \`Lcom/duoqin/xiaoai/MainActivity;\` + \`$1$2$3$5$6$8$9$a\` | UI、录音、中槽麦克风按钮、连接状态 |
| \`Lcom/duoqin/xiaoai/XiaoaiApp;\` / \`XiaoaiService;\` | Application / 前台 Service |
| \`Lcom/duoqin/xiaoai/ui/ChatViewModel;\` | 问答状态机 |
| \`Lcom/duoqin/xiaoai/model/data/ChatMessage;\` | 消息模型 |
| \`Lt;\` | **帧构造 + 登录 JSON**（\`a()Lt;\` 单例、\`a(I)[B\` 头、\`a(II[B)[B\` 整帧、\`a(String×6)[B\` 登录） |
| \`Lu;\` | 帧常量（a=5, b=7, c=11, d=15, e={FF×4}, f={F8×4}） |
| \`Ly;\` | **AES-128-CBC 加解密辅助**（只有加密） |
| \`Lm;\` | HTTP GET 辅助（\`executeGet\`） |
| \`Lh;\` | 电台/媒体 HTTP + AES |
| \`Lz;\` | 汉字拼音（无关） |

### 4.3 语音入口

现场信息：屏幕底部中槽麦克风按钮（约 120,304），长按录音。
odex 侧对应 \`MainActivity\` 的 \`ACTION_START_RECORDER\` / \`ACTION_STOP_RECORDER\`，
录音参数 \`startRecord: max size 409600\`。**录音→文字（ASR）在设备本地没有实现**，
所以要么是云端做（走同一个 socket），要么是别的组件——见 §9。

---

## 5. 校验链（权威说明）

| # | 位置 | 算法 | 原厂实测 | 结论 |
|---|---|---|---|---|
| 1 | dex 头 offset 8（**文件 48**） | \`adler32(dex[12:dexLength])\` | 存 \`0x8f43072d\`，算 \`0x8f43072d\` | **已确认，吻合**。**改 dex 必须改它** |
| 2 | dex 头 offset 12（**文件 52**） | \`sha1(dex[32:dexLength])\` | 存 \`aa32bb28c299a8d699e040a6354ca3a6d9c2b5a7\`，算 \`a569c3124d63cbcb521e0f2e8d3867f3f26d260b\` | **已确认：原厂就是陈旧的**。见下 |
| 3 | odex 头 offset 36 | \`adler32(file[depsOffset .. optOffset+optLength])\` | 存 \`0x760316c9\`，算 \`0x760316c9\` | **已确认，吻合**。注意它**只覆盖 deps+opt**，不覆盖 dex 区 |
| 4 | deps 区（文件 2896960, 1012 B） | — | 17 条依赖全部解析完，消耗 1012/1012 | **已确认：不含本 app 自身 dex 的校验**。每条 = \`u4 nameLen\` + \`name[nameLen]\` + 20 字节 **boot classpath dex 的 SHA-1** |

### 5.1 为什么 dex 的 SHA-1 是陈旧的（AOSP 依据）

AOSP 4.4 \`dalvik/vm/analysis/DexPrepare.cpp\`：

\`\`\`c
/* Update the Adler-32 checksum stored in the DEX file. ... */
static void updateChecksum(u1* addr, int len, DexHeader* pHeader)
{
    /* Rewrite the checksum.  We leave the SHA-1 signature alone. */
    uLong adler = adler32(0L, Z_NULL, 0);
    const int nonSum = sizeof(pHeader->magic) + sizeof(pHeader->checksum);
    adler = adler32(adler, addr + nonSum, len - nonSum);
    pHeader->checksum = adler;
}
\`\`\`

即 dexopt 改 dex 内容时**只重算 adler32，SHA-1 故意不重算**。所以 odex 里 SHA-1 陈旧是**设计行为**，不是文件损坏。
本仓库的 \`exploit/androidapp/icon-lab/odex_tools/patch_odex.py\` 也是同样处理（SHA-1 先算、adler32 后算）。

### 5.2 运行时到底校验什么（AOSP 依据）

本机 \`_my/DvmDex.cpp\`（AOSP 4.4 dalvik）：

\`\`\`c
int dvmDexFileOpenFromFd(int fd, DvmDex** ppDvmDex)
{
    int parseFlags = kDexParseDefault;
    if (gDvm.verifyDexChecksum)
        parseFlags |= kDexParseVerifyChecksum;
    ...
    pDexFile = dexFileParse((u1*)memMap.addr, memMap.length, parseFlags);
\`\`\`

\`dexFileParse\` 的 \`kDexParseVerifyChecksum\` 走 \`verifyChecksum()\`，只算 **adler32**；
**SHA-1 签名不在加载期校验范围内**。

AOSP \`dvmCheckOptHeaderAndDependencies()\`（DexPrepare.cpp 1170 行起）校验的是：
magic / opt magic 版本 / \`depsLength\` 范围 / 字节序 flag / \`DALVIK_VM_BUILD\` /
每条依赖的 20 字节 SHA-1 与当前 boot classpath 是否一致。
**它完全不校验 \`optHdr.checksum\`（即第 3 项那个 adler32）**，也**不校验本 app 自己 dex 的 SHA-1**。

而且：\`sourceAvail == false\`（.odex 文件即是）时，\`modWhen\` / \`crc\` 这两项**直接跳过**。

### 5.3 逐项置信度

- **已确认（附实测输出）**：第 1、3、4 项的公式与吻合性；第 2 项在原厂文件中即陈旧；APK 内无 dex。
- **已确认（AOSP 源码）**：dexopt 只重算 adler32；\`dvmCheckOptHeaderAndDependencies\` 不校验 odex header checksum、不校验本 app 的 dex SHA-1。
- **大概率**：运行时（dalvik 4.4）加载 odex 时会校验 dex 的 adler32（取决于 \`gDvm.verifyDexChecksum\` 的默认值，
  该默认值不在本机源码里）。⇒ **adler32 必须改对**，这是硬要求。
- **大概率**：运行时**不**校验 dex 的 SHA-1（原厂就是陈旧的却能正常用；\`dexFileParse\` 也不查它）。
  ⇒ 保持陈旧（照抄 AOSP 行为）是安全的；脚本默认也这么做。
- **纯推测（本地无依据）**：
  - dexopt 在 4.4 上遇到"已存在但 checksum 不匹配"的 odex 会**重新 dexopt** 而不是直接拒绝。
    我尝试取 AOSP 的 \`dexopt.cc\` / \`OatDexFile\` 未取到（aosp-mirror 对应路径 404），**本地没有 dexopt.cc 源码**。
    从 \`dvmCheckOptHeaderAndDependencies\` 的语义看（不匹配就 \`goto bail\` → 重来），倾向"重编"，但这是推测。
  - \`/system\` 完整性校验：依据现场实测（\`/system/etc/fs.db\` 不存在、\`filelist.txt\` 不含 vital-app），
    **这是你的现场结论，不是我测的**。
  - "OTA 完整性哈希只算 size+path"：同上，现场结论。

---

## 6. 自证（闭环实测输出）

命令：\`python patch_xiaoai.py selftest\`

### STEP 1 — 未修改原文件，每处校验位逐位重算

\`\`\`
  file size            : 3263280
  sha1(file)           : 43242275a1cb3be98dd106ebff2b82f62b120230
  dex  checksum  @48   : stored 0x8f43072d calc 0x8f43072d  -> MATCH
  dex  signature @52   : stored aa32bb28c299a8d699e040a6354ca3a6d9c2b5a7
                        calc   a569c3124d63cbcb521e0f2e8d3867f3f26d260b  -> STALE (AOSP 4.4 updateChecksum() leaves the SHA-1 alone)
  odex hdr cksum @36   : stored 0x760316c9 calc 0x760316c9  -> MATCH
\`\`\`

⇒ 两个 adler32 **逐位相同**；SHA-1 的差异是原厂就有的，且 AOSP 明确不重算它。

### STEP 2/3/4 — 无害等长替换（隔离验证校验和机制本身）

挑一条**没有任何 const-string 引用**的字符串，改最后一个字母：

\`\`\`
  victim string index  : 277
  victim chars file off: 1950432
  referenced by code?  : no (safe to mutate)
  old                  : '$SwitchMap$android$arch$lifecycle$Lifecycle$Event'
  new                  : '$SwitchMap$android$arch$lifecycle$Lifecycle$EvenZ'
  equal length         : True (49 bytes)

  dex  checksum  @48   : new 0xfac30713  (written into the file)
  odex hdr cksum @36   : new 0x760316c9  (written into the file)
  bytes changed        : 4        (2 字节在 dex checksum 字段 + 2 字节在字符串里)
  changed offsets      : [48, 50, 51, 1950480]
  length same          : True (3263280 vs 3263280)
  wrote                : XiaoAi.patched.test.odex (3263280 bytes)

  re-open: dex checksum MATCH | odex checksum MATCH | len 3263280
  patched string back  : '$SwitchMap$...$EvenZ' -> OK
  string count same    : True (26076)
  string offsets same  : True
  uleb prefix intact   : True (1 byte(s), utf16 len 49)
\`\`\`

### STEP 5 — 真实替换（endpoint host）

\`\`\`
byte search b'ai.duoqin.com' in XiaoAi.odex : 1 hit(s) at offset(s) 2354755
  string 'ai.duoqin.com' @file 2354755 : 'ai.duoqin.com' -> '192.168.0.xxx'  (equal length 13 bytes)
  changed segments     : 3
      file 48 .. 51  (4 bytes)   <- dex header adler32 字段（重算写入）
      file 2354755 .. 2354763  (9 bytes)  'ai.duoqin' -> '192.168.0'
      file 2354765 .. 2354767  (3 bytes)  'com'      -> '115'
  changed bytes total  : 16
  length same          : True (3263280 vs 3263280)
  new dex checksum     : 0xce0c04c4  (written @48)
  new odex hdr cksum   : 0x760316c9  (written @36)
  new dex signature    : unchanged (AOSP leaves the SHA-1 alone)
  wrote                : XiaoAi.patched.endpoint.odex (3263280 bytes)
  re-open verify       : dex checksum MATCH | odex checksum MATCH | len 3263280
  endpoint string back : '192.168.0.xxx'  (string index 12537) -> OK
  uleb prefix still ok : True
  bytes at host offset : '192.168.0.xxx'

SELFTEST PASSED
\`\`\`

改动段 = 3 段 / 16 字节：13 字节 host + 3 字节 dex checksum 字段里实际变化的 3 字节
（adler32 重算后 4 个字节里有 3 个变了）。文件总长不变。

### 带端口的 dry-run（端口字面量实测定位）

\`\`\`
byte search b'ai.duoqin.com' in XiaoAi.odex : 1 hit(s) at offset(s) 2354755
const/16 scan after const-string #12537 : 1 hit(s), value(s) 31940
  string 'ai.duoqin.com' @file 2354755 : 'ai.duoqin.com' -> '192.168.0.xxx'  (equal length 13 bytes)
  const/16 literal @file 1213278 : 31940 -> 80
bytes changed   : 18
length same     : True
dex_checksum_ok : True     odh_checksum_ok : True
\`\`\`

---

## 7. 等长替换候选表

机器可读版：\`replace_candidates.tsv\`。

| # | 类型 | 原始内容 | 偏移（文件） | 长度 | 拟替换 | 等长 | 替换后语义 | 优先级 |
|---|---|---|---|---|---|---|---|---|
| 1 | 字符串池 | \`ai.duoqin.com\` (idx 12537) | **2354755**（前缀 2354754 = \`0x0D\`） | 13 | \`192.168.0.xxx\` | ✅ 13=13 | AI/NLP 通道的 TCP 目标主机 | **最高** |
| 2 | 代码字面量 | \`const/16 #31940\` | **1213278**（指令在 1213276） | 2 | \`#80\` | ✅ 2=2 | 把 TCP 端口从 31940 改到 80 | 高（可选） |
| 3 | 字符串池 | \`duoqin1221keapaw\` (idx 14736) | 2397888 | 16 | 自定义密钥 | ✅ 16=16 | AES-128 密钥。**建议不改**：改了就得同时改服务端 | 不建议动 |
| 4 | 字符串池 | \`0000000000000000\` (idx 588) | 1994530 | 16 | 自定义 IV | ✅ 16=16 | AES-CBC IV。**建议不改** | 不建议动 |
| 5 | 字符串池 | \`AES/CBC/PKCS5Padding\` (idx 872) | 1999327 | 20 | 等长改算法名 | ✅ | 换加密算法（服务端需同步） | 不建议动 |
| 6 | 字符串池 | \`http://service.duoqin.com/location/ip\` (idx 17469) | 2448217 | 37 | — | ❌ | 查公网 IP，与问答无关 | — |
| 7 | 字符串池 | \`http://service.duoqin.com/resource/url?cp=\` (idx 17470) | 2448256 | 42 | — | ❌ | 资源 URL | — |
| 8 | 字符串池 | \`http://service.duoqin.com/rest/loadMore?sid=\` (idx 17471) | 2448300 | 44 | — | ❌ | 音乐加载更多 | — |
| 9 | 字符串池 | \`http://service.duoqin.com/rest/track?did=\` (idx 17472) | 2448346 | 41 | — | ❌ | 埋点上报 | — |

候选 #1 是唯一的必改项。候选 #2 与 #1 组合可以让设备连 \`192.168.0.xxx:80\`，
但**注意**：即使改到 80 端口，PC 上也必须说**自定义二进制帧协议**，不是 HTTP——
所以更省事的做法是 **PC 服务直接监听 31940**，只改 #1。

---

## 8. 风险评估

### 8.1 已确认

1. **odex header checksum 不覆盖 dex 区**（实测：改 dex 后它仍是 \`0x760316c9\`）。
   所以只改 dex 不会让 odex 头校验失效，但脚本仍会重算并写回（幂等）。
2. **dex 的 adler32 必须改对**：AOSP \`dexFileParse\` + \`kDexParseVerifyChecksum\` 会校验它。
   这是本次补丁唯一"改错就起不来"的校验位。
3. **dex 的 SHA-1 不用改**：原厂就是陈旧的，AOSP 明写 "We leave the SHA-1 signature alone."，
   \`dexFileParse\` 也不查它。脚本默认保持原值（\`--fix-signature\` 可强制重算）。
4. **deps 区不受影响**：17 条依赖全是 boot classpath 的 framework odex，各带一个 20 字节 SHA-1；
   我们没动 framework，所以它们继续匹配。
5. **APK 与 odex 无需同步**：APK 里**根本没有 dex**（454 条目、0 个 \`*.dex\`）。
   ⇒ "odex 与 apk 内同名 dex 是否要一致"这个问题在本机上**不存在**。
6. **等长替换不破坏 dex 结构**：字符串池条目数（26,076）、每个 \`string_data_item\` 的偏移、
   uleb 前缀长度全部不变（脚本已在写盘后重新解析验证）。

### 8.2 大概率

7. **odex 不需要和 apk 同步**：dalvik 4.4 优先用 odex；而且本机 apk 无 dex，
   即使触发重编也无法从 apk 重建 dex ⇒ 该 ROM 上"重编"这条路对这个 app 本来就走不通。
8. **dexopt 遇到不一致的 odex 会重编而不是直接拒绝**：倾向如此（依据
   \`dvmCheckOptHeaderAndDependencies\` 不匹配即 \`goto bail\` 的语义），但**本地无 dexopt.cc 源码，纯推测**。

### 8.3 纯推测 / 依据在别处

9. \`/system\` 完整性：依据**你的现场实测**（fs.db 不存在、filelist.txt 不含 vital-app），我无法验证。
10. "OTA 哈希只算 size+path"：同上，**你的现场结论**。

### 8.4 真正的技术风险（比校验和更值得注意）

| 风险 | 说明 | 应对 |
|---|---|---|
| **端口不是 80** | host 改了也连不到 PC 的 80 端口 | PC 监听 31940，或额外改 #2 |
| **协议不是 HTTP** | 设备发的是二进制帧，不是 HTTP 请求；PC 的 HTTP 代理收不到 | PC 服务要实现 §2.2 的帧格式 |
| **响应帧前缀未知** | 只测出类型字节在偏移 5、payload 从 11 开始 | 先抓一次真机回包，原样重放前缀 |
| **上行是 AES 密文** | 明文代理抓不到问题内容 | PC 端用硬编码 key/IV 解密 |
| 录音大小上限 | \`startRecord: max size 409600\` | 长问句可能被截断 |
| 无本地 ASR | odex 里没有 ASR 代码 | 推测云端 ASR 也在同一 socket 上（**未验证**） |

---

## 9. 我没查清的部分

> 本节多数条目已在第 11 章（活体抓包定案）给出答案；下面保留的是当时的状态。

1. **服务端 → 客户端 11 字节前缀的确切字节值**（只确定偏移 5 是类型位、payload 从 11 开始、尾 4 字节）。
2. **帧头偏移 4 / 偏移 6 两个 int 参数的语义和取值表**（登录帧里实测是 1 和 0，顺序未完全确定）。
3. **下行响应的类型字节该填几**（不同响应用不同 type 吗？）。
4. **读路径用单次 \`in.read(buf)\`** —— TCP 分包下的行为没有验证；真实服务端怎么保证一帧一次 read 读完，未知。
5. **语音提问的上行 payload 具体是什么**（裸 PCM？带 WAV 头？压缩格式？）。
6. **ASR 在哪一步做**（云端 ASR 还是别的组件），以及 \`Xiaoai.Voice\` / \`Xiaoai.RawMessage\` 的完整分工。
7. **odex 与 apk 在 dexopt 层的完整交互**（本地没有 AOSP 4.4 的 \`dexopt.cc\`；aosp-mirror 对应路径 404）。
8. \`gDvm.verifyDexChecksum\` 的默认值（决定运行时到底校不校 adler32）。
9. \`/system\` 完整性机制（依据在你的现场，不在我这）。

---

## 10. 交付物与用法

| 文件 | 说明 |
|---|---|
| \`odex_layout.json\` | 机读版 odex 布局 + 全部校验位位置与算法 + deps/opt 解析 + 关键字符串偏移 |
| \`patch_xiaoai.py\` | 等长替换 + 重算校验和工具；默认 dry-run，落盘需显式 \`--write\` |
| \`ANALYSIS.md\` | 本报告 |
| \`replace_candidates.tsv\` | 等长替换候选表（机读） |
| \`XiaoAi.patched.test.odex\` | 自证产物 1（无害字符串替换），3,263,280 B |
| \`XiaoAi.patched.endpoint.odex\` | 自证产物 2（真实 endpoint 替换），3,263,280 B |
| \`evidence/\` | 分析过程的中间产物（字符串池表、const-string 交叉引用、反汇编摘录） |

\`\`\`powershell
cd dl\xiaoai
python patch_xiaoai.py verify                       # 复核原文件每一处校验位
python patch_xiaoai.py layout --json odex_layout.json
python patch_xiaoai.py plan --endpoint 192.168.0.xxx # dry-run，打印搜索到的偏移
python patch_xiaoai.py plan --endpoint 192.168.0.xxx --port 80
python patch_xiaoai.py apply --endpoint 192.168.0.xxx --out XiaoAi.patched.odex --write
python patch_xiaoai.py selftest                     # 闭环自证
\`\`\`

脚本**永远不会写回输入文件**（输出路径 == 输入路径时直接拒绝），
原始 \`XiaoAi.odex\` / \`XiaoAi.apk\` 未被改动。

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
