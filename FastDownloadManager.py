#!/usr/bin/env python3
"""Fast Download Manager - IDM-like segmented downloader (stdlib only).
16 parallel connections default (up to 128), Range requests, pause/resume.
"""
import os, sys, json, time, threading, urllib.request, urllib.error
from urllib.parse import urlparse, unquote

CHUNK = 256 * 1024

def _speak(text):
    """Windows SAPI voice via PowerShell (built-in, no install)."""
    try:
        if sys.platform.startswith("win"):
            import subprocess
            ps = ("Add-Type -AssemblyName System.Speech; "
                  "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                  f"$s.Speak('{text}')")
            subprocess.run(["powershell","-NoProfile","-Command",ps],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            return
    except Exception:
        pass
    try:  # fallback chime
        import winsound
        winsound.MessageBeep(winsound.MB_ICONASTERISK)
    except Exception:
        pass

def _chime():
    """Completion BGM chime: pleasant ascending tones (winsound, Windows)."""
    try:
        import winsound
        for freq, dur in [(659,140),(784,140),(988,140),(1319,320)]:
            winsound.Beep(freq, dur)
    except Exception:
        pass

def announce(text, chime=False):
    """Voice (+ optional chime) in background thread - UI never freezes."""
    def run():
        if chime: _chime()
        _speak(text)
    threading.Thread(target=run, daemon=True).start()

def human(n):
    for u in ['B','KB','MB','GB','TB']:
        if n < 1024: return f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} PB"

def fmt_time(s):
    if s is None or s == float('inf'): return "--:--"
    s = int(s); return f"{s//3600:02d}:{(s%3600)//60:02d}:{s%60:02d}"

class Segment:
    def __init__(self, idx, start, end):
        self.idx, self.start, self.end = idx, start, end
        self.done = 0; self.status = "waiting"
    @property
    def size(self): return self.end - self.start + 1
    @property
    def remaining_start(self): return self.start + self.done

class DownloadEngine:
    """Core engine, usable headless (no GUI)."""
    def __init__(self, url, out_path, connections=16, on_progress=None):
        self.url, self.out_path = url, out_path
        self.connections = max(1, min(128, int(connections)))
        self.on_progress = on_progress
        self.segments = []; self.total = None; self.range_ok = False
        self.paused = threading.Event(); self.paused.set()  # set = running
        self.cancelled = False; self.error = None; self.finished = False
        self.start_time = None; self.bytes_done = 0
        self.meta_path = out_path + ".fdm.json"
        self.part_path = out_path + ".part"

    def probe(self):
        req = urllib.request.Request(self.url, method="HEAD",
              headers={"User-Agent": "FastDownloadManager/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                self.total = int(r.headers.get("Content-Length") or 0) or None
                self.range_ok = "bytes" in (r.headers.get("Accept-Ranges") or "").lower()
        except Exception:
            pass
        if self.total is None or not self.range_ok:
            # try a 1-byte range GET to confirm
            req = urllib.request.Request(self.url, headers={
                "User-Agent": "FastDownloadManager/1.0", "Range": "bytes=0-0"})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    if r.status == 206:
                        self.range_ok = True
                        cr = r.headers.get("Content-Range", "")
                        if "/" in cr: self.total = int(cr.rsplit("/",1)[1])
                    else:
                        self.range_ok = False
                        self.total = int(r.headers.get("Content-Length") or 0) or None
            except Exception as e:
                self.error = str(e); raise
        return self.total, self.range_ok

    def plan_segments(self):
        # resume from metadata if matches
        if os.path.exists(self.meta_path) and os.path.exists(self.part_path):
            try:
                m = json.load(open(self.meta_path))
                if m.get("url") == self.url and m.get("total") == self.total:
                    self.segments = []
                    for s in m["segments"]:
                        seg = Segment(s["idx"], s["start"], s["end"]); seg.done = s["done"]
                        if seg.done >= seg.size: seg.status = "done"
                        self.segments.append(seg)
                    self.bytes_done = sum(s.done for s in self.segments)
                    return len(self.segments)
            except Exception:
                pass
        n = self.connections if (self.range_ok and self.total) else 1
        if self.total:
            n = min(n, max(1, self.total // (64*1024)))  # avoid tiny segments
            seg_size = self.total // n
            self.segments = []
            for i in range(n):
                start = i * seg_size
                end = self.total - 1 if i == n-1 else (i+1)*seg_size - 1
                self.segments.append(Segment(i, start, end))
        else:
            self.segments = [Segment(0, 0, -1)]
        # preallocate .part
        if self.total:
            with open(self.part_path, "wb") as f:
                f.truncate(self.total)
        self.save_meta()
        return len(self.segments)

    def save_meta(self):
        try:
            json.dump({"url": self.url, "total": self.total,
                "segments": [{"idx": s.idx, "start": s.start, "end": s.end, "done": s.done}
                             for s in self.segments]}, open(self.meta_path, "w"))
        except Exception:
            pass

    def _download_segment(self, seg):
        if seg.done >= seg.size and seg.size > 0:
            seg.status = "done"; return
        seg.status = "downloading"
        headers = {"User-Agent": "FastDownloadManager/1.0"}
        if self.range_ok and seg.end >= 0:
            headers["Range"] = f"bytes={seg.remaining_start}-{seg.end}"
        req = urllib.request.Request(self.url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                mode = "r+b" if os.path.exists(self.part_path) else "wb"
                with open(self.part_path, mode) as f:
                    f.seek(seg.remaining_start if self.range_ok else 0)
                    while not self.cancelled:
                        self.paused.wait()
                        if self.cancelled: break
                        data = r.read(CHUNK)
                        if not data: break
                        f.write(data)
                        seg.done += len(data)
                        with self._lock: self.bytes_done += len(data)
                        if self.on_progress: self.on_progress(self)
            seg.status = "done" if (seg.size <= 0 or seg.done >= seg.size) else "paused"
        except Exception as e:
            seg.status = "error"; self.error = f"segment {seg.idx}: {e}"
        self.save_meta()

    def start(self):
        self._lock = threading.Lock()
        self.probe(); n = self.plan_segments()
        self.start_time = time.time()
        threads = [threading.Thread(target=self._download_segment, args=(s,), daemon=True)
                   for s in self.segments]
        for t in threads: t.start()
        for t in threads: t.join()
        if self.cancelled:
            self.save_meta(); return False
        if self.error and any(s.status == "error" for s in self.segments):
            self.save_meta(); return False
        # verify complete
        if self.total and self.bytes_done < self.total:
            self.save_meta(); return False
        os.replace(self.part_path, self.out_path)
        if os.path.exists(self.meta_path): os.remove(self.meta_path)
        self.finished = True
        if self.on_progress: self.on_progress(self)
        return True

    def pause(self): self.paused.clear()
    def resume(self): self.paused.set()
    def cancel(self): self.cancelled = True; self.paused.set()

    @property
    def speed(self):
        if not self.start_time: return 0
        el = time.time() - self.start_time
        return self.bytes_done / el if el > 0 else 0
    @property
    def eta(self):
        if not self.total or self.speed <= 0: return None
        return (self.total - self.bytes_done) / self.speed
    @property
    def percent(self):
        return (100.0 * self.bytes_done / self.total) if self.total else 0

# ---------------- GUI (sci-fi HUD) ----------------
BG="#050d16"; PANEL="#0a1a2a"; PANEL2="#0d2236"; CYAN="#4fd8f2"; CYAN2="#19a8cc"
DIM="#5f87a0"; WHITE="#e8f6ff"; ORANGE="#f2a03d"; GREEN="#57f2a8"; RED="#f25757"
W,H=1280,780

def run_gui():
    import tkinter as tk, math, random
    from tkinter import filedialog, messagebox
    root=tk.Tk(); root.title("FAST DOWNLOAD MANAGER v4.0")
    root.geometry(f"{W}x{H}"); root.resizable(False,False); root.configure(bg=BG)
    cv=tk.Canvas(root,width=W,height=H,bg=BG,highlightthickness=0); cv.pack()
    engine=[None]; speed_hist=[]; seg_hist={}
    state={"status":"SYSTEM: ONLINE // MULTI-THREAD STREAMING","pct":0,"done":0,"total":0,"speed":0,"eta":None}

    def angled(x,y,w,h,cut=14):
        return [x+cut,y,x+w,y,x+w,y+h-cut,x+w-cut,y+h,x,y+h,x,y+cut]
    def panel(x,y,w,h,cut=16,fill=PANEL,outline=CYAN2,width=2):
        cv.create_polygon(angled(x,y,w,h,cut),fill=fill,outline=outline,width=width)
        cv.create_polygon(angled(x+5,y+5,w-10,h-10,cut-4),fill="",outline="#123a52",width=1)
    def txt(x,y,s,size=13,color=WHITE,bold=False,anchor="w",tags=None):
        cv.create_text(x,y,text=s,font=("Consolas",size,"bold" if bold else "normal"),
                       fill=color,anchor=anchor,tags=tags)
    def spark(x,y,w,h,data,color=CYAN,tags=None):
        if len(data)<2: data=[0,0]
        mx=max(data) or 1
        pts=[]
        for i,v in enumerate(data):
            pts += [x+w*i/(len(data)-1), y+h-2-(h-4)*(v/mx)]
        cv.create_line(pts,fill=color,width=2,tags=tags,smooth=True)
    def hex_deco(cx,cy,r):
        pts=[]
        for i in range(6):
            a=math.pi/3*i; pts+=[cx+r*math.cos(a),cy+r*math.sin(a)]
        cv.create_polygon(pts,fill="",outline="#123a52",width=1)

    # static frame
    panel(18,14,W-36,H-28,22,fill="#071422")
    for hx in range(1080,1240,56):
        for hy in (90,140,640):
            hex_deco(hx,hy,26)
    txt(48,42,"⚡ FAST DOWNLOAD MANAGER v4.0",13,CYAN,True)
    txt(W-48,42,"▂▄▆  ▥  ◎   —  □  ✕",13,DIM,anchor="e")
    cv.create_line(40,64,W-40,64,fill=CYAN2,width=2)
    # waveform deco
    for side in (0,1):
        bx=270 if side==0 else 880
        for i in range(18):
            bh=4+14*abs(math.sin(i*1.3))
            cv.create_line(bx+i*7,108-bh/2,bx+i*7,108+bh/2,fill=DIM,width=2)
    txt(W//2,102,"FAST DOWNLOAD MANAGER",30,CYAN,True,anchor="center")
    txt(W//2,134,state["status"],12,DIM,anchor="center",tags="statusline")

    # inputs
    txt(56,182,"URL:",13,WHITE)
    url_var=tk.StringVar()
    url_e=tk.Entry(root,textvariable=url_var,bg=PANEL2,fg=WHITE,insertbackground=CYAN,
                   relief="flat",font=("Consolas",12),highlightthickness=1,highlightbackground=CYAN2)
    cv.create_window(110,182,window=url_e,width=1090,height=34,anchor="w")
    txt(56,232,"SAVE PATH:",13,WHITE)
    folder_var=tk.StringVar(value=os.path.join(os.path.expanduser("~"),"Downloads"))
    fold_e=tk.Entry(root,textvariable=folder_var,bg=PANEL2,fg=WHITE,insertbackground=CYAN,
                    relief="flat",font=("Consolas",12),highlightthickness=1,highlightbackground=CYAN2)
    cv.create_window(168,232,window=fold_e,width=430,height=34,anchor="w")
    conn_var=tk.IntVar(value=16)
    txt(760,232,"CONNECTIONS:",13,WHITE)
    conn_e=tk.Spinbox(root,from_=1,to=128,textvariable=conn_var,width=4,bg=PANEL2,fg=WHITE,
                      buttonbackground=PANEL2,relief="flat",font=("Consolas",13,"bold"),
                      highlightthickness=1,highlightbackground=CYAN2)
    cv.create_window(905,232,window=conn_e,width=64,height=34,anchor="w")
    txt(990,232,"STREAM MATRIX",13,DIM)
    txt(760,256,"PRESETS:",10,DIM)
    for pi,pv in enumerate((16,32,50,128)):
        px=838+pi*52; tag=f"preset_{pv}"
        pb=tk.Button(root,text=str(pv),command=lambda v=pv: conn_var.set(v),
                     bg=PANEL2,fg=CYAN,activebackground="#123a52",
                     relief="solid",bd=1,font=("Consolas",10,"bold"),cursor="hand2")
        cv.create_window(px,246,window=pb,width=46,height=20,anchor="nw")

    def hud_button(x,y,w,h,label,cmd,accent=CYAN):
        # Real tk.Button overlay: canvas tag_bind broke on labels with
        # spaces/emoji (tag split) and clicks were unreliable on Windows.
        btn=tk.Button(root,text=label,command=cmd,bg=PANEL2,fg=accent,
                      activebackground="#123a52",activeforeground=WHITE,
                      relief="solid",bd=2,font=("Consolas",14,"bold"),
                      cursor="hand2",highlightthickness=1,
                      highlightbackground=accent,highlightcolor=accent)
        cv.create_window(x,y,window=btn,width=w,height=h,anchor="nw")
        return btn
    hud_button(618,215,124,34,"BROWSE",lambda: folder_var.set(filedialog.askdirectory() or folder_var.get()))

    def draw_dynamic():
        cv.delete("dyn")
        pct=state["pct"]
        panel_dyn_y=268
        # progress panel (drawn dynamic to cover)
        cv.create_polygon(angled(48,panel_dyn_y,W-96,104,16),fill=PANEL,outline=CYAN2,width=2,tags="dyn")
        blocks=56; bw=(W-150)/blocks
        filled=int(blocks*pct/100)
        for i in range(blocks):
            col=CYAN if i<filled else "#14344c"
            cv.create_rectangle(72+i*bw,panel_dyn_y+16,72+(i+1)*bw-3,panel_dyn_y+42,fill=col,outline="",tags="dyn")
        txt(72,panel_dyn_y+74,f"{pct:.1f}% COMPLETE",20,CYAN,True,tags="dyn")
        txt(330,panel_dyn_y+74,f"{human(state['done'])} / {human(state['total'] or 0)}",15,WHITE,tags="dyn")
        txt(560,panel_dyn_y+74,f"SPEED: {human(state['speed'])}/s",15,WHITE,tags="dyn")
        txt(790,panel_dyn_y+74,f"ETA: {fmt_time(state['eta'])}",15,WHITE,tags="dyn")
        spark(1030,panel_dyn_y+52,170,40,speed_hist[-40:],CYAN,tags="dyn")
        # connections panel
        cy0=388; cv.create_polygon(angled(48,cy0,W-96,272,16),fill=PANEL,outline=CYAN2,width=2,tags="dyn")
        eng=engine[0]
        segs=eng.segments if eng and eng.segments else []
        rows=8
        for i in range(16):
            col=i//rows; row=i%rows
            x=64+col*596; y=cy0+12+row*29
            if i<len(segs):
                s=segs[i]; sp=100*s.done/s.size if s.size>0 else 0
                st={"downloading":"ACTIVE","done":"DONE","error":"ERROR","waiting":"WAIT","paused":"PAUSED"}.get(s.status,s.status.upper())
                colr=GREEN if st=="ACTIVE" else (CYAN if st=="DONE" else (RED if st=="ERROR" else DIM))
                mb=human(s.done)
            else:
                sp=0; st="IDLE"; colr=DIM; mb="0 B"
            cv.create_rectangle(x,y,x+576,y+24,fill="#081827",outline="#123a52",tags="dyn")
            cv.create_rectangle(x,y,x+4,y+24,fill=colr,outline="",tags="dyn")
            txt(x+12,y+12,f"CONN {i+1:02d}:",11,WHITE,tags="dyn")
            txt(x+92,y+12,st,11,colr,True,tags="dyn")
            txt(x+168,y+12,f"{sp:.1f}%",11,WHITE,tags="dyn")
            txt(x+232,y+12,mb,11,WHITE,tags="dyn")
            # mini segmented bar
            for b in range(18):
                c=CYAN if b<18*sp/100 else "#14344c"
                cv.create_rectangle(x+320+b*7,y+6,x+320+(b+1)*7-2,y+17,fill=c,outline="",tags="dyn")
            spark(x+462,y+3,100,18,seg_hist.get(i,[0,0])[-24:],CYAN,tags="dyn")
        if len(segs)>16:
            rest=segs[16:]
            r_done=sum(1 for s in rest if s.status=="done")
            r_act=sum(1 for s in rest if s.status=="downloading")
            r_err=sum(1 for s in rest if s.status=="error")
            r_bytes=sum(s.done for s in rest); r_size=sum(max(0,s.size) for s in rest)
            r_pct=100*r_bytes/r_size if r_size else 0
            txt(64,cy0+256,f"+ {len(rest)} MORE CONNECTIONS (17-{len(segs)}):  {r_act} ACTIVE  {r_done} DONE  {r_err} ERROR  |  {r_pct:.1f}%  {human(r_bytes)}",11,CYAN,True,tags="dyn")
        txt(56,H-24,state.get("msg","Ready. Paste a URL and click DOWNLOAD."),11,DIM,tags="dyn")

    def tick():
        eng=engine[0]
        if eng:
            state.update(pct=eng.percent,done=eng.bytes_done,total=eng.total or 0,
                         speed=eng.speed,eta=eng.eta)
            speed_hist.append(eng.speed)
            for s in eng.segments:
                seg_hist.setdefault(s.idx,[]).append(s.done)
        draw_dynamic()
        root.after(500,tick)

    def start():
        url=url_var.get().strip()
        if not url: messagebox.showwarning("Fast Download Manager","Paste a URL first."); return
        name=unquote(os.path.basename(urlparse(url).path)) or "download.bin"
        out=os.path.join(folder_var.get(),name)
        eng=DownloadEngine(url,out,int(conn_var.get()))
        engine[0]=eng; speed_hist.clear(); seg_hist.clear()
        state.update(pct=0,done=0,total=0,speed=0,eta=None,msg="Downloading started...")
        announce("Downloading started")
        root.after(100, lambda: messagebox.showinfo(
            "Fast Download Manager", f"Downloading started\n{name}"))
        def work():
            try:
                ok=eng.start()
                if ok:
                    state["pct"]=100; state["msg"]=f"Completed: {out}"
                    announce("Downloading completed", chime=True)
                    root.after(0, lambda: messagebox.showinfo(
                        "Fast Download Manager", f"Completed\n{out}"))
                else:
                    err=eng.error or 'incomplete - resume available'
                    state["msg"]=f"Stopped / error: {err}"
                    announce("Download failed")
                    root.after(0, lambda: messagebox.showerror(
                        "Fast Download Manager", f"Download failed\n{err}"))
            except Exception as e:
                state["msg"]=f"Download failed: {e}"
                announce("Download failed")
                root.after(0, lambda: messagebox.showerror(
                    "Fast Download Manager", f"Download failed\n{e}"))
        threading.Thread(target=work,daemon=True).start()

    hud_button(300,682,180,46,"⬇ DOWNLOAD",start)
    hud_button(500,682,160,46,"❚❚ PAUSE",lambda: engine[0] and engine[0].pause())
    hud_button(680,682,170,46,"▶ RESUME",lambda: engine[0] and engine[0].resume())
    hud_button(870,682,160,46,"✕ CANCEL",lambda: engine[0] and engine[0].cancel(),RED)
    root.bind("<Return>",lambda e:start())
    url_e.bind("<Return>",lambda e:start())
    # fit smaller laptop screens: scale window down if needed
    sw,sh=root.winfo_screenwidth(),root.winfo_screenheight()
    if sh<820: root.geometry(f"{W}x{min(H,sh-60)}")
    draw_dynamic(); tick()
    root.mainloop()

if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--download":
        eng = DownloadEngine(sys.argv[2], sys.argv[3],
                             int(sys.argv[4]) if len(sys.argv) > 4 else 16)
        ok = eng.start()
        print(f"ok={ok} segments={len(eng.segments)} bytes={eng.bytes_done} speed={human(eng.speed)}/s error={eng.error}")
        sys.exit(0 if ok else 1)
    run_gui()
