"""XiaoAi brain-swap proxy for Duoqin Qin 1s (com.duoqin.xiaoai).

Frame format VERIFIED byte-for-byte against vendor captures on 2026-11-23
(dl/xiaoai/brain_tts2/down_1.bin, 17 frames, length field matched 17/17):

  uplink   FFFFFFFF | cmd(1) seq(1) fmt(1) flag(1) | payload | F8F8F8F8
           cmd 01 = login    payload = AES-128-CBC(UTF-8 JSON)
                             key = duoqin1221keapaw, IV = ASCII "0000000000000000"
           cmd 02 = audio    fmt 06 = PCM chunk  (the App sends CUMULATIVE buffers:
                             the longest chunk is the full recording)
                             fmt 10 = end-of-voice marker (payload = 0x20)
           (the uplink carries NO length field: the payload runs to F8F8F8F8)

  downlink FFFFFFFF | type(1) sub(1) flag(1) | len(4 BE) | payload | F8F8F8F8
           len counts the PAYLOAD ONLY (verified on all 17 vendor frames)
           sub 0 = login ack            sub 5 = RESULT_TTS_BEGIN
           sub 1 = TRANSACTION_BEGIN    sub 6 = tts mp3 chunk (10240 B each)
           sub 2 = asr partial text     sub 7 = RESULT_TTS_END
           sub 3 = asr final text       sub 8 = TRANSACTION_END
           sub 4 = answer payload       sub 9 = PONG

Modes:
  relay      transparent frame-aware relay to the vendor server (protocol study)
  tts        relay, but replaces the uplink audio with a TTS wav (protocol study)
  replay     re-sends the captured vendor answer frames verbatim (A/B test)
  brain      FULL BRAIN SWAP, chat-style answer payload
             device mic -> MiniMax ASR -> MiniMax chat -> MiniMax TTS -> frames
  brain-tts  brain mode but the uplink audio is replaced by a wav file
             (deterministic acceptance)
  brain-tpl  brain mode but the answer payload keeps the vendor shape
             (domain / weather fields untouched, only the texts are swapped)

Usage:
  python xai_brain.py <listen_port> <up_host> <up_port> <out_dir> <mode> [extra]
"""
import socket, threading, sys, os, json, time, struct, subprocess, uuid, hashlib
import urllib.request, urllib.error, binascii

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
try:
    import mm_client
except Exception as _e:
    mm_client = None
    print('mm_client import failed:', _e, flush=True)
ADB = os.environ.get('MM_ADB') or os.environ.get('ADB') or 'adb'
MAGIC = bytes.fromhex('ffffffff')
END = bytes.fromhex('f8f8f8f8')
NL = chr(10)

LISTEN_PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 31940
UP_HOST = sys.argv[2] if len(sys.argv) > 2 else 'ai.duoqin.com'
UP_PORT = int(sys.argv[3]) if len(sys.argv) > 3 else 31940
OUT = sys.argv[4] if len(sys.argv) > 4 else 'brain'
MODE = sys.argv[5] if len(sys.argv) > 5 else 'brain'
EXTRA = sys.argv[6] if len(sys.argv) > 6 else ''
os.makedirs(OUT, exist_ok=True)
T0 = time.time()

LOG = open(os.path.join(OUT, 'brain.log'), 'a', encoding='utf-8', buffering=1)


def log(*a):
    s = '%8.2f | %s' % (time.time() - T0, ' '.join(str(x) for x in a))
    print(s, flush=True)
    try:
        LOG.write(s + NL)
    except Exception:
        pass


# ---------------------------------------------------------------- audio input
SUB_PCM = b''
if MODE in ('brain-tts',) and EXTRA and os.path.exists(EXTRA):
    _raw = open(EXTRA, 'rb').read()
    if _raw[:4] == b'RIFF' and b'data' in _raw[:64]:
        _i = _raw.index(b'data')
        _sz = int.from_bytes(_raw[_i + 4:_i + 8], 'little')
        _raw = _raw[_i + 8:_i + 8 + _sz]
    SUB_PCM = _raw
    log('tts substitution pcm = %d bytes' % len(SUB_PCM))

# The Windows system proxy (clash-verge 127.0.0.1:7897) adds ~10s to every
# request. urllib honours it by default; we always go direct.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

CFG = {}
TEMPLATE = None


def load_conf():
    try:
        raw = subprocess.run([ADB, 'shell', 'cat', '/data/local/tmp/dshlite.minimax.conf'],
                             capture_output=True, timeout=60).stdout.decode('utf-8', 'replace')
    except Exception as e:
        log('conf read failed:', e)
        raw = ''
    for line in raw.splitlines():
        s = line.strip()
        for k in ('key', 'base', 'model'):
            if s.startswith(k + '='):
                CFG[k] = s[len(k) + 1:].strip()
    CFG.setdefault('key', '')
    CFG.setdefault('base', 'https://api.minimaxi.com/v1')
    CFG.setdefault('model', 'MiniMax-M3.1-Flash')


def load_template():
    """Vendor answer payload (23300 B) captured live; used as the schema template."""
    p = os.path.join(HERE, '_tmp', 'down_frames', 'f08_sub4.bin')
    try:
        with open(p, 'rb') as f:
            return json.loads(f.read().decode('utf-8'))
    except Exception as e:
        log('answer template load failed:', e)
        return None


load_conf()
log('cfg base=%s model=%s keylen=%d mode=%s' % (CFG['base'], CFG['model'], len(CFG['key']), MODE))

SYSTEM_PROMPT = (
    '你是这台袖珍手机上的语音助手「小爱」。请用一到两句话自然、口语化地回答，'
    '不要用 Markdown、不要用列表、不要用表情符号、不要重复用户的话、不要复述问题。'
)

# ------------------------------------------------------------------ minimax
def http_json(url, payload, timeout=90):
    h = {'Authorization': 'Bearer ' + CFG['key'], 'Content-Type': 'application/json'}
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=h, method='POST')
    try:
        with OPENER.open(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:
        return -1, str(e).encode()


def wav_wrap(pcm, rate=16000):
    h = b'RIFF' + struct.pack('<I', 36 + len(pcm)) + b'WAVEfmt '
    h += struct.pack('<IHHIIHH', 16, 1, 1, rate, rate * 2, 2, 16)
    h += b'data' + struct.pack('<I', len(pcm))
    return h + pcm


def do_asr(pcm):
    if len(pcm) > 15 * 32000:
        pcm = pcm[:15 * 32000]
    boundary = '----mcode'
    parts = []
    parts.append(('--' + boundary + NL + 'Content-Disposition: form-data; name="model"' + NL + NL +
                  'asr-1.0' + NL).encode())
    parts.append(('--' + boundary + NL + 'Content-Disposition: form-data; name="file"; filename="a.wav"' +
                  NL + 'Content-Type: audio/wav' + NL + NL).encode())
    parts.append(wav_wrap(pcm))
    parts.append((NL + '--' + boundary + '--' + NL).encode())
    h = {'Authorization': 'Bearer ' + CFG['key'],
         'Content-Type': 'multipart/form-data; boundary=' + boundary,
         'language': 'zh'}
    req = urllib.request.Request('https://api.minimax.cn/v1/speech_to_text',
                                 data=b''.join(parts), headers=h, method='POST')
    try:
        with OPENER.open(req, timeout=90) as r:
            j = json.loads(r.read().decode('utf-8', 'replace'))
            return j.get('text', '')
    except Exception as e:
        log('  asr failed:', e)
        return ''


def do_llm(question):
    payload = {'model': CFG['model'], 'stream': False,
               'messages': [{'role': 'system', 'content': SYSTEM_PROMPT},
                            {'role': 'user', 'content': question}]}
    st, body = http_json(CFG['base'].rstrip('/') + '/chat/completions', payload)
    if st != 200:
        log('  llm status', st, body[:200])
        return ''
    try:
        j = json.loads(body.decode('utf-8', 'replace'))
        msg = j['choices'][0]['message']
        return (msg.get('content') or '').strip()
    except Exception as e:
        log('  llm parse failed:', e, body[:160])
        return ''


def strip_id3(mp3):
    if mp3[:3] == b'ID3' and len(mp3) > 10:
        size = ((mp3[6] & 0x7f) << 21) | ((mp3[7] & 0x7f) << 14) | ((mp3[8] & 0x7f) << 7) | (mp3[9] & 0x7f)
        return mp3[10 + size:]
    return mp3


def do_tts(text):
    payload = {'model': 'speech-02-turbo', 'text': text, 'stream': False,
               'voice_setting': {'voice_id': 'female-shaonv', 'speed': 1.0, 'vol': 1.0, 'pitch': 0},
               'audio_setting': {'sample_rate': 16000, 'bitrate': 128000, 'format': 'mp3', 'channel': 1}}
    for host in ['https://api.minimaxi.com/v1/t2a_v2', 'https://api.minimax.chat/v1/t2a_v2']:
        st, body = http_json(host, payload)
        if st == 200:
            try:
                hexa = (json.loads(body.decode('utf-8', 'replace')).get('data') or {}).get('audio')
                if hexa:
                    return strip_id3(binascii.unhexlify(hexa))
            except Exception as e:
                log('  tts parse failed:', e)
        else:
            log('  tts', host, st, body[:150])
    return b''


# ------------------------------------------------------------------- framing
def mk_frame(sub, payload, flag=1):
    """Downlink frame. len field = 4 bytes BE, counts the payload only."""
    return MAGIC + bytes([0x01, sub, flag]) + len(payload).to_bytes(4, 'big') + payload + END


def split_frames(buf):
    frames = []
    rest = buf
    while True:
        a = rest.find(MAGIC)
        if a < 0:
            return frames, b''
        b = rest.find(END, a + 4)
        if b < 0:
            return frames, rest[a:]
        frames.append(rest[a:b + 4])
        rest = rest[b + 4:]


# ------------------------------------------------------------ answer payload
def build_answer_fallback(question, text, rid, sid):
    now = int(time.time() * 1000)
    day = time.strftime('%Y%m%d')
    return {
        'eid': '',
        'instructions': [
            {'payload': {'query': question, 'display': {'full_screen': {'task': ''}}, 'text': text},
             'header': {'namespace': 'Template', 'name': 'Toast', 'id': rid, 'dialog_id': rid}},
            {'payload': {'sample_rate': '16000', 'text': text, 'text_with_tag': None},
             'header': {'namespace': 'SpeechSynthesizer', 'name': 'Speak', 'id': rid, 'dialog_id': rid}},
        ],
        'statistic': {'decision_recorder_new': {'isSkillConfidence': False, 'isLimit': False, 'isBvt': False,
                                                'deviceExeParams': {}, 'pushMessage': [], 'realSkillConfidence': False,
                                                'isInsPush': False},
                      'skill_ranker': {}},
        'latency': '0',
        'session_id': sid,
        'version': '2.2',
        'answer': [
            {'domain': 'chat', 'action': 'answer', 'text': text, 'widgets': [],
             'content': {'open_mic': False, 'to_speak': text, 'nowDate': now, 'date': day,
                         'subIntention': 'chat', 'errorInfo': {}, 'locateName': '', 'debug_info': None,
                         'IntentStatusCode': 'INTENTION_SUCCESS', 'weatherDataStatus': 'INTENTION_SUCCESS',
                         'lbsStatus': 'LBS_SUCCESS', 'intentionStatus': 'INTENTION_SUCCESS',
                         'weatherLbsError': False},
             'intention': {'query': question, 'domain': 'chat', 'sub_intent': 'chat', 'dialog_status': 'FINISH',
                           'complete': True, 'is_new_parser': True, 'answer_type': 'TEXT', 'nlp_sim': 1,
                           'score': 1.0, 'classifier_score': 1.0, 'pattern_matched': False,
                           'has_end_token': False, 'is_multi_turn': False, 'discontinuous_multi_turn': False,
                           'debug_multi_turn': '', 'debug_houyi': '', 'prob': 0, 'origin_time_spec': '',
                           'time_spec': '', 'date': '', 'action': 'answer', 'func': 'chat.general'}},
        ],
        'result_status': {'result': 'success'},
        'internal_data': {'original_query': question, 'timestamp': 0},
        'tts_enable': True,
        'intent_relation': {'intentions': [], 'relation': {'intent': ''}},
        'request_id': rid,
        'device_execution_params': [],
        'status': {'code': 200, 'error_type': 'success'},
    }


def build_answer(question, text, rid, sid, style='chat'):
    """Build the sub=4 payload.

    style 'chat' : vendor schema, but domain/intention forced to chat and the
                   weather card removed.
    style 'tpl'  : keep every vendor field (domain stays 'weather'), only the
                   user-visible texts and the ids are replaced.
    """
    tpl = load_template()
    if tpl is None:
        return build_answer_fallback(question, text, rid, sid)
    tpl = json.loads(json.dumps(tpl))
    tpl['request_id'] = rid
    tpl['session_id'] = sid
    if isinstance(tpl.get('internal_data'), dict):
        tpl['internal_data']['original_query'] = question
    keep = []
    for ins in tpl.get('instructions', []):
        hdr = ins.get('header', {})
        name = hdr.get('name', '')
        if name == 'Toast':
            ins['payload']['query'] = question
            ins['payload']['text'] = text
            hdr['id'] = rid
            hdr['dialog_id'] = rid
            keep.append(ins)
        elif name == 'Speak':
            ins['payload']['text'] = text
            hdr['id'] = rid
            hdr['dialog_id'] = rid
            keep.append(ins)
        elif name == 'Weather':
            if style == 'tpl':
                keep.append(ins)
        elif name == 'ShowContextSuggestions':
            pass
    tpl['instructions'] = keep
    a0 = tpl['answer'][0]
    a0['text'] = text
    content = a0.setdefault('content', {})
    content['to_speak'] = text
    if isinstance(content.get('to_display'), dict):
        content['to_display']['text'] = text
    content['open_mic'] = False
    content['nowDate'] = int(time.time() * 1000)
    content['date'] = time.strftime('%Y%m%d')
    intent = a0.setdefault('intention', {})
    intent['query'] = question
    if style != 'tpl':
        intent['domain'] = 'chat'
        intent['sub_intent'] = 'chat'
        intent['answer_type'] = 'TEXT'
        intent['func'] = 'chat.general'
        a0['domain'] = 'chat'
        a0['action'] = 'answer'
        a0['widgets'] = []
        content['subIntention'] = 'chat'
        for k in ('weather', 'local', 'destination', 'localCityTerm',
                  'destinationWeatherIndices', 'localWeatherIndices'):
            content.pop(k, None)
    return tpl


# ------------------------------------------------------------------- session
class Session(object):
    def __init__(self, conn, addr):
        self.conn = conn
        self.addr = addr
        self.cid = uuid.uuid4().hex[:8]
        self.lock = threading.Lock()
        self.dead = False
        self.up = None
        self.eof = False
        self.pending = False
        self.best_pcm = b''
        self.deadline = 0.0
        self.last_audio = 0.0
        self.fired = False
        self.upfile = open(os.path.join(OUT, 'up_%s.bin' % self.cid), 'ab')

    # -- plumbing ---------------------------------------------------------
    def send_raw(self, data, what=''):
        with self.lock:
            if self.dead:
                return False
            try:
                self.conn.sendall(data)
                return True
            except Exception as e:
                self.dead = True
                log('  [%s] send failed (%s): %r' % (self.cid, what, e))
                return False

    def send_frame(self, sub, payload, what=''):
        fr = mk_frame(sub, payload)
        ok = self.send_raw(fr, 'sub=%d %s' % (sub, what))
        if ok:
            log('  [%s] -> sub=%d %d bytes %s' % (self.cid, sub, len(payload), what))
        return ok

    def close(self):
        with self.lock:
            self.dead = True
        for s in (self.conn, self.up):
            try:
                if s:
                    s.close()
            except Exception:
                pass

    # -- uplink -----------------------------------------------------------
    def on_frame(self, fr):
        cmd = fr[4]
        seq = fr[5]
        fmt = fr[6]
        flag = fr[7]
        body = fr[8:-4]
        if cmd == 1:
            log('  [%s] UP login (%d bytes)' % (self.cid, len(body)))
            if self.up is not None:
                self.up.sendall(fr)
            else:
                ack = ('{' + NL + '  "data":[],' + NL + '  "code":0,' + NL
                       + '  "msg":"connected"' + NL + '}').encode('utf-8')
                self.send_frame(0, ack, 'login ack')
        elif cmd == 2:
            if fmt == 6:
                log('  [%s] UP audio fmt=6 %d bytes (%.2fs) %s' %
                    (self.cid, len(body), len(body) / 32000.0,
                     '(cumulative, kept)' if len(body) > len(self.best_pcm) else '(shorter, ignored)'))
                if len(body) > len(self.best_pcm):
                    self.best_pcm = body
                self.last_audio = time.time()
                if self.up is not None:
                    self.up.sendall(fr)
                else:
                    self.deadline = time.time() + 0.8
                    self.fired = False
            elif fmt == 16 or fmt == 8:
                # The App sends a PING (frame hdr 02 01 10 01 / 02 01 08 01) and then
                # blocks on a SYNCHRONOUS read that must return a frame whose byte[5]
                # is 9, otherwise it closes the socket without a word.
                # (verified in odex: XiaoaiRepository->r()V, file 1232450/1232694)
                log('  [%s] UP ping fmt=%d -> PONG' % (self.cid, fmt))
                if self.up is not None:
                    self.up.sendall(fr)
                else:
                    self.send_frame(9, b'PONG', 'pong (ping)')
                    # if it lands right after the audio it doubles as end-of-voice
                    if self.best_pcm and not self.fired and (time.time() - self.last_audio) < 2.0:
                        self.trigger()
            else:
                log('  [%s] UP audio fmt=%d %d bytes' % (self.cid, fmt, len(body)))
                if self.up is not None:
                    self.up.sendall(fr)
        else:
            log('  [%s] UP cmd=%d seq=%d fmt=%d flag=%d hdr=%s len=%d' %
                (self.cid, cmd, seq, fmt, flag, fr[4:8].hex(), len(body)))
            if self.up is not None:
                self.up.sendall(fr)
            else:
                # unknown command: the App may be pinging us
                self.send_frame(9, b'PONG', 'pong (unknown cmd %d)' % cmd)

    def trigger(self):
        if self.fired or self.pending:
            return
        pcm = self.best_pcm
        if not pcm:
            return
        self.fired = True
        self.best_pcm = b''
        if MODE == 'brain-tts' and SUB_PCM:
            n = len(pcm)
            pcm = (SUB_PCM + b'\x00' * n)[:n]
            log('  [%s] substituted %d bytes of wav' % (self.cid, len(pcm)))
        threading.Thread(target=self.run_brain, args=(pcm,), daemon=True).start()

    def uplink_loop(self):
        buf = b''
        try:
            while True:
                d = self.conn.recv(65536)
                if not d:
                    log('  [%s] app closed the connection (EOF)' % self.cid)
                    self.eof = True
                    break
                self.upfile.write(d)
                self.upfile.flush()
                buf += d
                frames, buf = split_frames(buf)
                for fr in frames:
                    self.on_frame(fr)
        except Exception as e:
            log('  [%s] uplink stop: %r' % (self.cid, e))
            self.eof = True
        finally:
            # trigger a pending utterance that never got its end marker
            if self.best_pcm and not self.fired:
                log('  [%s] uplink ended with %d bytes of audio, triggering' % (self.cid, len(self.best_pcm)))
                self.trigger()

    def debounce_loop(self):
        while not self.dead:
            time.sleep(0.05)
            if self.deadline and not self.fired and not self.pending and time.time() > self.deadline:
                log('  [%s] audio idle %.0fms, triggering' % (self.cid, 800))
                self.trigger()

    # -- the brain --------------------------------------------------------
    def run_brain(self, pcm):
        self.pending = True
        t0 = time.time()
        rid = str(int(time.time() * 1000) * 1000000 + (int(self.cid[:8], 16) & 0xFFFF))
        sid = hashlib.md5((self.cid + str(time.time())).encode()).hexdigest()
        try:
            self.send_frame(1, json.dumps({'type': 'TRANSACTION_BEGIN', 'transaction_id': rid,
                                           'timestamp': int(time.time() * 1000)},
                                          ensure_ascii=False).encode(), 'transaction begin')
            style = 'tpl' if MODE == 'brain-tpl' else 'chat'
            if mm_client is not None:
                # streaming path: LLM stream -> answer frame -> TTS stream chunks
                mm = mm_client.client()
                m = os.environ.get('XAI_MODEL', '')
                if not m:
                    mf = os.path.join(OUT, 'model.txt')
                    if os.path.exists(mf):
                        try:
                            with open(mf, 'r', encoding='utf-8') as fh:
                                m = fh.read().strip()
                        except Exception:
                            m = ''
                if m:
                    mm.model = m
                    log('  [%s] model = %s' % (self.cid, m))
                q = mm.asr(pcm)
                log('  [%s] ASR %.2fs -> %r' % (self.cid, time.time() - t0, q))
                self.send_frame(2, json.dumps(q, ensure_ascii=False).encode(), 'asr partial')
                self.send_frame(3, json.dumps(q, ensure_ascii=False).encode(), 'asr final')
                if not q:
                    q = '你好'
                    a = '我没听清，请再说一遍。'
                else:
                    a = ''.join(mm.llm_stream(q, system=SYSTEM_PROMPT)).strip()
                    log('  [%s] LLM %.2fs -> %r' % (self.cid, time.time() - t0, a[:120]))
                    if not a:
                        a = '抱歉，我暂时没法回答这个问题。'
                ans = build_answer(q, a, rid, sid, style)
                payload = json.dumps(ans, ensure_ascii=False).encode()
                self.send_frame(4, payload, 'answer payload')
                log('  [%s] ANSWER sent at %.2fs (%d bytes)' % (self.cid, time.time() - t0, len(payload)))
                self.send_frame(5, b'RESULT_TTS_BEGIN', 'tts begin')
                buf = b''
                total = 0
                for chunk in mm.tts_stream(a):
                    buf += chunk
                    while len(buf) >= 10240:
                        self.send_frame(6, buf[:10240], 'tts chunk')
                        buf = buf[10240:]
                        total += 10240
                if buf:
                    self.send_frame(6, buf, 'tts chunk')
                    total += len(buf)
                log('  [%s] TTS %.2fs -> %d bytes' % (self.cid, time.time() - t0, total))
                self.send_frame(7, b'RESULT_TTS_END', 'tts end')
            else:
                q = do_asr(pcm)
                log('  [%s] ASR %.2fs -> %r' % (self.cid, time.time() - t0, q))
                self.send_frame(2, json.dumps(q, ensure_ascii=False).encode(), 'asr partial')
                self.send_frame(3, json.dumps(q, ensure_ascii=False).encode(), 'asr final')
                if not q:
                    q = '你好'
                    a = '我没听清，请再说一遍。'
                else:
                    a = do_llm(q)
                    log('  [%s] LLM %.2fs -> %r' % (self.cid, time.time() - t0, a[:120]))
                    if not a:
                        a = '抱歉，我暂时没法回答这个问题。'
                ans = build_answer(q, a, rid, sid, style)
                payload = json.dumps(ans, ensure_ascii=False).encode()
                self.send_frame(4, payload, 'answer payload')
                log('  [%s] ANSWER sent at %.2fs (%d bytes)' % (self.cid, time.time() - t0, len(payload)))
                mp3 = do_tts(a)
                log('  [%s] TTS %.2fs -> %d bytes' % (self.cid, time.time() - t0, len(mp3)))
                self.send_frame(5, b'RESULT_TTS_BEGIN', 'tts begin')
                for i in range(0, len(mp3), 10240):
                    self.send_frame(6, mp3[i:i + 10240], 'tts chunk')
                self.send_frame(7, b'RESULT_TTS_END', 'tts end')
            self.send_frame(8, json.dumps({'type': 'TRANSACTION_END', 'transaction_id': rid,
                                           'timestamp': int(time.time() * 1000)},
                                          ensure_ascii=False).encode(), 'transaction end')
            self.send_frame(9, b'PONG', 'pong')
            log('  [%s] transaction done in %.2fs' % (self.cid, time.time() - t0))
        except Exception as e:
            log('  [%s] brain failed: %r' % (self.cid, e))
        finally:
            self.pending = False

    # -- downlink (relay modes) -------------------------------------------
    def downlink_loop(self):
        if self.up is None:
            return
        buf = b''
        try:
            while True:
                d = self.up.recv(65536)
                if not d:
                    break
                buf += d
                frames, buf = split_frames(buf)
                for fr in frames:
                    self.send_raw(fr, 'relay')
        except Exception as e:
            log('  [%s] downlink stop: %r' % (self.cid, e))


def serve(conn, addr):
    s = Session(conn, addr)
    log('=== device %s connected from %s:%d ===' % (s.cid, addr[0], addr[1]))
    if MODE in ('relay', 'tts'):
        try:
            s.up = socket.create_connection((UP_HOST, UP_PORT), timeout=30)
            s.up.settimeout(600)
            log('  vendor upstream connected')
        except Exception as e:
            log('  vendor upstream failed:', e)
    t1 = threading.Thread(target=s.uplink_loop, daemon=True)
    t2 = threading.Thread(target=s.debounce_loop, daemon=True)
    t3 = threading.Thread(target=s.downlink_loop, daemon=True)
    t1.start(); t2.start(); t3.start()
    t1.join()
    # do not close the socket while a transaction is still in flight
    waited = 0.0
    while s.pending and waited < 20.0:
        time.sleep(0.1)
        waited += 0.1
    log('=== device %s session closed (waited %.1fs for pending tx) ===' % (s.cid, waited))
    s.close()


srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(('0.0.0.0', LISTEN_PORT))
srv.listen(16)
log('listening on 0.0.0.0:%d mode=%s' % (LISTEN_PORT, MODE))
while True:
    c, a = srv.accept()
    threading.Thread(target=serve, args=(c, a), daemon=True).start()
