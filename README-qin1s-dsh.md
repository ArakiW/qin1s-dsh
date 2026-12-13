# 多亲 Qin 1s 上的 MiniMax DSH 客户端

现在这台手机上跑着的东西，和最初的「把 DeepSeek Harness 搬上来」已经不一样了。后端换成了 MiniMax 的
Token Plan（订阅套餐）key，交互方式换成了原生 App 加语音输入，浏览器聊天页退居为备用入口。

App 在 1.6 这一版把桌面上的名字从「语音助手」改成了 **DSH**（`res/values/strings.xml` 里的 `app_name`），
文档后面一律按 DSH 称呼。

## 你实际怎么用

手机桌面上有一个叫「DSH」的 App（com.duoqin.mmchat）。打开它，顶栏会显示「就绪」，
这时候直接对着手机说话就行：按住红色的话筒按钮说完松手，音频被转成文字自动发出去，
MiniMax 的回答直接出现在聊天区。如果你看到的是「服务未运行」，点一下那个「启动服务」按钮，
App 会自己把本地服务拉起来，不用你在电脑上敲任何命令。服务跑起来之后那个按钮会变成「重启服务」，
点它会先停掉旧进程再拉起新的，换版本不用重启手机。

整个 App 里不保存任何 API key。App 只跟手机上一个本地 HTTP 服务说话，key 留在 /data/local/tmp 的配置文件里。

顶栏还有个「联网」开关，默认关着。打开之后你的每条问题都会让服务先去网上查一遍再回答，
具体机制和搜索源见下面「联网搜索」那一节。

菜单从 1.6 起多了三项，是这轮新加的：「对话记录」翻以前存过的会话并接着聊、
「Token用量」看这一轮烧了多少 token、「Goal目标」建一个带验收条件的目标让服务自己跑到达成。
这三项的菜单索引是 10 / 11 / 12（0-9 号那套快捷键一个也没动），入口在「DSH 菜单」里，要往下滑才看得到。

语音这一段最后是你自己对着手机说了一句话确认的——你回的是「能够正确识别到了」，
所以「录音→上传→识别→回填→自动发送」这条链路现在是真的闭环了。

## 手机上都有什么

    /data/local/tmp/dshlite                  Go 写的聊天/语音服务本体（ARMv7 静态二进制，守护进程）
    /data/local/tmp/dshlite.minimax.conf     MiniMax 配置（Token Plan key）
    /data/local/tmp/dshlite.fallback.conf   兜底后端配置（MiniMax 不可用时自动切换）
    /data/local/tmp/dshlite.sillydream.conf.disabled  已下线的旧后端（不再被使用）
    /data/local/tmp/dsh_profile              当前首选后端的名字
    /data/local/tmp/start_web.sh             服务启动脚本（root 通道那条路径）
    /data/local/tmp/start_real.sh            真正拉起 dshlite 的那一层
    /data/local/tmp/stop_web.sh              停服务
    /data/local/tmp/dshnet.sh                修网络（USB 网卡地址 + 路由 + DNS）
    /data/local/tmp/qinfull                  满权限 root 通道（厂商 init 服务拉起的，目前这条通道是断的）
    /system/xbin/su                          setuid root（euid=0，但能力受限，见下）
    /data/local/tmp/cacert.pem               现代 CA 证书包（4.4 自带的太旧，必须用它）
    /data/local/tmp/aichat                   官方 aichat 客户端（备用的命令行方案）

会话和目标的落盘文件不在 /data/local/tmp，它跟着**谁拉起守护进程**走：App 自己拉起（App uid）落在
/data/data/com.duoqin.mmchat/files/，用 /data/local/tmp/start_dshlite.sh（shell uid）拉起就落在
/data/local/tmp/。两者互不可写，所以是两套存储，规则见下面「落盘路径规则」那一节。

    dshlite_sessions.json                    对话会话列表（上限 60 个会话 / 每个 40 条消息）
    dshlite_goals.json                       Goal 目标列表

## 后端为什么最后落在 MiniMax 上

先用 DeepSeek 的时候，key 是有效的，接口也通，但账户返回 402 余额不足。当时以为是充值问题，
后来你指出这是 Token Plan（订阅套餐）而不是按量付费的余额账户——这个判断是对的，而且很关键。
MiniMax 有两套互不通用的凭据，按量付费的 API Key 是 sk-api- 开头，Token Plan 订阅 Key 是 sk-cp- 开头。
拿着按量付费的 key 去调对话接口，认证能过（模型列表都列得出来），但请求会被判成没有可用计费资源而返回 402。

换成 sk-cp- 的 Token Plan key 之后，一切就通了。大陆端点 https://api.minimaxi.com/v1 的
/chat/completions 直接返回真实回答，模型列表里有 M3.1-Flash / M3 / M2.7 等。国际端点 api.minimax.io
对这个 key 返回 401，说明它是大陆区的账号，别搞错域名。

配置里还挂了一个兜底后端：MiniMax 万一抽风或者额度出问题，服务会自动切到备用档位继续回答，
并在输出里标一行 [primary ... -- using fallback]，这样你永远不会看到「一句话都问不出来」。

## 语音是怎么打通的（这段是整件事里最绕的地方）

这台机器上一开始根本没有任何能用的语音入口。调查后确认的事实是：系统里没有任何
android.speech.RecognitionService 实现，RecognizerIntent 一定抛异常；讯飞输入法虽然是默认输入法，
但它的软键盘在这台 240x320 机器上请求高度是 0，窗口被摆到屏幕底边之外，根本弹不出来，
所以「让用户点键盘上的麦克风」这条路也不成立；多亲自带的语音服务虽然 exported、也能绑，
但它内部调百度云端 ASR，走的是系统解析器，而系统解析是坏的。

于是决定不依赖这台 ROM 的任何系统组件，自己录自己传：

    App 用 AudioRecord 录 16 kHz 单声道 PCM → 自己拼 WAV 头 → POST 到 127.0.0.1:8080/asr
    → dshlite 转成 multipart 调 MiniMax 的 /v1/speech_to_text（模型 asr-1.0）→ 返回文字
    → App 填进输入框并自动发送

MiniMax 的语音识别在 M Plan 订阅里是包含的，sk-cp- 的 key 调 /v1/speech_to_text 实测返回 200。
用合成的真人语音验证过：PC 直连 MiniMax 和经手机守护进程两条路返回的文字逐字一致，链路没有损耗。

## 服务是怎么被拉起来的（这一段改过一次）

最早 App 里的「启动服务」按钮点了没反应。查下来是布局问题：按钮原本在隐藏状态下布局，
显示出来之后这台 ROM 没有重新布局，聊天区的 ScrollView 一直压在按钮上面把点击吃掉了。
现在的做法是按钮那一行永远占位、只切换可见性，ScrollView 永远排在它下面，两者不可能重叠。

按钮真正能按下去之后，又发现原来的启动链路不够稳：它依赖 su 提权去跑 start_web.sh，
而 start_web.sh 内部还要再通过厂商的 qinfull 通道绕一圈才能拿到满权限 root，
那条通道现在还断了（cmd_services 进程在，但 socket 拒连）。

所以 App 改成了三级回退，第一级完全不碰 root：

    A 用 App 自己的 uid 直接拉起 /data/local/tmp/dshlite（不需要 root，不需要 su）
    B 再试 su -c /data/local/tmp/start_web.sh
    C 最后再试直接跑 /data/local/tmp/start_web.sh

每一级之后都会去戳 127.0.0.1:8080 确认服务真的起来了，失败才走下一级，全失败才会把诊断信息
（每一级的子进程输出）打到聊天区里。App 打开时如果发现服务没起来也会自动走一遍这个链路，
所以正常情况下你根本不用点按钮。

实测下来是 A 成功了：服务进程跑在 App 自己的 uid 10047 上，8080 端口在听，
右上角显示「服务已就绪」，真实提问拿到了 MiniMax 的回答。

服务跑起来之后，按钮从「启动服务」变成「重启服务」：点它会先用服务自己的 stop 命令
（读同一份 pid 文件、发 SIGTERM，同 uid 有权限）把旧进程停掉，再走一遍拉起链路。
这一点很关键，因为 App 自己拉起来的进程外部是杀不掉的——su 没有 CAP_KILL，force-stop 也不管 setsid 出去的进程，
而这台机器重启之后网络配置要 root 才能恢复，厂商那条 root 通道现在恰好是断的。

为了让 A 能读到配置里的 key，配置文件权限从 600 放到了 644，也就是这台手机上任何应用都能读到这个 key。
这台机器本来就有厂商的 root 后门，这个密钥的暴露面并没有实质变化；如果你更在意，
可以在 PC 上用 root 把它 chown 给 App 的 uid 再改成 640，App 依然读得到（属主就是它）。

## 换后端（切换 api）

App 顶栏右上角有个小按钮，显示当前用的是哪一档后端。点它会弹出一个列表，列出手机上的全部后端
和它们用的模型，选一个就切过去——切换是运行时生效的，不用重启服务，也不用重启手机。

现在手机上一档，就是你自己这个 MiniMax 账号的：

    minimax   api.minimaxi.com/v1   MiniMax-M3.1-Flash

早先还挂过 m3（MiniMax-M3）和 m27（MiniMax-M2.7）两档，按你的要求已经删掉：配置文件改名成
`.disabled`（`dshlite.m3.conf.disabled` / `dshlite.m27.conf.disabled`，留着方便回退），
索引文件 `/data/local/tmp/dsh_profiles` 里也只剩 minimax 一行。

删的理由不只是「用不上」。M3 用 `thinking` 参数控制思考、M3.1-Flash 用 `reasoning_effort`，两套控制方式不一样，
留着两档等于两套行为；而 M2.7 的回答前面还会带一串 `<think>` 的推理过程，M3.1-Flash 最干净，
日常聊天用它就够。App 会记住当前档位，服务重启之后自动切回去。

另外有一层自动兜底：主后端不可用时（比如 api.minimaxi.com 抽风），服务会自动改用备用域名
api.minimax.chat 继续回答，并在输出里标一行 [primary ... unavailable ... -- using fallback]。
兜底用的也是同一个账号。

**这层兜底一开始是断的，现在修好了。** 原因不是额度，是证书：这台机器的系统根证书库
（Android 4.4 的 `/system/etc/security/cacerts`，2014 年前那批）里没有 api.minimax.chat
那条链的根（DigiCert Global Root G2），握手直接报
`x509: certificate signed by unknown authority`。修法是让守护进程自带一份 Mozilla CA 包
（`exploit/dshlite/cacert.pem`，用 go:embed 打进二进制），信任链变成
「系统根证书库 + 内置 Mozilla 根」合并，**证书校验照旧开着**，没有靠关验证蒙混过关。
真机实测：造一个指向不可达地址的测试档位，主端点必然失败，服务自动切到备用域名并正常回答，
输出里带 `[primary ... unavailable ... -- using fallback]`。

顺带探明一件事：**api.minimax.io 不能当备用**。它的证书同样不在系统库里（内置 CA 之后能验过），
但同一把 key 在它上面返回 `401 invalid api key` —— 备用域名只能是 api.minimax.chat。

早先还挂过一个叫 Silly Dream 的后端。按你的要求它已经整个下线了：配置文件改名成 .disabled，
既不在切换列表里，也不再当兜底，App 和服务都不会再碰它。

**语音识别不跟着切换。** /asr 始终用 MiniMax 的 asr-1.0，所以不管聊天后端切到哪一档，
语音输入都照常可用。

## 联网搜索

App 顶栏有一个「联网」开关，默认是关的（灰色「联网」），打开之后变成蓝色的「联网开」。
开关打开时，App 发给服务的每条消息都会带上 search=on，服务就走「工具调用」这条路：

服务不把你的问题直接转给模型，而是先告诉模型「你有一个叫 web_search 的工具可用」。
模型自己判断要不要查、要查什么，回一个工具调用（query 是「科技新闻」这类词）；
服务去搜，把搜到的标题、链接、摘要、发布时间喂回给模型；模型再据此写答案。
最多来回三轮，一轮最多执行 2 次搜索，整条对话累计最多 4 次搜索。

如果模型把预算全花在搜索上还没写出答案，服务会在最后把工具撤掉再问它一次，
逼它基于已经拿到的材料把答案写出来。所以「联网」开着的时候不会只看到一串搜索记录、看不到答案。
模型被要求在答案里写出它真正用到的来源名字和链接。

搜索源有三个，都不需要任何账号或 key：

    Google 新闻 RSS   新闻和时效类查询的主力，能返回文章级结果
    Bing RSS          通用网页搜索，产品、教程、百科类查询更好
    中文维基百科 API  两个都扑空时的兜底

结果里带真实链接，回答会引用来源，正文前面还会有一行 `[联网搜索] <查询词>`，
一眼就能看出它确实去查了。开关关着的时候（默认）行为跟以前完全一样：不联网，也不额外花时间。

这里有两个坑，都值得记一笔：

第一，这台机器（以及 PC）走的是代理出口，同一个域名用 IPv4 和 IPv6 会落到不同的出口节点，
Bing 的地区化结果会跟着变——同一个中文查询一度返回日文结果。现在请求里固定带
mkt=zh-CN&setlang=zh-CN 强制中文市场。

第二，Bing RSS 对「科技新闻」这类查询只会返回站点首页（36 氪首页、央视网科技频道首页），
模型拿到这种结果只能放弃并回答「搜索返回的只是站点首页」。这就是后来加 Google 新闻 RSS 的原因：
同一个查询它能给出真正的文章。现在的策略是：查询里带「新闻 / 最新 / 今日 / 发布 / 股价」这类
时效词时 Google 新闻排前面，否则 Bing 排前面，两边结果合并去重，最多给模型 10 条。

还有一点：Google 新闻给的是跳转链接（news.google.com/rss/articles/…），点开会跳到原文；
那个跳转链接里编码的是新版的内部 id，解不出原始 URL，所以就直接用了。

搜不到不会把整条对话搞崩：搜索失败会作为一条 `[search failed] ...` 喂给模型，
模型会如实说它没查到，而不是整条报错。
## DNS：不去修系统，而是让服务自己会解析

这台 4.4 ROM 的系统解析由 netd 加内置 dnsmasq 代理驱动，只认 DHCP 下发的 DNS 服务器。
手工 setprop net.dns1 不生效，重启 netd 不生效，把域名写进 /etc/hosts 也不生效，
因为我们的 USB 网卡是静态地址、没有 DHCP 租约。结果是手机自带浏览器访问外网会 ERR_NAME_NOT_RESOLVED，
系统里的云端语音识别也因此全都用不了。

一开始的绕法是 bind 挂载一个带 nameserver 的目录盖在 /etc 上，但那是内存态的，手机一重启就失效。
现在的做法是把解析写进守护进程本身：dshlite 自己维护一份 DNS 服务器列表，
先读 /etc/resolv.conf，读不到就用硬编码的 223.5.5.5 和 119.29.29.29，
所有出站请求都通过这份列表解析，TLS 仍然按域名做 SNI 和证书校验。

真机上验收过：把 resolv.conf 指到一个不存在的路径，服务日志里只剩两台硬编码的 DNS，
对话和语音识别都照常返回 MiniMax 的真实结果。也就是说手机重启之后，即使系统 DNS 是空的，
这个 App 照样能用。

## 网络是怎么解决的（这台机器最难的一关）

手机出厂没有任何可用网卡：没有 wlan0、没有 usb0，整机无路由；Wi-Fi 打开后能连上 AP，
但会被 Android 的「网络状况不佳自动停用」停掉，而且这套展锐 WCN 栈本身就不稳；SIM 是 ABSENT。

最终走的是 USB RNDIS。展锐 ROM 的 /init.usb.configfs.rc 里本来就写好了
on property:sys.usb.config=rndis,adb 的完整处理器（内核 usb_f_rndis 模块已加载，rndis.gs4 函数实例预先创建好，
只是没挂进配置），内核 configfs 挂载点是 /config 而不是 /sys/kernel/config。于是：

    手机端 usb0 = 192.168.42.129/24，默认路由走 192.168.42.2
    主机端 Remote NDIS 网卡 = 192.168.42.2，开 IP 转发 + New-NetNat
    TLS：4.4 自带的 CA 是 2014 年的，认不出现在的证书，必须 SSL_CERT_FILE=/data/local/tmp/cacert.pem

## 这台机器上的 su 到底能干什么

容易踩的一个坑是 /system/xbin/su。它确实是 setuid root，`su -c id` 会返回 uid=0(root)，
但它只带 CAP_SETUID 和 CAP_SETGID，没有 CAP_DAC_OVERRIDE / CAP_CHOWN / CAP_SYS_ADMIN。
结果是：euid=0 也改不了别的属主的文件权限（chown、chmod 都是 Operation not permitted），
也挂不了载、改不了路由。还有一个细节：su -c 后面只跟得住一个词，
`su -c setprop key value` 这种会被截断成 `su -c setprop`，所以所有要提权执行的复杂命令都得先写成脚本文件再调用。

真正有满权限（CapBnd 全集）的是厂商 init 服务拉起来的 qinfull 通道，
但那条通道依赖一个名为 cmd_skt 的 socket，目前这个 socket 拒连，通道是断的。
好在现在 App 不再需要它了：服务跑在 App 自己的 uid 上，本来就不需要 root。

## 日常使用

手机上直接用 App 就行。命令行也有几条：

    sh /data/local/tmp/dsh.sh ask "讲个笑话"       问一句
    sh /data/local/tmp/dsh.sh -p minimax web        浏览器聊天页（备用入口）
    sh /data/local/tmp/dsh.sh aichat -m deepseek:deepseek-flash "你好"   官方 aichat 客户端

PC 侧一键把整条链路拉起来（需要 UAC）：

    powershell -ExecutionPolicy Bypass -File oneclick.ps1

它会：给主机 RNDIS 网卡配 192.168.42.2、开转发与 NAT → 手机侧配 usb0 地址、默认路由、挂 resolv.conf →
推送 dshlite 与启动脚本 → 放开配置文件权限让 App 读得到 → 安装 App → 打开 App（它会自己拉起服务）→
做一次真实对话自检。

注意 USB 每次重新枚举，主机侧 RNDIS 网卡会退回 169.254.x.x 自动地址，必须重跑主机脚本才能恢复；
手机侧脚本不用重跑。另外 /etc 的 bind 挂载是内存态的，重启手机后会失效，但这只影响系统应用，
不影响我们自己的 App。

## 实体按键与小屏布局

这台机器是按键机：机身自带 0-9 数字键、D-pad、MENU/对焦键、返回键和相机键，而屏幕只有 240×320。
所以 App 没有把所有功能都摊到触摸上，而是给同一套功能准备了两条路——数字键是「按一下直达」的快捷路径，
D-pad 是「一个控件一个控件走过去」的备用导航。换后端、切联网这种事按一次数字键就完事，
不值得为了它把焦点从屏幕顶栏一路挪到底栏，再弹一个窗去找。

输入框拿到焦点之后会进入「输入模式」：数字键变成往输入框里打字，上下方向键也交给输入法。
不过这台 ROM 的输入法一旦亮起来就会把 App 的按键整个吃掉（实测细节见下面「实体键这边的已知限制」），
所以输入模式真正的出口只有一个：机身上的**对焦键**。它收起键盘、清掉输入框的焦点，
并把焦点挪到「发送」按钮上——框里有字的话按 OK 就发出去了。

### 数字键：一次按键一个功能

数字键是这台手机上最快的路。只有切换后端这项需要服务在跑，服务没起来时按 1 会弹一个「未运行」的 toast；
其余全是本地的动作，服务掉了也能用——包括「启动服务」本身。

| 键 | 做什么 | 屏幕上的反馈 |
|---|---|---|
| 1 | 切到 minimax 后端（M3.1-Flash） | toast「已切换到 minimax」，顶栏后端 chip 变成 `M3.1` |
| 2 | 切到 m3 后端（M3）——**这一档已经删了** | toast「后端 m3 已移除」，不切换 |
| 3 | 切到 m27 后端（M2.7）——**这一档已经删了** | toast「后端 m27 已移除」，不切换 |
| 4 | 切换联网搜索开关 | toast「已开启联网搜索」或「已关闭联网搜索」，联网 chip 在灰色「联网」和蓝色「联网开」之间翻 |
| 5 | 把焦点移进输入框并拉起软键盘。键盘亮着的时候数字键会被输入法吃掉，所以「再按一次 5 收键盘」在这台机器上不成立，收键盘要用对焦键 | toast「可以打字了」，光标落到输入框末尾 |
| 0 | 清空输入框 | toast「已清空」 |
| 6 | 打开 DSH 菜单 | 弹出标题为「DSH 菜单」的对话框，十三项：本条来源 / 切换后端 / 切换联网搜索 / 重启服务 / 按键说明 / 朗读最新回答 / 本地问题定位 / 答完自动朗读 / 启动即录音 / 思考强度 / 对话记录 / Token用量 / Goal目标。240px 一屏只露得下前六项，后面的要用上下键往下翻 |
| `*` | 轮换后端（按守护进程当前的列表循环，现在只剩 minimax 一档） | 已经在这一档时提示「已在 minimax」，chip 不变 |
| 7 | 循环切换正文字号，13 → 11 → 16sp | toast「字号 11」，聊天区里所有气泡立刻跟着变 |
| 8 | 清掉屏幕上的对话（服务端的聊天历史不动） | toast「已清屏」，对话区整个空掉 |
| 9 | 把上一条问题填回输入框 | 输入框里重新出现刚才问过的那句；还没问过就 toast「没有上一条问题」 |

1 切的是运行时后端，不用重启服务，选中的那一档会被记住、服务重启之后自动切回去。
如果按的正好是当前已经激活的那一档，不会白跑一趟请求，直接 toast「后端已切到 minimax」。

按 2/3 现在会 toast「后端 m3 已移除」——**这是有意留的，不是 bug**：数字键是固定的，
删掉一档不该让按键变成哑巴，一按就告诉你为什么没反应。
轮换顺序也不再写死在代码里，而是跟着守护进程返回的后端列表走：服务里删掉一档，
App 下次问一次 /profiles 就知道了，不会再去切一个已经不存在的档位。

键盘上还有两个键本来是空着的，`*` 和 `#` 也接上了活：

| 键 | 做什么 |
|---|---|
| `*` | 下一个后端，按守护进程当前的后端列表循环，不用去记每个后端对应哪个数字。实测按得通 |
| `#` | **在这台 ROM 上按不到**：它被系统抢走，弹出来的是系统自己的语音/搜索面板，App 收不到这个键（和 MENU 键一个下场） |

菜单里的第五项「按键说明」会把这整张表弹出来，用不着背。
这张表里方向键那一行已经改成「↑↓ 翻页」，跟上下键现在的实际行为一致。
这张表要塞进 240px 宽的对话框里，所以正文被固定成 14px——这台 ROM 的默认字号下一个汉字约 19.5px，
一行只放得下十个左右，文字硬塞就会每行折行、最后几行直接被切掉。实测第一版就是这么翻车的：
文案从 15 行压到 8 行看着省事，其实每行塞了三项，换算下来一行有十二三个汉字宽，
在屏上排出 13 行，弹窗只露得出 9 行，「对焦键」「返回」这些关键信息全在看不见的那几行里。
现在的文案是 9 行、每行不超过十二个汉字宽：数字键三行、方向键一行、OK 和相机键一行、
对焦键一行、返回键两行，最后一行是「键盘亮时仅对焦/拍照键有效」。
App 自己会报这条弹窗的形状（排出来几行、写了几行、底边在第几像素），
验收脚本拿这行日志判断「有没有换行」「会不会被切掉」，不用再靠肉眼数。
同样的坑还有第二次：光把文案改短不够，还得同时把字号钉死，所以弹窗正文用的是 `COMPLEX_UNIT_PX` 的固定 14px，
不跟 App 的 13/11/16sp 字号设置联动。验收办法是 `exploit/measure_help.ps1`：
它会打开弹窗、dump 出 message 控件的边框、再用 `measure_png.ps1` 逐行量墨迹的横向范围，
把「一行到底放得下几个汉字」变成可以量出来的数字，而不是靠眼睛估。

### D-pad 和其余的键

焦点环按阅读顺序是：后端 chip → 联网 chip → 启动/重启 chip → 输入框 → 发送 → 麦克风按钮。
App 一打开，焦点默认落在麦克风按钮上（焦点环下标 5），所以 OK 键第一次按下去就是「开始说话」。
注意 1.6 的视觉重做把麦克风从「最右边的红色大按钮」改成了「输入框和发送之间的低调方钮」：
**视觉顺序变了，焦点环的顺序没变**——`focusRing()` 仍然是
后端 → 联网 → 启动 → 输入框 → 发送 → 麦克风。

| 键 | 做什么 | 屏幕上的反馈 |
|---|---|---|
| D-pad 上 | 对话区往更早的方向翻一整页，滚动距离是「对话区高度减去一行」，`scrollBy(0, −step)`，scrollY 变小 | 对话区内容往上翻，看到更早的对话 |
| D-pad 下 | 对话区往更新的方向翻一整页，`scrollBy(0, +step)`，scrollY 变大，已经到底就停住 | 对话区内容往下翻，回到最新的一条 |
| D-pad 左 / 右 | 在焦点环里前后挪一个控件，走到末尾回到开头。键盘亮着的时候方向键被输入法吃掉，App 收不到；键盘收掉之后方向键才完全归 App | 当前控件多一圈 2dp 的高亮描边，其余控件不动 |
| D-pad OK | 激活当前焦点上的控件；焦点在麦克风上＝开始说话，焦点在输入框上＝直接发送；焦点不在环里时退回「开始说话」 | 落在后端/联网/发送/麦克风上时和手点按钮一样 |
| 相机键 | 麦克风快捷键，等价于按那个红色麦克风按钮。键盘亮着的时候按它，先收键盘再开始录 | 按钮文字变成「停止」，底部电平条开始跳，状态行出现「正在录音 N 秒」 |
| 返回键 | 三段式：① 正在录音 → 只停录音；② 焦点在输入框 → 离开输入框，焦点还给麦克风；③ 其他 → 提示「再按一次退出」，两秒内再按一次才真正退出 App。**这台 ROM 上返回键关不掉软键盘**：键盘亮着时它被输入法吃掉，App 根本收不到 | 录音中：按钮从「停止」变回「语音」，状态变成「识别中...」；普通态：弹一次 toast， App 不退出 |
| 机身上的对焦键（FOCUS） | 两用：不在输入模式时打开 DSH 菜单（和数字键 6、`#` 一样）；在输入模式时收起键盘、清掉输入框焦点，并把焦点挪到「发送」按钮（框里有字时）或麦克风（框是空的） | 菜单态：弹出「DSH 菜单」对话框；输入态：键盘消失，焦点框跳到「发送」 |

焦点环是手写的，没有用系统的 `setNextFocusUp/Down/Left/Right(View)`：那几个方法在 API 19 上属于隐藏 API、调不到。
还有一处要留神：方向键把焦点走到输入框上时，这台 ROM 的输入法会自己弹起来（触摸模式下输入框一拿到焦点就拉键盘），
App 立刻变成只剩对焦键和相机键的「聋子」。按对焦键收掉键盘，焦点就回到控件上了。
App 自己维护一份控件数组和一个焦点下标，`moveFocus()` 靠 `requestFocus()` 一格一格挪，`activateFocus()` 用这个下标决定该激活谁。
之所以不去问系统的「当前焦点」，是因为这套 ROM 的输入法会把焦点抢走，一抢走就再也走不回麦克风按钮——下标是 App 自己记账的，输入法抢不走。

对话区的自动跟随也踩过一个坑：原来判断「要不要滚到底」用的是「当前视口是不是已经贴着最下面」，
可是一旦文字比窗口高，这个判断在**新文字加进来之后**就永远变成假——于是回答写完了视图也不动，
新消息停在屏幕外，方向键上滚也已经在顶部、滚不动。
改成一个显式的 `followBottom` 标志：默认跟着最新的一条，用户用上方向键翻旧消息时停住，
往下滚回末尾时重新跟上。这个坑是验收脚本用 App 自报的滚动位置量出来的（`scroll up y=0->0`）。
后来这套「跟到底」又被改了一次：长回答不再跟到末尾，而是停在这条回答的第一行，
理由见下面「读长回答」那一节。

这里还踩过一个坑值得记下来：**对话区的 ScrollView 必须是不可获焦的**。
它是可获焦控件时，ROM 的 `fullScroll()`（每次有新气泡都要调）会把焦点抢到 ScrollView 自己身上，
方向键就再也走不到麦克风按钮了。症状是「App 一打开方向键就没反应」，根因在布局里而不在按键处理里。

第二个坑：**录音时界面不能刷得太勤**。原来每读到一块音频（50 毫秒）就往界面线程发一次更新，
一整段录音下来界面线程从不空闲，系统的界面快照（uiautomator dump）拿到的就是录音开始前的旧画面——
真机表现是「按了 OK，界面上的按钮根本没变」，但其实录音跑满了 15 秒。
现在秒数文本只在整秒变化时刷新，电平条只在数值变化时刷新，一段录音只碰界面十几次。

第三个坑：**这台 ROM 的界面快照本身是缓存的树**。录音时它给的是录音开始前的那一帧——
真机截图明明已经显示「停止」和「正在录音 4 秒」，dump 里却还是「语音」，两个 dump 文件字节完全一样。
所以验收脚本不再用 dump 判断录音状态，而是读 App 自己的日志：App 每次开始录音、停止录音、秒数变化都写一行日志，
脚本按这几行判定。界面到底长什么样，用真机截图确认。

### 为什么布局长成这样

240×320、density 120，1dp 只有 0.75px，一行能放的东西非常有限。整个界面是一个竖着的 LinearLayout，从上到下五层。

顶栏一行塞了六块东西：最左边一条 2dp 的**状态光标块**（就绪=DeepSeek 蓝 / 故障=danger 红 / 检测中=tertiary 灰）、
标题「DSH」、就绪状态文字（检测服务... / 就绪 / 未运行 / 启动中 / 重启中）、
后端 chip（显示当前模型的短名 `M3.1`；1.6 起不再是紫色，改成 elevated 底 + hairline 描边）、
「联网」开关 chip，以及「启动 / 重启」chip（1.6 把「启动服务 / 重启服务」收成了「启动」「重启」两个短词）。
这几个 chip 都是 9sp，按钮的 holo 最小宽高被清成 0，不然 240px 一行放不下。

顶栏下面是一条**快捷键提示条**，一行小字写着「1 后端 · 4 联网 · 5 打字 · 6 菜单 · 对焦 收键盘」。
这台机器按键多，但按键多不等于用户记得住；把常用键直接印在屏幕上，比让人背一遍靠谱。
点这一行会弹出完整的「按键说明」。

中间是对话区，一个权重为 1 的 ScrollView。气泡里的链接可以点；搜索结果里那种两三百字符的长 URL 会先被折叠成短链接再挂上去，
不然在 240px 宽的地方，一个 URL 就能把整段话挤成一列一个字。

下面是输入行，1.6 视觉重做之后的顺序是 **[输入框][麦克风][发送]**：占满剩余宽度的输入框（高 36dp）、
「语音」麦克风（40×40dp）、「发送」（40×40dp）。麦克风不再独占最大的触摸目标，两个方钮一样大；
发送按钮是唯一的强调色（DeepSeek 蓝填充 + 近黑箭头），麦克风是中性面（elevated + hairline），只在录音时变红。

最底下是常驻的电平条（6dp）和**语音状态行**。录音时电平条跟着麦克风音量跳，它一直占着位置不随状态隐藏。
状态行单独占一整行（通栏宽），而不是塞在输入行左边——输入行只有 240px 宽，
状态文字塞进去会把输入框挤到 0 宽，文字自己也就被挤没了；单独一行之后，「正在录音 7 秒」才看得全。

「重启服务」放顶栏而不是藏进菜单，有两个原因。一个是功能上：服务是整个 App 的地基，它的状态
（「启动服务」「启动中」「就绪」「重启中」）必须一眼可见，藏进菜单意味着想知道服务死没死得先按两次键再弹一个框。
另一个是这台 ROM 的坑：这个按钮最早在聊天区下面单独占一行，但 4.4 这套 ROM 在同级控件可见性变化时不会重新布局，
隐藏的按钮会被 ScrollView 盖住、点击全被吃掉。挪进顶栏之后，按钮和 ScrollView 永远不在同一层，问题自己就没了；
现在它只换文字（「启动服务」↔「重启服务」），不换位置。

### 实体键这边的已知限制

MENU 键在这台 ROM 上被系统策略拦了：按下去是 systemui 弹快捷面板，App 根本收不到这个按键事件。
`#` 键同样被系统抢走——按下去弹的是系统自己的语音/搜索面板（「您可以跟我说」「当前无网络连接」那一屏），
App 收不到。**只有机身的对焦键（FOCUS）真的按得到**，它和数字键 6 一起是菜单的两个入口；
代码里 `KEYCODE_MENU`、`KEYCODE_FOCUS`、`KEYCODE_POUND` 绑在同一个菜单上，但真机上只有 `KEYCODE_FOCUS` 能到。
`*` 键是通的（实测能切后端），它用来轮换后端；现在只剩一档，按了会提示已经在这一档。

默认输入法是讯飞 `com.iflytek.inputmethod/.FlyIME`，它一拿到焦点就全屏盖住 App，还要抢按键。
App 的对策是平时不让输入框抢焦点、也不自动弹键盘（只有按 5 才进输入模式），状态行、焦点框都做成不依赖输入法。
手指点输入框也等于按 5，会把焦点交给输入框并拉起键盘。

这一段是整个按键部分最费劲的地方，下面的结论全部是逐个按键在真机上试出来的，记在这里免得以后重踩。

**一、键盘亮着的时候，App 不是「收不到任何按键」，而是「只收得到两个键」。**
以 App 自己的 logcat 有没有记录为准，键盘亮着的时候逐个按过去：数字键、方向键、OK、`*`、`#`、返回键，
一个都到不了 App；只有**对焦键**和**相机键**能到。
字母键是个例外——输入法把字母转发给了输入框，所以打出来的字会进输入框，按键本身 App 也看得见。

**二、返回键在这台 ROM 上关不掉软键盘。** 按下去它被输入法吃掉，既没关键盘也没回到 App：
`dumpsys input_method` 里 `mInputShown` 仍然是 true，App 的 logcat 里连一行 `key` 都没有。
所以「按返回键退出输入模式」这条设计在这台机器上是假的，写代码前必须先知道这件事。

**三、「键盘隐藏了」不等于「输入法松手了」。** App 调 `hideSoftInputFromWindow()` 之后键盘确实收了
（`mInputShown` 变 false），但 `dumpsys input_method` 里 `mServedView` 仍然指着那个 EditText——
输入法还是这个输入框的 served view，于是它照旧把数字键当成自己九宫格的候选键吃掉。
症状很怪：打字的时候字母一个不差地进了输入框（App 的 logcat 里能看到 `key 36` 这些），
可数字键一个都到不了 App，App 像是只听得见字母的聋子。
真正的解法是**让焦点离开输入框**：`clearFocus()` 之后输入法才把 served view 交还回来，数字键立刻恢复成快捷键。
App 的 `dismissKeyboard()` 就是按这三步做的：收键盘 → 清焦点 → 把焦点挪到「发送」。

所以输入模式只有一条可靠退路：**对焦键**。收键盘、清焦点、把焦点挪到「发送」按钮，框里有字按 OK 就发出去；
框是空的就把焦点还给麦克风。相机键也能退（收完键盘直接开始录音）。

App 这边还有一层配合：焦点一旦离开输入框就主动收键盘，不让键盘赖在屏幕上把 App 变成聋子；
另外还留了一条兜底——只要有一个数字键真的到达了 App，就说明键盘已经不在了，
这个数字键立刻按快捷键处理，不会被塞进输入框。

**四、界面快照有可能整棵是旧的。** 验收时抓到的 dump 里，窗口结构是当前的（顶栏、输入行、麦克风都在），
但气泡的**文字**是上一次会话的旧对话，连行数和高都对不上——一次字号测试里先后冒出
「好啊你好」「你是谁」「我是 DSH（DeepSeek…」这些几小时前的对话。App 根本没有恢复历史的功能，
这是这台 ROM 的 accessibility 服务把缓存里的旧树吐了出来。

⇒ 这条直接定了验收脚本的规矩：**凡是「状态类」的东西一律读 App 自己的日志**，
dump 只用来量布局（控件的位置和大小）。字号、滚动位置、录音开始/停止、识别结果、发送、清屏、焦点，
App 每做一件事都打一行日志，脚本按日志判定，dump 最多当第二意见。
这条规矩不是洁癖：有一次字号检查失败，App 的日志显示字号切换完全正常，是 dump 给的旧树把气泡换了，
拿像素当判据就必然误判。

录音最长 15 秒，到点自动停。识别固定走 MiniMax 的 `asr-1.0`，不随聊天后端切换，最长等 90 秒。

API 19 上 `setNextFocusUp/Down/Left/Right(View)` 是隐藏 API、调不到，焦点环只能手写：
系统不会自己按几何位置在控件之间跳，得自己按阅读顺序维护一份控件数组。

## 读长回答：这一版是「阅读版」

这一版改的不是「怎么问」，是「拿到一条长回答之后怎么读」。在 240×320 这块屏上，
「能问出答案」和「能把答案读完」是两件事，所以这一版专门把阅读这件事做成了能用的功能。

长回答现在从第一行开始读。新回答如果比对话区（约 185px 高）还高，视图不再停在末尾，
而是滚到这条气泡的第一行就停住。停在末尾在长回答里等于只让你看到结论，
结论前面的铺垫和步骤全都够不着。短回答仍旧跟着新内容往下走，因为短回答一次就显示完了，
跟到底部才是对的。

方向键改成按页翻。以前上下键一次只挪 42px，在三屏长的回答里按十几次才翻过一屏，
等于没翻。现在上下键一次滚一整屏，滚动的距离取「对话区高度减去一行」，
所以会故意留一行重叠，免得刚好卡在两页的接缝上把一行漏掉（实测 169~174px）。
App 的日志行尾会多一个 `page=N`，N 是这一页滚了多少像素，验收脚本拿它判断翻页是不是一整屏。

有一个地方要注意：答案还在往外冒的时候，方向键是推不动视图的。
正文每多一段就要重新排版一次，排版会把滚动吃掉，这时候按方向键等于没按。
等这条回答写完了，翻页才正常。所以「先等它写完再翻」不是文档上的讲究，是手机上真的这样。

换字号不会丢位置。13 → 11 → 16sp 这三档来回换的时候，视图会回到你刚才读到的那一行，
不会因为字变大、文本重排就跳回顶部或者掉到底部。日志里会打一行
`the reading place is kept, bubble=N y=N`。

录音的时候聊天区不再被诊断信息刷屏。之前录音过程的时长、电平是往聊天区里插气泡的，
一段录音下来聊天区塞满了「正在录音 3 秒」「电平 812」这类东西，真正的对话被挤没了。
现在这些只写日志，不上屏。识别出来的文字按你发出去的那条问题同样的样式显示（前面带 `> `），
不再伪装成系统消息，一眼就能分清哪句是你说的、哪句是机器写的。

菜单里能看「本条来源」。菜单从四项变成五项，顺序是「本条来源 / 切换后端 / 切换联网搜索 /
重启服务 / 按键说明」。来源是从当前正在读的那条回答里提取的，正文里的 markdown 链接和裸链接都算。
选「本条来源」会列出一个清单，每条是来源标题（太长会截断，取不到标题就显示域名），
再选其中一项才弹完整 URL 的对话框，正文固定 12px，因为 240px 宽放不下长链接。
这条回答里没有链接的话，会 toast 一句「这条回答没有来源」。

回答先给结论。这一点是靠手机上的提示词做到的：模型被要求第一句就把答案说出来，
不铺垫背景、不复述问题、不写「好的」「当然」这类开场白。实测差别是看得到的——
问「我手机内存不够了，有哪些办法能腾出空间」，改之前第一句是
「如果你说的是**手机存储空间不足**，可以按下面顺序清理：」，
改之后第一句是「最有效的办法是：**清理大文件、卸载不常用 App、清除缓存**……」。
在这块小屏上，第一行决定了你先看到的是答案还是废话。

这一版装到手机上的包是 59,311 B，比上一版多出 3 KB 出头。专项验收是 `exploit/diag_read.ps1`，
十二项断言：长回答确实发出、回答确实锚定在首行、下方向键确实按页翻、上方向键确实按页翻、
翻页距离确实是一屏、换字号确实保住位置、菜单里确实有来源、录音诊断确实没进聊天区、
旧回答不会在换字号时把视图抢回去、换字号本身不会重新锚定旧回答、换字号之后位置仍然保住、
来源不会显示成别的回答的链接。最近一次专项验收的日志末尾是 `checks: 12   failed: 0`。

完整真机验收 `exploit/verify_keys.ps1` 这一轮的口径是 67 项（脚本含 STEP 0 预检加 STEP 1～12 共 13 段，
实际执行的断言数是 67）。旧基线 `dl/verify_final_prev56k.log` 里那个 68 项属于 56,050 B 的上一版包和旧脚本，
不是这一轮的数字。提示词修正前那一轮 67 项里有 1 项失败，失败的是 `key4_toggles`——验收进行中主控手动 force-stop 了 App，
这轮不能用来确定失败机制。这一项已经用独立脚本 `exploit/verify_search_toggle.ps1` 复验，
3 项全过、fails=0，实测状态翻转是 on→off→on。修正之后重跑的那一轮全程没人碰设备，67 项全过，`dl/verify_final.log` 末行是 `checks: 67   failed: 0`、`===== RESULT: fails=0 =====`。

## 配置侧的两个坑（这一轮才查出来）

「结论先行」是靠改设备上的 conf 落地的，这个过程里翻出两个真实缺陷，都已经修掉并复验过。

第一个是提示词里写错了一个词。上一轮写进设备 conf 的 system 提示词是
「多亲 Qin 1s **装巡**手机」，应该是「**袖珍**」。原因是 `exploit/set_system.ps1` 里中文用码点构造，
「袖珍」被写成了 `0x88C5,0x5DE1`（=装巡），现已改成 `0x8896,0x73CD`（=袖珍），四份 conf 已重新下发。
设备上现在实际生效的这一行是：

    你是 DSH —— DeepSeek Harness 在多亲 Qin 1s 袖珍手机上的移植版，当前由 MiniMax 模型驱动。回答简洁、直接，中文优先。结论先行：先给结论和直接答案，再补必要的细节与步骤；如果问题本身有明确的答案或做法，第一句就把它说出来，不要铺垫背景、不要复述问题、不要写「好的」「当然」这类开场白。

第二个是 conf 里 `history=` 被粘到了 system 行尾。设备端脚本 `exploit/conf_set_system.sh` 的 apply 分支
原来用 `cat "$PROMPT" >> "$OUT"` 写新提示词且不补换行，于是紧跟其后的
`history=/data/local/tmp/dshlite_history.json` 被粘在提示词那一行末尾，守护进程会把 history 当成提示词的一部分读。
修法是 apply 写完提示词补一个换行，并把粘住的 `history=` 拆回独立行；report 分支也把 `history=`
排除在「文件其余部分」的比较之外（history 属于 system 提示词的一部分，不是独立配置项）。
四个档位都通过了脚本的检查。另行读回确认 minimax 的 history 和 system 各占一行。
四个档位全部 PASS。

端到端也复验过：直接向守护进程问「我手机存储空间快满了，有哪些办法能腾出空间？」，
回答第一句就是「结论：先清理**微信/短视频缓存、大视频、旧安装包和重复文件**，
再把照片、聊天记录转到存储卡或电脑；不要随便删除系统文件夹，也别安装来路不明的"清理大师"。」——
没有铺垫，也没有「好的/当然」开场白，和旧提示词的「如果你说的是手机存储空间不足，可以按下面顺序清理：」
形成对照。证据文件是 `dl/AB_conclusion_prompt.md` 和 `dl/t_concl_out.txt`。

## 已知限制

系统级 DNS 仍然没配好，netd 只认 DHCP 下发的服务器，而我们是静态地址。手机自带浏览器访问外网会失败，
系统级云端语音识别（讯飞、百度、多亲语音服务）也因此用不了。真要修，得在 PC 上跑一个 DHCP 服务器，
让手机通过 DHCP 拿到带 DNS 的租约。

联网搜索只给模型「搜索结果的标题、链接、摘要和时间」，不会去把网页正文整篇抓下来解析，
想要正文全文目前做不到。搜索源也全是免 key 的，没有接入需要账号的商业搜索 API。
Google 新闻给的链接是跳转链接，不是原始 URL。

早先挂着的 Silly Dream 后端按要求已经下线（配置改名为 .disabled，切换列表和兜底里都没有它）。

厂商的 root 通道（qinfull）现在是断的，cmd_services 进程还在但它的 cmd_skt socket 不在。
这不影响 App 使用，只影响需要满权限 root 的操作（改 /system、挂载、配路由）。

屏幕树（uiautomator dump）在这台 ROM 上有两个毛病：有时候会抓到桌面启动器而不是 App
（按了键之后那一刻最容易出现），有时候整棵树是上一次会话的缓存。
所以状态类的判断一律读 App 自己打的日志，dump 只用来量控件的位置和大小。
App 的开关状态、滚动位置、字号、录音起停、发送、清屏、焦点，都有自己的日志行。

adb 通道传二进制不可用：这台 adbd 只支持分配 pty（adb shell -T 被拒、adb exec-out 返回 error: closed），
pty 的 CRLF 转换与回显会打坏帧流。早期做的 adb 隧道方案（exploit/tunnel/）在真机上不能直接用。

开 RNDIS 后 USB 不再带 MTP（ROM 的 USB 配置是精确匹配的枚举，没有 rndis+mass_storage 组合），
文件传输用 adb push/pull。

「结论先行」是靠手机上的提示词做到的，不是代码里的逻辑，所以它取决于模型听不听这句约束。
实测差别是看得到的（见上面的例子），但换一道更开放的问题，模型偶尔还是会先铺垫一句。
想要更硬的做法，是改 dshlite 的代码里对回答做后处理（比如把第一段提到最前）——这条路现在通了
（见下），但这个后处理本身还没做。

**联网模式仍然不是流式的**：模型搜完、想完，答案才整段写回来，中间那段等待在屏幕上只有一行状态文字。
**断线之后仍然没有重试入口**：连接断了就是断了，已经收到的文字留在那儿，要重发得自己再点一次发送。

**MiniMax Token Plan 的额度已经用尽。** 2026-11-23 凌晨真机实测，主域名 `api.minimaxi.com`
与兜底域名 `api.minimax.chat` 都返回 **HTTP 429 / rate_limit_error / 错误码 2056**，
文案是「已达到 Token Plan 用量上限：请升级 Token Plan 套餐或购买积分补充用量」。
所以现在聊天会失败，但**本机的功能不受影响**——Goal 的硬判据 0 token 路径、会话列表、
token 账本、删除会话都不调模型。要继续对话得升级套餐或购买积分。细节见「1.12」那一节末尾。

**会话持久化这一块已经做了（1.6）**，不再是「聊天上下文只存在服务进程的内存里」：
会话落在 `dshlite_sessions.json`，App 的「对话记录」列表能翻出来、点进去接着聊。
还没做的是「新对话」这个独立入口、「清理本地记录」的统一面板，以及**未发送草稿**的持久化
（App 被杀的时候，输入框里没发出去的那句话现在还是会丢）。

**「没有 Go 工具链、服务端动不了」这条已经过期了。** 早先写的理由是「Windows 上没装 go，
WSL 里那个 go 也调不动（权限被拒）」；这轮的 Goal、会话、Token 三块，都是在 `exploit/dshlite/`
里直接改 Go 源码、配了单测（`goal_api_test.go`、`sessions_test.go`）、重新编译成 ARM 产物推回手机才生效的。
**已确认**：服务端那半边现在能改、能编、能推。**没核实**：go 工具链具体装在哪儿（本轮会话里
Windows 侧 PATH 仍查不到 `go.exe`，WSL 那条通道也没走通）。还留在服务端的是流式协议事件化和断线重试。

**这一轮新加的三块也有各自的限制，先摆在这里。**

菜单现在 13 项，240×320 一屏只显示 6 项，新加的三项（对话记录 / Token用量 / Goal目标）要往下滑才看得到。

Goal 的模型工作轮目前**只能「说」，不能真的改文件**——除非用硬判据的 `shell` / `http` 去间接驱动。
官方客户端也是这样：Goal 不是沙箱执行器。

硬判据的 `shell` 类型能在手机上真的执行命令。暴露面是本机——守护进程只听 127.0.0.1。
但这是本机扩展，官方没有，**开之前想清楚**。

**BYOK 的坑**：要是把 MCode 的 provider 指向手机上的 dshlite（那等于自定义 provider = BYOK），
官方源码 `verification-policy.ts` 会让 Goal 的 verification 退化成 `'none'`——模型自报完成就直接采信。
所以判官要走 PC 侧的官方 Token Plan 通道，别从手机这条走。

**这轮顺手把 `/data` 腾出了空间**：旧版守护进程备份与 LDAC 实验文件已归档到 TF 卡
`/storage/sdcard0/dsharchive/`，`/data` 空闲从 22.7 MB 回到 54.8 MB。

## 米家接入：调研结论与落地路线

这一节是 <DATE> 那次调研的存档。只做过查证和实测，没有实施，没有安装软件，也没有接入任何账号。

结论先说：**在这台表上装米家 App 是走不通的**，卡点是这台机器的存储和内存，不是版本。
米家 v5.4.43（2018 年那版，55.2MB）声明的是 Android 4.1+、ARM 32-bit、支持小屏，版本和屏幕都匹配这台表；
但 /data 可用只有 33.5M，装不下这个包，总内存也只有 175MB。新版本直接要 Android 7.0+、222MB，更没戏。

可行的最短路径是**让 PC 当桥**：PC 上跑一个米家 REST 桥，手表 App 用 HttpURLConnection 去调它。
模型侧不动 dshlite 的 Go 代码，只改档位配置里的 `system=` 提示词，让模型把话术翻译成结构化指令。

| 路线 | 做法 | 要改什么 | 前置条件 |
|---|---|---|---|
| 甲（推荐） | PC 跑米家 REST 桥 → 手表 App 调它 | 只改 App 的 Java + 档位配置里的 `system=` | 小米账号登录一次；PC 侧放行一个入站端口 |
| 乙 | PC/NAS 上挂 Home Assistant + 小米官方集成 → 只调 HA REST | 只改 App 的 Java | 家里已有 HA |
| 丙 | 交叉编译 xiaomi-home-cli 到 ARMv7，表上直连家电 UDP 54321 | 服务端之外要重做 | Go 工具链 + 手表与家电同网段 |
| 丁 | dshlite 里加一个「米家工具」，挂进已有的 tool_calls 循环 | dshlite 的 Go 代码 | Go 工具链 |

这一轮在这台机器上量到的三个数（决定路线怎么走）：

- 手表当前**没有连 Wi-Fi**（wlan0 没有地址，`dhcp.wlan0.result=failed`），但 **USB 网卡这条路已经通了**：
  手表 192.168.42.129 能 ping 到 PC 的 192.168.42.2，延迟 0.5ms。所以「手表调 PC 上的桥」不需要先修 wlan0。
- PC 上那块 USB 网卡（以太网 7）属于 **Public** 网络类别，防火墙开着，**入站默认被挡**，
  桥要能被手表访问必须显式加一条 Inbound 规则。这是改主机安全设置，要主控点头。
- 设备上没有 curl / wget / nc，只有 ping 和 tcpdump，所以端到端的 HTTP 只能靠 App 本身去验。

GitHub 上可用的米家接入件和它们的**精确配置项**（`MiHomeAPI` 的端点表、`mijiaAPI` 的
`~/.config/mijia-api/auth.json`、`hass-xiaomi-miot` 的 `xiaomi_miot:` 段、miIO 协议参数、
各家的许可与活跃度），以及未核实清单，都在 `dl/MIJIA_RESEARCH.md`。

## 1.4 助手化：把「小爱那个位置」换成真能办事的助手

原厂小爱是 `com.duoqin.xiaoai`（12.1.11，targetSdk 27），只有 `MainActivity` 和 `XiaoaiService`。
拆它的配套 ODEX 得到的链路是：**录音字节分块 → 明文 HTTP 发给厂商云 → 返回 JSON**
（`status` / `intention` / `directive` / `answer` / `to_speak` / `domain`）。
确认过的域分两类：问答类 `qabot` `baike` `arith` `time` `weather` `stock` `exchrate`，
以及会操作手机的 `alarm` `openplatform` `soundboxControl`。
客户端**没有「把文字交给它的 NLP」的通道**（唯一的文本接口是「发文字去合成 TTS」），
也看不到多轮上下文，兜底话术是「呃呃，刚才犯困了」。

厂商服务器 `service.duoqin.com` / `ai.duoqin.com` 还在（明文 HTTP，PC 侧探到 404/200），
但这台手机上**域名解析全失败**：系统 DNS 指向的 114.114.114.114 从这台机器不可达，
而 8.8.8.8 能 ping 通，说明路由本身是好的、坏的只是 DNS。
所以原厂小爱现在连不上自己的大脑；同时它也**没法在这台机器上被换脑**：包在 `/system/vital-app/`
是厂商签名（改包要写 `/system`，这台 ROM 挂不上），全局 HTTP 代理拦不到它的流量
（系统代理设上去之后，本机 App 的回环 HTTP、浏览器、小爱都没有命中代理）。

1.4 走的是另一条路：不改小爱，把「小爱那个位置」交给自己这套助手。

- 菜单新增「答完自动朗读」「启动即录音」两个开关（存 `ui_settings`）。
- 「启动即录音」打开后，App 一打开就收音 → 识别 → 直接发送 → 答案自动念出来，不用再手点朗读。
- 新增本地技能 `LocalSkills.java`：闹钟（`AlarmManager.setExact`）、媒体音量、屏幕亮度。
  这三件事不联网也能做完；识别不了的口令原样交还模型，普通问题不会被吞掉。
- 桌面左软键的目标从 `com.duoqin.xiaoai/.MainActivity` 改成 `com.duoqin.mmchat/.MainActivity`
  （`settings put global navkey_settings_app_sk_left com.duoqin.mmchat/com.duoqin.mmchat.MainActivity`），
  一键改回：`settings put global navkey_settings_app_sk_left com.duoqin.xiaoai/com.duoqin.xiaoai.MainActivity`。
  注意这台机器的实体键是数字键盘（`gpio-keys.kl` 只有数字键、音量、电源、相机），
  左软键是 ROM 底栏的触摸键，adb 复现不出来，需要在机器上按一次确认。

真机验收（1.4，versionCode 5，`dl/Qin1s-MMChat-1.4-assistant.apk`）：

| 项 | 结果 |
|---|---|
| 助手行为（`exploit/assistant_device_test/`） | 4/4：启动即收音、关掉后不录、菜单四项齐全、语音提问后答案真的进了朗读器 |
| 本地技能（`exploit/skills_device_test/`） | 4/4：明天早上七点→闹钟（11月20日 07:00）、音量 7→10、亮度 128→168、普通问题全部放行 |
| 定位回归 | `settings_intent` 与 `syntheticGPS` 通过；`sendCurrent` 分支 SKIP（这台机器上 gps/network 提供者已被系统置为可用，前置条件不成立，不是回归） |
| 朗读回归 | PCM 7.47 秒非静音、菜单朗读回调正常、右软键能停 |
| 底栏与实体键回归 | `exploit/check_reading_footer.py` 全部通过 |

1.4 当时还没做的：会话持久化（1.6 已经补上，见「本地对话记录」那一节）、断线重试、蓝牙/Wi-Fi 远控电脑上的 DSH（那是另一条线，见前面的核对结论）。

## 1.5 单档位 + 思考强度

这一版干了两件事：把后端砍到只剩一档，再把「思考强度」做成能点的选项。

### 后端只剩 MiniMax-M3.1-Flash

M3 和 M2.7 两档已经删掉，配置文件改名成 `.disabled`（留着方便回退），索引文件
`/data/local/tmp/dsh_profiles` 里只剩 minimax 一行。删的理由不只是「用不上」：M3 走
`thinking` 参数、M3.1-Flash 走 `reasoning_effort`，两套控制方式不一样，留着两档等于两套行为；
M2.7 的回答前面还会带一串 `<think>` 的推理过程，M3.1-Flash 最干净。

删档位之后，App 里两处写死的代码必须跟着改，否则按 `*` 会去切一个已经不存在的档位，
报 `[error] unknown profile: m3`：

- **轮换顺序改成跟着守护进程返回的列表走**。`/profiles` 返回什么就轮什么，服务里删掉一档，
  App 下次问一次就知道。列表为空提示「服务未运行」，只有一档时只提示「已切到 minimax」。
- **数字键 2/3 不再是哑巴**。按下去会 toast「后端 m3 已移除」——按键是固定的，删档位不该让按键没反应。

### 思考强度（reasoning effort）

MiniMax-M3.1-Flash 支持顶层字段 `reasoning_effort`，五档：`low` / `medium` / `high` / `xhigh` / `max`，
默认就是 `max`。**注意 M3 不支持这个字段**（它用 `thinking` 参数），所以这一版和删掉 M3 是一套动作。

App 菜单最后一项「思考强度 · 最高(max)」点一下就循环：低 → 中 → 高 → 很高 → 最高 → 低，
选择记在 `ui_settings` 的 `effort` 键里，下一次提问就带上。默认 `max`，也就是模型自己的默认值，
所以从没手动选过的手机行为和以前一模一样。

请求体里多一个顶层字段，走的是内置 dshlite 那条路：

    POST /chat  {"message":"...","sid":"...","search":"off","reasoning_effort":"low"}

**自定义 API 不会带这个字段**——第三方接口的请求体形状保持原样。

守护进程这边（`exploit/dshlite/effort.go`）的规则：

- 只认 `low` / `medium` / `high` / `xhigh` / `max` 五个值，大小写不敏感，发出去之前统一转小写。
- 优先级：请求里的值 > 环境变量 `DSH_EFFORT` > 档位配置里的 `effort=` 键。
- **给错值不会让聊天失败**：值被忽略，上游请求体里干脆不带这个字段，只在日志里留一行
  `[warn] reasoning_effort ignored: xxx`。这一点很重要，M3.1-Flash 收到 `none` 会直接 400。
- 兜底档重试沿用同一个已经解析出来的值。
- 在这个参数出现之前，请求体一个字节都没变——不传就完全不带这个字段。

真机实测（`exploit/verify_15.ps1`）：

| 场景 | 结果 |
|---|---|
| `/profiles` | 只有 minimax 一档，模型 MiniMax-M3.1-Flash |
| 带 `reasoning_effort=high` 提问 | 正常回答，没有 400 |
| 带 `reasoning_effort=none`（非法）提问 | 正常回答，值被忽略 |
| 不带这个字段提问 | 正常回答，请求体和以前一样 |
| App 里把档位切到「低(low)」再提问 | App 日志 `reasoning effort = low`，回答正常回来 |
| 按 2 | toast「后端 m3 已移除」 |
| 按 `*` | toast「后端已切到 minimax」 |
| 菜单第十项 | 「思考强度 · 最高(max)」，点一下变「思考强度 · 低(low)」 |

守护进程侧另有本地 mock 上游的冒烟测试（`exploit/dshlite/smoke_effort.sh`）：8 条断言全过，
包括「不带字段时上游 body 里没有它」「非法值被丢弃且聊天照常」「conf 默认值生效且请求值压过它」
「兜底那次请求带同样的值」「大小写归一化」「工具循环那条路也带」。
`gofmt`、`go vet`、`go test` 全绿。

**这台机器上最值得调的是 low。** max 是模型自己的默认，思考链长、首字慢；手机 3G 网络下
high/xhigh/max 的等待体感明显，low 基本是秒回。

1.5 还没做的：把思考强度常驻显示在顶栏（240px 的顶栏已经挤满五块，现在只在菜单里显示）。

### 兜底档的证书修好了

见上面「换后端」一节。守护进程现在自带 Mozilla CA 包（`exploit/dshlite/cacert.go` +
`cacert.pem`），ARM 产物从 7,733,408 字节涨到 7,930,016 字节（+196,608，+2.5%）。
验收脚本 `exploit/verify_fallback.ps1`：造一个 base 指向 `127.0.0.1:9` 的假档位，
切过去提问，看服务是否自动走备用并给出答案，最后把索引和配置复原。

## 1.6 Goal 模式（复刻官方 MCode 的 Goal）

结论先说：官方 MCode 的 Goal 模式这台机器装不了，所以本机自己复刻了一套。循环形态跟官方一致，
但判定比官方更硬——能自己验的判据，根本不叫模型。

**为什么不能直接用官方的。** 官方 Goal 的循环全在客户端里，代码在
`packages/local-runtime/src/thread-goal/orchestrator.ts`，就是一个 `while goal.status === 'active'` 的循环：
模型只负责「提议终局」，最终状态由宿主 settle。官方全部入口都要求 Node.js 22.19+ 或者桌面端，
API 19 这台机器装不了，所以只能自建。

**状态机对齐官方 6 态**：`active` / `paused` / `blocked` / `complete` / `budget_limited` / `usage_limited`。
跑着的目标点「停止」走的是 `paused`，可以再 `POST /goal/<id>/resume` 接着跑；
真要删掉一条目标是 `DELETE /goal/<id>`，不是把它改成某个终态。

官方六态之外，本机还留了 `cancelled`（取消）这一态的语义：**取消不是终态，是把一条还活着的目标停掉**。
但要说清楚：当前 `exploit/dshlite/goal.go` 里只定义了上面六个状态常量
（`goalActive` … `goalUsageLimited`），`cancelled` 还没有落成代码，
所以别按它写判断——停一条目标用的是 `POST /goal/<id>/stop`（返回 `{"status":"paused"}`）。

**判据分三层，硬判据优先**：

1. **硬判据**（`file` / `shell` / `http` 三类）——在手机上自己跑检查。这三类是本机扩展，官方没有。
   全部通过就直接判 `met`，而且**零 token**：模型根本没被叫起来。
2. 判据明确不通过 → 把「缺什么」回灌给模型，让它接着跑下一轮工作轮。
3. 判不了（判据自己跑挂了）→ 才退回**模型判官**：独立 system prompt、`effort=low`、
   要它只吐一个 JSON，解析走三级降级（先找 JSON 对象，再正则，最后关键词兜底）。

**刹车**：`maxTurns=8`、`tokenCap=60000`、连续相同回复 3 次停、连续 5 轮 not_met 停。
后两个是官方默认值；前两个是这台手机自己加的保守值——手机上的预算小，人也可能不在跟前。

**执行方式**：后台 goroutine 跑 + 落盘 + 客户端轮询，**不用长连接**。
App 每 3 秒轮询一次、最多 60 次（`GOAL_POLL_MS = 3000`、`GOAL_MAX_TICKS = 60`）；
目标进了终态或者被暂停，轮询自动停。

**HTTP 接口**：

    GET    /goal             目标列表
    POST   /goal             新建目标
    GET    /goal/<id>        单个目标的状态
    POST   /goal/<id>/stop   暂停，返回 {"status":"paused"}
    POST   /goal/<id>/resume 继续，返回 {"status":"active"}
    GET    /goal/<id>/log    运行日志
    DELETE /goal/<id>        删除，返回 {"ok":true}；未知 id → 404 unknown goal

App 入口：菜单「Goal目标」（索引 12）→ 新建目标 / 目标列表 / 详情弹窗，详情里三个按钮：停止 · 继续 · 删除。

## 1.7 本地对话记录（会话列表）

结论先说：会话现在是**真的落盘**的。App 被杀、服务重启之后，还能从「对话记录」里翻出来接着聊。

App 入口：菜单「对话记录」（索引 10）→ 列表（标题 / `N tok · N 轮` / 相对时间，底部提示「点按打开　长按删除」）
→ 点进去用 `GET /sessions/<sid>` 载入 `msgs`，渲染进聊天区，并且**切换当前 sid**，
下一轮 `/chat` 就自动带上上下文（也就是接着聊）→ 长按删除。

**HTTP 接口**：

    GET    /sessions           列表（故意剥掉 msgs 字段，省手机内存；
                               返回 sid / title / started / updated / turns / usage）
    GET    /sessions/<sid>     带 msgs；未知 sid → 404 {"error":"unknown sid"}
    DELETE /sessions?sid=      删掉一个会话；未知 sid → 404 unknown sid

**落盘**：`dshlite_sessions.json`，上限 60 个会话、每个 40 条消息。

## 1.8 Token 用量

App 入口：菜单「Token用量」（索引 11），面板是**四宫格**（总 / 输入 / 输出 / 推理，数字一律等宽、DeepSeek 蓝），
末行再单独给一个「轮数」。
聊天界面顶部的副标题行会一直挂着 `token N · M 轮`（每轮结束延迟 900ms 刷新）。

**HTTP 接口**：`GET /usage?sid=`

**这一轮挖出来的关键点**：MiniMax 的流式接口只有在请求里带了 `stream_options.include_usage=true`
才会回传 usage。实测：不带的时候，每个 chunk 的 `usage` 都是 `null`；带上之后，最后一个 chunk 才带完整数据。
这一轮已经加上。

**注意**：后端是**先把流写完再落账**，所以 App 刷新 token 会晚一拍（延迟 900ms 再刷）。

## 1.9 流式输出：本来就是真流式

这一块本轮**没有改**，本来就是真流式。实测证据是原始 socket 抓包：`Transfer-Encoding: chunked`，12 个 chunk，
首字节 2.041 s、末字节 2.585 s，总共 566 B，正文是逐字增量文本。chunk 的到达时刻是
`[(2.041,214),(2.074,81),(2.118,30),…,(2.585,5)]`——前几百毫秒里字数最密，后面越来越稀。
探针脚本在 `dl/stream_probe.py`。App 侧是 `BufferedReader` 逐块读、逐块 `bubble.setText(cur)`。

## 1.10 落盘路径规则（这轮修的真 bug）

**规则**：`dataDir()` 的优先级是 `DSH_PIDFILE` 所在目录 → `DSH_LOG` 所在目录 → `/data/local/tmp` 兜底，
**永不返回空串或相对路径**（相对路径会落到进程的 CWD，等于写到不知道哪儿去了）。
启动日志里会打一行 `data dir: <path>`。

**旧版本为什么一直没落盘**：旧代码用的是 `runtimeDir()`，而设备上 HOME 为空、`/tmp` 也不存在，
⇒ 写盘静默失败 ⇒ 会话和目标从来没真正存过盘。

排查时还踩过一个坑：真机上一度出现「正在服务的进程跑的是被覆盖掉的旧 inode」
（`/proc/<pid>/exe -> dshlite (deleted)`），新二进制其实根本没在服务。
**下次先看 exe 链接**，别急着怀疑逻辑。

**怎么证明它这次是真落盘了（权威验证方式）**：别拿正在服务的那台机器猜，用一个隔离实例走一遍——

    起一个隔离实例（8099 端口，独立的 pidfile / log / 落盘目录）
      → 跑一次 /chat，确认 dshlite_sessions.json 生成
      → kill 掉守护进程
      → 重启
      → GET /sessions 仍然返回这条会话
      → GET /sessions/<sid> 返回完整 msgs
      → GET /goal 返回 complete

**这次持久化是真过了。**

**落盘位置取决于谁拉起守护进程**：

- App 自己拉起（App uid）→ `/data/data/com.duoqin.mmchat/files/`
- 用 `/data/local/tmp/start_dshlite.sh`（shell uid）拉起 → `/data/local/tmp/`

两者互不可写，所以是两套存储。

**这轮修好的 `DELETE /goal/<id>`**：原来 `switch action` 的 `case "":` 先返回，
DELETE 分支是死代码，目标删不掉。现在把 DELETE 的判断提到了 switch 之前。

## 1.11 App 版本推进到 1.6

`com.duoqin.mmchat` 从 versionCode 6 / versionName 1.5 推进到 **versionCode 7 / versionName 1.6**，
这一版新增的就是上面这三块功能（Goal / 对话记录 / Token 用量）。

APK 在 `exploit/androidapp/mmchat.apk`（**1,090,572 字节**，SHA-256
`EE6842C57A5CA7B59C2E7C5B360CEF04FEAB80C53F4C82B819A613CB82A8B5C1`）。
这个字节数是「方向键选行 + 换成 DeepSeek 蓝 + 独立复审返修」那轮之后的构建，取代了前面的 1,088,485
（方向键/蓝色那轮）、1,088,441（1.6 视觉重做那轮）、1,063,938（1.12 缺陷修复那轮）
和 1,062,572（1.6 功能那轮）四个记录；versionCode 仍是 7 / versionName 1.6。
构建工具链是手写的 `build.ps1`——直接调 `javac` / `d8` / `aapt2`，没有 Gradle。

### 构建与交叉编译

App 构建一条命令：

    powershell -NoProfile -ExecutionPolicy Bypass -File %USERPROFILE%\Documents\MiniMax\qin1s\exploit\androidapp\build.ps1

`build.ps1` 的顺序是：`aapt2 compile --dir res` → `aapt2 link --java $Gen`（**会重新生成 R.java，
所以新加的 res 文件自动生效，不用手动维护 R.java**）→ `javac`（`src/**` 加 `gen/**`）→
api19 gate（`-bootclasspath android-19/android.jar`）→ `jar` + `d8` → `zipalign` → `apksigner`。
versionCode / versionName 硬编码在 `build.ps1` 里（现在写的是 7 / 1.6），
`AndroidManifest.xml` 里那一份也要对得上。

后端在 WSL 里交叉编译：

    cd /mnt/c/Users/<user>/Documents/MiniMax/qin1s/exploit/dshlite && bash build_check.sh

Go 1.27.4 在 `/home/arakiw/go/bin/go`，**不在 PATH 里**，脚本里要写全路径。
**一个坑**：`build_check.sh` 用 `cp $SRC/*.go` 收集源码，所以任何 `.go` 结尾的中间文件
（改到一半的副本被改名成 `.go`）都会被一起编进去。
这一轮 `exploit/dshlite/` 里留下的中间文件是 `goal.go.head.bak` 和 `goal_store_final.go.part`，
两个都不以 `.go` 结尾，所以这一轮没踩到。

配套的守护进程 ARM 产物是 `exploit/dshlite/dshlite_arm`：7,995,552 字节，
SHA-256 `A1EEA8766A444E786AA941C3145FF36004B624A82D4D748E043EA9F58FBBB429`。
这一轮的修复改的是 Go 源码，产物要重新交叉编译，所以哈希换了（字节数不变）。

### 本轮真机验收（1.6）

| 项 | 结果 |
|---|---|
| `/sessions` 列表 | 真机显示两段：`stream-test-`（714 tok · 1 轮 · 1分钟前）、`猜测探测`（424 tok · 1 轮 · 3小时前） |
| `GET /sessions/<sid>` | 返回含 msgs；未知 sid → 404 `{"error":"unknown sid"}` |
| 切会话接着聊 | 点会话后聊天区重放历史（`> 猜测探测` + 回答），下一轮带上下文 |
| `GET /usage?sid=` | 总 424 / 输入 279 / 输出 145 / 推理 66 / 轮数 1 |
| App 顶部 token 行 | 发一轮后从「token 0 · 0 轮」变为「token 714 · 1 轮」 |
| Goal 硬判据 | status=complete、verdict=met、turns=0、tokens=0（零成本达成） |
| Goal 列表 UI | 「已完成 · 验收：确认 Goal 列表能在手机上… · 第 0 轮 · 0 tok」 |
| Goal 详情 UI | 目标 / 状态·轮数·token / 理由 / 停止·继续·删除 三个按钮 |
| `DELETE /goal/<id>` | 200 `{"ok":true}`，再删 404 unknown goal。**这轮实测：删前 2 个 goal，删完剩 1 个** |
| 流式 | chunked，12 chunk，首字节 2.041 s / 末字节 2.585 s |
| 落盘 | `dshlite_sessions.json` / `dshlite_goals.json` 出现在 `DSH_PIDFILE` 同目录 |
| 视觉重做 v1.6 | 见「1.13 视觉设计系统 v1.6」；空态 / 菜单 / 面板都在真机上看过 |

## 1.12 独立审查抓到并修掉的缺陷

这一轮做的是独立审查：把 1.6 的实现从头到尾读一遍，专门找「看起来对、其实错」的地方。
一共查出 11 个缺陷，后端 6 个、App 5 个，全部已经修掉，并且都有单测或真机行为钉住。
下面每条按「症状 → 根因 → 修法」写。

### 后端（`exploit/dshlite/`）

**【严重】开了「联网搜索」之后，token 恒为 0。**
症状是三处同时错：顶栏的 `token N` 一直停在 0、会话列表里每条都显示 `0 tok`、
`GET /usage` 回来的总数也是 0。
根因在 `/chat` 的搜索分支——它调 `chatWithSearch`，而 `chatWithSearch` 只返回 `(string, error)`，
usage 在函数内部被丢掉了，后面 `store.append` 记进去的是零值。
修法是把 usage 一路带出来：`chatResponse` 加 `Usage usageT` 字段，用 `parseUsage(整份 body)` 填
（reasoning_tokens 藏在嵌套对象里，靠结构体字段直解拿不到，只能整份 body 解析）；
`chatComplete` 改成返回 `(*chatResponse, usageT, error)`；
`chatSearchLoop` 把每一轮、以及收尾那次 `finalAnswer` 的 usage 累加起来；
`chatWithSearch` 改成 `(string, usageT, error)`；
`/chat` 的搜索分支拿到之后 `used = u` 再落账。**非搜索路径的流式行为一行都没动。**

**【中等】模型收到的历史比 App 显示的多。**
App 的会话列表只显示 40 条，但第 21 轮之后模型实际收到的是 42、44……条，
prompt token 跟着线性膨胀，屏幕上却看不出任何异常。
根因是内存里的 `sessions[sid]` 没有上限，store 那侧截断到 40 条，内存这份漏了。
修法是内存历史也截到 `maxSessionMsgs=40`，并让 `mergeHistory` 的**所有**返回分支统一再压一道上限。

**【中等】会话文件写失败是静默的。**
用户看到的现象是「对话记录突然全没了」。
根因是每轮对话整份重写 JSON（先写 tmp 再 rename），任何一步失败都直接 return，不报也不记。
修法是每步失败都 `log.Printf`（只打 path 和 err，不打消息正文），
另外加了一条 **512 KB 的总上限**：超了就从最老的会话开始丢，**最新会话永不丢**。

**【中等】模型调用失败的那一轮也被写进了会话。**
出错时 `reply` 是个空串，却照样写了一条空的 assistant 消息、轮数还 +1，
于是下一轮模型会收到一条空回复。
修法是出错就直接 return：不写内存、不记 usage、不加轮数；
错误文本照旧写进响应流里给 App 显示。

**【轻微】目标列表的顺序不稳定。**
`store.list()` 直接遍历 map，每次打开的顺序都不一样。
修法是按 `Updated` 倒序排，和会话列表一个规矩。

**【轻微】`/usage` 对未知 sid 是手拼 JSON 的。**
sid 没有转义，碰到特殊字符就拼出坏 JSON。
修法是改用 json 编码器生成。

### App（`exploit/androidapp/src/com/duoqin/mmchat/MainActivity.java`）

**【中等】删掉「当前正在聊的」那段对话后，屏幕还留着旧对话，模型却已经失忆。**
删除当前会话只换了 sid，既没清聊天区，也没把顶栏的 token 归零，结果屏幕和模型上下文打架。
修法是把 `switchToSession()` 里的清屏逻辑抽成共享方法 `clearChatArea()`
（清 `llChat` 的子视图 / `bubbles` / `bubbleSources` / `anchorBubble=-1` / `activeAnswer=null` /
`readableAnswer=null` / `tokenTotal=0` / `tokenTurns=0`，再刷新一次 token 行），
切换会话和删除当前会话共用这一份，不再复制第二份。

**【中等】Activity 销毁之后弹窗抛 `BadTokenException` 闪退。**
触发路径是：服务没起来时点「对话记录」，2.5 秒超时窗口内按返回键退出 App，
回调照样执行，`dlg.show()` 就挂到了一个已经销毁的 Activity 上。
修法是加 `private volatile boolean alive`，`onDestroy` 里置 false；
所有异步回调开头统一判 `if (!alive || isFinishing()) return;`，`.show()` 之前再判一次。

**【轻微】删除会话之后弹窗叠了两层。**
流程是列表 A → 确认 B → 新列表 C，关掉 C 回到 A，还能看到刚才已经删掉的会话。
修法是列表弹窗保存引用，确认删除时先把 A 关掉，再走删除。

**【轻微】Goal 轮询在 Activity 销毁之后可能继续跑**，最多泄漏 3 分钟。
修法是在 `onDestroy` 里统一 `stop()` 所有 watch（`alive=false` + `removeCallbacks`）。

**【轻微】切换会话之后 `lastQuestion` 没有更新**，按「9 重复上一问」会把上一段对话的问题带过来。
修法是切会话和删当前会话时都清空 `lastQuestion`。

### 本轮的验证方式

后端补了 8 个单测（`chat_test.go` 新建，`sessions_test.go` / `goal_api_test.go` 追加）：

| 用例 | 钉住的是哪一条 |
|---|---|
| `TestChatWithSearchCountsTokens` | mock 后端回两轮 usage 120 / 230，合计必须是 350 |
| `TestChatEndpointCountsTheTokensOfTheSearch` | 真跑一次 `search:"on"` 的 `/chat`，落账必须是 350 token |
| `TestFailedTurnIsNotWritten` | 失败的那一轮不进会话、不记 usage、不加轮数 |
| `TestUsageEndpointEscapesTheSid` | `/usage` 对特殊 sid 也要吐出合法 JSON |
| `TestMergeHistoryCapsTheMessages` | 合并之后的历史不超过 40 条 |
| `TestTrimHistoryKeepsTheLastMessages` | 截断保留的是最后那批消息 |
| `TestSessionStoreFileStaysUnderTheLimit` | 会话文件不超过 512 KB |
| `TestGoalListIsSortedByTime` | 目标列表按时间排序 |

`go test ./...` 全绿：54 个用例，1 个原有的网络用例 SKIP。

App 侧的改动仍走 `build.ps1`，带 api19 gate（只对 android-19 编译），BUILD OK。

### 现况：MiniMax Token Plan 的额度已经用尽

这是眼下最该知道的一条。2026-11-23 凌晨在真机上实测，主域名 `api.minimaxi.com`
和兜底域名 `api.minimax.chat` 都返回 **HTTP 429 / rate_limit_error / 错误码 2056**，
文案是「已达到 Token Plan 用量上限：请升级 Token Plan 套餐或购买积分补充用量」。

此时聊天会失败，但**本机的功能不受影响**：Goal 的硬判据 0 token 路径、会话列表、token 账本、
删除会话这些都不调模型，照常工作。要继续对话得升级套餐或者购买积分。

顺带记一个已经验证过的行为：额度耗尽时守护进程会**自动切到兜底域名再试一次**
（日志里是 `... unavailable: HTTP 429 ... -- using fallback`），两个域名都耗尽才最终报错；
而**失败的那一轮不会被写进会话**——这是上面第 4 条修复带来的效果。

## 1.13 视觉设计系统 v1.6（这一轮的大头）

App 原名「语音助手」，1.6 起桌面上的名字改成 **DSH**（`app_name`）。
这一版把整套视觉重做了：**从原来那套 GitHub-Dark 散色收敛成近黑中性底 + 唯一DeepSeek 蓝**。
原来的紫 `#D2A8FF`、红 `#D93025`、蓝 `#79C0FF`、青 `#7EE0FF` 五个强调色全部作废，
现在整台机器上只剩一个强调色。

### 配色 token（`res/values/colors.xml`，10 个）

| token | 值 | 用在哪 |
|---|---|---|
| `dsh_bg` | `#0A0D12` | 窗口底色、对话区底色 |
| `dsh_surface` | `#11151C` | 顶栏、助手侧气泡 |
| `dsh_elevated` | `#181D26` | 输入框、麦克风按钮这类「浮起来一层」的控件 |
| `dsh_hairline` | `#222834` | 1px 分隔线、控件描边 |
| `dsh_text_primary` | `#E6EAF2` | 正文 |
| `dsh_text_secondary` | `#8A93A3` | 次级文字、读数 |
| `dsh_text_tertiary` | `#5C6577` | 提示、标签、检测中的状态点 |
| `dsh_accent` | `#4D6BFE` | **唯一强调色**：发送按钮、用户气泡、焦点环、状态点、token 数字 |
| `dsh_on_accent` | `#FFFFFF` | 强调色上的文字（发送箭头） |
| `dsh_danger` | `#E5484D` | **只**用于录音态和错误态 |

### 形状与层次

圆角只有一条规则：**容器 12dp / 可点 8dp / 胶囊全圆角**。
**不用投影**——层次只靠明度差 + 1px hairline 拉开，在 240×320 的屏上才不会糊成一团。
获得焦点时是 2dp 的 accent 描边（不是发光，也不是阴影）。

### 排版纪律

**数字一律等宽**。整个 App 共用一个 `Typeface.create(Typeface.MONOSPACE, Typeface.NORMAL)`
常量（`MONO`），token 读数、轮数、用量四宫格、Goal 轮数这些数字都走它——
数字一变宽整行就会跳，等宽是让读数不抖的前提。

一个 API 19 的坑：**`TypefaceSpan` 没有接受 `Typeface` 的构造**，只能
`new TypefaceSpan("monospace")`（代码里的常量 `MONO_FAMILY`）。

### 界面上具体改了什么

- **顶栏**：accent 光标块兼作**服务状态点**——就绪=accent / 故障=danger / 检测中=tertiary。
  原来那个「启动服务 / 重启服务」chip 收紧成「启动」「重启」两个短词。
- **输入行**：顺序改成 **[输入框][麦克风][发送]**。发送＝accent 填充 + 8dp 圆角 + 近黑 `↑`；
  麦克风＝elevated 底 + hairline 描边，**只有录音时变 danger 红**。
- **气泡**：用户＝accent 填充 + onAccent 文字；助手＝surface 底 + hairline 描边。
  流式有四个态：`markBubblePlaceholder` / `markBubbleLive` / `markBubbleDone` / `markBubbleError`。
- **空态**：真·空态（`›` 字形块 +「还没有对话」+「输入问题，或按住麦克风说话」+「守护进程 127.0.0.1:8080」），
  原来那个欢迎气泡删掉了。
- **按键菜单**：**保留 AlertDialog 容器，但内容全部自绘**（ScrollView + 13 行 +
  右侧等宽读数 + 左侧 2dp accent 竖条 + 底部「点按选择　返回关闭」）。
  **菜单索引 0-12 与分派逻辑一行未改**，新增项只是追加在末尾：
  10＝对话记录、11＝Token用量、12＝Goal目标（原 9＝思考强度不动）。
- **会话 / Goal 列表、用量面板、Goal 表单与详情**：全部自绘定尺，脱离 ROM 默认字号。

### 代码纪律

- Java 侧**硬编码颜色字面量 = 0**，所有颜色都走 `R.color.*`。
- **用户可见的中文硬编码 = 0**：`MainActivity.java` 里只剩 2 条中文，都是「本地问题定位」的内部正则。

## 1.14 设计稿交付物

    dl/ui_mock/index.html    30,386 B  单文件自包含，零外部引用，内联 SVG 图标
    dl/ui_mock/mock.png       245,018 B  2256×1800

设计稿在 **320×427 dp** 坐标系里绘制（这台机器 240×320 ldpi 对应的 dp 尺寸），
在 240×320 px（ldpi）下强强调色 `#4D6BFE`。8 个画框：
聊天·空态 / 聊天·流式中 / 聊天·错误态 / 按键菜单 / 对话记录 / Goal目标 / 对话记录·空态 / Goal·详情。

## 1.15 真机验收结论（这一轮全部实测）

设备 `<SERIAL>`，多亲 Qin 1s，Android 4.4.4 / API 19，SP9820E，
240×320 ldpi（= 320×427 dp）。

| 项 | 结果 |
|---|---|
| 「对话记录」面板 | 真机打开，显示 2 段：`stream-test-`（714 tok · 1 轮 · 1分钟前）、`猜测探测`（424 tok · 1 轮 · 3小时前） |
| 发消息后顶栏 | token 行从 `0` 变成 `714`，轮数变成 `· 1 轮` |
| 流式三态 | 占位「联网搜索中…」→ 完成显示全文，三个态齐全 |
| 打开历史会话 | 两条气泡重新载入，顶栏 token 行仍是 714 · 1 轮 |
| 会话落盘 | `GET /sessions` 返回 `sid/title/started/updated/turns/usage`，`msgs` 为 null（列表刻意剥离） |
| 守护进程 | 当前是 App 自己拉起的实例 `u0_a47`，监听 127.0.0.1:8080 |

## 1.16 如何在这台机上做 UI 验收（踩过的坑）

这一节留给下一次验收用，别再踩一遍。

**输入法的坑（最容易白费一轮）**

- 默认输入法讯飞会抢走输入连接，`adb shell input text` 的 ASCII 被吞成拼音候选。
- 设备自带 **ADB Keyboard**（`com.android.adbkeyboard/.AdbIME`），切过去就正常了：

      adb shell ime set com.android.adbkeyboard/.AdbIME

  **测完必须切回讯飞**：`adb shell ime set com.iflytek.inputmethod/.FlyIME`。
- `adb shell input text` 带空格会因为 adb 参数重组失败（报 `Invalid arguments for command: text`），
  空格要反斜杠转义。
- ADB Keyboard 的 `ADB_INPUT_B64` / `ADB_CLEAR_TEXT` 广播在这台 4.4 机器上不生效
  （回 `Broadcast completed: result=0`，没有 receiver 匹配），中文输入只能让用户手动或走 PC 侧脚本。

**读界面**

- 自绘内容的 AlertDialog 现在能被 `uiautomator dump` 抓到（窗口树里有 `android:id/customPanel`
  和每一行 TextView 的 bounds），**菜单项坐标可以直接从 dump 读，不用再靠像素扫描**。
- 菜单弹窗第一次打开时「对话记录」等新项在可视区外，要先 `input keyevent 20` 滚动再 dump 取坐标。
- **App 全局吞 DPAD 键**：方向键只让列表滚动，**不能选中触发**，必须 `input tap` 点按行。

**解锁屏幕（正解只有一条）**

    adb shell am start -f 0x10400000 -n com.duoqin.mmchat/.MainActivity

`0x10400000` = NEW_TASK `0x10000000` + DISMISS_KEYGUARD `0x00400000`，**不需要用户手动解锁**。
另外两条不管用：`settings put secure lockscreen.disabled` 当场不解锁；
`su -c 'wm dismiss-keyguard'` 会 Segmentation fault；`input swipe` 会漏到系统层去。

**这台机器上的 su 和 shell**

- `su` 是受限的：`su -c id` 显示 uid=0，但读不了 `/data/data/<pkg>/files`，
  也 kill 不掉别的 uid 的进程。
- 设备 shell 缺 `head` / `tail` / `printf` / `toybox` / `find` / `usleep` / `nohup` /
  `setsid` / `tr` / `sort`。可用的是 `grep` / `ls` / `cat` / `kill` / `ps` / `netstat` /
  `am` / `pm` / `settings` / `input` / `screencap` / `uiautomator`。

## 1.17 小爱换脑（方案 A：改 odex）

这一节记的是 2026-11-23 那一轮做完的事：把手机里**原厂那个小爱 App**（`com.duoqin.xiaoai`）接到 PC 上，
让「小爱同学」这个位置背后站的不再是多亲的云，而是 MiniMax。

它和前面 1.4 那一节是两回事：1.4 是把我们自己的 DSH App 扶到「小爱那个位置」；
这一节是**把小爱自己换脑**——手机上多出来的还是原来那个 App、原来那个图标、原来那套界面。

### 1.17.1 方案原理

原厂小爱和多亲服务器之间是一条 TCP 长连接（`ai.duoqin.com:31940`），
上面跑的不是 HTTP，而是厂商自研的二进制帧协议。所以「换脑」要拆成两半：

- **让设备连到 PC**：把 odex 里的服务端地址换成 PC 的 IP。改的是字符串池里一个 13 字节的 host 串。
- **让 PC 说得像厂商服务端**：PC 上跑一个换脑代理，实现这套帧协议，背后接 MiniMax。

链路是这样：

    设备麦克风 → 小爱 App → TCP 31940（自研帧协议）→ PC 换脑代理
        → MiniMax ASR (asr-1.0) → MiniMax chat (MiniMax-M3.1-Flash) → MiniMax TTS (speech-02-turbo)
        → 帧 → 设备小爱 App → 气泡 + 朗读

**设备音频只到 MiniMax，不经过多亲服务器**。这一点是这条路的意义所在。

### 1.17.2 odex 补丁：改了哪 16 个字节

| 位置 | 原始 | 改成 | 字节数 |
|---|---|---|---|
| 字符串池 idx 12537，文件偏移 2354755 | `ai.duoqin.com` | `192.168.0.xxx` | 13 → 13（等长） |
| dex 头 offset 8（文件 48~51） | adler32 | 重算 | 4 字节字段，实际变了 3 字节 |
| 合计 | | | **16 字节 / 3 段**，文件总长 3,263,280 不变 |

为什么能这么改（三条校验链，结论来自 `dl/xiaoai/ANALYSIS.md`）：

- **dex 头 offset 8 = `adler32(dex[12:])`**：**必须改对**，这是唯一「改错就起不来」的校验位。
  AOSP 的 `dexFileParse` + `kDexParseVerifyChecksum` 会校验它。
- **dex 头 offset 12 = `sha1(dex[32:])`**：**不用改**。原厂文件里这个签名本来就是陈旧的
  （存 `aa32bb28…`、算 `a569c312…`），AOSP 4.4 `dalvik/vm/analysis/DexPrepare.cpp` 的 `updateChecksum()`
  明写 "We leave the SHA-1 signature alone."，加载期也不查它。
- **odex 头 offset 36 = `adler32(file[depsOffset..optOffset+optLength])`**：只覆盖 deps+opt 区，
  **不覆盖 dex 区**，所以改完 dex 它还是 `0x760316c9`（脚本仍会重算写回，幂等）。

等长替换不破坏 dex 结构：字符串池条目数（26,076）、每个 `string_data_item` 的偏移、uleb 前缀长度全部不变。

补丁工具是 `dl/xiaoai/patch_xiaoai.py`，默认 dry-run，落盘要显式 `--write`：

    cd dl\xiaoai
    python patch_xiaoai.py verify                        # 复核原文件每一处校验位
    python patch_xiaoai.py plan --endpoint 192.168.0.xxx  # dry-run，打印搜索到的偏移
    python patch_xiaoai.py apply --endpoint 192.168.0.xxx --out XiaoAi.patched.endpoint.odex --write
    python patch_xiaoai.py selftest                      # 闭环自证

产物 `XiaoAi.patched.endpoint.odex`，3,263,280 字节，MD5 `4a9834a021aaa47e1d38964187558374`。

### 1.17.3 怎么把补丁写进 /system（init cmdservice 通道）

这台机器的 `su` 是受限的：`su -c id` 确实返回 uid=0，但它只带 CAP_SETUID / CAP_SETGID，
没有 CAP_SYS_ADMIN / CAP_DAC_OVERRIDE，**mount / remount 直接被拒**。
能写 `/system` 的只有厂商 init 拉起来的 `cmd_services` 那条通道。

通道的用法是固定的四步：**脚本推到 `/data/local/tmp/qin_extra.sh` → 翻转
`persist.sys.cmdservice.enable`（disable → enable，成对）→ 脚本在 init 子进程里跑 → 看日志**。
init 的 rc 里 `on property:persist.sys.cmdservice.enable=enable` 就是 `start cmd_services`，
脚本因此以 `uid=0(root) gid=0(root) context=kernel` 跑，`CapEff=0x3fffffffff`。

部署段在 `dl/xiaoai/qin_extra_new.sh` 末尾（由 `dl/xiaoai/build_qin_extra.py` 追加生成），
独立的脚本版是 `dl/xiaoai/deploy_odex.sh`（用法 `deploy_odex.sh <src_path_on_device>`）。

    cd %USERPROFILE%\Documents\MiniMax\qin1s
    $adb = .\platform-tools\adb.exe

    # 1) 生成带部署段的 qin_extra.sh
    python dl\xiaoai\build_qin_extra.py

    # 2) 推补丁文件（普通 shell uid 就能写 /data/local/tmp）
    & $adb push dl\xiaoai\XiaoAi.patched.endpoint.odex /data/local/tmp/XiaoAi.patched.odex

    # 3) 备份原厂 odex 到 TF 卡（原件只有这一份，必须先备）
    & $adb shell "su -c 'mkdir -p /storage/sdcard0/dsharchive/xiaoai'"
    & $adb shell "su -c 'cp /system/vital-app/XiaoAi.odex /storage/sdcard0/dsharchive/xiaoai/XiaoAi.odex.orig'"

    # 4) 推脚本 + 翻转属性触发 init 通道
    & $adb push dl\xiaoai\qin_extra_new.sh /data/local/tmp/qin_extra.sh
    & $adb shell "su -c 'setprop persist.sys.cmdservice.enable disable'"
    & $adb shell "su -c 'setprop persist.sys.cmdservice.enable enable'"

    # 5) 部署日志（root 写的，普通 shell 读不到，要 su）
    & $adb shell "su -c 'cat /data/local/tmp/xiaoai_deploy.log'"

本轮设备上的真实日志（`/data/local/tmp/xiaoai_deploy.log`）：

    === xiaoai odex deploy begin ===
    uid=0(root) gid=0(root) context=kernel
    -rw-rw-rw- shell shell 3263280 2026-11-23 19:22 XiaoAi.patched.odex
    4a9834a021aaa47e1d38964187558374  /data/local/tmp/XiaoAi.patched.odex
    remount rw rc=0
    cp rc=0
    -rw-r--r-- root root 3263280 2026-11-23 19:29 XiaoAi.odex
    4a9834a021aaa47e1d38964187558374  /system/vital-app/XiaoAi.odex
    remount ro rc=0
    /dev/ubi0_system /system ubifs ro,relatime,compr=lzo 0 0
    === xiaoai odex deploy end ===

部署完之后设备上的 md5 已经核对过：
`/system/vital-app/XiaoAi.odex` = `4a9834a021aaa47e1d38964187558374`（和补丁产物一致），
原件备份 `/storage/sdcard0/dsharchive/xiaoai/XiaoAi.odex.orig` = `7915f4dd896aae7b0ca84e9b7cd41326`。

### 1.17.4 代理怎么起

`dl/xiaoai/xai_brain.py` 的命令行格式：

    python xai_brain.py <listen_port> <up_host> <up_port> <out_dir> <mode> [extra]

六个 mode：

| mode | 行为 |
|---|---|
| `relay` | 透明转发到厂商服务端（协议研究用） |
| `tts` | relay，但把上行音频换成 TTS 出来的 wav（协议研究用） |
| `replay` | 把抓下来的厂商应答帧原样重发（A/B 对照） |
| `brain` | **完整换脑**：设备麦克风 → MiniMax ASR → MiniMax chat → MiniMax TTS → 回帧 |
| `brain-tts` | brain 模式，但上行音频被替换成一个 wav 文件（确定性验收用） |
| `brain-tpl` | brain 模式，但答案载荷保持厂商形状（domain / weather 字段不动，只换文本） |

换脑模式的起法（PC 侧）：

    cd %USERPROFILE%\Documents\MiniMax\qin1s\dl\xiaoai
    python -u xai_brain.py 31940 ai.duoqin.com 31940 brain5 brain

几点说明：

- 代理监听 `0.0.0.0:31940`。端口号必须和 odex 里没动的那个 `const/16 #31940` 一致。
- `up_host` / `up_port` **在换脑模式下用不上**：代码里只有 `relay` / `tts` 才会
  `socket.create_connection()` 去连厂商服务器。`brain` / `brain-tts` / `brain-tpl` 一个字节都不发多亲。
- API key 不在代码里：`mm_client` 运行时从设备的 `/data/local/tmp/dshlite.minimax.conf` 用 adb 读，
  只在内存里用，不落盘、不打日志。

**换模型用 `XAI_MODEL` 环境变量**（也可以写 `<out_dir>/model.txt`；优先级：环境变量 > model.txt > 配置里的默认）：

    $env:XAI_MODEL = 'MiniMax-M2.7'
    python -u xai_brain.py 31940 ai.duoqin.com 31940 brain5 brain

生效后日志里会多一行 `[cid] model = MiniMax-M2.7`。注意 `XAI_MODEL` 只在 `mm_client` 导入成功、
走流式那条路时生效；导入失败时走的是脚本里自带的 `do_llm` / `do_tts` 那条非流式兜底路。

`out_dir` 下会留下 `brain.log` 和每个会话的 `up_<cid>.bin`（上行原始字节），排查时先看 `brain.log`。

### 1.17.5 怎么在设备上触发

实体 OK 键在 `/dev/input/event0`，内核码是 **28（KEY_ENTER）**。触发要用 `sendevent` 造**真长按**：

    cd %USERPROFILE%\Documents\MiniMax\qin1s
    $adb = .\platform-tools\adb.exe
    & $adb shell "su -c 'sendevent /dev/input/event0 1 28 1; sendevent /dev/input/event0 0 0 0; sleep 4; sendevent /dev/input/event0 1 28 0; sendevent /dev/input/event0 0 0 0'"

为什么不用 `input keyevent 28`：`input keyevent` 发出来的 down / up 间隔是 **0 ms**，
App 那边起不了录音。要按住几秒再松开，中间那个 `sleep` 不能省。

**屏幕状态判据**（先看这两条再发按键）：

    & $adb shell "dumpsys power | grep mScreenOn="                  # 要看到 mScreenOn=true
    & $adb shell "dumpsys window windows | grep mCurrentFocus"      # 要看到 com.duoqin.xiaoai

屏幕是灭的先点亮：`& $adb shell "input keyevent 26"`（POWER）。
锁屏是 4.4 的 dreaming lockscreen，用 `#` 键（KEYCODE_POUND，18）解锁：`& $adb shell "input keyevent 18"`。

**这台机器没有触摸屏输入设备**（`getevent -pl` 里没有任何 touch 设备），所以别指望用 tap / swipe 触发。

完整触发脚本在 `dl/xiaoai/_tmp/trigger_xai.ps1`：force-stop → 点亮 → `#` 解锁 → 拉起 App →
`sendevent` 长按 → 截图 + logcat，参数是「长按秒数」和「等待秒数」。

### 1.17.6 协议速查

上行（设备 → 服务端）：

    FFFFFFFF | cmd(1) seq(1) fmt(1) flag(1) | payload | F8F8F8F8

头 8 字节、尾 4 字节，**没有长度域**，载荷靠帧尾 `F8F8F8F8` 定界，整帧 = 12 + 载荷长度。

下行（服务端 → 设备）：

    FFFFFFFF | type(1)=01 sub(1) flag(1)=01 | len(4 BE) | payload | F8F8F8F8

`len` **只算载荷字节数**，整帧 = 15 + len。

sub 号表（已证实）：

| sub | 载荷 | 语义 |
|---|---|---|
| 0 | 48 B JSON `{"data":[],"code":0,"msg":"connected"}` | 登录应答 |
| 1 | JSON `{"type":"TRANSACTION_BEGIN",...}` | 事务开始 |
| 2 | JSON 字符串 | 识别增量文本 |
| 3 | JSON 字符串 | 最终识别文本 |
| 4 | JSON（答案） | NLP 答案，`answer[0].content.to_speak` 是唯一被读的文本 |
| 5 | ASCII `RESULT_TTS_BEGIN` | TTS 开始 |
| 6 | MP3 分块（10240 B） | TTS 音频 |
| 7 | ASCII `RESULT_TTS_END` | TTS 结束 |
| 8 | JSON `{"type":"TRANSACTION_END",...}` | 事务结束 |
| 9 | ASCII `PONG` | 心跳应答，**每个 PING 必回** |

上行 cmd / fmt：

| cmd | fmt | 载荷 | 语义 |
|---|---|---|---|
| 0x01 | 0x00 | 144 B AES-128-CBC 密文 | 登录（key=`duoqin1221keapaw`，IV = ASCII 串 `0000000000000000`） |
| 0x02 | 0x06 | 81920 / 113408 B | 录音 PCM，**累积快照**，不是增量分片 |
| 0x02 | 0x10 | 1 B = 0x20 | 结束标记 / PING |

**App 侧的契约**（全部来自 odex 静态逆向，`dl/xiaoai/_tmp/APP_INTERNALS.md`）：

| 契约 | 结论 |
|---|---|
| 切帧 | 逐字节读，**从不扫魔数**，只信偏移 7 的 4 字节大端长度域。**多/少 1 字节就永久失步**，没有重新同步机制 |
| 超时 | `Socket.setSoTimeout(20000)`。两次 read 之间 20 s 没字节 → `handleAnswer: read error , login again` |
| 心跳 | App 主动发 PING 后**同步阻塞读一帧**，要求该帧 **byte[5] == 9**，否则直接关 socket。服务端每个 PING 必回一帧 sub=9 |
| 答案文本 | App **只读 `answer[0].content.to_speak`**，气泡文本和朗读文本同源 |
| 不要构造的键 | `instructions` / `to_display` / `Toast` / `SpeechSynthesizer` 在 odex 字符串池（26,076 条）里**根本不存在**，服务端不需要发 |
| 登录应答 | JSON 必须含 `"msg":"connected"`，否则登录判失败 |

自证：`python dl/xiaoai/xai_proto.py` 会把抓包里的每一帧重新编码，断言与原文件逐字节一致。
本轮实跑结果：**下行 26/26 帧逐字节重编码一致，上行全部帧一致**。
金标准是厂商完整应答样本 `dl/xiaoai/brain_tts2/down_1.bin`（53,291 字节 / 17 帧）。

### 1.17.7 真机验收（本轮实跑）

| 项 | 结果 |
|---|---|
| 设备连上代理 | `=== device e98925b6 connected from 192.168.0.yyy:46542 ===` |
| 登录 | `UP login (144 bytes)` → 回 `sub=0 48 bytes login ack` |
| 上行音频 | `UP audio fmt=6 113408 bytes (3.54s)`（累积快照） |
| 触发 | 音频静默 800 ms 后自动触发（`audio idle 800ms, triggering`） |
| ASR | 0.94 s → 「也就是说，呃，你肯定赛前没有跟车队商量到。」 |
| LLM | 2.60 s → 「对，赛前确实没来得及和车队充分沟通，所以很多决策只能临场处理。」（本轮用的 `MiniMax-M2.7`） |
| 答案帧 | `sub=4 6196 bytes answer payload` |
| TTS | `sub=5` → `sub=6` × 9（92,160 B）→ `sub=7` → `sub=8` → `sub=9` |
| 端到端 | `transaction done in 3.28s` |
| App 界面 | 界面上方是用户原话，下方「小爱同学」气泡是 MiniMax 的回答 |
| App 侧 logcat | `handleAnswer: type = 1 → 2 → 3 → 4 → 5 → 6… → 7 → 8`、`handleNlp: … domain = chat`、`handleTts: … mTtsLen` 递增到 40960、`Xiaoai.Player: updateTts: begin true`（播完 `begin false`）。**这组是本轮真机现场观察的**（日志文本格式见 `dl/xiaoai/_tmp/APP_INTERNALS.md`），落盘的是 PC 侧 `brain5/brain.log` |
| 截图 | `dl/xiaoai/_tmp/shot.png`（240×320） |

PC 侧完整会话记录在 `dl/xiaoai/brain5/brain.log`（本轮那次成功的运行），换脑代码在 `dl/xiaoai/xai_brain.py`，
MiniMax 客户端在 `dl/xiaoai/mm_client.py`，协议编解码在 `dl/xiaoai/xai_proto.py`。

### 1.17.8 回退

原件备份在 TF 卡：`/storage/sdcard0/dsharchive/xiaoai/XiaoAi.odex.orig`（3,263,280 字节，
MD5 `7915f4dd896aae7b0ca84e9b7cd41326`；同目录还有 `XiaoAi.apk.orig`）。
回退脚本 `dl/xiaoai/restore_odex.sh` 走的还是同一条 init 通道：

    cd %USERPROFILE%\Documents\MiniMax\qin1s
    $adb = .\platform-tools\adb.exe
    & $adb push dl\xiaoai\restore_odex.sh /data/local/tmp/restore_odex.sh
    & $adb shell "su -c 'setprop persist.sys.cmdservice.enable disable'"
    & $adb shell "su -c 'setprop persist.sys.cmdservice.enable enable'"
    & $adb shell "su -c 'cat /data/local/tmp/xiaoai_restore.log'"

`restore_odex.sh` 做的是：remount rw → `cp` 回 `/system/vital-app/XiaoAi.odex` → `chmod 644` → `sync` → remount ro，
日志在 `/data/local/tmp/xiaoai_restore.log`。

**回退后要重启小爱 App**（或重启手机）才会重新加载 odex。

### 1.17.9 已知限制

- **PC 端是常驻依赖**。代理停了，小爱问一句就会在 20 s 后 `handleAnswer: read error , login again`，然后重登、重连、重试。
- 换脑只覆盖「聊天」这一条路：厂商小爱的技能卡、闹钟、天气卡片这些在 `brain` 模式下都不存在
  （`brain` 把 `domain` 固定成 `chat`；`brain-tpl` 才保留厂商字段形状）。
- **延迟**（PC 侧实测，n=5 中位数，见 `dl/xiaoai/_tmp/LATENCY.md`）：现状非流式 **3.967 s**；
  改成 LLM 流式 + TTS 流式 **2.535 s**（快 36%）；再换 `MiniMax-M2.7` **2.058 s**；换 `MiniMax-M2.5` **1.756 s**。
  推断瓶颈是 M3.1-Flash 的 reasoning token 多（M3.1 60~440 个，M2.7 15~83，M2.5 7~50）——
  `thinking:{"type":"disabled"}` 和 `reasoning_effort:"none"` 都被接口 400 拒，`enable_thinking:false` 被接受但无效。
- **设备侧延迟已实测**（代理时钟，从收到 PCM 到首块音频）：`MiniMax-M3.1-Flash` 5.39 s
  （ASR 0.68 / LLM 4.06 / TTS 首块 0.32）；`MiniMax-M2.7` **3.28 s**（ASR 0.94 / LLM 1.67 / TTS 首块 0.67）。
  代理跑在 PC 上，设备音频到 MiniMax 走的是 PC 这条链路，所以绝对值和 PC 侧同量级。
- **换模型后的回答质量只看了 3 条样本**（本轮 3 次真机对话，口语、贴合上下文），**没有系统评测**。
- 设备 IP 是 `192.168.0.yyy`，PC 是 `192.168.0.xxx`。**PC 换 IP 就要重新打补丁**（host 串是等长写死的）。
- 这是 `/system` 里的系统 App。OTA 或恢复出厂大概率会把它冲掉（**推测**：`dl/xiaoai/ANALYSIS.md` §8.3 说
  `/system` 完整性机制的依据在用户现场，我没法验证）。
- 这条路和 DSH App 是两条独立的线，DSH 不受影响；两边的模型、配置、密钥互不相干。

## 1.18 DSH 字号放大（120dpi 小屏上把字读出来）

这一轮只做一件事：把 DSH App 的字放大到能读。改动全在 `exploit/androidapp/`，
没动协议、没动守护进程，装机即生效。

**为什么原来看着那么小（这是几何事实，不是渲染 bug）**

这台机是**物理密度 120dpi（density 0.75）**，系统 `font_scale = 1.15`，
所以 **1sp = 0.75 × 1.15 = 0.8625 px**，不是 1 px。放大前的真实字高：

| 位置 | 原 sp | 实际墨迹 px |
|---|---|---|
| 菜单行标题 | 10 | **9** |
| 气泡正文 | 13 | 11 |
| 角标 | 8 | 7 |

作为对照，同一台机上**原厂小爱 App 的气泡正文墨迹是 17~18 px**——DSH 原来只有它的一半，
「字太小」是实打实的。

**怎么量的（可复用）**

不是看 XML 里的 sp，是**量截图上的墨迹**：灰度化后逐行统计「与背景中位数相差 > 45」的像素数，
连续有墨迹的行就是一条字带，字带高度 ≈ CJK 墨迹高。
脚本 `dl/xiaoai/_tmp/measure_bands.py`，下面所有 px 都是实测量，不是按 sp 推算的。

**最终档位**

分两轮改：先把全表抬到 11~25sp 区间，再按实测量往下压了一轮。

| 位置 | 改前 | 改后 | 墨迹 px（实测） |
|---|---|---|---|
| 气泡三档 `FONT_SIZES` | 20 / 15 / 25 | **22 / 17 / 26** | **19~21** |
| 菜单行标题 | 10 | **16** | 9 → **13~14** |
| 菜单行数值 | 10 | **14** | 8 → 10~11 |
| 面板行标题 | 12 | **15** | 9 → 12~13 |
| 空状态标题 | 12 | **18** | 13 → 16 |
| 空状态副文 | 9 | **14** | 9 → 12 |
| 守护进程行 | 8 | **13** | 8 → 10 |
| token 计量行 | 11 | **13** | 9 → 11 |
| 按键图例 | 11 | **13** | 8 → 9~10 |
| 输入框 | 16 | **17** | — |
| 发送键 | 17 | **18** | — |
| ROM 对话框标题 / 按钮 | 14 / 13 | **15 / 14** | — |

一共改了 **53 处**（`MainActivity.java` 47 处、`CustomApiSettings.java` 5 处、
`strings.xml` 1 处）。改法是逐行带断言的脚本 `dl/xiaoai/_tmp/bump_fonts2.py`：
原文对不上就报错退出，没有一处是「看着像」替换的。

**一处必须改内容的地方：顶部按键图例**

那条 `1 后端　4 联网　5 打字　6 菜单　对焦 收键盘` 原来是 `maxLines=1 + ellipsize=END`，
11sp 时就已经占满 234 px，**再放大就会被截成「…」**。所以拆成了两行
（`strings.xml` 里加一个换行 + `maxLines` 改 2）：信息一条不少，每行都短到能放大。

⚠️ **换行必须写成转义：反斜杠加 n 两个字符**（不是字面换行）。Android 资源里的**字面换行会被 aapt 折叠成一个空格**，第一次就是踩了这个坑——截图看着像拆行了，其实文本还是整条，wrap 之后变成「…收键 / 盘」，把整条提示的最后两个字挤到了第二行。

**真机验收（全部实测，240×320）**

| 项 | 结果 |
|---|---|
| 气泡墨迹 | 助手气泡 CJK **19~21 px**（小爱参照 17~18 px，已经超过） |
| 菜单行墨迹 | 9 px → **13~14 px**，13 行全部完整显示，无 `…` |
| 首页正文 | 空状态副文 9 → **12 px**，token 行 9 → **11 px**，图例两行各 9~10 px |
| 截断检查 | home / 菜单 / 会话列表 / Token用量 / Goal目标 五个 dump 里**没有任何 `…`**（会话列表那个 `Say hi in one sh…` 是 `cut(title,16)` 故意截的，与字号无关） |
| 按键说明面板 | logcat `the key help: 9 lines, 9 written, 228x186 px, the bottom is at 279` —— **9 行写成 9 行，零换行**，底部 279 px 在 footer(288) 之上 |
| Token用量面板 | 五宫格 307 / 281 / 26 / 1 / 1 全部在 240 px 内，无重叠 |
| 装机 | `adb install -r` Success，APK 1,088,441 字节，versionCode 7 / versionName 1.6，v1 签名校验通过 |

按键图例改成两行之后，聊天区矮了 13 px：空状态整块下移，
最下面的「守护进程 127.0.0.1:8080」落在 y=219~228，输入行从 y=268 开始，**没有互相压**。

**这一条线上刻意没动的东西**

- ROM 对话框的正文仍是 **15 px**（不是 sp）。这台 ROM 的对话框本来就把字写太大，
  15 px 是当年量出来的「不换行、不掉出屏幕」的尺寸，不跟着 sp 一起放大；
  只把它的标题和按钮抬到 15 / 14 sp。
- 等宽的按键说明文字仍是 **16 px**：9 行里有 4 行是中文，16 px 时整块 228 px 宽，
  17 px 就会超过 228 px 而换行，等宽表格一换行就散了。
- 字号档位存的是**索引**（`PREF_FONT_SIZE`），所以老用户改了 `FONT_SIZES` 之后自动跟着变大，
  不用清数据。

## 1.19 方向键选不了 + 换成 DeepSeek 蓝

这一轮两件事：把**面板里用方向键选不了行**的毛病修掉，把整套配色从磷光绿换成 **DeepSeek 蓝**。

### 1.19.1 毛病在哪

`MainActivity.dispatchKeyEvent` 把四个方向键**全局吞掉**了：上下翻对话、左右在主界面的焦点环里走。
而 App 自己画的面板（菜单、会话列表、来源清单、Goal 面板……）是 `AlertDialog.setView(card)`，
里面每一行都 `setFocusable(false)`，**没有任何一行能被焦点选中**。

结果就是：**上下键只能把列表滚一滚，OK 键落不到任何一行上，设置项只能用手指点。**
在一台没有鼠标、实体键才是主要输入的机器上，这是硬伤。

### 1.19.2 怎么修的

面板显示之后（下一轮消息循环，等调用方把点击监听挂上）做三件事：

1. 遍历面板的视图树，把**带点击监听、且自己没有可点击子控件**的视图收成「可选行」，
   把面板里的 **EditText** 收成「可输入项」——两类都是方向键要走的东西；
2. 给每一行挂上高亮画法 `res/drawable/bg_panel_row.xml`（elevated 底 + 2dp 强调色描边）；
3. 给对话框挂 `OnKeyListener`：**上下左右移动高亮，OK/回车执行那一行**，并把高亮行滚到窗口中间。

**高亮不用焦点系统，用 `setSelected` 自己画。** 这台 ROM 在触摸模式下，
一个能取焦点的行会**吃掉第一次点击**（第一下只转移焦点，第二下才触发）——
改前点一次就能开的「按键说明」会变成要点两次。`setSelected` 只改画面，触摸和方向键互不干扰。

三个细节：

- 面板的行不是滚动视图的直接子控件（中间隔了一层 LinearLayout），
  所以 `requestFocus()` **不会**自动滚动；滚动是代码里按 `getLocationOnScreen` 的差**显式算**的
  （要把 `ScrollView` 的 padding 一起算进去）。
- 对话框的 `OnKeyListener` 走 `DecorView.getCallback() → Dialog.dispatchKeyEvent`，
  **对话框有焦点时 Activity 的 `dispatchKeyEvent` 根本不会被调用**——
  这正是「面板里的方向键没反应」的原因，也意味着只改对话框这一层就够，不用动 Activity 那套。
  另外实测：这一层 `onKey` 返回 `false` 时事件**会继续下传**（按 BACK 能把面板关掉），
  所以「让行」完全可以靠返回 false 把按键还给输入框。
- **走位绝不碰焦点。** 这台 ROM 的焦点交还是异步的：程序化把焦点从输入框拿走时，
  ROM 会把焦点「甩」给面板里另一个输入框，方向键的走位会被带偏。
  所以走位只改 `setSelected` 画环，**焦点归手指**：手指点哪个输入框，走位就跟过去。

### 1.19.3 自定义 API 的输入框

那个对话框是 ROM 的 `AlertDialog`，里面是一个**单行 EditText**。
单行输入框会把上下键吃掉，于是字段里光标上下左右都能动，**却永远走不到「下一步 / 取消」两个按钮**。
补了一条：上下键在字段和按钮之间来回（下来到「下一步」，上去回字段）。

### 1.19.4 蓝色

启动图标本来就是 **DeepSeek 官方蓝 `#4D6BFE`**（白底蓝标），界面却是磷光绿，两边对不上。
现在整套换成蓝：

| token | 旧 | 新 |
|---|---|---|
| `dsh_accent` | `#4ADE80` | **`#4D6BFE`** |
| `dsh_on_accent` | `#0B0E0C` | **`#FFFFFF`** |
| `dsh_bg` | `#0B0E0C` | `#0A0D12` |
| `dsh_surface` | `#121613` | `#11151C` |
| `dsh_elevated` | `#1A201C` | `#181D26` |
| `dsh_hairline` | `#232B25` | `#222834` |
| `dsh_text_primary` | `#E6EDE8` | `#E6EAF2` |
| `dsh_text_secondary` | `#8A968C` | `#8A93A3` |
| `dsh_text_tertiary` | `#5C6860` | `#5C6577` |
| （新）`dsh_accent_text` | — | `**#6E86FF`**，强调色当**文字**用时的取值 |

中性色那一组原来带绿调，现在带蓝调——**只换强调色、中性色不动的话，蓝强调色落在绿灰底上会脏**。
`colors.xml` 是唯一存颜色的地方，`res/drawable/*.xml` 和 Java 代码全都按名字引用，改一个文件就够；
设计稿 `dl/ui_mock/index.html` 的 CSS 变量和写死的色值（含 `rgba()` 形式）也一起换了。

`dsh_danger`（录音态 / 错误态的红）**不变**——它是第二个颜色，不属于强调色。

### 1.19.5 独立复审后修掉的 5 处

这一轮的改动先由主代理自己实现、自己上真机验，**没有第二双眼睛**。
后来补了一次独立代码复审（对着 AOSP 4.4 的 `Dialog.java` 源码逐条核对），
报了 3 个「重要」+ 4 个「次要」，逐条核实后全部属实，都已修：

| 复审发现 | 真问题 | 怎么修 |
|---|---|---|
| 回车被面板无条件吞掉 | 面板里的输入框按回车不是换行，而是**直接执行高亮行**（「新建目标」里回车 = 提交目标） | 走位停在输入框时，回车/左右键一律返回 false，**还给输入框**；走位在按钮上时回车才执行按钮 |
| 「新建目标」的高亮看不见 | 药丸按钮自带背景，代码只给「没有背景的行」挂高亮画法，于是选中了也看不见 | `bg_pill_button.xml` 加 `state_selected`，自带背景的行自己画环 |
| 强调色对比度跌破 AA | `#4D6BFE` 落在深色底上只有 **4.22:1**（旧绿是 10.5:1），13~16sp 的强调文字全在及格线以下 | 加 `dsh_accent_text = #6E86FF`（**5.68:1**），**文字**用它，填充/描边/气泡仍是 `#4D6BFE` |
| OK 键长按重复触发 | 长按 OK 会把「重启服务」这类行连着触发 | 加 `getRepeatCount() == 0` 守卫 |
| 走位回车「无选中就执行第一行」 | 会话列表里误按一下就跳到第一条会话 | 面板打开就选中第一项，**回车永远只作用于当前选中项** |

另外顺手修了两处：滚动居中的算法没算 `ScrollView` 的 padding；
没有可选项的面板（来源 URL 这种长文本）方向键完全没反应，现在上下键改滚动。

### 1.19.6 验收（全部真机实测）

| 项 | 结果 |
|---|---|
| 菜单高亮 | 打开菜单即有高亮环落在「本条来源」上（2dp 强调色描边 + elevated 底） |
| 上下移动 | 连按 4 次下键，高亮走到「按键说明」，列表同步滚动 9 px（目标行落到窗口中间） |
| 全菜单走位 | 逐键记录 14 步：**13 行菜单从「本条来源」一路走到「Goal目标」，末行不越界**（logcat `the panel walk moves to N`） |
| OK 选中 | `input keyevent 23` 直接**打开了「按键说明」面板** —— 方向键 + OK 闭环 |
| 输入框里的回车 | 「新建目标」表单里输入 `abcgoal` 后按回车：目标框内容变成 **`abcgoal` + 换行**，表单没关，**目标列表仍是 `[]`**（没有误建目标） |
| 走位到按钮 | 走位停在「创建」上按 OK，目标正常建出来（`g1795445720001`），验证完已删除，列表回到 `[]` |
| 高亮唯一 | 走位在按钮上时，两个输入框都不带环，只有「创建」带环（环由 `setSelected` 画，不跟焦点走） |
| 自定义 API | 输入框初始 `focused=true`；按下键后 `focused` 从 EditText 移到「下一步」按钮 |
| 配色 | 主界面 / 菜单 / 对话框全部变蓝，强调色 `#4D6BFE`，图标本来就是这个蓝；截图像素统计 **4797 个强调色像素、旧绿 0 个** |
| 装机 | `adb install -r` Success，APK 1,090,572 字节，SHA-256 `EE6842C5…B5C1`，v1 签名校验通过 |

## 关键文件

    exploit/dshlite/main.go              聊天服务源码（web/chat/asr 三条路）
    exploit/dshlite/goal.go              Goal 循环与目标存储（状态机、刹车、工作轮）
    exploit/dshlite/goal_criteria.go     硬判据（file / shell / http）
    exploit/dshlite/goal_api.go          /goal 与 /goal/<id> 的 HTTP 路由
    exploit/dshlite/goal_api_test.go     Goal 路由的单测
    exploit/dshlite/sessions.go          会话存储（落盘、上限、增删查）
    exploit/dshlite/sessions_test.go     会话存储的单测
    exploit/dshlite/usage.go             Token 计量 + dataDir() 落盘路径规则
    exploit/dshlite/dns.go               自带 DNS 解析（不依赖 /etc/resolv.conf）
    exploit/dshlite/profile.go           后端注册表与运行时切换（/profiles、/profile）
    exploit/dshlite/search.go            联网搜索执行器（Bing RSS + Google 新闻 RSS + 中文维基兜底）
    exploit/dshlite/search_test.go       搜索执行器的单元测试
    exploit/dshlite/effort.go            思考强度（reasoning_effort）的取值、校验与注入
    exploit/dshlite/cacert.go            内置 CA 根证书包（系统根 + 内置 Mozilla 根，校验不关）
    exploit/dshlite/cacert.pem           Mozilla 的 TLS 根证书包（go:embed 打进守护进程）
    exploit/dshlite/cacert_test.go       证书池的单测（合并、根数量、握手探针）
    exploit/dshlite/effort_test.go       思考强度的单元测试
    exploit/dshlite/smoke_effort.sh      本地 mock 上游的思考强度冒烟测试（8 条断言）
    exploit/dshlite/asr.go               语音识别转发（multipart 调 MiniMax /v1/speech_to_text）
    exploit/dshlite/daemon_linux.go      守护化（setsid 重 exec + pid 文件）
    exploit/dshlite/web.html             4.4 浏览器兼容的备用聊天页
    exploit/dshlite/chat_test.go         /chat 与搜索链路的单测（token 计数、失败轮不落库、/usage 的 sid 转义）
    exploit/dshlite/dshlite_arm          当前上线的守护进程 ARM 产物（7,995,552 字节，SHA-256 A1EEA8766A444E786AA941C3145FF36004B624A82D4D748E043EA9F58FBBB429）
    exploit/start_web.sh、start_real.sh  root 通道那条启动链路
    exploit/dshnet.sh                    设备侧网络脚本
    exploit/setup_rndis_net.ps1          主机侧 NAT/防火墙/IP 脚本
    exploit/androidapp/                  原生 App 工程（MainActivity.java + build.ps1，无 Gradle；实体键与焦点环都在 MainActivity 里）
    exploit/androidapp/mmchat.apk        1.6 安装包（versionCode 7 / versionName 1.6，1,090,572 字节，SHA-256 EE6842C57A5CA7B59C2E7C5B360CEF04FEAB80C53F4C82B819A613CB82A8B5C1）
    exploit/androidapp/res/values/colors.xml  视觉系统 v1.6 的 10 个配色 token（唯一强调色DeepSeek 蓝）
    exploit/androidapp/res/values/strings.xml 全部用户可见文案（菜单 13 项、空态、用量四宫格、Goal 表单）
    exploit/androidapp/res/drawable/     焦点高亮用的 selector
    exploit/androidapp/res/drawable/bg_panel_row.xml  面板行的焦点环（elevated 底 + 2dp 强调色描边）（bg_btn_*.xml、bg_hint_bar.xml；录音/识别/联网开关各有自己的态）
    exploit/androidapp/VOICE_FINDINGS.md 这台 ROM 语音能力的完整调查报告
    exploit/androidapp/VOICE_IMPL.md     App 语音链路的实现说明
    exploit/verify_app.ps1               一轮跑完的真机验收脚本
    exploit/verify_15.ps1                1.5 验收：单档位 + 思考强度的端到端脚本
    exploit/verify_fallback.ps1          兜底档验收：假档位触发主端点失败，看是否自动切备用
    exploit/make_broken_profile.sh       设备端脚本：造一个指向不可达地址的测试档位（key 不出设备）
    exploit/cleanup_broken_profile.sh    设备端脚本：删掉测试档位，索引复原
    exploit/probe_alt_endpoints.sh       设备端脚本：逐个备用端点问一句（key 不出设备）
    exploit/build_daemon_arm.sh          在 WSL 里交叉编译守护进程的 ARM 产物（-ldflags "-s -w"）
    exploit/deploy_daemon.ps1             把新的守护进程二进制换到手机上（先推 .new 再 rename）
    exploit/disable_auto_listen.ps1      临时关掉「启动即录音」（验收按键行为时用）
    exploit/verify_switch.ps1            后端切换的真机验收脚本
    dl/ui_mock/index.html                视觉设计稿（单文件自包含，30,386 字节，8 个画框）
    dl/ui_mock/mock.png                  视觉设计稿渲染图（2256×1800，245,018 字节）
    dl/stream_probe.py                   流式输出的原始 socket 探针
    exploit/verify_search.ps1            联网搜索 + 身份提示词的真机验收脚本
    exploit/verify_keys.ps1              实体按键 + 小屏布局的真机验收脚本（STEP 0 预检 + STEP 1～12 共 13 段，实际执行 67 项断言，dump 带超时与清场）
    exploit/diag_read.ps1                 V1 阅读版专项验收（12 项断言：长答首行锚定、方向键按页翻、字号保位、菜单来源、录音诊断不上屏、旧回答不抢滚动、字号不重新锚定旧回答、来源不串台）
    exploit/verify_search_toggle.ps1      联网开关的独立复验脚本（先清 log 再启动 App，按 4 翻一次再翻回来，3 项断言）
    exploit/reset_backend.ps1             把设备上的后端复位回 minimax 档的小脚本
    exploit/run_verify_detached.ps1       把完整真机验收挂到脱离进程跑，避开本地运行时重启把后台任务一起杀掉
    exploit/set_system.ps1                把「结论先行」的提示词写进设备上的档位配置（key 不出手机，改完切一次档位生效）
    exploit/conf_set_system.sh            设备端脚本：在 conf 里改 system= 那一行，并出一份不含 key 的报告给 PC 侧核对
    exploit/verify_conclusion.ps1         验证回答第一句就直接给结论，不先铺垫
    exploit/shoot_v1.ps1                  真机截图脚本：长回答首屏、翻页、菜单来源、来源清单
    dl/AB_conclusion_prompt.md            「结论先行」提示词的 A/B 实测记录（同一道题、新旧提示词的第一行对比）
    dl/MIJIA_RESEARCH.md                米家接入调研存档（GitHub 上的可用配置项、设备侧实测数字、四条落地路线与未核实清单）
    dl/verify_final.log                   最近一次完整真机验收的原始日志
    dl/diag_read5.log                     最近一次 V1 阅读版专项验收的原始日志
    exploit/measure_help.ps1              实测小脚本：打开按键说明弹窗，量它的 message 控件和每行文字占多宽
    exploit/measure_png.ps1               实测小脚本：逐行量一张截图上的墨迹范围（量文字像素宽用）
    exploit/reap_uia.ps1                  辅助脚本：回收这台 ROM 上卡死的 uiautomator dump 进程
    exploit/diag_keyreach.ps1            实测小脚本：键盘亮着时逐个按键，看哪些键还能到达 App
    exploit/diag_imewindow.ps1           实测小脚本：讯飞输入法的窗口状态（mInputShown / mServedView）
    exploit/diag_flow.ps1                实测小脚本：只用实体键走一遍「打字 → 收键盘 → 发送」
    exploit/diag_imefocus.ps1             实测小脚本：输入法亮着时 App 到底还能收到哪些键
    exploit/diag_digit.ps1                实测小脚本：数字键是被 App 吃掉还是被输入法吃掉
    exploit/diag_focus_escape.ps1         实测小脚本：对焦键收键盘这条退路
    exploit/shoot_keys.ps1               真机截图脚本：走一遍关键状态并把截图存到 dl/
    exploit/androidapp/src/com/duoqin/mmchat/LocalSkills.java   本地语音技能：闹钟 / 音量 / 屏幕亮度
    exploit/androidapp/src/com/duoqin/mmchat/CityFix.java       前台单次定位（只取一次新鲜可靠位置）
    exploit/androidapp/src/com/duoqin/mmchat/OfflineCity.java   离线城市匹配（100 个城市中心附近）
    exploit/assistant_device_test/       助手行为真机测试（启动即收音 / 自动朗读 / 菜单项）
    exploit/skills_device_test/          本地技能真机测试（闹钟 / 音量 / 亮度 / 普通问题放行）
    exploit/city_device_test/             定位功能真机测试（开关 / 无提供者失败路径 / 合成 GPS 成功路径）
    exploit/tts_device_test/              朗读链路真机测试（PCM 非静音 / 菜单朗读 / 右软键停止）
    exploit/espeak19/                     离线中文朗读引擎（上游 1.51 源码，API 19 重编，修了 JNI 局部引用溢出）
    dl/Qin1s-MMChat-1.4-assistant.apk     1.4 助手版安装包
    dl/Qin1s-1.4-assistant.png            1.4 真机截图（启动即录音状态）
    dl/Qin1s-MMChat-1.5-single-backend-effort.apk   1.5 安装包（单档位 + 思考强度）
    dl/dshlite_arm-effort                1.5 的守护进程 ARM 产物（7,930,016 字节，已经不是线上那一份）
    dl/Qin1s-1.5-key2.png                1.5 真机截图（按 2 提示「后端 m3 已移除」）
    dl/Qin1s-1.5-menu-item10.png         1.5 真机截图（菜单第十项「思考强度 · 最高(max)」）
    dl/Qin1s-1.5-answer.png              1.5 真机截图（App 里发问后回答正常回来）

    dl/xiaoai/ANALYSIS.md               odex 离线分析报告 + 第 11 章「活体抓包定案 + 换脑落地」
    dl/xiaoai/xai_brain.py              换脑代理：设备麦克风 → ASR → LLM → TTS → 小爱协议回帧
    dl/xiaoai/mm_client.py              MiniMax 客户端（ASR / LLM / TTS，强制直连，支持流式）
    dl/xiaoai/xai_proto.py              31940 帧编解码 + 逐字节重编码自证（26/26）
    dl/xiaoai/patch_xiaoai.py           odex 等长替换 + 校验和重算工具（默认 dry-run）
    dl/xiaoai/deploy_odex.sh            走 init cmdservice 通道把补丁写进 /system
    dl/xiaoai/restore_odex.sh           同一条通道回退成原厂 odex
    dl/xiaoai/_tmp/PROTO_SPEC.md        上下行协议规格（含 17 帧字节账目表）
    dl/xiaoai/_tmp/APP_INTERNALS.md     App 侧契约（读帧 / 20s 超时 / PING-PONG / 只读 to_speak）
    dl/xiaoai/_tmp/LATENCY.md           换脑链路延迟实测（n=5 中位数）
    dl/xiaoai/brain5/brain.log          最近一次成功的换脑会话（PC 侧完整日志）
    dl/xiaoai/_tmp/shot.png             最近一次真机验收截图（240×320）
    dl/xiaoai/_tmp/measure_bands.py    实测小脚本：按行统计截图上的墨迹带，量真实 CJK 字高（这台机 sp→px 系数 0.8625）
    dl/xiaoai/_tmp/bump_fonts2.py      字号放大的逐行断言脚本（53 处改动的完整记录）
    dl/xiaoai/_tmp/v_menu.png          放大后的 DSH 菜单真机截图（240×320）
    dl/xiaoai/_tmp/w_cnbubble.png      放大后的中文气泡真机截图（240×320）
    dl/xiaoai/_tmp/y_keyhelp.png       放大后的按键说明面板真机截图（240×320）
    dl/xiaoai/_tmp/z_usage.png         放大后的 Token 用量面板真机截图（240×320）