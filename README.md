# 🧠 YouTube → Notes & Mind Map (Streamlit + Groq)

![img.png](img.png)

Streamlit Web App Link - https://youtubenotesapp-nxhb2u2sykplq65ckdhkkx.streamlit.app/

Turn any YouTube video into clean, structured notes **and** a shareable Mermaid mind map — in a few clicks.

* **LLM:** Groq `llama-3.3-70b-versatile`
* **Captions:** YouTube Transcript API → yt-dlp subtitles → Whisper (3-stage fallback)
* **UI:** Streamlit, with live Mermaid rendering

---

## ✨ Features

* Paste a YouTube URL → get:

  * 📚 **Executive summary + hierarchical notes** with timestamps `[MM:SS]`
  * 🗺️ **Mermaid mind map** (rendered inline, downloadable as `.mmd`)
  * 💾 **One-click downloads** (Markdown notes + Mermaid file)
* Smart transcript sourcing:

  1. YouTube official captions → 2) yt-dlp subtitles → 3) **Whisper transcription**
* Language preference (auto/en/en-GB/es/fr/de/hi/ta/si)
* Robust error handling with helpful tips

---

## 🧩 Architecture (High-Level)

```
YouTube URL
   ├── Metadata (yt-dlp)
   ├── Transcript
   │     ├─ YouTube Transcript API
   │     ├─ yt-dlp subtitles (VTT → parsed)
   │     └─ Whisper on audio (yt-dlp download)
   ├── Timestamped transcript → chunked
   ├── Groq LLM (notes per chunk → merged)
   └── Groq LLM (notes → Mermaid mind map)
Streamlit UI → Render + Download
```

---

## 📦 Requirements

* Python 3.9+
* FFmpeg (needed by yt-dlp audio/Whisper path)
* Groq API key

**Python deps (minimum):**

```bash
pip install streamlit groq python-dotenv youtube-transcript-api yt-dlp
```

> The app imports only what it uses. If you deploy in a clean environment, add:
> `pip install --upgrade pip` and ensure FFmpeg is on PATH.

---

## 🔑 Configuration

Optional (pre-set in code, change if you need):

* `GROQ_CHAT_MODEL = "llama-3.3-70b-versatile"`
* `GROQ_WHISPER_MODEL = "whisper-large-v3-turbo"`

### .env example (local runs)

Create a file named `.env` in the project root:

```env
GROQ_API_KEY=your_groq_key_here
```

### Streamlit secrets (for Streamlit Community Cloud)

Go to **App → Settings → Secrets** and add:

```toml
GROQ_API_KEY = "your_groq_key_here"
```

---

## ▶️ Run Locally

1. **Install FFmpeg**

   * Windows (Chocolatey): `choco install ffmpeg`
   * macOS (Homebrew): `brew install ffmpeg`
   * Linux (Debian/Ubuntu): `sudo apt-get install ffmpeg`

2. **Create & activate a venv**

```bash
# Windows (PowerShell)
python -m venv .venv
. .\.venv\Scripts\Activate.ps1

# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
```

3. **Install deps**

```bash
pip install -r requirements.txt
# or
pip install streamlit groq python-dotenv youtube-transcript-api yt-dlp
```

4. **Add your `.env`** (see above)

5. **Run**

```bash
streamlit run app.py
```

Open the local URL printed by Streamlit.

---

## ☁️ Deploy to Streamlit Community Cloud

1. Push the repo to GitHub (default branch `main` or `master` is fine).
2. Go to **share.streamlit.io** → **New app** → select the repo & branch → `app.py`.
3. **Add Secrets** (Settings → Secrets):

```toml
GROQ_API_KEY = "your_groq_key_here"
```

4. **FFmpeg** is available in Streamlit’s managed environment. If missing, add to your build commands in `packages.txt`:

```
ffmpeg
```

*(Create `packages.txt` in repo root if you need system packages.)*

---

## 🧭 Usage

1. Paste a **YouTube URL** in the input field.
2. Pick a **Transcript Language** (or keep `auto`).
3. Click **“Generate Notes & Mind Map”**.
4. Review:

   * **Notes** (expandable Markdown)
   * **Mind map** (rendered inline; raw Mermaid not shown in UI, but you can download it)
5. **Download** your `.md` and `.mmd` files.

> Tip: Paste the `.mmd` file in the [Mermaid Live Editor](https://mermaid.live) or commit it to GitHub for instant rendering.

---

## 🧪 Example Output (Mermaid)

```mermaid
mindmap
  root((Sample Video Title))
    Key Ideas
      Concept A
      Concept B
    How-To
      Step 1
      Step 2
    Pitfalls
      Common mistake
```

---

## 🗂️ Suggested Project Structure

```
.
├─ app.py
├─ requirements.txt
├─ packages.txt        # optional (ffmpeg, etc.)
├─ .env                # local only, never commit
└─ README.md
```

**requirements.txt (example)**

```
streamlit
groq
python-dotenv
youtube-transcript-api
yt-dlp
```

---

## ⚙️ Configuration Tips

* **Chunk size**: The code uses ~6000-char chunks for LLM calls. Reduce to lower latency or increase if your prompts are short.
* **Temperature**: Set `temperature=0.2` for consistency; raise slightly for more creative outlines.
* **Throughput**: Groq is fast; Whisper transcription depends on audio length. Prefer official/auto captions when available to skip ASR.

---

## 🛠️ Troubleshooting

**`❌ Missing GROQ_API_KEY`**
Add the key to `.env` (local) or Secrets (Streamlit Cloud). Restart.

**`No caption files were downloaded` / `YouTube API failed`**
The app automatically falls back to:

1. yt-dlp subtitles
2. audio download + Whisper
   Ensure **FFmpeg** is installed and on PATH.

**`Audio download failed - file not found`**
YouTube title may include characters that clash with filesystem. Re-run; yt-dlp usually normalizes. If persistent, adjust `outtmpl` or sanitize filenames.

**`Mermaid render error`**
The LLM must return a **single fenced** `mermaid` code block. Re-run once; the app also tries a fallback extractor. You can still **download** the `.mmd` and validate in Mermaid Live.

**`rate_limit` / `overloaded`**
Wait a moment and retry; consider batching fewer/shorter chunks.

---

## 🔐 Privacy & Fair Use

* The app downloads captions or audio for personal summarization.
* Respect the video’s license and YouTube’s Terms of Service.
* Do not redistribute transcripts where prohibited.

---

## 🗺️ Roadmap

* [ ] Export to PDF (notes & mind map preview)
* [ ] Multi-language notes summarization
* [ ] Outline editing & re-generation controls
* [ ] Batch processing playlist support

---

## 🤝 Contributing

PRs welcome! Please:

* Keep dependencies minimal
* Add clear error messages for end-users
* Test both captioned and no-caption paths

---

## 📄 License

MIT — do as you wish, just keep the notice.

---

## 🙋 FAQ

**Q: How do I “not show raw Mermaid code” but still get a mind map?**
A: The app renders the mind map inline via Mermaid JS and only offers the raw `.mmd` as a **download** for your tooling/GitHub — it’s not shown in the UI.

**Q: Can I change the model?**
A: Yes — update `GROQ_CHAT_MODEL` / `GROQ_WHISPER_MODEL` in `app.py`, and ensure your Groq account has access.

**Q: Does it work on long videos?**
A: Yes. The transcript is chunked, summarized per chunk, then **merged** with a dedicated prompt to avoid repetition.

---
