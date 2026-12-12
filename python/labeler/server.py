"""Cut and label "哦津津" calls out of longer recordings (e.g. audio of videos), for training her little call model.

    python python/labeler/server.py            # then open http://127.0.0.1:5182

Put recordings (mp3 / m4a / mp4 / wav / flac / webm ... anything ffmpeg reads) into voice_data/raw/. The page shows
one as a waveform: drag over a call, pick its mood and actions, save. The cut is taken from the recording itself
(decoded once to a 44.1 kHz mono wav in voice_data/.cache/), not re-encoded by the browser.

Output (voice_data/dataset/):
    <mood>/<mood>_0001.wav     each saved call, sorted into a folder per mood
    metadata.jsonl              one line per call: id, file, mood, actions, text, quality, note, source, start, end
    metadata.csv                the same as a table (rewritten after every change), for training scripts / Excel
Deleted calls go to voice_data/trash/ (file and its metadata line), nothing is thrown away.
The mood and action lists are in voice_data/labels.json (editable on the page or by hand).

Downloading: paste video links (or Bilibili share text, the links are picked out of it) on the page; yt-dlp
fetches the best audio stream of each, one after another, into raw/ as "<title> [<id>].<ext>". Optional: the
logged-in cookies of a local browser (Bilibili answers HTTP 412 or wants a login now and then).

Only listens on 127.0.0.1. Standard library + ffmpeg and yt-dlp on PATH.
"""

from __future__ import annotations

import csv
import itertools
import json
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import wave
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
DATA = ROOT / "voice_data"
RAW, CACHE, DATASET, TRASH = DATA / "raw", DATA / ".cache", DATA / "dataset", DATA / "trash"
META = DATASET / "metadata.jsonl"
LABELS = DATA / "labels.json"
COOKIES = DATA / "cookies.txt"       # optional: a logged-in Bilibili session exported from the browser (Netscape format)
SR = 44100
PORT = 5182

DEFAULT_LABELS = {
    "moods": ["开心", "撒娇", "享受", "疑问", "惊讶", "委屈", "生气", "困", "叫人", "其他"],
    "actions": ["被摸头", "被捏脸", "被戳", "吃饭团", "跳起来", "跳上座位", "睡觉", "醒来", "发呆", "看手机", "摸猫", "走路", "叫人"],
    "qualities": ["干净", "有背景音", "有杂音"],
}
AUDIO_EXT = {".mp3", ".m4a", ".mp4", ".wav", ".flac", ".webm", ".ogg", ".opus", ".aac", ".mkv", ".mov", ".flv"}


def setup() -> None:
    for d in (RAW, CACHE, DATASET, TRASH):
        d.mkdir(parents=True, exist_ok=True)
    gi = DATA / ".gitignore"
    if not gi.exists():                  # downloaded audio is not ours to publish: keep the whole folder out of git
        gi.write_text("# local voice data (downloads, cuts): never committed\n*\n", encoding="utf-8")
    if not LABELS.exists():
        LABELS.write_text(json.dumps(DEFAULT_LABELS, ensure_ascii=False, indent=1), encoding="utf-8")


def raw_path(name: str) -> Path:
    p = (RAW / Path(name).name).resolve()          # a bare file name inside raw/, nothing else
    if p.parent != RAW.resolve() or not p.is_file():
        raise FileNotFoundError(name)
    return p


VENV_PY = next((p for p in (HERE / ".venv" / "Scripts" / "python.exe", HERE / ".venv" / "bin" / "python") if p.exists()),
               Path(sys.executable))   # 人声分离用的环境（PyTorch + audio-separator）：labeler/.venv 优先，没有就用当前 Python
SEP: dict[str, dict] = {}                                # recording -> {status: queued|running|done|failed, step, error}
SEPQ: "queue.Queue[str]" = queue.Queue()


def vocals_wav(name: str) -> Path:
    """The recording's vocals (music taken out by separate.py), next to its decoded wav in the cache."""
    return CACHE / (raw_path(name).name + ".vocals.wav")


def has_vocals(name: str) -> bool:
    v = vocals_wav(name)
    return v.exists() and v.stat().st_mtime >= raw_path(name).stat().st_mtime


def queue_separation(name: str) -> dict:
    raw_path(name)                                       # (a file in raw/)
    if not VENV_PY.exists():
        raise ValueError("分离环境还没装好（需要 audio-separator，见 README）")
    job = SEP.get(name)
    if job and job["status"] in ("queued", "running"):
        return job
    SEP[name] = {"status": "queued", "step": "", "error": ""}
    SEPQ.put(name)
    return SEP[name]


def run_separation(name: str) -> None:
    job = SEP[name]
    job["status"] = "running"
    p = subprocess.Popen([str(VENV_PY), str(HERE / "separate.py"), str(raw_path(name)), str(vocals_wav(name))],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=str(HERE),
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    tail = []
    for raw in p.stdout:
        line = raw.decode("utf-8", "replace").strip()
        if line.startswith("STEP "):
            job["step"] = {"decode": "解码", "load model": "加载模型（第一次会下载）", "separate": "分离中",
                           "write": "保存"}.get(line[5:], line[5:])
        elif line:
            tail = (tail + [line])[-5:]
    p.wait()
    if p.returncode == 0 and has_vocals(name):
        job.update(status="done", step="完成")
    else:
        job.update(status="failed", error=" | ".join(tail)[-400:])


def separation_worker() -> None:
    while True:
        name = SEPQ.get()
        try:
            run_separation(name)
        except Exception as e:
            SEP[name].update(status="failed", error=str(e)[-400:])


def cached_wav(name: str) -> Path:
    src = raw_path(name)
    out = CACHE / (src.name + ".wav")
    if not out.exists() or out.stat().st_mtime < src.stat().st_mtime:
        tmp = out.with_suffix(".tmp.wav")
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vn",
                        "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", str(tmp)], check=True)
        tmp.replace(out)
    return out


def read_meta() -> list[dict]:
    if not META.exists():
        return []
    return [json.loads(line) for line in META.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_meta(rows: list[dict]) -> None:
    META.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    with open(DATASET / "metadata.csv", "w", encoding="utf-8-sig", newline="") as f:     # -sig: Excel reads 中文
        w = csv.writer(f)
        w.writerow(["id", "file", "mood", "moods", "intensity", "actions", "text", "quality", "note", "source", "version", "start", "end", "seconds"])
        for r in rows:
            w.writerow([r["id"], r["file"], r["mood"], "|".join(moods_of(r)), intensity_of(r), "|".join(r["actions"]), r["text"], r["quality"], r["note"],
                        r["source"], r.get("version", "原声"), r["start"], r["end"], round(r["end"] - r["start"], 3)])


def intensity_of(r: dict) -> int:
    """How strong the mood is: 1 轻, 2 中, 3 强 (clips saved before there was one: 2)."""
    return int(r.get("intensity") or 2)


def clamp_intensity(v) -> int:
    try:
        return min(3, max(1, int(v)))
    except (TypeError, ValueError):
        return 2


def moods_of(r: dict) -> list[str]:
    """All the moods of a clip, the main one first (clips saved before there were several: just their one)."""
    return r.get("moods") or [r["mood"]]


def safe_folder(mood: str) -> str:
    s = "".join(c for c in mood if c.isalnum() or c in "-_ ").strip()
    return s or "其他"


def save_clip(body: dict) -> dict:
    src = body["source"]
    start, end = float(body["start"]), float(body["end"])
    if end - start < 0.05:
        raise ValueError("selection too short")
    # moods: the first is the main one (its folder); the others go along with it. Old clients send "mood" only.
    moods = [safe_folder(str(m)) for m in (body.get("moods") or [body.get("mood") or "其他"]) if str(m).strip()]
    moods = list(dict.fromkeys(moods)) or ["其他"]
    mood = moods[0]
    vocals = body.get("version") == "vocals"
    if vocals and not has_vocals(src):
        raise ValueError("这段录音还没有分离出人声")
    wav = vocals_wav(src) if vocals else cached_wav(src)
    with wave.open(str(wav), "rb") as r:
        sr, n = r.getframerate(), r.getnframes()
        a, b = max(0, int(start * sr)), min(n, int(end * sr))
        r.setpos(a)
        frames = r.readframes(b - a)
        params = r.getparams()
    rows = read_meta()
    folder = DATASET / mood
    folder.mkdir(exist_ok=True)
    k = 1 + max([int(p.stem.rsplit("_", 1)[-1]) for p in folder.glob(f"{mood}_*.wav") if p.stem.rsplit("_", 1)[-1].isdigit()] or [0])
    out = folder / f"{mood}_{k:04d}.wav"
    with wave.open(str(out), "wb") as w:
        w.setparams(params)
        w.writeframes(frames)
    row = {"id": f"{mood}_{k:04d}", "file": f"{mood}/{out.name}", "mood": mood, "moods": moods, "intensity": clamp_intensity(body.get("intensity")), "version": "人声" if vocals else "原声",
           "actions": [str(x) for x in body.get("actions") or []], "text": body.get("text") or "",
           "quality": body.get("quality") or "", "note": body.get("note") or "", "source": src,
           "start": round(a / sr, 6), "end": round(b / sr, 6), "created": time.strftime("%Y-%m-%d %H:%M:%S")}
    rows.append(row)
    write_meta(rows)
    return row


def next_id(mood: str) -> tuple[str, Path]:
    folder = DATASET / mood
    folder.mkdir(exist_ok=True)
    k = 1 + max([int(p.stem.rsplit("_", 1)[-1]) for p in folder.glob(f"{mood}_*.wav") if p.stem.rsplit("_", 1)[-1].isdigit()] or [0])
    return f"{mood}_{k:04d}", folder / f"{mood}_{k:04d}.wav"


def update_clip(body: dict) -> dict:
    """Change a saved clip: its labels, and (start / end given and different) its bounds, cut again from the same
    version (原声 / 人声) of its recording. A new main mood moves it to that mood's folder under a new number. The
    audio it had before a re-cut goes to trash/."""
    rows = read_meta()
    hit = [r for r in rows if r["id"] == body["id"]]
    if not hit:
        raise FileNotFoundError(body["id"])
    r = hit[0]
    old_file = DATASET / r["file"]
    moods = [safe_folder(str(m)) for m in (body.get("moods") or moods_of(r)) if str(m).strip()]
    moods = list(dict.fromkeys(moods)) or ["其他"]
    start = float(body.get("start", r["start"]))
    end = float(body.get("end", r["end"]))
    if end - start < 0.05:
        raise ValueError("selection too short")
    # only a change of bounds (more than ~1 ms) needs the recording: labels alone can change even without it
    recut = abs(start - r["start"]) > 0.001 or abs(end - r["end"]) > 0.001
    if recut:
        vocals = r.get("version") == "人声"
        wav = vocals_wav(r["source"]) if vocals else cached_wav(r["source"])
        if not wav.exists():
            raise ValueError("要改边界，但这段录音的人声版本不在了：先重新分离，或只改标签")
        with wave.open(str(wav), "rb") as w:
            sr, n, params = w.getframerate(), w.getnframes(), w.getparams()
            a, b = max(0, int(start * sr)), min(n, int(end * sr))
            w.setpos(a)
            frames = w.readframes(b - a)
    if moods[0] != r["mood"]:
        cid, out = next_id(moods[0])
    else:
        cid, out = r["id"], old_file
    if recut:
        if old_file.exists():
            shutil.move(str(old_file), str(TRASH / f"{int(time.time())}_edited_{old_file.name}"))
        with wave.open(str(out), "wb") as w:
            w.setparams(params)
            w.writeframes(frames)
        r["start"], r["end"] = round(a / sr, 6), round(b / sr, 6)
    elif out != old_file:
        shutil.move(str(old_file), str(out))
    r.update({"id": cid, "file": f"{moods[0]}/{out.name}", "mood": moods[0], "moods": moods,
              "intensity": clamp_intensity(body.get("intensity", intensity_of(r))),
              "actions": [str(x) for x in body.get("actions", r["actions"])], "text": body.get("text", r["text"]) or "",
              "quality": body.get("quality", r["quality"]) or "", "note": body.get("note", r["note"]) or "",
              "edited": time.strftime("%Y-%m-%d %H:%M:%S")})
    write_meta(rows)
    return r


def delete_clip(cid: str) -> None:
    rows = read_meta()
    keep = [r for r in rows if r["id"] != cid]
    gone = [r for r in rows if r["id"] == cid]
    for r in gone:
        f = DATASET / r["file"]
        if f.exists():
            shutil.move(str(f), str(TRASH / f"{int(time.time())}_{f.name}"))
        with open(TRASH / "deleted.jsonl", "a", encoding="utf-8") as t:
            t.write(json.dumps(r, ensure_ascii=False) + "\n")
    write_meta(keep)


UPLOAD_TYPES = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/wav": ".wav", "video/webm": ".webm"}


def save_upload(h: BaseHTTPRequestHandler, name: str) -> str:
    """A recording made on the page (tab audio): into raw/ as "<name or 录音>_<date time>.<ext>"."""
    n = int(h.headers.get("Content-Length") or 0)
    if n <= 0:
        raise ValueError("空的录音")
    if n > 500_000_000:
        raise ValueError("录音太大（超过 500 MB）")
    ctype = (h.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    ext = UPLOAD_TYPES.get(ctype, ".webm")
    base = "".join(c for c in name if c.isalnum() or c in "-_ ").strip()[:60] or "录音"
    out = RAW / f"{base}_{time.strftime('%Y%m%d_%H%M%S')}{ext}"
    left = n
    with open(out, "wb") as f:
        while left > 0:
            chunk = h.rfile.read(min(left, 1 << 20))
            if not chunk:
                break
            f.write(chunk)
            left -= len(chunk)
    if left:
        out.unlink(missing_ok=True)
        raise ValueError("录音没传完")
    return out.name


def peak_of(name: str) -> float:
    """Loudest sample of a recording (0..1), from its decoded wav: ~0 means the capture got no sound."""
    from array import array
    with wave.open(str(cached_wav(name)), "rb") as r:
        a = array("h", r.readframes(r.getnframes()))
    return max((abs(v) for v in a), default=0) / 32768


def file_list() -> list[dict]:
    counts: dict[str, int] = {}
    for r in read_meta():
        counts[r["source"]] = counts.get(r["source"], 0) + 1
    files = sorted((p for p in RAW.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXT), key=lambda p: p.name)
    return [{"name": p.name, "clips": counts.get(p.name, 0), "mb": round(p.stat().st_size / 1e6, 1),
             "vocals": has_vocals(p.name), "sep": SEP.get(p.name)} for p in files]


# --- downloads (yt-dlp), one at a time in a worker thread -----------------------------------------------------------
JOBS: list[dict] = []                 # newest last: {id, url, status: queued|running|done|failed, percent, line, file}
JOBQ: "queue.Queue[dict]" = queue.Queue()
JOB_IDS = itertools.count(1)
URL_RE = re.compile(r"https?://[^\s<>\"'，。；、]+")
BROWSERS = {"edge", "chrome", "firefox", "brave", "opera", "vivaldi", "chromium"}


def links_in(text: str) -> list[str]:
    """The http(s) links in pasted text (Bilibili's share text is "【title】 https://b23.tv/xxxx"), deduplicated."""
    return list(dict.fromkeys(m.rstrip(").,】]") for m in URL_RE.findall(text)))


def clean_url(u: str) -> str:
    """Bilibili links without the tracking (spm_id_from, vd_source, share_*...): only the video and its part (?p=)."""
    pu = urlparse(u)
    if pu.netloc.endswith("bilibili.com") and "/video/" in pu.path:
        p = parse_qs(pu.query).get("p")
        return f"https://www.bilibili.com{pu.path}" + (f"?p={p[0]}" if p and p[0].isdigit() else "")
    return u


def queue_downloads(body: dict) -> list[dict]:
    urls = links_in(str(body.get("text") or ""))
    if not urls:
        raise ValueError("没找到链接（需要 http:// 或 https:// 开头）")
    cookies = body.get("cookies") or None
    if cookies == "file":
        if not COOKIES.is_file():
            raise ValueError(f"没找到 {COOKIES}：先用浏览器扩展导出 bilibili.com 的 cookies 存成这个文件")
    elif cookies and cookies not in BROWSERS:
        raise ValueError(f"unknown browser {cookies}")
    jobs = []
    for u in map(clean_url, urls):
        job = {"id": next(JOB_IDS), "url": u, "status": "queued", "percent": 0.0, "line": "", "file": None,
               "cookies": cookies, "all_parts": bool(body.get("all_parts"))}
        JOBS.append(job)
        JOBQ.put(job)
        jobs.append(job)
    return jobs


def run_download(job: dict) -> None:
    exe = shutil.which("yt-dlp")
    if not exe:
        job.update(status="failed", line="没找到 yt-dlp（winget install yt-dlp.yt-dlp）")
        return
    cmd = [exe, "--newline", "--progress", "--no-simulate", "--encoding", "utf-8", "--print", "after_move:filepath",
           "-f", "bestaudio/best", "-o", str(RAW / "%(title).80s [%(id)s].%(ext)s"), "--no-mtime"]
    if not job["all_parts"]:
        cmd.append("--no-playlist")
    if job["cookies"] == "file":
        cmd += ["--cookies", str(COOKIES)]
    elif job["cookies"]:
        cmd += ["--cookies-from-browser", job["cookies"]]
    cmd += ["--", job["url"]]                      # "--": the link can never be read as an option
    job["status"] = "running"
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=str(RAW),
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    files, errors = [], []
    for raw in p.stdout:
        line = raw.decode("utf-8", "replace").strip()
        if not line:
            continue
        m = re.search(r"\[download\]\s+([\d.]+)%", line)
        if m:
            job["percent"] = float(m.group(1))
        elif line.startswith("ERROR"):
            errors.append(line)
        elif Path(line).suffix and Path(line).is_absolute() and Path(line).exists():
            files.append(Path(line).name)          # --print after_move:filepath
        job["line"] = line[-200:]
    p.wait()
    if p.returncode == 0 and files:
        job.update(status="done", percent=100.0, file=", ".join(files), line=f"已下载 {len(files)} 个文件")
    else:
        err = errors[-1] if errors else job["line"]
        job.update(status="failed", line=f"{hint(err)}（{err[-160:]}）")


def hint(err: str) -> str:
    """A plain-words reading of yt-dlp's usual errors."""
    e = err.lower()
    if "412" in e or "precondition" in e:
        return "B 站拒绝了请求：在下拉框里选“借用 Edge/Chrome 的登录”再试"
    if "netscape" in e or ("cookies" in e and "file" in e and ("invalid" in e or "load" in e)):
        return "cookies.txt 的格式不对：要用扩展导出的 Netscape 格式（以 # Netscape HTTP Cookie File 开头）"
    if "cookie" in e and ("lock" in e or "permission" in e or "could not copy" in e or "decrypt" in e):
        return "读不到浏览器的登录信息：先把那个浏览器完全关掉（包括后台）再试，或换一个浏览器"
    if "login" in e or "登录" in err or "premium" in e or "vip" in e:
        return "这个视频要登录（或大会员）才能下：选“借用浏览器的登录”"
    if "unsupported url" in e:
        return "不是视频页面的链接"
    if "10061" in e or "connection" in e or "timed out" in e or "getaddrinfo" in e:
        return "连不上：检查网络或链接"
    if "404" in e or "not found" in e or "不存在" in err:
        return "视频不存在或已删除"
    return "下载失败"


def download_worker() -> None:
    while True:
        job = JOBQ.get()
        try:
            run_download(job)
        except Exception as e:                     # keep the worker alive whatever one download does
            job.update(status="failed", line=str(e)[-300:])


def summary() -> dict:
    rows = read_meta()
    by: dict[str, int] = {}
    for r in rows:
        by[r["mood"]] = by.get(r["mood"], 0) + 1
    return {"total": len(rows), "seconds": round(sum(r["end"] - r["start"] for r in rows), 1), "by_mood": by}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):            # quiet: only errors
        pass

    def send(self, data: bytes, ctype: str, code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def json(self, obj, code: int = 200) -> None:
        self.send(json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8", code)

    def body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/index.html"):
                self.send((HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
            elif u.path == "/api/state":
                self.json({"files": file_list(), "labels": json.loads(LABELS.read_text(encoding="utf-8")),
                           "summary": summary(), "raw": str(RAW), "dataset": str(DATASET)})
            elif u.path == "/api/audio":
                wav = vocals_wav(q["f"]) if q.get("v") == "vocals" else cached_wav(q["f"])
                self.send(wav.read_bytes(), "audio/wav")
            elif u.path == "/api/sep":
                self.json({"job": SEP.get(q["f"]), "vocals": has_vocals(q["f"]), "ready": VENV_PY.exists()})
            elif u.path == "/api/jobs":
                self.json({"jobs": JOBS[-30:], "ytdlp": bool(shutil.which("yt-dlp")), "cookies_file": COOKIES.is_file(),
                           "cookies_path": str(COOKIES)})
            elif u.path == "/api/clips":
                self.json([r for r in read_meta() if r["source"] == q["f"]])
            elif u.path == "/api/clip":
                rows = [r for r in read_meta() if r["id"] == q["id"]]
                if not rows:
                    raise FileNotFoundError(q["id"])
                self.send((DATASET / rows[0]["file"]).read_bytes(), "audio/wav")
            else:
                self.json({"error": "not found"}, 404)
        except FileNotFoundError as e:
            self.json({"error": f"not found: {e}"}, 404)
        except subprocess.CalledProcessError:
            self.json({"error": "ffmpeg could not read this file"}, 500)

    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/api/upload":                # a recording from the page (raw audio bytes, not JSON)
            try:
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                name = save_upload(self, q.get("name", ""))
                p = peak_of(name)
                self.json({"file": name, "peak": round(p, 4), "silent": p < 0.003})
            except ValueError as e:
                self.json({"error": str(e)}, HTTPStatus.BAD_REQUEST)
            return
        try:
            b = self.body()
            if u.path == "/api/save":
                self.json({"clip": save_clip(b), "summary": summary()})
            elif u.path == "/api/update":
                self.json({"clip": update_clip(b), "summary": summary()})
            elif u.path == "/api/delete":
                delete_clip(b["id"])
                self.json({"ok": True, "summary": summary()})
            elif u.path == "/api/separate":
                self.json({"job": queue_separation(b["f"])})
            elif u.path == "/api/download":
                self.json({"jobs": queue_downloads(b)})
            elif u.path == "/api/labels":
                labels = {k: [str(x).strip() for x in b.get(k, []) if str(x).strip()] for k in DEFAULT_LABELS}
                LABELS.write_text(json.dumps(labels, ensure_ascii=False, indent=1), encoding="utf-8")
                self.json(labels)
            else:
                self.json({"error": "not found"}, 404)
        except (KeyError, ValueError, FileNotFoundError) as e:
            self.json({"error": str(e)}, HTTPStatus.BAD_REQUEST)


def main() -> None:
    setup()
    threading.Thread(target=download_worker, daemon=True).start()
    threading.Thread(target=separation_worker, daemon=True).start()
    port = int(sys.argv[1]) if len(sys.argv) > 1 else PORT
    print(f"voice labeler: http://127.0.0.1:{port}   recordings: {RAW}   output: {DATASET}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
