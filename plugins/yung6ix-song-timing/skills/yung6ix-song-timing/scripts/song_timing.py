"""Measure a song: exact length, lyric line/word times, tempo and beats. Everything runs locally."""
import warnings; warnings.filterwarnings("ignore")
# Word starts are shifted 40 ms earlier: the aligner lagged that much on a track with known word times.
import argparse, hashlib, json, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os; os.environ.setdefault("CT2_VERBOSE", "-1")
if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import numpy as np, soundfile as sf, imageio_ffmpeg

FF = imageio_ffmpeg.get_ffmpeg_exe()
SR = 44100
T0 = time.time()
def log(m): print(f"[{time.time()-T0:5.1f}s] {m}", flush=True)
def clock(t, ms=2):
    t = round(t, ms); m = int(t // 60); return f"{m}:{t-60*m:0{3+ms}.{ms}f}"

def decode(path):
    r = subprocess.run([FF, "-v", "error", "-i", str(path), "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
    if r.returncode or not r.stdout: sys.exit("Could not decode audio: " + r.stderr.decode()[-500:])
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()

def separate(y):
    import torch
    from demucs.pretrained import get_model
    from demucs.apply import apply_model
    m = get_model("htdemucs").eval()
    x = torch.from_numpy(y.T); ref = x.mean(0); mu, sd = ref.mean(), ref.std() + 1e-8
    dev = "mps" if torch.backends.mps.is_available() else "cpu"
    with torch.no_grad():
        out = apply_model(m, ((x - mu) / sd)[None], device=dev, shifts=0, split=True, overlap=0.25)[0].cpu() * sd + mu
    voc = out[m.sources.index("vocals")].numpy().T
    return voc, y - voc

def beats(y, hint=None):
    """Fit one steady grid to the whole song; fall back to a beat tracker if the tempo moves."""
    import librosa
    hop = 256; sr = 22050
    mono = librosa.resample(y.mean(1), orig_sr=SR, target_sr=sr)
    env = librosa.onset.onset_strength(y=mono, sr=sr, hop_length=hop); e = env - env.mean(); t = np.arange(len(e)) * hop / sr
    if len(e) < 400 or np.abs(e).sum() < 1e-6: return None, [], None
    S = lambda f: np.abs(np.exp(-2j * np.pi * np.outer(f, t)) @ e) / np.abs(e).sum()
    grid = np.arange(hint * .97, hint * 1.03, .01) if hint else np.arange(65, 200, .05)
    score = lambda b: sum(S(b / 60 * k) for k in (.5, 1, 2, 4))
    s = score(grid); b = grid[int(np.argmax(s))]
    if not hint and b > 140: b /= 2            # report the slower feel; the double is listed as an alternative
    fine = np.arange(b - .05, b + .05, .002); b = float(fine[int(np.argmax(score(fine)))])
    if abs(b - round(b)) < .03: b = float(round(b))
    per = 60 / b
    def phase(lo, hi):                           # best offset of the grid within a slice of the song
        off = np.arange(0, per, .004); n = np.arange(int(lo / per), int(hi / per))
        g = off[:, None] + n * per; return off, np.interp(g, t, env).mean(1)
    off, sc = phase(0, t[-1]); o = float(off[int(np.argmax(sc))])
    drift = []
    for c in np.array_split(np.arange(0, t[-1]), 8):
        of, q = phase(c[0], c[-1]); d = (of - o + per / 2) % per - per / 2; near = np.abs(d) < per / 6
        drift.append(float(d[near][int(np.argmax(q[near]))]))
    spread = float(np.median(np.abs(drift)))
    if spread > .04:
        _, bb = librosa.beat.beat_track(onset_envelope=env, sr=sr, hop_length=hop, trim=False, units="time", bpm=hint)
        return round(60 / float(np.median(np.diff(bb))), 1), [round(float(x), 3) for x in bb], None
    o = (o - .017) % per                         # onset detector lags 17 ms (measured on click tracks)
    return round(b, 2), [round(float(x), 3) for x in np.arange(o, len(y) / SR, per)], round(spread, 3)

ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "x x twenty thirty forty fifty sixty seventy eighty ninety".split()
def num(n):
    if n < 20: return ONES[n]
    if n < 100: return TENS[n // 10] + (ONES[n % 10] if n % 10 else "")
    if 100 < n < 1000 and n % 100: return ONES[n // 100] + ("oh" if n % 100 < 10 else "") + num(n % 100)   # 405 = four oh five
    if n < 1000: return ONES[n // 100] + "hundred" + (num(n % 100) if n % 100 else "")
    if n < 1000000: return num(n // 1000) + "thousand" + (num(n % 1000) if n % 1000 else "")
    return "".join(ONES[int(c)] for c in str(n))
SAY = {}
def norm(w):
    import unicodedata
    w = SAY.get(w.lower().replace("’", "'").strip(".,!?()[]\""), w)
    w = w.lower().replace("6ix", "six").replace("’", "'").replace("&", "and").replace("$", "s").replace("%", "percent")
    w = "".join(c for c in unicodedata.normalize("NFKD", w) if not unicodedata.combining(c))
    w = re.sub(r"\d+", lambda m: num(int(m[0])), w)
    return re.sub(r"[^a-z']", "", w).strip("'").upper()

def read_lyrics(path):
    p = Path(path)
    if p.suffix.lower() in (".rtf", ".docx", ".doc"):
        import shutil
        if not shutil.which("textutil"): sys.exit("Save the lyrics as a plain .txt file and try again.")
        txt = subprocess.run(["textutil", "-convert", "txt", "-stdout", str(p)], capture_output=True, check=True).stdout.decode()
    else: txt = p.read_text(encoding="utf-8-sig", errors="replace")
    lines = [re.sub(r"^\s*(\[[\d:.]+\])+", "", l).strip() for l in txt.replace("\u2028", "\n").splitlines()]
    return [l for l in lines if l and not re.fullmatch(r"[\[(]?\s*(intro|verse|hook|chorus|bridge|outro|pre-?chorus|refrain|interlude|post-?chorus)\b[^\])]{0,30}[\])]?:?", l, re.I)
            and not re.fullmatch(r"\[.*\]", l)]

def transcribe(v16, lang):
    from faster_whisper import WhisperModel
    m = WhisperModel("small", device="cpu", compute_type="int8")
    segs, _ = m.transcribe(v16, language=lang, word_timestamps=True, vad_filter=False, condition_on_previous_text=False)
    return [{"text": s.text.strip(), "start": float(s.start), "end": float(s.end), "words": [(w.word.strip(), float(w.start), float(w.end)) for w in s.words or []]} for s in segs]

def emissions(v16):
    """Letter probabilities per 20 ms, in 20 s windows with 2 s context so memory stays flat."""
    import torch, torchaudio
    b = torchaudio.pipelines.WAV2VEC2_ASR_BASE_960H; dev = "mps" if torch.backends.mps.is_available() else "cpu"; m = b.get_model().eval().to(dev)
    hop, win, ctx = 320, 1000, 100; n = len(v16) // hop; out = []
    with torch.inference_mode():
        for s in range(0, n, win):
            a = max(0, s - ctx); e = min(n, s + win + ctx)
            x = torch.from_numpy(np.pad(v16[a*hop:e*hop], (0, 400)))[None]
            em = m(x.to(dev))[0][0].float().cpu().log_softmax(-1)
            keep = em[s-a:s-a+min(win, n-s)]
            if len(keep): out.append(keep)
    return torch.cat(out), {c: i for i, c in enumerate(b.get_labels())}

def align(lines, em, labels, star_cost):
    import torch, torchaudio.functional as F
    star = em.shape[1]
    em = torch.cat([em, torch.full((len(em), 1), -star_cost)], 1)   # wildcard: ad-libs / words not in the sheet
    toks, own, words = [star], [None], []
    for li, line in enumerate(lines):
        for w in line.split():
            t = norm(w); words.append({"line": li, "word": w, "ok": bool(t)}); wi = len(words) - 1
            if t:
                if own[-1] is not None: toks.append(labels["|"]); own.append(None)
                for c in t: toks.append(labels[c]); own.append(wi)
        if toks[-1] != star: toks.append(star); own.append(None)
    need = len(toks) + sum(a == b for a, b in zip(toks, toks[1:]))
    if need > len(em): raise ValueError(f"Lyrics have too many letters ({need}) for this audio ({len(em)} frames). Wrong song or section?")
    path, sc = F.forced_align(em[None], torch.tensor([toks]), blank=0)
    for sp, wi in zip(F.merge_tokens(path[0], sc[0].exp()), own):
        if wi is None: continue
        w = words[wi]; w.setdefault("start", max(0, sp.start * .02 - .04)); w["end"] = sp.end * .02; w.setdefault("p", []).append(sp.score)
    for w in words: w["conf"] = round(float(np.mean(w.pop("p"))), 3) if "p" in w else 0.0
    return words

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio"); ap.add_argument("--lyrics"); ap.add_argument("--out", required=True)
    ap.add_argument("--bpm", type=float, help="known tempo, fixes half/double-time guesses")
    ap.add_argument("--language", default="en", help="for the draft transcript")
    ap.add_argument("--frames", action="store_true", help="video input: save a frame at each lyric line")
    ap.add_argument("--star-cost", type=float, default=1.0)
    ap.add_argument("--say", action="append", default=[], help="how a word is sung, e.g. \"2nite=tonight\"")
    a = ap.parse_args(); SAY.update({k.lower(): v for k, v in (x.split("=", 1) for x in a.say)}); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    import librosa
    y = decode(a.audio); dur = len(y) / SR; log(f"length {clock(dur, 3)} ({dur:.3f}s)")
    key = hashlib.sha1(y.tobytes()).hexdigest()[:12]; vf = out / "vocals.flac"; kf = out / ".audio-id"
    if vf.exists() and kf.exists() and kf.read_text() == key:
        voc = sf.read(vf, dtype="float32")[0]; inst = y[:len(voc)] - voc; log("reusing separated vocals")
    else:
        voc, inst = separate(y); sf.write(vf, np.clip(voc, -1, 1), SR); kf.write_text(key); log("vocals separated")
    v16 = librosa.resample(voc.mean(1), orig_sr=SR, target_sr=16000).astype(np.float32)
    hf = out / ".heard.json"; hk = key + a.language; heard = None
    if hf.exists():
        c = json.loads(hf.read_text(encoding="utf-8")); heard = c["heard"] if c["key"] == hk else None
    with ThreadPoolExecutor() as ex:
        fb = ex.submit(beats, inst, a.bpm); fw = ex.submit(transcribe, v16, a.language) if not heard else None
        em, labels = emissions(v16); heard = heard or fw.result(); bpm, bt, spread = fb.result()
    log("beats, transcript and letter map done")
    hf.write_text(json.dumps({"key": hk, "heard": heard}), encoding="utf-8")
    draft = not a.lyrics
    lines = read_lyrics(a.lyrics) if a.lyrics else [s["text"] for s in heard if s["text"]]
    if not lines and not draft: sys.exit("The lyrics file has no lines to align.")
    if not lines: log("no words heard: measuring length and beats only")
    if draft: (out / "draft_lyrics.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if draft:                                   # draft text has holes, so keep each line where it was heard
        words = []
        for li, g in enumerate([g for g in heard if g["text"]]):
            lo = max(0, int((g["start"] - .6) * 50)); hi = min(len(em), int((g["end"] + .6) * 50))
            try: ws = align([g["text"]], em[lo:hi], labels, a.star_cost)
            except ValueError: ws = [{"word": w, "ok": bool(norm(w)), "start": s_ - lo * .02, "end": e_ - lo * .02, "conf": 0.0} for w, s_, e_ in g["words"]]
            for w in ws:
                w["line"] = li
                if "start" in w: w["start"] += lo * .02; w["end"] += lo * .02
            words += ws
    else: words = align(lines, em, labels, a.star_cost)
    log("lyrics aligned")
    # Second opinion: nearest place Whisper heard the same word (nearest, because hooks repeat).
    hw = {}
    for g in heard:
        for w, s_, _ in g["words"]: hw.setdefault(norm(w), []).append(s_)
    for w in words:
        if "start" in w and norm(w["word"]) in hw: w["other"] = min(hw[norm(w["word"])], key=lambda x: abs(x - w["start"]))
    for w in words:                              # an unsure word stretched over an ad-lib: keep its start, trim its tail
        if "start" in w and w["conf"] < .25 and w["end"] - w["start"] > 1: w["end"] = w["start"] + .6
    # Stability: does the line move when the aligner is stricter or looser about ad-libs?
    first = lambda ws: {li: min(w["start"] for w in ws if w["line"] == li and "start" in w) for li in {w["line"] for w in ws if "start" in w}}
    alts = [] if draft else [first(align(lines, em, labels, c)) for c in (a.star_cost * .5, a.star_cost * 2)]
    # Runs of 4+ identical lines on a steady beat: put strays back on the pattern the others agree on.
    snapped = {}
    if bpm and spread is not None and not draft:
        f0 = first(words); k = 0
        while k < len(lines):
            e = k
            while e < len(lines) and norm(lines[e]) == norm(lines[k]): e += 1
            if e - k >= 4 and all(x in f0 for x in range(k, e)):
                st_ = np.array([f0[x] for x in range(k, e)]); n = np.arange(e - k); half = 30 / bpm
                gap = max(1, round(float(np.median(np.diff(st_))) / half)) * half; o = float(np.median(st_ - n * gap))
                off = np.abs(st_ - (o + n * gap)) > .12
                if (~off).mean() >= .7 and off.any():
                    ref = k + int(np.where(~off)[0][0]); rw = [w for w in words if w["line"] == ref]
                    for q in np.where(off)[0]:
                        t = o + q * gap; snapped[k + int(q)] = round(t - f0[k + int(q)], 2)
                        for w, r in zip([w for w in words if w["line"] == k + q], rw):
                            w.pop("other", None)
                            if "start" in r: w["start"] = r["start"] - f0[ref] + t; w["end"] = r["end"] - f0[ref] + t
            k = e
    res = []
    for li, text in enumerate(lines):
        ws = [w for w in words if w["line"] == li and "start" in w]
        if not ws: res.append({"text": text, "start": None, "end": None, "check": ["nothing to align"]}); continue
        conf = float(np.mean([w["conf"] for w in ws])); d = [w["start"] - w["other"] for w in ws if "other" in w]
        near = sum(abs(x) < .3 for x in d); confirmed = near >= 2 and near >= .4 * len(ws)
        moved = max([abs(x[li] - ws[0]["start"]) for x in alts if li in x] or [0]); why = []
        if li in snapped: why.append(f"placed by repeat pattern, moved {snapped[li]:+.2f}s")
        else:
            if conf < .45 and not confirmed and (conf < .25 or draft or moved > .12 or not near): why.append(f"low confidence {conf:.2f}")
            if moved > .12: why.append(f"start unsure by {moved:.2f}s")
        gap = max([b["start"] - a_["end"] for a_, b in zip(ws, ws[1:])] or [0])
        if gap > 2: why.append(f"{gap:.1f}s gap inside line")
        res.append({"text": text, "start": round(ws[0]["start"], 2), "end": round(ws[-1]["end"], 2), "confidence": round(conf, 2),
                    "confirmed_by_second_method": bool(confirmed), "check": why,
                    "words": [{"word": w["word"], "start": round(w["start"], 2), "end": round(w["end"], 2), "conf": w["conf"]} for w in ws]})
    timed = [r for r in res if r["start"] is not None]
    for r, nx in zip(timed, timed[1:]):          # captions must not overlap
        if r["start"] < nx["start"] < r["end"]: r["end"] = nx["start"]
    # Vocal that no lyric line covers: missing words, ad-libs or a skipped section.
    h = 1600; rms = np.sqrt(np.mean(v16[:len(v16)//h*h].reshape(-1, h) ** 2, 1)); loud = rms > .15 * np.percentile(rms, 95)
    for r in res:
        for w in r.get("words", []): loud[max(0, int(w["start"]*10) - 4):int(w["end"]*10) + 5] = False
    holes, i = [], 0
    while res and i < len(loud):                 # nothing to compare against when no words were heard
        j = i
        while j < len(loud) and loud[j:j+4].any(): j += 1
        if j - i >= 12: holes.append([round(i / 10, 1), round(j / 10, 1)])
        i = j + 1
    data = {"uncovered_vocals": holes, "file": str(a.audio), "length_seconds": round(dur, 3), "length": clock(dur, 3), "lyrics_source": "whisper draft" if draft else a.lyrics,
            "bpm": bpm, "bpm_alternatives": [bpm / 2, bpm * 2] if bpm else [], "beat_grid_wobble_seconds": spread, "beats": bt, "lines": res}
    (out / "timing.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    good = [r for r in res if r["start"] is not None]
    st = lambda t: "{:02d}:{:02d}:{:02d},{:03d}".format(*(lambda m: (m//3600000, m//60000%60, m//1000%60, m%1000))(round(t*1000)))
    (out / "lyrics.srt").write_text("\n".join(f"{i}\n{st(r['start'])} --> {st(r['end'])}\n{r['text']}\n" for i, r in enumerate(good, 1)), encoding="utf-8")
    (out / "lyrics.lrc").write_text("\n".join(f"[{int(round(r['start'],2)//60):02d}:{round(r['start'],2)%60:05.2f}]{r['text']}" for r in good) + "\n", encoding="utf-8")
    flagged = sum(bool(r["check"]) for r in res)
    rep = [f"Length: {data['length']}", f"Tempo: {bpm} BPM (could be felt as {data['bpm_alternatives']}), {len(bt)} beats, " + (f"grid drift {spread}s" if spread is not None else "tempo varies or grid unclear: check beats by ear"),
           f"Lyrics: {data['lyrics_source']}, {len(res)} lines, {flagged} to check by ear", *[f"Vocal with no lyric: {clock(x)} to {clock(z)}" for x, z in holes], ""]
    rep += [f"{clock(r['start']) if r['start'] is not None else '  ?  '}  {r['text']}" + (f"   <-- CHECK: {'; '.join(r['check'])}" if r["check"] else "") for r in res]
    (out / "report.txt").write_text("\n".join(rep) + "\n", encoding="utf-8"); print("\n".join(rep))
    if a.frames:
        fd = out / "frames"; fd.mkdir(exist_ok=True)
        def grab(ir):
            i, r = ir; f = fd / f"{i:03d}_{r['start']:.2f}s.jpg"
            subprocess.run([FF, "-v", "error", "-y", "-ss", str(r["start"]), "-i", a.audio, "-frames:v", "1", "-vf", "scale=768:-2", str(f)])
            return f.exists()
        with ThreadPoolExecutor(4) as ex: n = sum(ex.map(grab, enumerate(good, 1)))
        log(f"{n}/{len(good)} frames saved")
    log("done")
main()
