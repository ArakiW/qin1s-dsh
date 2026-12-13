# MiniMax 换脑链路首字节延迟实测

测量机器：Windows PC（`%USERPROFILE%\Documents\MiniMax\qin1s`），直连 MiniMax 官方域名（clash-verge TUN 已用 `ProxyHandler({})` 绕开）。
测量日期：2026-11-23。输入音频：`dl/xiaoai/_tmp/q16k.wav`（16 kHz / mono / 16 bit，1.977 s，内容「今天天气怎么样？」）。
所有数字都是本机真实请求打出来的，没有一条是估算值；估算的地方单独标注在最后一节。

---

## 一、结论（先看这个）

| 方案 | 端到端首字节中位数 | 相对现状 |
|---|---|---|
| 现状：ASR → LLM 非流式 → TTS 非流式 → 一次性发 | **3.967 s**（本机同条件复测，5 次中位数） | 基准 |
| 现状（主代理此前给的基线） | 3.40 s | 基准 |
| **推荐 A：ASR → LLM 流式 → TTS 流式（保持 M3.1-Flash）** | **2.535 s** | 比现状快 **36%**，比 3.40 s 基线快 **25%** |
| 方案 B：同上，但换 M2.7 | 2.058 s | 比现状快 48% |
| 方案 C：同上，但换 M2.5 | 1.756 s | 比现状快 56% |

推荐先用 **方案 A**：不改模型、不改协议语义，只把「算完再发」改成「边算边发」，端到端首字节从 3.40 s 降到 **2.535 s（−25%）**。
如果主代理愿意换模型，**M2.7 → 2.058 s（−39%）**、**M2.5 → 1.756 s（−48%）**。
换模型这件事我只做了延迟测量，**能力/口吻是否达标没有测**，需要主代理自己拍板。

---

## 二、复现命令

```powershell
# 完整自检（打印每段耗时、字节数、usage）
& '<MARVIS_HOME>\MarvisAgent\1.60.3400.795\runtime\python311\python.exe' -u dl\xiaoai\mm_client.py

# 复现本文所有表格（5 次重复取中位数）
& '<MARVIS_HOME>\MarvisAgent\1.60.3400.795\runtime\python311\python.exe' -u dl\xiaoai\mm_client.py --bench 5
```

密钥运行时用 adb 从设备 `/data/local/tmp/dshlite.minimax.conf` 读，只在内存里用，不落盘、不打日志。

---

## 三、端到端实测（n=5，中位数）

| 链路 | 中位数 (s) | 5 次原始值 (s) |
|---|---|---|
| 现状 asr + llm(非流式) + tts(非流式) | **3.967** | 3.967 3.169 4.857 3.085 4.835 |
| 推荐A asr + llm(流式) + tts(流式)，M3.1-Flash | **2.535** | 2.535 2.909 2.698 2.167 2.335 |
| 方案B 同上，M2.7 | **2.058** | 2.058 2.074 2.226 1.848 1.713 |
| 方案C 同上，M2.5 | **1.756** | 1.698 1.835 1.756 1.463 2.189 |

「现状」这一行是**用现有代码路径在同一台机器同一时间复测**的，不是抄来的 3.40 s。
两者的差（3.40 vs 3.967）主要来自回答文本长度不同：本次 ASR 文本是「今天天气怎么样？」，模型答的是「请告诉我你所在的城市或地区，我才能查询今天的天气。」（26 字），TTS 非流式合成这段要 0.84 s。

独立复算（另一次 3 次重复的运行）：现状 3.563 s / 推荐A 3.195 s / M2.7 2.355 s / M2.5 1.691 s —— 结论方向一致，绝对值有 0.2~0.5 s 的抖动。

### 推荐A 的分段时序（一次真实 run 的 timeline）

```
asr = 0.830 s
llm_first_delta = 2.701 s   <- LLM 第一个可用文本增量
clause1        = 2.701 s   <- 断句器切出第一句（与上一行同刻，切句不花时间）
tts1_req       = 2.701 s   <- 立刻发出第一个 TTS 请求
first_audio    = 2.980 s   <- 第一段 mp3 落地  = llm_first + 0.279
total          = 3.515 s   <- 整段音频放完
```

关键点：**TTS 只贡献 0.279 s**，其余全在 ASR + LLM。断句器在首句上没有额外开销（clause1 == llm_first_delta）。

---

## 四、分阶段实测（n=5，中位数）

| 阶段 | 中位数 (s) | 5 次原始值 (s) |
|---|---|---|
| ASR asr-1.0（wav 上传） | **0.522** | 0.886 0.522 0.481 0.531 0.516 |
| LLM M3.1-Flash 非流式（整段返回） | 1.770 | 1.770 2.442 1.634 1.963 1.586 |
| LLM M3.1-Flash 流式 · 首个 token | 1.627 | 1.557 1.524 1.847 2.103 1.627 |
| LLM M3.1-Flash 流式 · 全部结束 | 1.970 | 1.792 1.938 2.136 2.399 1.970 |
| LLM M2.7 非流式 | 1.303 | 3.700 1.018 1.312 1.303 1.259 |
| LLM M2.7 流式 · 首个 token | **0.777** | 0.774 0.777 0.944 0.759 0.936 |
| LLM M2.7 流式 · 全部结束 | 1.136 | 1.098 1.136 1.172 0.988 1.328 |
| LLM M2.5 非流式 | 1.217 | 0.918 1.234 1.217 1.096 1.294 |
| LLM M2.5 流式 · 首个 token | 0.832 | 0.795 0.879 0.832 0.682 1.487 |
| LLM M2.5 流式 · 全部结束 | 1.089 | 1.018 1.123 1.089 0.872 1.698 |
| TTS speech-02-turbo 非流式 | 0.841 | 0.859 0.888 0.775 0.697 0.841 |
| TTS speech-02-turbo 流式 · 首段音频 | **0.282** | 0.249 0.263 0.282 0.294 0.304 |
| TTS speech-02-turbo 流式 · 全部结束 | 0.495 | 0.439 0.533 0.473 0.495 0.597 |
| TTS speech-02-turbo 流式 · 首段音频（第二组） | 0.271 | 0.271 0.290 0.247 0.323 0.233 |
| TTS speech-02-turbo 流式 · 全部结束（第二组） | 0.500 | 0.500 0.519 0.436 0.584 0.460 |
| TTS speech-2.5-turbo-preview 流式 · 首段 | 0.301 | 0.287 0.301 0.349 0.289 0.400 |
| TTS speech-2.5-turbo-preview 流式 · 全部 | 0.610 | 0.878 0.610 0.602 0.541 0.616 |
| TTS speech-02-hd 流式 · 首段 | 0.293 | 0.355 0.293 0.340 0.283 0.292 |
| TTS speech-02-hd 流式 · 全部 | 0.628 | 0.628 0.628 0.677 0.592 0.578 |

**TTS 换模型没意义**：6 个语音模型首段都在 0.23~0.40 s，继续用 `speech-02-turbo`。

---

## 五、协议实测细节（踩过的坑）

### 5.1 TTS 流式：SSE，且最后有一个「把整段音频重发一遍」的事件

```
Content-Type: text/event-stream; charset=utf-8
data: {"data":{"audio":"<hex>","status":2,"ced":0},"trace_id":"...","base_resp":{...}}
...
data: {"data":{"audio":"","status":2,"ced":0},...}            <- 空 audio = 增量流结束标记
data: {"data":{"audio":"<整段hex>"},"extra_info":{...},...}  <- 又把完整音频发了一遍
```

- **增量 chunk 是完整的音频，不是片段**：3 次实测中，增量 chunk 去掉 ID3 后的音频长度与最后一个事件去掉 ID3 后的音频长度**完全相等**
  （76032 / 72576 / 80064 字节），两者字节差恒为 1095 = 两个 ID3 标签长度差（1140 - 45）。
- 那个「重发整段」的事件**必须丢掉**，否则播放两遍。客户端用两条规则兜底：遇到 `data.audio` 为空就停；遇到带 `extra_info` 的事件也停。
- 第一段 chunk 自带 ID3（`ID3...TSSE`，45 字节），客户端已剥掉。
- 首段 mp3 大小约 2~4.6 KB（128 kbps 下约 0.29 s 音频）。

### 5.2 LLM 流式：SSE，usage 必须显式要

- `stream_options: {"include_usage": true}` **必须带**，否则流里 `usage` 恒为 `null`（实测确认：不带就是 null，带了才有完整 token 统计）。
- **M3.1-Flash 会先输出 `reasoning_content` 再输出 `content`**，这就是为什么「首个 content token」要 1.6 s 而响应头只要 0.5 s。
- M2.7 / M2.5 把思考过程直接塞在 `content` 里（`<think>...</think>`）。客户端用过滤器剥掉，否则 TTS 会把英文思考过程念出来。

### 5.3 直连与代理

- 本机跑着 clash-verge（TUN），`urllib.request` 默认读 Windows 注册表里的代理 `127.0.0.1:7897`，**每个请求多花约 10 s**。必须用 `build_opener(ProxyHandler({}))`。
- TLS 握手成本实测：`api.minimaxi.com` 0.088 s 中位数（0.088 / 0.114 / 0.084），`api.minimax.cn` 0.074 s（0.074 / 0.069 / 0.082）。
- **连接复用不值得做**：用 `http.client` keep-alive 复测，冷连接 1.745 s / 复用后 1.603 s / 再复用 1.561 s，差异在噪声内，TLS 握手只占 ~0.09 s。所以仍然用最简单的 urllib，不引入连接池。

### 5.4 ASR

- `asr-1.0` + wav 上传是唯一可用组合，0.522 s 中位数，识别结果稳定为「今天天气怎么样？」。
- **接口只接受容器格式**：把裸 PCM 当 `a.pcm` / `audio/pcm` 上传 → HTTP 400 `Invalid data found when parsing`。客户端内部自动补 WAV 头。
- `language` 放请求头或放 multipart 字段都行，结果一致。
- 这个 key 上**没有别的 ASR 模型**：`asr-1.6` / `asr-2.0` / `asr-1.0-fast` / `speech-01-asr` / `MiniMax-Speech` / `asr` 全部 HTTP 400 `invalid model`。
- ASR 也可以打到 `https://api.minimaxi.com/v1/speech_to_text`（0.574 / 0.619 s，结果相同），这样三个阶段同域名。

---

## 六、试过但没用的（负面结果，省得再试一遍）

| 尝试 | 结果 |
|---|---|
| `thinking: {"type":"disabled"}` | HTTP 400：`MiniMax-M3.1-Flash requires adaptive thinking` |
| `reasoning_effort: "none"` | HTTP 400：`reasoning effort none is not allowed` |
| `enable_thinking: false` | 参数被接受但**无效**，思考 token 照样有（207 个） |
| `reasoning_split: true`（M2.7） | 会把思考拆到 `reasoning_content`，首个 content 反而更晚（1.616 s），没必要 |
| `MiniMax-Text-01` / `MiniMax-M2` | HTTP 404 `no longer available` |
| 裸 PCM 直接 POST 给 ASR | HTTP 400，只能传 wav/mp3 等容器 |
| TTS 换模型（hd / 2.5 / 2.6） | 首段延迟都在 0.23~0.40 s，没有改善 |
| 换 TTS 域名 `api.minimax.chat` | ASR 0.71~0.76 s，比 `api.minimaxi.com` 的 0.57~0.62 s 慢 |

---

## 七、已实测 vs 推断

**已实测（本机真实请求，5 次重复中位数）**：第一节所有端到端数字、第四节所有分阶段数字、第五节全部协议细节、第六节全部负面结果。

**推断（没有直接测）**：
1. 「现状 3.40 s」用的是主代理给的基线（ASR 0.64 + LLM 2.33 + TTS 约 0.43），不是本机复测；本机同路径复测是 3.967 s，差异来自回答文本长度。
2. **设备侧数字会不同**：设备走自己的网络到 MiniMax，绝对值大概率比 PC 高。上面 36% / 25% 的相对提升是按「各阶段耗时同比缩放」估的，没在设备上跑过。
3. 换 M2.7 / M2.5 能省时间，原因推断是这两个模型思考 token 少（M3.1 是 60~440 个，M2.7 是 15~83 个，M2.5 是 7~50 个），但**换模型后的回答质量没有测**。
4. 「LLM 流式」对 M3.1-Flash 的收益不大（首个 token 1.627 s vs 整段 1.970 s），因为它的正文是一次性吐出来的（实测多数只有 1~2 个 delta）；真正的收益来自 TTS 流式。M2.7/M2.5 才会一点点一点吐（6~13 个 delta），流式收益更大。

---

## 八、给主代理的可编码时序

```python
# mm_client.py 已经封装好，直接用：
for chunk in mm.speak_stream(pcm16k):        # 内部：ASR -> LLM 流式 -> 断句 -> TTS 流式
    sink.write(chunk)                        # 收到第一块就立刻推给设备（首字节 ~2.5 s）
# 或者分阶段调用：
q = mm.asr(pcm16k)                           # 0.52 s
for delta in mm.llm_stream(q):               # 首个 token 1.63 s（M3.1-Flash）
    ...
for chunk in mm.tts_stream(clause):          # 首段音频 0.28 s
    ...
```

注意事项：
- `speak_stream` 里 LLM 读取跑在后台线程、TTS 逐句跑在另一个线程，所以合成第 N 句时第 N+1 句的 token 还在继续收，不会互相拖死。
- 断句参数：首句最短 4 字、后续每句 8~28 字，标点集合 `，。！？；、,.;!?\n`。
- 想换模型：`MiniMax(model="MiniMax-M2.7")` 或 `mm.speak_stream(pcm, model="MiniMax-M2.7")`。
