# Fast Download Manager

IDM jaisa fast download manager — **16 parallel connections** (1–32 choose kar sakte ho),
segmented download, pause/resume, speed + ETA, per-connection status.

## Install (Windows)
1. Python install karo: https://www.python.org/downloads/ — install ke time **"Add Python to PATH"** tick karo.
2. Zip extract karo.
3. `FastDownloadManager.bat` double-click karo. Koi extra library nahi chahiye (sirf Python stdlib).

## Use
1. Download link (URL) paste karo.
2. Save folder choose karo (default Downloads).
3. Connections: default **16** (slow server par kam, fast par 32 tak).
4. **Download** dabao. Progress bar, speed, ETA aur har connection ka status dikhega.
5. **Pause / Resume** kabhi bhi. App band karke dobara same URL + same folder se download karoge to
   `.part` file se wahi se resume hoga jaha ruka tha.
6. Server Range support nahi karta to automatically single connection se download hoga.

## Notes
- Sirf wahi files download karo jinke rights tumhare paas hain.
- Speed server aur tumhare net par depend karti hai; 16 connections slow-per-connection servers par sabse zyada fayda dete hain.
- Command line: `python FastDownloadManager.py --download <URL> <output-file> [connections]`

## UI v4.0
Dark sci-fi HUD: cyan glow, segmented progress bar, speed graph, 16 connection rows
(2 columns, per-connection % / size / mini bar / sparkline), angled
DOWNLOAD / PAUSE / RESUME / CANCEL buttons. Preview: `ui-preview.png`.
