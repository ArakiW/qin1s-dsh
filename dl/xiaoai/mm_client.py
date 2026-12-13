"""MiniMax ASR / LLM / TTS client for the XiaoAi brain-swap proxy.

Chain: device mic PCM -> MiniMax ASR -> MiniMax LLM (OpenAI compatible) -> MiniMax TTS -> mp3.

Standard library only, and it always connects DIRECTLY: this box runs
clash-verge in TUN mode and urllib honours the Windows registry proxy
(127.0.0.1:7897) by default, which adds ~10 s to every single request.
Every request therefore goes through an opener built with ProxyHandler({}).

Measured facts this module is built around (2026-11-23, see _tmp/LATENCY.md):

* ASR  POST https://api.minimax.cn/v1/speech_to_text
        multipart: model=asr-1.0, file=a.wav, header `language: zh`
        The API only accepts a container (wav/mp3/...): a bare .pcm upload
        is rejected with HTTP 400. asr-1.0 is the only ASR model on this key.

* LLM  POST {base}/chat/completions       (base = https://api.minimaxi.com/v1)
        stream=false -> one JSON body holding the whole answer.
        stream=true  -> SSE `data: {"choices":[{"delta":{"content":"..."}}]}`
        `stream_options: {"include_usage": true}` is REQUIRED, otherwise
        `usage` is null in the stream.
        MiniMax-M3.1-Flash is "adaptive thinking": it always reasons first
        (delta.reasoning_content) and `thinking.type=disabled` /
        `reasoning_effort=none` are rejected with HTTP 400.
        MiniMax-M2.7 / M2.5 inline the reasoning as <think>...</think> inside
        `content`; the filter below strips it so TTS never speaks it.

* TTS  POST {base}/t2a_v2
        stream=false -> JSON body, data.audio = hex of the whole mp3.
        stream=true  -> SSE `data: {"data":{"audio":"<hex>"}, ...}`
          - incremental chunks;
          - terminated by an event whose data.audio is EMPTY;
          - the event AFTER that repeats the WHOLE audio (it carries
            extra_info).  It must be dropped or the answer is played twice.

The API key is read at runtime from the device conf over adb; it is never
printed, never written to a file and never stored in this module.
"""

import binascii
import json
import os
import queue
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.request

ADB = os.environ.get('MM_ADB') or os.environ.get('ADB') or 'adb'
CONF_PATH = os.environ.get('MM_CONF', "/data/local/tmp/dshlite.minimax.conf")
ASR_URL = os.environ.get('MM_ASR_URL', "https://api.minimax.cn/v1/speech_to_text")
DEFAULT_BASE = "https://api.minimaxi.com/v1"
ASR_MODEL = "asr-1.0"
TTS_MODEL = "speech-02-turbo"
DEFAULT_VOICE = "female-shaonv"
DEFAULT_SYSTEM = (
    '你是这台袖珍手机上的语音助手「小爱」。请用一到两句话自然、口语化地回答，'
    '不要用 Markdown、不要用列表、不要用表情符号、不要重复用户的话、不要复述问题。'
)

# clash-verge runs a TUN proxy on 127.0.0.1:7897; urllib would pick it up from
# the Windows registry and every request would pay ~10 s. Empty ProxyHandler
# forces a direct connection.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def wav_wrap(pcm, rate=16000):
    """Wrap raw PCM (16 bit signed LE, mono) into a RIFF/WAVE container."""
    pcm = bytes(pcm)
    head = b'RIFF' + struct.pack('<I', 36 + len(pcm)) + b'WAVEfmt '
    head += struct.pack('<IHHIIHH', 16, 1, 1, rate, rate * 2, 2, 16)
    head += b'data' + struct.pack('<I', len(pcm))
    return head + pcm


def strip_id3(mp3):
    """Drop a leading ID3v2 tag (the mp3 frames themselves start after it)."""
    if len(mp3) > 10 and mp3[:3] == b'ID3':
        size = ((mp3[6] & 0x7f) << 21) | ((mp3[7] & 0x7f) << 14) \
               | ((mp3[8] & 0x7f) << 7) | (mp3[9] & 0x7f)
        return mp3[10 + size:]
    return mp3


def load_conf(path=CONF_PATH):
    """Read key/base/model/system from the device conf over adb.

    The key is only ever returned in memory.  It is never logged and never
    written anywhere.
    """
    raw = ''
    try:
        raw = subprocess.run([ADB, 'shell', 'cat', path], capture_output=True,
                             timeout=60).stdout.decode('utf-8', 'replace')
    except Exception:
        raw = ''
    cfg = {}
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith('#'):
            continue
        for k in ('key', 'base', 'model', 'system'):
            if s.startswith(k + '='):
                cfg[k] = s[len(k) + 1:].strip()
    return cfg


def load_key(path=CONF_PATH):
    """The API key, straight from the device conf.  Never printed."""
    return load_conf(path).get('key', '') or os.environ.get('MINIMAX_API_KEY', '')


def _split_marker(buf, marker):
    """Split buf on marker; keep a trailing partial marker pending."""
    i = buf.find(marker)
    if i >= 0:
        return buf[:i], buf[i + len(marker):], True
    for k in range(len(marker) - 1, 0, -1):
        if buf.endswith(marker[:k]):
            return buf[:-k], buf[-k:], False
    return buf, '', False


class _ThinkFilter:
    """Strip <think>...</think> reasoning that some models inline in content."""

    def __init__(self):
        self.buf = ''
        self.in_think = False
        self.dropped = ''

    def feed(self, text):
        if not text:
            return ''
        self.buf += text
        out = ''
        while True:
            if self.in_think:
                before, after, found = _split_marker(self.buf, '</think>')
                self.dropped += before
                self.buf = after
                if not found:
                    return out
                self.in_think = False
                continue
            if '</think>' in self.buf:
                i = self.buf.find('</think>')
                out += self.buf[:i]
                self.buf = self.buf[i + 8:]
                continue
            before, after, found = _split_marker(self.buf, '<think>')
            self.buf = after
            out += before
            if found:
                self.in_think = True
                continue
            return out

    def flush(self):
        out, self.buf = self.buf, ''
        return out


class _ClauseSplitter:
    """Cut the LLM answer into speakable clauses.

    The first clause is cut as early as possible (short = earlier first audio);
    later clauses are longer so the TTS keeps a natural rhythm.
    """

    PUNCT = '，。！？；、,.;!?\n'

    def __init__(self, min_first=4, min_next=8, max_len=28):
        self.pending = ''
        self.min_first = min_first
        self.min_next = min_next
        self.max_len = max_len
        self.emitted = 0

    def feed(self, text):
        self.pending += text
        self.pending = self.pending.lstrip()
        out = []
        while True:
            need = self.min_first if self.emitted == 0 else self.min_next
            # first punctuation that already carries enough text
            cut = -1
            for i, ch in enumerate(self.pending):
                if ch in self.PUNCT and i + 1 >= need:
                    cut = i
                    break
            if cut >= 0:
                out.append(self.pending[:cut + 1])
                self.pending = self.pending[cut + 1:]
                self.emitted += 1
                continue
            if len(self.pending) >= self.max_len:
                out.append(self.pending[:self.max_len])
                self.pending = self.pending[self.max_len:]
                self.emitted += 1
                continue
            break
        return out

    def flush(self):
        if self.pending.strip():
            out = [self.pending]
            self.pending = ''
            self.emitted += 1
            return out
        return []


def _sse_lines(resp):
    """Yield raw SSE lines without waiting for a full buffer.

    HTTPResponse.read1() hands back whatever already arrived, which matters
    for the TTS stream: its SSE lines carry up to ~120 KB of hex each and a
    plain readline() would walk them one byte at a time.
    """
    buf = b''
    while True:
        chunk = resp.read1(65536)
        if not chunk:
            break
        buf += chunk
        while True:
            i = buf.find(b'\n')
            if i < 0:
                break
            yield buf[:i]
            buf = buf[i + 1:]
    if buf:
        yield buf


def _sse_json(line):
    """Return the JSON payload of an SSE 'data:' line, or None."""
    s = line.strip()
    if not s or s.startswith(b':'):
        return None
    if not s.startswith(b'data:'):
        return None
    payload = s[5:].strip()
    if not payload or payload == b'[DONE]':
        return None
    try:
        return json.loads(payload.decode('utf-8', 'replace'))
    except Exception:
        return None


# --------------------------------------------------------------------------
# client
# --------------------------------------------------------------------------

class MiniMax:
    """MiniMax ASR + chat + TTS, direct-connect, streaming aware."""

    def __init__(self, key=None, base=None, model=None, system=None,
                 voice=DEFAULT_VOICE, timeout=120):
        cfg = load_conf()
        self.key = key or cfg.get('key') or os.environ.get('MINIMAX_API_KEY', '')
        self.base = (base or cfg.get('base') or DEFAULT_BASE).rstrip('/')
        self.model = model or cfg.get('model') or 'MiniMax-M3.1-Flash'
        self.system = system or cfg.get('system') or DEFAULT_SYSTEM
        self.voice = voice
        self.timeout = timeout
        self.stats = {}
        self.last = {}

    # -- low level ------------------------------------------------------
    def _json_req(self, url, payload):
        h = {'Authorization': 'Bearer ' + self.key,
             'Content-Type': 'application/json'}
        req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'),
                                     headers=h, method='POST')
        return req

    def _messages(self, prompt, system):
        msgs = []
        sys_text = system if system is not None else self.system
        if sys_text:
            msgs.append({'role': 'system', 'content': sys_text})
        msgs.append({'role': 'user', 'content': prompt})
        return msgs

    # -- ASR ------------------------------------------------------------
    def asr(self, pcm, rate=16000, language='zh', model=ASR_MODEL):
        """Speech -> text.

        `pcm` may be raw 16 bit LE mono PCM (it gets a WAV header) or an
        already built RIFF container.  The API refuses a bare PCM upload.
        """
        if isinstance(pcm, (bytes, bytearray, memoryview)):
            data = bytes(pcm)
        else:
            with open(pcm, 'rb') as fh:
                data = fh.read()
        if data[:4] != b'RIFF':
            data = wav_wrap(data, rate)
        boundary = '----mmclient'
        parts = [
            ('--%s\r\nContent-Disposition: form-data; name="model"\r\n\r\n%s\r\n'
             % (boundary, model)).encode(),
            ('--%s\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
             'Content-Type: audio/wav\r\n\r\n' % boundary).encode(),
            data,
            ('\r\n--%s--\r\n' % boundary).encode(),
        ]
        h = {'Authorization': 'Bearer ' + self.key,
             'Content-Type': 'multipart/form-data; boundary=' + boundary,
             'language': language}
        req = urllib.request.Request(ASR_URL, data=b''.join(parts), headers=h, method='POST')
        t0 = time.perf_counter()
        with _OPENER.open(req, timeout=self.timeout) as resp:
            raw = resp.read()
        j = json.loads(raw.decode('utf-8', 'replace'))
        self.stats['asr_s'] = time.perf_counter() - t0
        self.stats['asr_text'] = (j.get('text') or '').strip()
        return self.stats['asr_text']

    # -- LLM ------------------------------------------------------------
    def llm(self, prompt, system=None, model=None):
        """One shot chat completion (non streaming)."""
        payload = {'model': model or self.model, 'stream': False,
                   'messages': self._messages(prompt, system)}
        req = self._json_req(self.base + '/chat/completions', payload)
        t0 = time.perf_counter()
        with _OPENER.open(req, timeout=self.timeout) as resp:
            raw = resp.read()
        j = json.loads(raw.decode('utf-8', 'replace'))
        self.stats['llm_s'] = time.perf_counter() - t0
        self.stats['llm_usage'] = j.get('usage')
        content = (j['choices'][0]['message'].get('content') or '').strip()
        self.stats['llm_text'] = content
        return content

    def llm_stream(self, prompt, system=None, model=None):
        """Yield the answer as it is produced (SSE delta.content).

        Reasoning is never yielded: delta.reasoning_content is dropped and
        inline <think>...</think> blocks are filtered out.
        """
        payload = {'model': model or self.model, 'stream': True,
                   'stream_options': {'include_usage': True},
                   'messages': self._messages(prompt, system)}
        req = self._json_req(self.base + '/chat/completions', payload)
        t0 = time.perf_counter()
        filt = _ThinkFilter()
        reason = []
        full = []
        with _OPENER.open(req, timeout=self.timeout) as resp:
            self.stats['llm_hdr_s'] = time.perf_counter() - t0
            for line in _sse_lines(resp):
                j = _sse_json(line)
                if j is None:
                    continue
                if j.get('usage'):
                    self.stats['llm_usage'] = j['usage']
                for ch in (j.get('choices') or []):
                    d = ch.get('delta') or {}
                    if d.get('reasoning_content'):
                        reason.append(d['reasoning_content'])
                    out = filt.feed(d.get('content') or '')
                    if out:
                        self.stats.setdefault('llm_first_token_s', time.perf_counter() - t0)
                        full.append(out)
                        yield out
        out = filt.flush()
        if out:
            full.append(out)
            yield out
        self.stats['llm_s'] = time.perf_counter() - t0
        self.stats['llm_reasoning'] = ''.join(reason)
        self.stats['llm_text'] = ''.join(full)

    # -- TTS ------------------------------------------------------------
    def _tts_payload(self, text, voice, stream):
        return {'model': TTS_MODEL, 'text': text, 'stream': stream,
                'voice_setting': {'voice_id': voice or self.voice,
                                  'speed': 1.0, 'vol': 1.0, 'pitch': 0},
                'audio_setting': {'sample_rate': 16000, 'bitrate': 128000,
                                  'format': 'mp3', 'channel': 1}}

    def tts(self, text, voice=None, model=TTS_MODEL, keep_id3=False):
        """Text -> one mp3 blob (ID3 tag removed unless keep_id3)."""
        payload = self._tts_payload(text, voice, False)
        if model != TTS_MODEL:
            payload['model'] = model
        req = self._json_req(self.base + '/t2a_v2', payload)
        t0 = time.perf_counter()
        with _OPENER.open(req, timeout=self.timeout) as resp:
            raw = resp.read()
        j = json.loads(raw.decode('utf-8', 'replace'))
        hexa = (j.get('data') or {}).get('audio')
        mp3 = binascii.unhexlify(hexa) if hexa else b''
        self.stats['tts_s'] = time.perf_counter() - t0
        self.stats['tts_bytes'] = len(mp3)
        return mp3 if keep_id3 else strip_id3(mp3)

    def tts_stream(self, text, voice=None, model=TTS_MODEL, keep_id3=False):
        """Yield mp3 chunks as they arrive.

        The incremental stream ends with an event whose data.audio is empty;
        the event after it repeats the whole audio and is dropped.
        """
        payload = self._tts_payload(text, voice, True)
        payload['model'] = model or TTS_MODEL
        req = self._json_req(self.base + '/t2a_v2', payload)
        t0 = time.perf_counter()
        first = True
        total = 0
        with _OPENER.open(req, timeout=self.timeout) as resp:
            self.stats['tts_hdr_s'] = time.perf_counter() - t0
            for line in _sse_lines(resp):
                j = _sse_json(line)
                if j is None:
                    continue
                if j.get('extra_info'):
                    break                      # final event: repeats everything
                d = j.get('data') or {}
                hexa = d.get('audio') or ''
                if not hexa:
                    break                      # empty chunk: end of the stream
                chunk = binascii.unhexlify(hexa)
                if first and not keep_id3:
                    chunk = strip_id3(chunk)
                first = False
                total += len(chunk)
                self.stats.setdefault('tts_first_chunk_s', time.perf_counter() - t0)
                yield chunk
        self.stats['tts_s'] = time.perf_counter() - t0
        self.stats['tts_bytes'] = total

    # -- fused pipeline --------------------------------------------------
    def speak_stream(self, pcm, rate=16000, system=None, model=None, voice=None,
                     min_first=4, min_next=8, max_len=28):
        """ASR -> LLM (stream) -> TTS (stream), yielding mp3 chunks.

        The LLM is read in a background thread so the TTS request for a clause
        does not stall the token stream, and the TTS of clause N+1 starts
        while clause N is still playing.

        Yields mp3 chunks; self.last carries asr_text / answer_text / timings.
        """
        t0 = time.perf_counter()
        question = self.asr(pcm, rate)
        t_asr = time.perf_counter() - t0
        if not question:
            question = '你好'
        clauses = queue.Queue()
        chunks = queue.Queue()
        state = {'answer': '', 'error': None, 'llm_first': None,
                 'clause1': None, 'tts1': None}

        def reader():
            try:
                split = _ClauseSplitter(min_first, min_next, max_len)
                for delta in self.llm_stream(question, system=system, model=model):
                    if state['llm_first'] is None:
                        state['llm_first'] = time.perf_counter() - t0
                    state['answer'] += delta
                    for c in split.feed(delta):
                        if state['clause1'] is None:
                            state['clause1'] = time.perf_counter() - t0
                        clauses.put(c)
                for c in split.flush():
                    if state['clause1'] is None:
                        state['clause1'] = time.perf_counter() - t0
                    clauses.put(c)
            except Exception as exc:
                state['error'] = exc
            clauses.put(None)

        def speaker():
            while True:
                c = clauses.get()
                if c is None:
                    break
                try:
                    if state['tts1'] is None:
                        state['tts1'] = time.perf_counter() - t0
                    for chunk in self.tts_stream(c, voice=voice):
                        chunks.put(chunk)
                except Exception as exc:
                    state['error'] = exc
            chunks.put(None)

        th_r = threading.Thread(target=reader, daemon=True)
        th_t = threading.Thread(target=speaker, daemon=True)
        th_r.start()
        th_t.start()

        first_audio = None
        while True:
            c = chunks.get()
            if c is None:
                break
            if first_audio is None:
                first_audio = time.perf_counter() - t0
            yield c
        th_r.join(timeout=self.timeout)
        th_t.join(timeout=self.timeout)
        self.last = {'asr_text': question, 'answer_text': state['answer'],
                     'asr_s': t_asr, 'first_audio_s': first_audio,
                     'total_s': time.perf_counter() - t0,
                     'error': state['error'],
                     'timeline': {'asr': t_asr,
                                  'llm_first_delta': state['llm_first'],
                                  'clause1': state['clause1'],
                                  'tts1_req': state['tts1'],
                                  'first_audio': first_audio,
                                  'total': time.perf_counter() - t0}}


# --------------------------------------------------------------------------
# module level convenience wrappers (lazy singleton)
# --------------------------------------------------------------------------

_CLIENT = None
_CLIENT_LOCK = threading.Lock()


def client():
    global _CLIENT
    with _CLIENT_LOCK:
        if _CLIENT is None:
            _CLIENT = MiniMax()
        return _CLIENT


def asr(pcm, rate=16000):
    return client().asr(pcm, rate)


def llm(prompt, system=None):
    return client().llm(prompt, system)


def llm_stream(prompt, system=None):
    return client().llm_stream(prompt, system)


def tts(text, voice=DEFAULT_VOICE):
    return client().tts(text, voice)


def tts_stream(text, voice=DEFAULT_VOICE):
    return client().tts_stream(text, voice)


def speak_stream(pcm, rate=16000, system=None):
    return client().speak_stream(pcm, rate, system)


# --------------------------------------------------------------------------
# self check
# --------------------------------------------------------------------------

def _self_check(repeat=1):
    here = os.path.dirname(os.path.abspath(__file__))
    wav = os.path.join(here, '_tmp', 'q16k.wav')
    mm = MiniMax()
    print('== MiniMax client self check ==')
    print('cfg  base=%s model=%s keylen=%d  (the key is never printed)'
          % (mm.base, mm.model, len(mm.key)))
    if not os.path.exists(wav):
        print('missing %s' % wav)
        return 1
    with open(wav, 'rb') as fh:
        blob = fh.read()
    pcm = blob
    if blob[:4] == b'RIFF' and b'data' in blob[:64]:
        i = blob.index(b'data')
        sz = int.from_bytes(blob[i + 4:i + 8], 'little')
        pcm = blob[i + 8:i + 8 + sz]
    print('input %s  %d bytes wav / %d bytes pcm / %.3fs'
          % (os.path.basename(wav), len(blob), len(pcm), len(pcm) / 32000.0))

    t0 = time.perf_counter()
    text = mm.asr(pcm)
    print('[ASR ] %-22s %6.3fs  text=%r' % ('asr-1.0', time.perf_counter() - t0, text))

    t0 = time.perf_counter()
    answer = mm.llm(text)
    t_llm = time.perf_counter() - t0
    print('[LLM ] %-22s %6.3fs  usage=%s' % ('non-stream', t_llm,
          json.dumps(mm.stats.get('llm_usage'), ensure_ascii=False)))
    print('       answer=%r' % answer[:60])

    t0 = time.perf_counter()
    mp3 = mm.tts(answer)
    print('[TTS ] %-22s %6.3fs  %d bytes mp3 (ID3 stripped)'
          % ('non-stream', time.perf_counter() - t0, len(mp3)))

    mm.stats.pop('llm_first_token_s', None)
    t0 = time.perf_counter()
    n = 0
    for delta in mm.llm_stream(text):
        n += 1
    print('[LLM ] %-22s first-token=%6.3fs total=%6.3fs chunks=%d usage=%s'
          % ('stream', mm.stats.get('llm_first_token_s', -1), time.perf_counter() - t0, n,
             json.dumps(mm.stats.get('llm_usage'), ensure_ascii=False)))

    mm.stats.pop('tts_first_chunk_s', None)
    t0 = time.perf_counter()
    total = 0
    for chunk in mm.tts_stream(answer):
        total += len(chunk)
    print('[TTS ] %-22s first-chunk=%6.3fs total=%6.3fs %d bytes mp3'
          % ('stream', mm.stats.get('tts_first_chunk_s', -1), time.perf_counter() - t0, total))

    for i in range(repeat):
        t0 = time.perf_counter()
        base = 0
        q = mm.asr(pcm)
        a = mm.llm(q)
        b = mm.tts(a)
        t_base = time.perf_counter() - t0
        print('[BASE] %-22s first-audio=%6.3fs total=%6.3fs %d bytes'
              % ('asr+llm+tts', t_base, t_base, len(b)))

        t0 = time.perf_counter()
        first = None
        nbytes = 0
        for chunk in mm.speak_stream(pcm):
            if first is None:
                first = time.perf_counter() - t0
            nbytes += len(chunk)
        print('[PIPE] %-22s first-audio=%6.3fs total=%6.3fs %d bytes  asr=%r'
              % ('asr+llm(s)+tts(s)', first if first else -1,
                 time.perf_counter() - t0, nbytes, mm.last.get('asr_text')))
    return 0



def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return 0.0
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def _fmt_row(name, runs, unit='s', extra=''):
    med = _median(runs)
    return '| %s | %d | %.3f | %s | %s |' % (
        name, len(runs), med,
        ' '.join('%.3f' % x for x in runs), extra)


def bench(repeat=3, models=('MiniMax-M3.1-Flash', 'MiniMax-M2.7', 'MiniMax-M2.5')):
    """Measure every stage of the chain and print a markdown table.

    Reproduce with:  python -u dl/xiaoai/mm_client.py --bench 3
    """
    here = os.path.dirname(os.path.abspath(__file__))
    wav = os.path.join(here, '_tmp', 'q16k.wav')
    mm = MiniMax()
    with open(wav, 'rb') as fh:
        blob = fh.read()
    pcm = blob
    if blob[:4] == b'RIFF' and b'data' in blob[:64]:
        i = blob.index(b'data')
        sz = int.from_bytes(blob[i + 4:i + 8], 'little')
        pcm = blob[i + 8:i + 8 + sz]
    print('== benchmark  repeat=%d ==' % repeat)
    print('base=%s  conf model=%s  input=%.3fs wav' % (mm.base, mm.model, len(pcm) / 32000.0))

    rows = []
    # --- ASR ---
    asr_r, question = [], ''
    for _ in range(repeat):
        t0 = time.perf_counter()
        question = mm.asr(pcm)
        asr_r.append(time.perf_counter() - t0)
    rows.append(_fmt_row('ASR asr-1.0 (wav)', asr_r, extra='text=%r' % question))
    print('ASR text=%r' % question)

    answer = mm.llm(question)
    print('answer=%r' % answer[:60])

    # --- LLM per model ---
    llm_ns, llm_s_first, llm_s_tot = {}, {}, {}
    for model in models:
        ns, sf, st = [], [], []
        for _ in range(repeat):
            t0 = time.perf_counter()
            mm.llm(question, model=model)
            ns.append(time.perf_counter() - t0)
        for _ in range(repeat):
            mm.stats.pop('llm_first_token_s', None)
            t0 = time.perf_counter()
            for _d in mm.llm_stream(question, model=model):
                pass
            st.append(time.perf_counter() - t0)
            sf.append(mm.stats.get('llm_first_token_s', -1))
        llm_ns[model], llm_s_first[model], llm_s_tot[model] = ns, sf, st
        rows.append(_fmt_row('LLM %s non-stream' % model, ns))
        rows.append(_fmt_row('LLM %s stream first-token' % model, sf))
        rows.append(_fmt_row('LLM %s stream total' % model, st))

    # --- TTS ---
    tts_ns, tts_sf, tts_st, tts_bytes = [], [], [], []
    for _ in range(repeat):
        t0 = time.perf_counter()
        mp3 = mm.tts(answer)
        tts_ns.append(time.perf_counter() - t0)
        tts_bytes.append(len(mp3))
    for _ in range(repeat):
        mm.stats.pop('tts_first_chunk_s', None)
        t0 = time.perf_counter()
        n = 0
        for _c in mm.tts_stream(answer):
            n += 1
        tts_st.append(time.perf_counter() - t0)
        tts_sf.append(mm.stats.get('tts_first_chunk_s', -1))
    rows.append(_fmt_row('TTS speech-02-turbo non-stream', tts_ns, extra='%d bytes' % tts_bytes[-1]))
    rows.append(_fmt_row('TTS speech-02-turbo stream first-chunk', tts_sf))
    rows.append(_fmt_row('TTS speech-02-turbo stream total', tts_st))

    # --- TTS model comparison (stream first chunk) ---
    for tm in ('speech-02-turbo', 'speech-2.5-turbo-preview', 'speech-02-hd'):
        sf, st = [], []
        for _ in range(repeat):
            mm.stats.pop('tts_first_chunk_s', None)
            t0 = time.perf_counter()
            for _c in mm.tts_stream(answer, model=tm):
                pass
            st.append(time.perf_counter() - t0)
            sf.append(mm.stats.get('tts_first_chunk_s', -1))
        rows.append(_fmt_row('TTS %s stream first-chunk' % tm, sf))
        rows.append(_fmt_row('TTS %s stream total' % tm, st))

    # --- chains ---
    base_r = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        q = mm.asr(pcm)
        a = mm.llm(q)
        mm.tts(a)
        base_r.append(time.perf_counter() - t0)
    rows.append(_fmt_row('CHAIN base asr+llm(ns)+tts(ns)', base_r, extra='first byte == total'))

    pipe_r, pipe_tl = [], []
    for _ in range(repeat):
        t0 = time.perf_counter()
        first = None
        for _c in mm.speak_stream(pcm):
            if first is None:
                first = time.perf_counter() - t0
        pipe_r.append(first if first else -1)
        pipe_tl.append(mm.last.get('timeline'))
    rows.append(_fmt_row('CHAIN stream asr+llm(s)+tts(s)', pipe_r, extra='first audio'))
    print('last pipeline timeline: %s' % (pipe_tl[-1],))

    for model in models:
        if model == mm.model:
            continue
        r = []
        for _ in range(repeat):
            t0 = time.perf_counter()
            first = None
            for _c in mm.speak_stream(pcm, model=model):
                if first is None:
                    first = time.perf_counter() - t0
            r.append(first if first else -1)
        rows.append(_fmt_row('CHAIN stream %s' % model, r, extra='first audio'))

    print()
    print('| stage | n | median(s) | runs | note |')
    print('|---|---|---|---|---|')
    for r in rows:
        print(r)
    return rows


if __name__ == '__main__':
    import sys
    rep = 1
    if '--repeat' in sys.argv:
        rep = int(sys.argv[sys.argv.index('--repeat') + 1])
    if '--bench' in sys.argv:
        n = rep
        if '--bench' in sys.argv and len(sys.argv) > sys.argv.index('--bench') + 1:
            try:
                n = int(sys.argv[sys.argv.index('--bench') + 1])
            except ValueError:
                n = rep
        bench(n)
        sys.exit(0)
    sys.exit(_self_check(rep))
