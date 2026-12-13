# qin1s-dsh

多亲 Qin 1s 这台 2019 年的智能手表上，跑着一套完全自建的三件套：**DSH 客户端 App**、
**dshlite 常驻守护进程**，以及把原厂「小爱同学」**换成任意大模型**的完整逆向与工程资料。

整机环境：Android 4.4.4 (API 19) · 展讯 SC9820E · 240×320 px · ldpi (density 120) ·
无 LTE、无 NFC、无陀螺仪，实体按键是 10 键 + 麦克风。

这不是一个 demo 集合，而是一条已经在真机上跑通并逐条验收过的链路。
全部细节、踩坑记录和验收数据都在 [`README-qin1s-dsh.md`](README-qin1s-dsh.md)（124 KB / 1700 余行），
路线图在 [`QIN1S-DSH-ROADMAP.md`](QIN1S-DSH-ROADMAP.md)。

## 三个真正做出来的东西

### 1. 把原厂小爱换成自己的大模型

原厂小爱和厂商服务器之间是一条 TCP 长连接（`ai.duoqin.com:31940`），跑的是自研二进制帧协议。
方案 A 直接改设备上的 `XiaoAi.odex`：

- **只改 16 个字节**，而且全部是等长替换，所以 odex 里的字符串池结构和 uleb 前缀都不受影响
- 一处把 `ai.duoqin.com` 换成 PC 主机（13 字符，等长），一处把端口字面量一起对齐
- 补丁通过厂商 init cmdservice 满权限通道写进 `/system`，不需要重启刷机
- PC 侧 [`dl/xiaoai/xai_brain.py`](dl/xiaoai/xai_brain.py) 扮演小爱协议服务端：
  ASR → LLM → TTS → 回帧，设备端体感就是「小爱变聪明了」

实测延迟（代理时钟，从收到 PCM 到首块音频）：

| 模型 | 端到端 | ASR | LLM | TTS 首块 |
|---|---|---|---|---|
| MiniMax-M2.7 | **3.28 s** | 0.94 s | 1.67 s | 0.67 s |
| MiniMax-M3.1-Flash | 5.39 s | 0.68 s | 4.06 s | 0.32 s |

协议字段、帧格式、密钥来源、抓包证据都在 [`dl/xiaoai/ANALYSIS.md`](dl/xiaoai/ANALYSIS.md) 第 11 章
和 [`dl/xiaoai/evidence/`](dl/xiaoai/evidence/)（反汇编与字符串表）。

### 2. D-pad 能在 240×320 上选行

这台 ROM 的 `MainActivity.dispatchKeyEvent` 全局吞掉 DPAD，面板里的行又全部 `setFocusable(false)`，
所以方向键一按就没反应。修法不是抢焦点，而是**自绘高亮**：

- 走位只用 `setSelected(true/false)` 画环，**完全不碰焦点系统**
- 焦点永远归手指，字段被触摸时才同步走位（用 `OnTouchListener`）
- 回车键在输入框上必须原样还给输入框，否则「新建目标」里回车等于误提交
- 菜单打开即选中第一项，14 步走位实测 13 行不越界，列表同步滚动

原理和复审记录见 [`README-qin1s-dsh.md`](README-qin1s-dsh.md) 的 1.19 节。

### 3. 小屏上把字读出来

这台机器 `font_scale = 1.15`，物理 density 120，所以 **1sp = 0.75 × 1.15 = 0.8625 px**，
不是 1 px。53 处字号整体上调后，菜单正文 10sp、气泡 13sp，CJK 墨迹从 17~18 px 提到 **19~21 px**。

配色换成 DeepSeek 蓝（启动图标本来就是这个蓝，界面却是磷光绿）：强调色 `#4D6BFE`，
文字另用 `#6E86FF`（**5.68:1**，过 AA；`#4D6BFE` 直接当文字只有 4.22:1，不合格）。

## 仓库结构

| 路径 | 内容 |
|---|---|
| [`exploit/androidapp/`](exploit/androidapp/) | DSH 客户端 App（Java，API 19），含 `src/` `res/` `build.ps1` 和真机截图 |
| [`exploit/dshlite/`](exploit/dshlite/) | Go 守护进程：对话、Goal、联网搜索、用量统计，内嵌 web UI |
| [`exploit/tunnel/`](exploit/tunnel/) | PC 与手机之间的 relay / 代理 |
| [`exploit/`](exploit/) | root 与部署脚本、`su.c` / `qinrootd.c` / `qinclient.c` 源码 |
| [`dl/xiaoai/`](dl/xiaoai/) | 小爱换脑：协议分析、odex 补丁器、PC 端换脑代理、反汇编证据 |
| [`dl/ui_mock/`](dl/ui_mock/) | 界面设计稿（`index.html` + 渲染图） |
| [`analysis/cmd_services`](analysis/cmd_services) | 厂商 init 服务清单（找 cmdservice 通道用） |
| [`tools/release/`](tools/release/) | 发布用的隐私自检脚本 |

## 快速开始

构建 App（需要 Android SDK 与 JDK）：

    powershell -NoProfile -ExecutionPolicy Bypass -File exploit/androidapp/build.ps1

签名密钥库**不在本仓库里**。脚本优先读环境变量 `DSH_KEYSTORE_PASS`，
没设置时用的默认口令在公开版里是占位符，需要自己指定。

交叉编译守护进程：

    cd exploit/dshlite
    GOOS=linux GOARCH=arm GOARM=7 CGO_ENABLED=0 go build -o dshlite_arm .

拉起换脑代理（PC 侧）：

    python -u dl/xiaoai/xai_brain.py 31940 ai.duoqin.com 31940 brain5 brain

代理监听 `0.0.0.0:31940`，端口必须和 odex 里没动过的 `const/16 #31940` 一致。
脚本里的 adb 路径默认走 PATH，也可以用环境变量 `ADB` 或 `MM_ADB` 覆盖。

## 隐私处理

发布前对全仓库做了脱敏，仓库里出现的下列符号**都是占位符，不是真值**：

| 占位符 | 含义 |
|---|---|
| `<SERIAL>` | 设备序列号 |
| `192.168.0.xxx` | PC 主机地址（保持 13 字符，odex 等长替换语义不变） |
| `192.168.0.yyy` | 手机地址 |
| `<PUBLIC_IP>` | 设备当时的出口 IP |
| `xx:xx:xx:xx:xx:xx` | MAC 地址 |
| `%USERPROFILE%` / `C:/Users/<user>` | 本机用户目录 |
| `%MINIMAX_DATA_DIR%` / `<MARVIS_HOME>` | 本机运行时目录 |
| `<KEYSTORE_PASS>` | 签名口令 |
| `<REDACTED_API_KEY>` | API key |

密钥文件、keystore、ADB 认证私钥、配置文件一律不入库。
原始抓包里包含真实对话内容与真实天气/城市信息的片段已整份剔除。
加新文件之后跑一遍自检：

    python tools/release/privacy_scan.py

## 许可

本仓库采用 **MPL-2.0**（见 [`LICENSE`](LICENSE)）。
选它的原因很实际：内嵌的 Mozilla CA 根证书包（[`exploit/androidapp/deps/mozilla-ca/`](exploit/androidapp/deps/mozilla-ca/)）
本身就是 MPL-2.0，许可证随包分发。第三方组件的说明见 [`NOTICE`](NOTICE)。

## 说明

- 本仓库**不包含**任何原厂二进制（原厂 APK / odex / 固件），只包含逆向分析产出与自研代码
- 文档里出现的 AES key 与 IV 是原厂 App 字符串池里的公开常量，不是本项目引入的凭据
- 设备 root 相关操作仅供研究，请自行承担风险
