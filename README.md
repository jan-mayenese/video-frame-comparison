# Frame Comparison

A desktop viewer for comparing frames from up to five local encodings of the same video. Each frame uses the same centered canvas and is scaled to fit while preserving its display aspect ratio.

## Run

Use Python 3.12 or later with Tkinter installed. On Linux, Tkinter may be packaged separately as `python3-tk` or `python3-tkinter`.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

## Compare frames

1. Select **Add videos** and choose up to five files. Paste a folder path into **Folder address** and press **Enter** or click **Go**. Use Ctrl/Shift-click to select multiple files. The viewer uses each video's embedded title when present and falls back to its filename stem.
2. Enter a playback timestamp such as `00:01:14.883`, then select **Fetch frames** or press **Ctrl+Enter**. Each source shows the frame visible at that playback position, using its own presentation timestamps.
3. Press **1–5** or click a video to switch frames. Hold and drag a video row or its dotted handle, then release over the highlighted slot to reorder it and update its shortcut. Press **Esc** while dragging to cancel. Choose **Nearest**, **Bilinear**, **Bicubic** (default), or **Lanczos** in the **Scaling** menu to change how the captured frames fit the canvas.
4. Press **Enter** to enter or leave fullscreen. **Esc** also exits fullscreen. Switching videos in fullscreen briefly shows the selected title.
