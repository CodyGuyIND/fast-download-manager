# Fast Download Manager

IDM jaisa fast download manager — **16 parallel connections** default (1–128 choose kar sakte ho),
segmented download, pause/resume, speed + ETA, per-connection status.

## Install (Windows)
1. Python install karo: https://www.python.org/downloads/ — install ke time **"Add Python to PATH"** tick karo.
2. Zip extract karo.
3. `FastDownloadManager.bat` double-click karo. Koi extra library nahi chahiye (sirf Python stdlib).

## Use
1. Download link (URL) paste karo.
2. Save folder choose karo (default Downloads).
3. Connections: default **16** (slow server par kam, fast server par **128 tak** (preset buttons: **16 / 32 / 50 / 128**)). Zyada connections har server par fayda nahi dete — server limit kar sakta hai, to 16/32 se shuru karo.
4. **Download** dabao. Progress bar, speed, ETA aur har connection ka status dikhega.
5. **Pause / Resume** kabhi bhi. App band karke dobara same URL + same folder se download karoge to
   `.part` file se wahi se resume hoga jaha ruka tha.
6. Server Range support nahi karta to automatically single connection se download hoga.
7. **Voice + popup:** download start par popup + voice "Downloading started", complete par
   chime BGM + voice "Downloading completed" + "Completed" popup, error par error popup.
   Windows ki built-in SAPI voice use hoti hai — kuch install nahi karna.

## Notes
- Sirf wahi files download karo jinke rights tumhare paas hain.
- Speed server aur tumhare net par depend karti hai; 16 connections slow-per-connection servers par sabse zyada fayda dete hain.
- Command line: `python FastDownloadManager.py --download <URL> <output-file> [connections]`

## UI v4.0
Dark sci-fi HUD: cyan glow, segmented progress bar, speed graph, connection rows (pehle 16, 2 columns, per-connection % / size / mini bar / sparkline;
16 se zyada par neeche summary line: baki connections ke active/done/error + %), angled
DOWNLOAD / PAUSE / RESUME / CANCEL buttons. Preview: `ui-preview.png`.
