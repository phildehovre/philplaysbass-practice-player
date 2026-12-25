#!/usr/bin/env python3
"""
PhilPlaysBass Player
--------------------
Paste a YouTube link -> the audio is downloaded -> practise with it:
  * speed 25%-150% without changing pitch
  * pitch +/-12 semitones (plus fine cents) without changing speed
  * loop any section (drag on the waveform, or set A / B)

Run:      python3 practice_player.py
Needs:    Python 3.8+ and yt-dlp   ->   python3 -m pip install -U yt-dlp
Audio is saved in an "Audio" folder next to this file (change with PRACTICE_DIR).
"""
import json
import os
import shutil
import subprocess
import sys
import re
import threading
import unicodedata
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.environ.get("PRACTICE_PORT", "8765"))
LIB = Path(os.environ.get("PRACTICE_DIR", str(Path(__file__).resolve().parent / "Audio"))).expanduser()
AUDIO_TYPES = {
    ".m4a": "audio/mp4", ".mp4": "audio/mp4", ".aac": "audio/aac",
    ".webm": "audio/webm", ".opus": "audio/ogg", ".ogg": "audio/ogg",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".flac": "audio/flac",
}
# m4a first: every browser (incl. Safari) can decode it, and no ffmpeg is needed.
FORMAT = "bestaudio[ext=m4a]/bestaudio/best"
TEMPLATE = "%(title).80B [%(id)s].%(ext)s"


def ytdlp_mode():
    try:
        import yt_dlp  # noqa: F401
        return "module"
    except ImportError:
        return "binary" if shutil.which("yt-dlp") else None


def download(url: str) -> Path:
    LIB.mkdir(parents=True, exist_ok=True)
    mode = ytdlp_mode()
    if mode == "module":
        import yt_dlp
        opts = {
            "format": FORMAT,
            "outtmpl": str(LIB / TEMPLATE),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if info.get("_type") == "playlist" and info.get("entries"):
                info = next(e for e in info["entries"] if e)
            reqs = info.get("requested_downloads") or []
            path = reqs[0].get("filepath") if reqs else None
            return Path(path or ydl.prepare_filename(info))
    if mode == "binary":
        r = subprocess.run(
            ["yt-dlp", "-f", FORMAT, "-o", str(LIB / TEMPLATE), "--no-playlist",
             "--no-simulate", "--print", "after_move:filepath", url],
            capture_output=True, text=True)
        if r.returncode != 0:
            err = [l for l in r.stderr.splitlines() if l.strip()]
            raise RuntimeError(err[-1] if err else "yt-dlp failed")
        return Path(r.stdout.strip().splitlines()[-1])
    raise RuntimeError("yt-dlp is not installed. Run:  python3 -m pip install -U yt-dlp  "
                       "then restart PhilPlaysBass Player.")


def library_ids() -> dict:
    """YouTube id -> file name, for songs already downloaded."""
    out = {}
    if LIB.exists():
        for p in LIB.iterdir():
            m = re.search(r"\[([\w-]{11})\]$", p.stem)
            if m and p.is_file() and p.suffix.lower() in AUDIO_TYPES:
                out[m.group(1)] = p.name
    return out


def search(query: str, count: int = 8) -> list:
    """Search YouTube without downloading anything; returns the top results."""
    target = f"ytsearch{count}:{query}"
    mode = ytdlp_mode()
    if mode == "module":
        import yt_dlp
        opts = {"quiet": True, "no_warnings": True, "skip_download": True,
                "extract_flat": "in_playlist"}
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(target, download=False)
    elif mode == "binary":
        r = subprocess.run(["yt-dlp", "--flat-playlist", "-J", target],
                           capture_output=True, text=True)
        if r.returncode != 0:
            err = [l for l in r.stderr.splitlines() if l.strip()]
            raise RuntimeError(err[-1] if err else "yt-dlp search failed")
        info = json.loads(r.stdout)
    else:
        raise RuntimeError("yt-dlp is not installed. Run:  python3 -m pip install -U yt-dlp  "
                           "then restart PhilPlaysBass Player.")
    have = library_ids()
    results = []
    for e in (info or {}).get("entries") or []:
        vid = (e or {}).get("id")
        if not vid or len(vid) != 11:
            continue  # skip channels and playlists
        results.append({
            "id": vid,
            "title": e.get("title") or "Untitled",
            "channel": e.get("channel") or e.get("uploader") or "",
            "duration": e.get("duration"),
            "url": f"https://www.youtube.com/watch?v={vid}",
            "thumb": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
            "file": have.get(vid),
        })
    return results


def title_of(p: Path) -> str:
    stem = p.stem
    if stem.endswith("]") and " [" in stem:
        stem = stem[: stem.rfind(" [")]
    return stem


PRESET_LOCK = threading.Lock()


def presets_file() -> Path:
    return LIB / "presets.json"


def read_presets() -> dict:
    try:
        return json.loads(presets_file().read_text("utf-8"))
    except Exception:
        return {}


def write_presets(key: str, items) -> list:
    clean = []
    for it in (items or [])[:200]:
        try:
            a, b = float(it["a"]), float(it["b"])
            name = str(it.get("name") or "Loop")[:60]
        except Exception:
            continue
        if b > a >= 0:
            clean.append({"name": name, "a": round(a, 3), "b": round(b, 3)})
    with PRESET_LOCK:
        data = read_presets()
        if clean:
            data[key] = clean
        else:
            data.pop(key, None)
        LIB.mkdir(parents=True, exist_ok=True)
        tmp = presets_file().with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), "utf-8")
        os.replace(tmp, presets_file())
    return clean


def library():
    if not LIB.exists():
        return []
    files = [p for p in LIB.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_TYPES
             and not p.name.endswith(".part")]
    items = [{"file": p.name, "title": title_of(p)} for p in files]
    items.sort(key=lambda it: sort_key(it["title"]))
    return items


def sort_key(title: str):
    """Alphabetical, ignoring upper/lower case and accents ("Éclat" sorts with "E"),
    with numbers in natural order ("Track 2" before "Track 10")."""
    plain = unicodedata.normalize("NFKD", title)
    plain = "".join(c for c in plain if not unicodedata.combining(c)).casefold().strip()
    return [(0, int(part), "") if part.isdigit() else (1, 0, part)
            for part in re.split(r"(\d+)", plain) if part]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep the terminal quiet
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/":
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/library":
            self.send_json(library())
        elif path == "/api/search":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            query = (q.get("q") or [""])[0].strip()[:200]
            if not query:
                self.send_json([])
                return
            try:
                self.send_json(search(query))
            except Exception as e:
                msg = str(e).replace("\x1b[0;31m", "").replace("\x1b[0m", "")
                print(f"  search error: {msg}", flush=True)
                self.send_json({"error": msg}, 500)
        elif path == "/api/presets":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            key = (q.get("key") or [""])[0]
            self.send_json(read_presets().get(key, []))
        elif path.startswith("/audio/"):
            name = Path(urllib.parse.unquote(path[len("/audio/"):])).name
            f = LIB / name
            if not name or not f.is_file() or f.suffix.lower() not in AUDIO_TYPES:
                self.send_error(404)
                return
            data = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", AUDIO_TYPES[f.suffix.lower()])
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_error(404)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path not in ("/api/download", "/api/presets", "/api/delete"):
            self.send_error(404)
            return
        # Requiring JSON stops other websites from triggering downloads.
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            self.send_error(415)
            return
        if path == "/api/delete":
            try:
                n = int(self.headers.get("Content-Length", "0"))
                name = Path(str(json.loads(self.rfile.read(n) or b"{}").get("file") or "")).name
                f = LIB / name
                if not name or f.suffix.lower() not in AUDIO_TYPES or not f.is_file() \
                        or f.resolve().parent != LIB.resolve():
                    raise ValueError("That song isn't in your library.")
                f.unlink()
                write_presets(name, [])   # forget its saved loops too
                print(f"Deleted {name}", flush=True)
                self.send_json({"ok": True})
            except Exception as e:
                self.send_json({"error": str(e)}, 400)
            return
        if path == "/api/presets":
            try:
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(n) or b"{}")
                key = str(body.get("key") or "")
                if not key:
                    raise ValueError("missing key")
                self.send_json(write_presets(key, body.get("presets")))
            except Exception as e:
                self.send_json({"error": str(e)}, 400)
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            url = (json.loads(self.rfile.read(n) or b"{}").get("url") or "").strip()
            if not url.startswith(("http://", "https://")):
                raise RuntimeError("That doesn't look like a link.")
            print(f"Downloading {url} ...", flush=True)
            p = download(url)
            print(f"  saved {p.name}", flush=True)
            self.send_json({"file": p.name, "title": title_of(p)})
        except Exception as e:  # report any yt-dlp error to the page
            msg = str(e).replace("\x1b[0;31m", "").replace("\x1b[0m", "")
            print(f"  error: {msg}", flush=True)
            self.send_json({"error": msg}, 500)


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PhilPlaysBass Player</title>
<style>
:root{--bg:#131519;--panel:#1c1f25;--line:#2d313a;--text:#e9e7e4;--muted:#8d929b;
--accent:#00ffff;--teal:#00d8e6;--loop:rgba(0,255,255,.16);--wave:#4f5665;--played:#c8ccd3}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.4 system-ui,-apple-system,Segoe UI,sans-serif}
.wrap{max-width:1000px;margin:0 auto;padding:22px 20px 40px}
h1{font-size:18px;margin:0 0 14px;letter-spacing:.02em}
h1 span{color:var(--accent)}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);margin:0 0 10px;display:flex;justify-content:space-between}
h2 b{color:var(--text);font-weight:600;letter-spacing:0;text-transform:none;font-size:15px}
.load{display:flex;gap:8px}
.finder{position:relative;z-index:5}
.searchwrap{flex:1;display:flex;align-items:center;background:var(--panel);border:1px solid var(--line);border-radius:8px;padding-left:11px}
.searchwrap:focus-within{border-color:var(--accent)}
.searchwrap .ico{color:var(--muted);font-size:19px;line-height:1;margin-right:2px}
.searchwrap input[type=text]{border:0;background:transparent;outline:none}
#results{position:absolute;left:0;right:0;top:calc(100% + 6px);background:var(--panel);border:1px solid var(--line);border-radius:10px;overflow:hidden;box-shadow:0 14px 40px rgba(0,0,0,.55)}
#results[hidden]{display:none}
.res{display:flex;gap:12px;align-items:center;padding:7px 10px 7px 13px;cursor:pointer;border-left:3px solid transparent}
.res.sel{background:rgba(0,255,255,.10);border-left-color:var(--accent)}
.res img{width:80px;height:45px;object-fit:cover;border-radius:4px;background:#2f3542;flex-shrink:0}
.res .meta{flex:1;min-width:0}
.res .t{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.res .c{font-size:12px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.res .tag{font-size:11px;color:var(--accent);border:1px solid rgba(0,255,255,.5);border-radius:4px;padding:1px 6px;white-space:nowrap}
.res .enter{display:none;font-size:11px;color:#04282b;background:var(--accent);border-radius:4px;padding:1px 6px}
.res.sel .enter{display:inline-block}
.resmsg{padding:12px 14px;color:var(--muted)}
.resmsg.err{color:#ff7b6b}
.reshint{padding:6px 13px;font-size:12px;color:var(--muted);border-top:1px solid var(--line)}
.spin{display:inline-block;width:12px;height:12px;border:2px solid rgba(0,255,255,.25);border-top-color:var(--accent);border-radius:50%;animation:spin .7s linear infinite;vertical-align:-2px;margin-right:8px}
@keyframes spin{to{transform:rotate(360deg)}}
input[type=text],input[type=number],select{background:var(--panel);color:var(--text);border:1px solid var(--line);border-radius:8px;padding:9px 11px;font:inherit}
input[type=text]{flex:1}
input[type=number]{width:90px}
button,.filebtn{background:#2a2e36;color:var(--text);border:1px solid var(--line);border-radius:8px;padding:8px 12px;font:inherit;cursor:pointer;white-space:nowrap}
button:hover,.filebtn:hover{border-color:#4a505c}
button.primary{background:var(--accent);color:#04282b;border-color:var(--accent);font-weight:600}
button.primary:hover{background:#5ffcff;border-color:#5ffcff}
button:disabled{opacity:.5;cursor:default}
.row2{display:flex;gap:8px;margin-top:8px;align-items:center;flex-wrap:wrap}
.songs{position:relative;flex:1;min-width:200px;z-index:4}
.songsbtn{width:100%;display:flex;justify-content:space-between;align-items:center;gap:8px;text-align:left;background:var(--panel);padding:9px 11px}
.songsbtn span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.songsbtn .chev{color:var(--muted);font-size:12px}
.songlist{position:absolute;top:calc(100% + 6px);left:0;right:0;max-height:340px;overflow:auto;background:var(--panel);border:1px solid var(--line);border-radius:10px;box-shadow:0 14px 40px rgba(0,0,0,.55);padding:4px 0}
.songlist[hidden]{display:none}
.song{display:flex;align-items:center}
.song:hover{background:rgba(255,255,255,.04)}
.song .nm{flex:1;min-width:0;text-align:left;border:0;background:transparent;border-radius:0;padding:8px 12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.song.cur .nm{color:var(--accent)}
.song .del{border:0;background:transparent;border-radius:6px;color:var(--muted);opacity:.35;padding:4px 10px;margin-right:4px;font-size:15px;line-height:1}
.song:hover .del,.song .del:focus-visible{opacity:1}
.song .del:hover{color:#ff7b6b;background:rgba(255,123,107,.1)}
.songempty{padding:10px 12px;color:var(--muted);font-size:13px}
#status{color:var(--muted);font-size:13px;margin-top:8px;min-height:18px}
#status.err{color:#ff7b6b}
#title{margin:22px 0 8px;font-size:17px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#wave{width:100%;height:158px;transition:height .15s;display:block;background:var(--panel);border:1px solid var(--line);border-radius:10px;cursor:crosshair;touch-action:none}
.times{display:flex;justify-content:space-between;color:var(--muted);font-size:13px;margin-top:4px;font-variant-numeric:tabular-nums}
.transport{display:flex;gap:8px;justify-content:center;margin:12px 0 18px;align-items:center}
#play{min-width:110px;padding:10px 18px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px}
input[type=range]{width:100%;accent-color:var(--teal)}
input[type=checkbox]{accent-color:var(--teal)}
.btns{display:flex;gap:6px;margin-top:8px;flex-wrap:wrap}
.btns button{flex:1;padding:6px 4px}
.ab{display:grid;grid-template-columns:auto 1fr auto auto auto;gap:6px;align-items:center;margin-bottom:8px}
.ab button{padding:6px 8px}
.sub{color:var(--muted);font-size:12px;margin-top:10px}
.presetAdd{display:flex;gap:6px;margin-top:12px}
.presetAdd input{min-width:0;padding:6px 9px}
.presetAdd button{padding:6px 10px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.chip{display:inline-flex;border:1px solid var(--line);border-radius:999px;overflow:hidden;font-size:12px}
.chip button{border:0;border-radius:0;padding:3px 9px;background:transparent}
.chip .x{color:var(--muted);padding:3px 7px;border-left:1px solid var(--line)}
.chip .x:hover{color:#ff7b6b}
.chip.active{border-color:var(--accent)}
.chip.active .nm{color:var(--accent)}
label.toggle{display:flex;gap:6px;align-items:center;cursor:pointer}
.looprow{display:flex;justify-content:space-between;align-items:center;margin-top:6px}
#rendering{color:var(--accent);font-size:12px;min-height:16px;margin-top:6px}
.keys{color:var(--muted);font-size:12px;text-align:center;margin-top:18px}
.top{display:flex;justify-content:space-between;align-items:center;margin-bottom:14px}
.top h1{margin:0}
#helpBtn{padding:5px 11px;font-size:13px}
/* key hints on buttons */
.k{display:inline-block;margin-left:7px;padding:0 5px;border:1px solid rgba(255,255,255,.2);border-radius:4px;font-size:11px;line-height:16px;color:var(--muted);font-weight:500;vertical-align:1px}
.k.pre{margin:0 6px 0 0}
button.primary .k{border-color:rgba(4,40,43,.35);color:#04282b}
.chip.active .k{border-color:rgba(0,255,255,.5);color:var(--accent)}
/* light up when a key is used */
.flash{animation:flash .5s ease-out}
@keyframes flash{0%{box-shadow:0 0 0 3px rgba(0,255,255,.9),0 0 18px rgba(0,255,255,.6);border-color:#00ffff}100%{box-shadow:0 0 0 0 rgba(0,255,255,0)}}
#keytoast{position:fixed;left:50%;bottom:26px;transform:translate(-50%,10px);background:#0b2629;border:1px solid var(--accent);color:var(--text);padding:8px 14px;border-radius:10px;opacity:0;transition:opacity .2s,transform .2s;pointer-events:none;font-size:14px;box-shadow:0 6px 24px rgba(0,0,0,.4)}
#keytoast.show{opacity:1;transform:translate(-50%,0)}
#keytoast kbd{border-color:var(--accent);color:var(--accent);margin-right:8px}
/* shortcuts pop-up */
.modal{position:fixed;inset:0;background:rgba(5,8,10,.7);display:flex;align-items:center;justify-content:center;z-index:10;padding:20px}
.modal[hidden]{display:none}
.modal .box{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:22px 24px;max-width:460px;width:100%;box-shadow:0 20px 60px rgba(0,0,0,.5)}
.modal h3{margin:0 0 4px;font-size:18px}
.modal h3 span{color:var(--accent)}
.modal table{width:100%;border-collapse:collapse;margin:12px 0}
.modal td{padding:6px 0;border-bottom:1px solid var(--line);font-size:14px}
.modal td:first-child{width:110px;white-space:nowrap}
.modal kbd{font-size:13px;padding:1px 7px}
.modal .actions{display:flex;justify-content:flex-end;margin-top:14px}
kbd{border:1px solid var(--line);border-radius:4px;padding:0 5px;background:var(--panel)}
</style></head><body><div class="wrap">
<div class="top"><h1>PhilPlaysBass <span>Player</span></h1><button id="helpBtn" title="Keyboard shortcuts (?)">? Shortcuts</button></div>
<div class="finder">
  <div class="load">
    <div class="searchwrap">
      <span class="ico" aria-hidden="true">⌕</span>
      <input type="text" id="url" placeholder="Search YouTube or paste a link…" autocomplete="off" spellcheck="false"
             role="combobox" aria-expanded="false" aria-controls="results" aria-autocomplete="list">
    </div>
    <button id="go" class="primary">Search</button>
  </div>
  <div id="results" role="listbox" hidden></div>
</div>
<div class="row2">
  <div class="songs" id="songs">
    <button id="songsBtn" class="songsbtn" aria-haspopup="listbox" aria-expanded="false"><span id="songsLbl">Your songs</span><span class="chev">▾</span></button>
    <div id="songList" class="songlist" role="listbox" hidden></div>
  </div>
  <label class="filebtn">Open audio file…<input type="file" id="file" accept="audio/*,video/*" hidden></label>
</div>
<div id="status"></div>

<div id="title">No track loaded</div>
<canvas id="wave"></canvas>
<div class="times"><span id="cur">0:00.0</span><span id="dur">0:00.0</span></div>
<div class="transport">
  <button id="back" title="Back 1 s">« 1s<span class="k">←</span></button>
  <button id="toA" title="Go to loop start">⇤ A<span class="k">Home</span></button>
  <button id="play" class="primary"><span id="playLbl">Play</span><span class="k">Space</span></button>
  <button id="fwd" title="Forward 1 s">1s »<span class="k">→</span></button>
</div>

<div class="grid">
  <div class="card">
    <h2>Loop <b id="loopLen">—</b></h2>
    <div class="ab">
      <span>A</span><input type="number" id="a" step="0.01" min="0">
      <button data-nudge="a,-0.05">−</button><button data-nudge="a,0.05">+</button><button id="setA">Set A<span class="k">[</span></button>
      <span>B</span><input type="number" id="b" step="0.01" min="0">
      <button data-nudge="b,-0.05">−</button><button data-nudge="b,0.05">+</button><button id="setB">Set B<span class="k">]</span></button>
    </div>
    <div class="looprow">
      <label class="toggle" id="loopLabel"><input type="checkbox" id="loopOn"> Loop on<span class="k">L</span></label>
      <button id="clearLoop">Clear loop</button>
    </div>
    <div class="presetAdd">
      <input type="text" id="presetName" placeholder="Preset name, e.g. Chorus" maxlength="60">
      <button id="savePreset">Save as preset</button>
    </div>
    <div id="presets" class="chips"></div>
    <div class="sub">Drag on the waveform to select a section; drag the edges to adjust. Loop points are remembered per track.</div>
  </div>
  <div class="card" id="speedCard">
    <h2>Speed <b id="speedVal">100%</b></h2>
    <input type="range" id="speed" min="25" max="150" step="1" value="100">
    <div class="btns">
      <button data-speed="-10">−10</button><button data-speed="-1">−1</button>
      <button data-speed="0">100%</button>
      <button data-speed="1">+1</button><button data-speed="10">+10</button>
    </div>
    <div class="sub">Changes tempo without changing pitch. Keys <span class="k pre" style="margin:0 2px">−</span>/<span class="k" style="margin:0 2px">+</span> change it by 5%.</div>
  </div>
  <div class="card">
    <h2>Pitch <b id="pitchVal">0 st</b></h2>
    <input type="range" id="semis" min="-12" max="12" step="1" value="0">
    <div class="btns">
      <button data-semi="-1">−1 st</button><button data-semi="0">Reset</button><button data-semi="1">+1 st</button>
    </div>
    <div style="margin-top:10px;display:flex;align-items:center;gap:8px;font-size:13px;color:var(--muted)">
      Fine <input type="range" id="cents" min="-50" max="50" step="1" value="0"> <span id="centsVal" style="min-width:48px;text-align:right">0 ¢</span>
    </div>
    <div id="rendering"></div>
  </div>
</div>
<div class="card" style="margin-top:12px;display:flex;align-items:center;gap:12px">
  <span style="color:var(--muted);font-size:13px">Volume</span>
  <input type="range" id="vol" min="0" max="100" value="100">
</div>
<p class="keys">Press <kbd>?</kbd> to see all keyboard shortcuts</p>
<div id="keytoast"></div>
<div id="help" class="modal" hidden>
  <div class="box" role="dialog" aria-labelledby="helpTitle">
    <h3 id="helpTitle">Keyboard <span>shortcuts</span></h3>
    <div class="sub" style="margin:0">Buttons show their key, and light up when you use it.</div>
    <table>
      <tr><td><kbd>Space</kbd></td><td>Play / pause (starts from the loop start)</td></tr>
      <tr><td><kbd>←</kbd> <kbd>→</kbd></td><td>Back / forward 1 second</td></tr>
      <tr><td><kbd>[</kbd> <kbd>]</kbd></td><td>Set loop start / end at the playhead</td></tr>
      <tr><td><kbd>L</kbd></td><td>Loop on / off</td></tr>
      <tr><td><kbd>Home</kbd></td><td>Go to loop start</td></tr>
      <tr><td><kbd>−</kbd> <kbd>+</kbd></td><td>Speed down / up 5%</td></tr>
      <tr><td><kbd>1</kbd> … <kbd>9</kbd></td><td>Jump to a saved loop preset</td></tr>
      <tr><td><kbd>?</kbd></td><td>Show this list</td></tr>
    </table>
    <div class="sub" style="margin:0">Tip: drag on the waveform to make a loop, and drag its edges to adjust it.</div>
    <div class="actions"><button id="helpClose" class="primary">Got it</button></div>
  </div>
</div>
</div>

<script>
const $ = id => document.getElementById(id);
const el = new Audio();
function keepPitch(){ el.preservesPitch = true; el.mozPreservesPitch = true; el.webkitPreservesPitch = true; }
keepPitch();

let actx = null;        // AudioContext, used for decoding
let orig = null;        // decoded AudioBuffer of the track
let origUrl = null;     // blob URL of the original file
let curUrl = null;      // blob URL currently in the <audio> element
let p = 1;              // pitch factor baked into the current source
let speed = 1, semis = 0, cents = 0;
let A = null, B = null, loopOn = false;
let presets = [];
const LANE = 18;  // height of one row of preset labels under the waveform
const WAVE_H = 140; // height of the waveform itself
let laneOf = new Map(), nRows = 1;
// Longest loops take the row nearest the waveform; a loop drops to the next row
// only when it overlaps one already placed in a row above.
function relayout(){
  laneOf = new Map();
  const rows = [];
  const order = [...presets].sort((p, q) => (q.b - q.a) - (p.b - p.a) || p.a - q.a);
  for(const pr of order){
    let r = 0;
    while(rows[r] && rows[r].some(o => pr.a < o.b - 0.001 && o.a < pr.b - 0.001)) r++;
    (rows[r] = rows[r] || []).push(pr);
    laneOf.set(pr, r);
  }
  nRows = Math.max(1, rows.length);
  const h = WAVE_H + nRows * LANE + 'px';
  if(cv.style.height !== h) cv.style.height = h;
}
let peaks = null, trackKey = null, renderToken = 0, pitchTimer = null;

const fmt = t => { if(!isFinite(t)||t<0) t=0; const m=Math.floor(t/60), s=t-m*60; return m+':'+(s<10?'0':'')+s.toFixed(1); };
function status(msg, err){ const s=$('status'); s.textContent=msg||''; s.className=err?'err':''; }
const origTime = () => el.currentTime * p;
const pitchFactor = () => Math.pow(2, (semis + cents/100) / 12);
const haveLoop = () => A!=null && B!=null && B - A > 0.03;

function seek(t){
  if(!orig) return;
  t = Math.max(0, Math.min(orig.duration - 0.01, t));
  el.currentTime = t / p;
  draw();
}
function applyRate(){ keepPitch(); el.defaultPlaybackRate = el.playbackRate = speed / p; }

/* ---------- loading ---------- */
async function loadArrayBuffer(ab, mime, title, key){
  status('Decoding audio…');
  actx = actx || new (window.AudioContext || window.webkitAudioContext)();
  let buf;
  try { buf = await actx.decodeAudioData(ab.slice(0)); }
  catch(e){ status("This browser couldn't decode that audio format. Try Chrome or Firefox.", true); return; }
  el.pause();
  orig = buf;
  if(origUrl) URL.revokeObjectURL(origUrl);
  origUrl = URL.createObjectURL(new Blob([ab], {type: mime || ''}));
  trackKey = key; A = B = null; loopOn = false;
  restoreLoop();
  presets = []; loadPresets();
  computePeaks();
  $('title').textContent = title;
  $('dur').textContent = fmt(orig.duration);
  await setSource(pitchFactor(), 0);
  updateLoopUI();
  status('');
}

async function loadFromServer(file, title){
  status('Loading…');
  currentFile = file; renderSongs();
  const r = await fetch('/audio/' + encodeURIComponent(file));
  if(!r.ok) throw new Error('Could not load ' + file);
  await loadArrayBuffer(await r.arrayBuffer(), r.headers.get('Content-Type'), title, file);
}

let library = [], currentFile = null;
async function refreshLibrary(select){
  try{ library = await (await fetch('/api/library')).json(); }catch(e){}
  if(select) currentFile = select;
  renderSongs();
}
function renderSongs(){
  const cur = library.find(s => s.file === currentFile);
  $('songsLbl').textContent = cur ? cur.title : 'Your songs (' + library.length + ')';
  const box = $('songList'); box.innerHTML = '';
  if(!library.length){
    const d = document.createElement('div'); d.className = 'songempty';
    d.textContent = 'No songs yet. Search above to add one.'; box.appendChild(d); return;
  }
  for(const s of library){
    const row = document.createElement('div');
    row.className = 'song' + (s.file === currentFile ? ' cur' : '');
    const nm = document.createElement('button'); nm.className = 'nm'; nm.textContent = s.title;
    nm.setAttribute('role', 'option'); nm.title = s.title;
    nm.onclick = () => { openSongs(false); loadFromServer(s.file, s.title).catch(e => status(e.message, true)); };
    const del = document.createElement('button'); del.className = 'del'; del.textContent = '×';
    del.title = 'Delete this song'; del.setAttribute('aria-label', 'Delete ' + s.title);
    del.onclick = e => { e.stopPropagation(); deleteSong(s); };
    row.append(nm, del); box.appendChild(row);
  }
}
function openSongs(on){
  $('songList').hidden = !on;
  $('songsBtn').setAttribute('aria-expanded', on ? 'true' : 'false');
  if(on){ renderSongs(); const c = $('songList').querySelector('.song.cur'); if(c) c.scrollIntoView({block:'nearest'}); }
}
$('songsBtn').onclick = () => openSongs($('songList').hidden);
document.addEventListener('mousedown', e => { if(!e.target.closest('#songs')) openSongs(false); });
$('songs').addEventListener('keydown', e => { if(e.key === 'Escape'){ e.stopPropagation(); openSongs(false); } });
async function deleteSong(s){
  if(!confirm('Delete “' + s.title + '” for good?\n\nThis removes the audio file and its saved loops. It can\'t be undone.')) return;
  try{
    const r = await fetch('/api/delete', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({file: s.file})});
    const j = await r.json().catch(() => ({}));
    if(!r.ok) throw new Error(j.error || 'Could not delete that song.');
  }catch(e){ status(e.message, true); return; }
  try{ localStorage.removeItem('loop:' + s.file); }catch(e){}
  if(trackKey === s.file) unloadTrack();
  if(currentFile === s.file) currentFile = null;
  results.forEach(r => { if(r.file === s.file) r.file = null; });
  await refreshLibrary();
  status('Deleted “' + s.title + '”.');
}
function unloadTrack(){
  el.pause(); el.removeAttribute('src'); el.load();
  orig = null; peaks = null; trackKey = null; A = B = null; loopOn = false; presets = [];
  $('title').textContent = 'No track loaded';
  $('dur').textContent = fmt(0); $('cur').textContent = fmt(0);
  updateLoopUI(); draw();
}

async function getAudio(link, name){
  const url = (link || $('url').value).trim();
  if(!url) return;
  $('go').disabled = true;
  status(name ? 'Downloading “' + name + '”…' : 'Downloading audio… this usually takes a few seconds.');
  try{
    const r = await fetch('/api/download', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({url})});
    const j = await r.json();
    if(!r.ok) throw new Error(j.error || 'Download failed');
    await refreshLibrary(j.file);
    await loadFromServer(j.file, j.title);
    $('url').value = '';
    return j.file;
  }catch(e){ status(e.message, true); }
  finally{ $('go').disabled = false; }
}

/* ---------- pitch: resample, then let the browser time-stretch back ---------- */
async function renderPitch(buf, f){
  const len = Math.ceil(buf.length / f);
  const oc = new OfflineAudioContext(buf.numberOfChannels, len, buf.sampleRate);
  const s = oc.createBufferSource();
  s.buffer = buf; s.playbackRate.value = f;
  s.connect(oc.destination); s.start(0);
  return oc.startRendering();
}

function wavBlob(buf){
  const ch = buf.numberOfChannels, n = buf.length, sr = buf.sampleRate, dataLen = n*ch*2;
  const ab = new ArrayBuffer(44 + dataLen), v = new DataView(ab);
  const w = (o,s) => { for(let i=0;i<s.length;i++) v.setUint8(o+i, s.charCodeAt(i)); };
  w(0,'RIFF'); v.setUint32(4,36+dataLen,true); w(8,'WAVE'); w(12,'fmt ');
  v.setUint32(16,16,true); v.setUint16(20,1,true); v.setUint16(22,ch,true);
  v.setUint32(24,sr,true); v.setUint32(28,sr*ch*2,true); v.setUint16(32,ch*2,true);
  v.setUint16(34,16,true); w(36,'data'); v.setUint32(40,dataLen,true);
  const out = new Int16Array(ab, 44), chans = [];
  for(let c=0;c<ch;c++) chans.push(buf.getChannelData(c));
  let k = 0;
  for(let i=0;i<n;i++) for(let c=0;c<ch;c++){
    let s = chans[c][i]; s = s < -1 ? -1 : s > 1 ? 1 : s;
    out[k++] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  return new Blob([ab], {type:'audio/wav'});
}

// startAt: original-time position to start at (undefined = keep current position)
async function setSource(newP, startAt){
  if(!orig) return;
  const token = ++renderToken;
  let url;
  if(Math.abs(newP - 1) < 1e-6) url = origUrl;
  else{
    $('rendering').textContent = 'Shifting pitch…';
    const out = await renderPitch(orig, newP);
    if(token !== renderToken) return;
    url = URL.createObjectURL(wavBlob(out));
  }
  const t = startAt !== undefined ? startAt : origTime();
  const playing = startAt === undefined && !el.paused;
  el.pause();
  const old = curUrl;
  p = newP; curUrl = url;
  await new Promise((res, rej) => {
    el.addEventListener('loadedmetadata', res, {once:true});
    el.addEventListener('error', () => rej(new Error('Audio failed to load')), {once:true});
    el.src = url;
  }).catch(e => status(e.message, true));
  el.currentTime = t / p;
  applyRate();
  if(playing) el.play().catch(()=>{});
  if(old && old !== origUrl && old !== url) URL.revokeObjectURL(old);
  if(token === renderToken) $('rendering').textContent = '';
  draw();
}

function pitchChanged(){
  const total = semis + cents/100;
  $('pitchVal').textContent = (semis>0?'+':'') + semis + ' st';
  $('centsVal').textContent = (cents>0?'+':'') + cents + ' ¢';
  $('semis').value = semis; $('cents').value = cents;
  clearTimeout(pitchTimer);
  if(!orig) return;
  $('rendering').textContent = 'Shifting pitch…';
  pitchTimer = setTimeout(() => setSource(pitchFactor()), 250);
}

/* ---------- waveform ---------- */
const cv = $('wave'), g = cv.getContext('2d');
const N = 3000;
function computePeaks(){
  peaks = new Float32Array(N*2);
  const n = orig.length, chans = [];
  for(let c=0;c<orig.numberOfChannels;c++) chans.push(orig.getChannelData(c));
  for(let b=0;b<N;b++){
    const s0 = Math.floor(b*n/N), s1 = Math.floor((b+1)*n/N);
    let mn = 0, mx = 0;
    for(const d of chans) for(let i=s0;i<s1;i+=4){ const v=d[i]; if(v<mn) mn=v; if(v>mx) mx=v; }
    peaks[2*b] = mn; peaks[2*b+1] = mx;
  }
  let m = 0; for(const v of peaks) m = Math.max(m, Math.abs(v));
  if(m > 0) for(let i=0;i<peaks.length;i++) peaks[i] /= m;
}
function draw(){
  const dpr = window.devicePixelRatio || 1, W = cv.clientWidth, H = cv.clientHeight;
  if(cv.width !== Math.round(W*dpr) || cv.height !== Math.round(H*dpr)){ cv.width = Math.round(W*dpr); cv.height = Math.round(H*dpr); }
  g.setTransform(dpr,0,0,dpr,0,0);
  g.clearRect(0,0,W,H);
  if(!orig || !peaks) return;
  const dur = orig.duration, x = t => t/dur*W, now = origTime(), WH = WAVE_H;
  // saved presets: a darker band over the waveform (nested ones stack darker)
  // and their label in its row under the waveform
  g.fillStyle = 'rgba(0,0,0,.18)'; g.fillRect(0, WH, W, nRows * LANE);
  g.fillStyle = 'rgba(255,255,255,.04)';
  for(let r = 1; r < nRows; r++) g.fillRect(0, WH + r * LANE, W, 1);
  for(const pr of presets){
    const x0 = x(pr.a), x1 = x(pr.b), act = isActive(pr), y0 = WH + (laneOf.get(pr) || 0) * LANE;
    g.fillStyle = 'rgba(0,0,0,.24)'; g.fillRect(x0, 0, x1-x0, WH);
    g.fillStyle = act ? 'rgba(0,255,255,.32)' : 'rgba(255,255,255,.06)';
    g.fillRect(x0+1, y0+2, Math.max(1, x1-x0-2), LANE-4);
    g.save(); g.beginPath(); g.rect(x0+2, y0, Math.max(0, x1-x0-4), LANE); g.clip();
    g.fillStyle = act ? '#00ffff' : '#8d929b'; g.font = '11px system-ui'; g.textBaseline = 'middle';
    g.fillText(pr.name, x0+6, y0 + LANE/2 + 0.5);
    g.restore();
  }
  if(A!=null && B!=null){
    g.fillStyle = loopOn ? 'rgba(0,255,255,.24)' : 'rgba(255,255,255,.06)';
    g.fillRect(x(A), 0, x(B)-x(A), WH);
  }
  const mid = WH/2, amp = WH/2 - 6, px = x(now);
  for(let i=0;i<W;i++){
    const b0 = Math.floor(i/W*N), b1 = Math.max(b0+1, Math.floor((i+1)/W*N));
    let mn = 0, mx = 0;
    for(let b=b0;b<b1 && b<N;b++){ if(peaks[2*b]<mn) mn=peaks[2*b]; if(peaks[2*b+1]>mx) mx=peaks[2*b+1]; }
    const inLoop = A!=null && B!=null && i >= x(A) && i <= x(B);
    g.fillStyle = inLoop ? (i < px ? '#b8feff' : (loopOn ? '#00e5f0' : '#3fa9b1'))
                         : (i < px ? '#c8ccd3' : '#4f5665');
    g.fillRect(i, mid - mx*amp, 1, Math.max(1, (mx-mn)*amp));
  }
  g.fillStyle = '#00ffff';
  for(const t of [A,B]) if(t!=null) g.fillRect(x(t)-1, 0, 2, WH);
  g.font = '11px system-ui';
  if(A!=null) g.fillText('A', x(A)+4, 13);
  if(B!=null) g.fillText('B', x(B)-12, 13);
  g.fillStyle = '#fff'; g.fillRect(px-1, 0, 2, H);
}
window.addEventListener('resize', draw);

let drag = null;
const evT = e => { const r = cv.getBoundingClientRect(); return Math.max(0, Math.min(1, (e.clientX - r.left)/r.width)) * orig.duration; };
cv.addEventListener('pointerdown', e => {
  if(!orig) return;
  cv.setPointerCapture(e.pointerId);
  const t = evT(e), tol = 6/cv.clientWidth*orig.duration;
  let mode = 'new';
  if(A!=null && Math.abs(t-A) < tol) mode = 'A';
  else if(B!=null && Math.abs(t-B) < tol) mode = 'B';
  drag = {mode, t0:t, x0:e.clientX, moved:false};
});
cv.addEventListener('pointermove', e => {
  if(!orig) return;
  if(!drag){
    const t = evT(e), tol = 6/cv.clientWidth*orig.duration;
    const edge = (A!=null && Math.abs(t-A)<tol) || (B!=null && Math.abs(t-B)<tol);
    const hit = presetAt(e);
    cv.style.cursor = edge ? 'ew-resize' : (hit && (hit.inLane || !inActiveLoop(t))) ? 'pointer' : 'crosshair';
    cv.title = hit ? hit.pr.name + '  (' + fmt(hit.pr.a) + ' – ' + fmt(hit.pr.b) + ')' : '';
    return;
  }
  if(Math.abs(e.clientX - drag.x0) > 4) drag.moved = true;
  if(!drag.moved) return;
  const t = evT(e);
  if(drag.mode === 'new'){ A = Math.min(drag.t0, t); B = Math.max(drag.t0, t); loopOn = true; }
  else if(drag.mode === 'A'){ A = t; }
  else { B = t; }
  if(A!=null && B!=null && A > B){ [A,B] = [B,A]; drag.mode = drag.mode==='A'?'B':drag.mode==='B'?'A':'new'; }
  updateLoopUI(); draw();
});
cv.addEventListener('pointerup', e => {
  if(!drag) return;
  if(!drag.moved){
    // a label always selects its loop; on the waveform, clicking inside the
    // active loop moves the playhead, elsewhere it selects the loop under it
    const hit = presetAt(e), t = evT(e);
    if(hit && hit.inLane) selectPreset(hit.pr);
    else if(inActiveLoop(t) || !hit) seek(t);
    else selectPreset(hit.pr);
  }
  else { if(drag.mode === 'new') seek(A); saveLoop(); }
  drag = null;
});

/* ---------- loop ---------- */
/* ---------- presets ---------- */
const isActive = pr => A!=null && B!=null && Math.abs(pr.a-A) < 0.005 && Math.abs(pr.b-B) < 0.005;
function presetAt(e){
  if(!orig || !presets.length) return null;
  const r = cv.getBoundingClientRect(), y = e.clientY - r.top, t = evT(e);
  if(y > WAVE_H){
    // in the label rows: the loop whose label is in this row, under the pointer
    const row = Math.floor((y - WAVE_H) / LANE);
    const pr = presets.find(p => laneOf.get(p) === row && t >= p.a && t <= p.b);
    return pr ? {pr, inLane: true} : null;
  }
  // over the waveform: the innermost (shortest) loop under the pointer
  let best = null;
  for(const pr of presets) if(t >= pr.a && t <= pr.b && (!best || pr.b-pr.a < best.b-best.a)) best = pr;
  return best ? {pr: best, inLane: false} : null;
}
const inActiveLoop = t => haveLoop() && t >= A && t <= B;
async function loadPresets(){
  const key = trackKey;
  try{
    const r = await fetch('/api/presets?key=' + encodeURIComponent(key));
    const list = await r.json();
    if(key === trackKey && Array.isArray(list)) presets = list;
  }catch(e){}
  renderPresets(); draw();
}
function savePresets(){
  if(!trackKey) return;
  fetch('/api/presets', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({key: trackKey, presets})})
    .then(r => { if(!r.ok) throw 0; }).catch(() => status('Could not save presets.', true));
}
function addPreset(){
  if(!orig) return;
  if(!haveLoop()){ status('Select a loop first, then save it as a preset.', true); return; }
  const name = $('presetName').value.trim() || ('Loop ' + (presets.length + 1));
  const existing = presets.find(isActive);
  if(existing) existing.name = name;               // same section: just rename
  else presets.push({name, a: +A.toFixed(3), b: +B.toFixed(3)});
  presets.sort((p, q) => p.a - q.a);
  $('presetName').value = '';
  status('');
  savePresets(); renderPresets(); draw();
}
function selectPreset(pr){
  A = pr.a; B = pr.b; loopOn = true;
  updateLoopUI(); saveLoop(); seek(A);
}
function deletePreset(pr){
  if(!confirm('Delete preset "' + pr.name + '"?')) return;
  presets = presets.filter(p => p !== pr);
  savePresets(); renderPresets(); draw();
}
function renderPresets(){
  relayout();
  const box = $('presets');
  box.innerHTML = '';
  presets.forEach((pr, i) => {
    const chip = document.createElement('span');
    chip.className = 'chip' + (isActive(pr) ? ' active' : '');
    chip.dataset.i = i + 1;
    const nm = document.createElement('button');
    nm.className = 'nm';
    if(i < 9){ const k = document.createElement('span'); k.className = 'k pre'; k.textContent = i + 1; nm.appendChild(k); }
    nm.appendChild(document.createTextNode(pr.name));
    nm.title = fmt(pr.a) + ' – ' + fmt(pr.b);
    nm.onclick = () => selectPreset(pr);
    const x = document.createElement('button');
    x.className = 'x'; x.textContent = '×'; x.title = 'Delete preset';
    x.onclick = () => deletePreset(pr);
    chip.append(nm, x); box.appendChild(chip);
  });
}
$('savePreset').onclick = addPreset;
$('presetName').addEventListener('keydown', e => { if(e.key === 'Enter') addPreset(); });

function updateLoopUI(){
  $('a').value = A!=null ? A.toFixed(2) : '';
  $('b').value = B!=null ? B.toFixed(2) : '';
  $('loopOn').checked = loopOn;
  $('loopLen').textContent = haveLoop() ? fmt(B-A) : '—';
  renderPresets();
}
function saveLoop(){ try{ if(trackKey) localStorage.setItem('loop:'+trackKey, JSON.stringify({A,B})); }catch(e){} }
function restoreLoop(){ try{ const s = JSON.parse(localStorage.getItem('loop:'+trackKey) || 'null'); if(s){ A = s.A; B = s.B; } }catch(e){} }
function setPoint(which, t){
  if(!orig) return;
  t = Math.max(0, Math.min(orig.duration, t));
  if(which === 'a'){ A = t; if(B!=null && B <= A) B = null; }
  else { B = t; if(A!=null && A >= B) A = null; }
  if(haveLoop()) loopOn = true;
  updateLoopUI(); saveLoop(); draw();
}
$('setA').onclick = () => setPoint('a', origTime());
$('setB').onclick = () => setPoint('b', origTime());
$('a').onchange = () => { const v = parseFloat($('a').value); if(!isNaN(v)) setPoint('a', v); };
$('b').onchange = () => { const v = parseFloat($('b').value); if(!isNaN(v)) setPoint('b', v); };
document.querySelectorAll('[data-nudge]').forEach(btn => btn.onclick = () => {
  const [w, d] = btn.dataset.nudge.split(','), cur = w==='a' ? A : B;
  if(cur != null) setPoint(w, cur + parseFloat(d));
});
$('loopOn').onchange = () => { loopOn = $('loopOn').checked && haveLoop(); updateLoopUI(); draw(); };
$('clearLoop').onclick = () => { A = B = null; loopOn = false; updateLoopUI(); saveLoop(); draw(); };

/* ---------- transport ---------- */
function togglePlay(){
  if(!orig) return;
  if(el.paused){
    if(actx && actx.state === 'suspended') actx.resume();
    if(A != null) seek(A);   // always start from the loop start when one is set
    el.play().catch(e => status(e.message, true));
  } else el.pause();
}
el.addEventListener('play', () => $('playLbl').textContent = 'Pause');
el.addEventListener('pause', () => $('playLbl').textContent = 'Play');
el.addEventListener('ended', () => { if(loopOn && haveLoop()){ seek(A); el.play(); } });
$('play').onclick = togglePlay;
$('back').onclick = () => seek(origTime() - 1);
$('fwd').onclick = () => seek(origTime() + 1);
$('toA').onclick = () => seek(A != null ? A : 0);

function tick(){
  if(orig){
    const t = origTime();
    if(loopOn && haveLoop() && !el.paused && t >= B) seek(A);
    $('cur').textContent = fmt(origTime());
    if(!el.paused || drag) draw();
  }
  requestAnimationFrame(tick);
}
requestAnimationFrame(tick);

/* ---------- speed / pitch / volume controls ---------- */
function setSpeed(pct){
  pct = Math.max(25, Math.min(150, Math.round(pct)));
  speed = pct/100; $('speed').value = pct; $('speedVal').textContent = pct + '%';
  applyRate();
}
$('speed').oninput = () => setSpeed(+$('speed').value);
document.querySelectorAll('[data-speed]').forEach(b => b.onclick = () => {
  const d = +b.dataset.speed; setSpeed(d === 0 ? 100 : speed*100 + d);
});
$('semis').oninput = () => { semis = +$('semis').value; pitchChanged(); };
$('cents').oninput = () => { cents = +$('cents').value; pitchChanged(); };
document.querySelectorAll('[data-semi]').forEach(b => b.onclick = () => {
  const d = +b.dataset.semi;
  if(d === 0){ semis = 0; cents = 0; } else semis = Math.max(-12, Math.min(12, semis + d));
  pitchChanged();
});
$('vol').oninput = () => el.volume = $('vol').value/100;

/* ---------- inputs ---------- */
/* ---------- search box: YouTube search with a results dropdown ---------- */
let results = [], selIdx = -1, searchToken = 0, lastQuery = '';
const isLink = s => /^(https?:\/\/|www\.|youtu\.be\/|youtube\.com\/|m\.youtube\.com\/)/i.test(s.trim());
const fmtDur = d => d ? Math.floor(d/60) + ':' + String(Math.round(d%60)).padStart(2,'0') : '';
function updateGoLabel(){ $('go').textContent = isLink($('url').value) ? 'Get audio' : 'Search'; }
function openResults(on){
  $('results').hidden = !on;
  $('url').setAttribute('aria-expanded', on ? 'true' : 'false');
}
function resMessage(text, opts = {}){
  const box = $('results'); box.innerHTML = '';
  const d = document.createElement('div'); d.className = 'resmsg' + (opts.err ? ' err' : '');
  if(opts.spin){ const sp = document.createElement('span'); sp.className = 'spin'; d.appendChild(sp); }
  d.appendChild(document.createTextNode(text));
  box.appendChild(d); openResults(true);
}
function renderResults(){
  const box = $('results'); box.innerHTML = '';
  results.forEach((r, i) => {
    const row = document.createElement('div');
    row.className = 'res' + (i === selIdx ? ' sel' : '');
    row.setAttribute('role', 'option'); row.id = 'res' + i;
    row.setAttribute('aria-selected', i === selIdx ? 'true' : 'false');
    const img = document.createElement('img'); img.src = r.thumb; img.alt = ''; img.loading = 'lazy';
    img.onerror = () => { img.style.visibility = 'hidden'; };
    const meta = document.createElement('div'); meta.className = 'meta';
    const t = document.createElement('div'); t.className = 't'; t.textContent = r.title;
    const c = document.createElement('div'); c.className = 'c';
    c.textContent = [r.channel, fmtDur(r.duration)].filter(Boolean).join(' · ');
    meta.append(t, c); row.append(img, meta);
    if(r.file){ const tag = document.createElement('span'); tag.className = 'tag'; tag.textContent = 'In library'; row.appendChild(tag); }
    const ent = document.createElement('span'); ent.className = 'enter'; ent.textContent = 'Enter'; row.appendChild(ent);
    row.addEventListener('mousemove', () => { if(selIdx !== i){ selIdx = i; markSel(); } });
    row.addEventListener('mousedown', e => e.preventDefault());   // keep focus in the box
    row.addEventListener('click', () => pickResult(i));
    box.appendChild(row);
  });
  const hint = document.createElement('div'); hint.className = 'reshint';
  hint.textContent = '↑ ↓ to choose · Enter to load · Esc to close';
  box.appendChild(hint);
  openResults(true);
  $('url').setAttribute('aria-activedescendant', selIdx >= 0 ? 'res' + selIdx : '');
}
function markSel(){
  document.querySelectorAll('#results .res').forEach((el, i) => {
    el.classList.toggle('sel', i === selIdx);
    el.setAttribute('aria-selected', i === selIdx ? 'true' : 'false');
  });
  const cur = $('res' + selIdx); if(cur) cur.scrollIntoView({block:'nearest'});
  $('url').setAttribute('aria-activedescendant', selIdx >= 0 ? 'res' + selIdx : '');
}
async function doSearch(){
  const q = $('url').value.trim();
  if(!q) return;
  const token = ++searchToken;
  lastQuery = q; results = []; selIdx = -1;
  resMessage('Searching YouTube…', {spin:true});
  try{
    const r = await fetch('/api/search?q=' + encodeURIComponent(q));
    const j = await r.json();
    if(token !== searchToken) return;
    if(!r.ok) throw new Error(j.error || 'Search failed');
    results = j; selIdx = results.length ? 0 : -1;
    if(!results.length) resMessage('No results for “' + q + '”.');
    else renderResults();
  }catch(e){
    if(token === searchToken) resMessage('Search failed: ' + e.message, {err:true});
  }
}
async function pickResult(i){
  const r = results[i]; if(!r) return;
  openResults(false);
  $('url').blur();
  try{
    if(r.file){
      await refreshLibrary(r.file);
      await loadFromServer(r.file, r.title);
    } else {
      r.file = (await getAudio(r.url, r.title)) || null;   // now in the library
    }
    $('url').value = ''; updateGoLabel();
  }catch(e){ status(e.message, true); }
}
function submitBox(){
  const v = $('url').value.trim();
  if(!v) return;
  if(isLink(v)){ openResults(false); getAudio(v); }
  else if(!$('results').hidden && results.length && v === lastQuery && selIdx >= 0) pickResult(selIdx);
  else doSearch();
}
$('go').onclick = submitBox;
$('url').addEventListener('input', () => {
  updateGoLabel();
  if($('url').value.trim() !== lastQuery) { searchToken++; openResults(false); }
});
$('url').addEventListener('keydown', e => {
  const open = !$('results').hidden && results.length > 0;
  if(e.key === 'Enter'){ e.preventDefault(); submitBox(); }
  else if(e.key === 'Escape'){ if(!$('results').hidden){ e.preventDefault(); openResults(false); } else $('url').blur(); }
  else if(e.key === 'ArrowDown' && open){ e.preventDefault(); selIdx = (selIdx + 1) % results.length; markSel(); }
  else if(e.key === 'ArrowUp' && open){ e.preventDefault(); selIdx = (selIdx - 1 + results.length) % results.length; markSel(); }
});
$('url').addEventListener('focus', () => {
  if(results.length && $('url').value.trim() === lastQuery) renderResults();
});
document.addEventListener('mousedown', e => { if(!e.target.closest('.finder')) openResults(false); });
$('file').onchange = async () => {
  const f = $('file').files[0]; if(!f) return;
  currentFile = null; renderSongs();
  await loadArrayBuffer(await f.arrayBuffer(), f.type, f.name, 'file:' + f.name + ':' + f.size);
};

/* ---------- keyboard: shortcuts, cues and help ---------- */
let toastTimer = null;
function cue(target, key, text){
  const node = typeof target === 'string' ? $(target) || document.querySelector(target) : target;
  if(node){ node.classList.remove('flash'); void node.offsetWidth; node.classList.add('flash'); }
  const t = $('keytoast');
  t.textContent = '';
  const k = document.createElement('kbd'); k.textContent = key;
  t.append(k, text);
  t.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('show'), 1300);
}
function showHelp(on){
  $('help').hidden = !on;
  if(on) $('helpClose').focus();
  try{ localStorage.setItem('seenShortcuts', '1'); }catch(e){}
}
$('helpBtn').onclick = () => showHelp(true);
$('helpClose').onclick = () => showHelp(false);
$('help').addEventListener('click', e => { if(e.target === $('help')) showHelp(false); });
try{ if(!localStorage.getItem('seenShortcuts')) showHelp(true); }catch(e){}

// after clicking a button, give focus back to the page so Space doesn't "click" it again
document.addEventListener('click', e => { const b = e.target.closest('button'); if(b && b.id !== 'helpClose') b.blur(); });

document.addEventListener('keydown', e => {
  if(!$('help').hidden){
    if(e.key === 'Escape' || e.key === '?'){ e.preventDefault(); showHelp(false); }
    return;
  }
  const tag = (e.target.tagName || '').toLowerCase();
  if(tag === 'input' && e.target.type !== 'range' && e.target.type !== 'checkbox') return;
  if(tag === 'select') return;
  if(tag === 'input' && e.target.type === 'range' && e.key.startsWith('Arrow')) return; // let sliders use arrows
  if(e.metaKey || e.ctrlKey || e.altKey) return;
  if(e.key === '?'){ e.preventDefault(); showHelp(true); return; }
  if(!orig) return;
  switch(e.key){
    case ' ': e.preventDefault(); togglePlay(); cue('play', 'Space', el.paused ? 'Paused' : 'Playing'); break;
    case 'ArrowLeft': e.preventDefault(); seek(origTime() - 1); cue('back', '←', 'Back 1 s'); break;
    case 'ArrowRight': e.preventDefault(); seek(origTime() + 1); cue('fwd', '→', 'Forward 1 s'); break;
    case '[': setPoint('a', origTime()); cue('setA', '[', 'Loop start set'); break;
    case ']': setPoint('b', origTime()); cue('setB', ']', 'Loop end set'); break;
    case 'l': case 'L':
      loopOn = !loopOn && haveLoop(); updateLoopUI(); draw();
      cue('loopLabel', 'L', haveLoop() ? (loopOn ? 'Loop on' : 'Loop off') : 'Select a loop first');
      break;
    case 'Home': e.preventDefault(); seek(A != null ? A : 0); cue('toA', 'Home', A != null ? 'Back to loop start' : 'Back to the start'); break;
    case '-': case '_': setSpeed(speed*100 - 5); cue('speedCard', '−', 'Speed ' + Math.round(speed*100) + '%'); break;
    case '+': case '=': setSpeed(speed*100 + 5); cue('speedCard', '+', 'Speed ' + Math.round(speed*100) + '%'); break;
    case '1': case '2': case '3': case '4': case '5': case '6': case '7': case '8': case '9': {
      const pr = presets[+e.key - 1];
      if(pr){ selectPreset(pr); cue('.chip[data-i="' + e.key + '"]', e.key, pr.name); }
      else cue(null, e.key, 'No preset ' + e.key + ' yet');
      break;
    }
  }
});

refreshLibrary();
draw();
</script>
</body></html>
"""


def main():
    for stream in (sys.stdout, sys.stderr):  # song titles with odd characters on Windows consoles
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass
    mode = ytdlp_mode()
    if not mode:
        print("! yt-dlp not found. YouTube downloads won't work until you run:\n"
              "    python3 -m pip install -U yt-dlp\n"
              "  (You can still open local audio files.)\n")
    server, port = None, PORT
    for port in range(PORT, PORT + 20):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if server is None:
        sys.exit("Couldn't find a free port.")
    url = f"http://127.0.0.1:{port}/"
    print(f"PhilPlaysBass Player running at {url}")
    print(f"Audio is saved in {LIB}")
    print("Press Ctrl+C to quit.")
    threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBye!")


if __name__ == "__main__":
    main()
