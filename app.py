import io
import os
import re
import textwrap
import tempfile
from dataclasses import dataclass
from datetime import timedelta
from typing import List, Dict, Optional, Tuple

import streamlit as st
from groq import Groq
from youtube_transcript_api import YouTubeTranscriptApi, NoTranscriptFound, TranscriptsDisabled
from yt_dlp import YoutubeDL
from dotenv import load_dotenv
from streamlit.components.v1 import html as components_html

# Load environment variables
load_dotenv()

# Configuration
GROQ_CHAT_MODEL = "llama-3.3-70b-versatile"
GROQ_WHISPER_MODEL = "whisper-large-v3-turbo"

# yt-dlp options for fetching metadata only
YTDLP_META_OPTIONS = {
    "quiet": True,
    "no_warnings": True,
    "skip_download": True,
    "extract_flat": False,
}

# yt-dlp options for downloading audio
YTDLP_AUDIO_OPTIONS = {
    "quiet": True,
    "no_warnings": True,
    "format": "bestaudio/best",
    "outtmpl": "%(title)s.%(ext)s",
    "postprocessors": [{
        "key": "FFmpegExtractAudio",
        "preferredcodec": "m4a",
        "preferredquality": "192"
    }],
    "noplaylist": True,
}


def get_groq_api_key() -> str:
    key = st.secrets.get("GROQ_API_KEY") or os.getenv("GROQ_API_KEY")
    if not key:
        st.error("GROQ_API_KEY not set. Add it in Streamlit Secrets or your local .env")
        st.stop()
    return key

def get_groq_client() -> Groq:
    return Groq(api_key=get_groq_api_key())

@dataclass
class TranscriptSegment:
    """Represents a single segment of transcript with timing"""
    start: float
    duration: float
    text: str

    @property
    def end(self) -> float:
        return self.start + self.duration


def format_timestamp(seconds: float) -> str:
    """Convert seconds to HH:MM:SS or MM:SS format"""
    td = timedelta(seconds=int(seconds))
    timestamp = str(td)
    # Remove leading "0:" for timestamps under an hour
    if timestamp.startswith("0:"):
        return timestamp[2:]
    return timestamp


def extract_youtube_video_id(url: str) -> Optional[str]:
    """Extract video ID from various YouTube URL formats"""
    patterns = [
        r"(?:v=|\/)([0-9A-Za-z_-]{11})(?:\?|&|\/|$)",  # Standard watch URLs
        r"youtu\.be\/([0-9A-Za-z_-]{11})",  # Short URLs
    ]

    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)

    return None


@st.cache_data(show_spinner=False)
def get_video_metadata(url: str) -> Dict:
    """Fetch basic video metadata using yt-dlp"""
    with YoutubeDL(YTDLP_META_OPTIONS) as ydl:
        info = ydl.extract_info(url, download=False)

    return {
        "title": info.get("title") or "Untitled Video",
        "uploader": info.get("uploader") or "",
        "duration": info.get("duration") or 0,
        "thumbnail": info.get("thumbnail"),
        "channel_url": info.get("channel_url"),
    }


def parse_timestamp_to_seconds(timestamp: str) -> float:
    """Convert timestamp string (HH:MM:SS.mmm or MM:SS.mmm) to seconds"""
    parts = timestamp.split(":")
    parts = [p.strip() for p in parts]

    if len(parts) == 3:  # HH:MM:SS
        hours, minutes, seconds = parts
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds.replace(",", "."))
    elif len(parts) == 2:  # MM:SS
        minutes, seconds = parts
        return int(minutes) * 60 + float(seconds.replace(",", "."))

    return 0.0


def parse_vtt_file(vtt_filepath: str) -> List[TranscriptSegment]:
    """Parse a VTT subtitle file into transcript segments"""
    segments = []

    with open(vtt_filepath, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.read().splitlines()

    start_time = None
    end_time = None
    text_buffer = []

    for line in lines:
        # Skip WebVTT header
        if line.strip().upper().startswith("WEBVTT"):
            continue

        # Check for timestamp line (e.g., "00:00:04.617 --> 00:00:07.797")
        if "-->" in line:
            # Save previous segment if exists
            if start_time is not None and text_buffer:
                combined_text = " ".join(text_buffer).strip()
                if combined_text:
                    duration = max(0.0, end_time - start_time)
                    segments.append(TranscriptSegment(
                        start=start_time,
                        duration=duration,
                        text=combined_text
                    ))

            # Reset buffer and parse new timestamps
            text_buffer = []
            left_timestamp = line.split("-->")[0].strip().split(" ")[0]
            right_timestamp = line.split("-->")[1].strip().split(" ")[0]
            start_time = parse_timestamp_to_seconds(left_timestamp)
            end_time = parse_timestamp_to_seconds(right_timestamp)
            continue

        # Blank line indicates end of current cue
        if not line.strip():
            if start_time is not None and text_buffer:
                combined_text = " ".join(text_buffer).strip()
                if combined_text:
                    duration = max(0.0, end_time - start_time)
                    segments.append(TranscriptSegment(
                        start=start_time,
                        duration=duration,
                        text=combined_text
                    ))
            start_time = None
            end_time = None
            text_buffer = []
            continue

        # Skip numeric cue identifiers
        if re.fullmatch(r"\d+", line.strip()):
            continue

        # Collect caption text (remove HTML tags)
        cleaned_text = re.sub(r"<[^>]+>", "", line).strip()
        if cleaned_text:
            text_buffer.append(cleaned_text)

    # Save final segment if exists
    if start_time is not None and text_buffer:
        combined_text = " ".join(text_buffer).strip()
        if combined_text:
            duration = max(0.0, end_time - start_time)
            segments.append(TranscriptSegment(
                start=start_time,
                duration=duration,
                text=combined_text
            ))

    return segments


@st.cache_data(show_spinner=False)
def download_subtitles_with_ytdlp(url: str, preferred_languages: List[str],
                                  cookies_file: Optional[str] = None) -> List[TranscriptSegment]:
    """Download VTT subtitles using yt-dlp and parse them"""
    temp_dir = tempfile.mkdtemp(prefix="yt_subtitles_")

    # Clean up language preferences
    languages = [lang for lang in preferred_languages if lang] or ["en"]

    # Configure yt-dlp to download subtitles
    options = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": languages,
        "subtitlesformat": "vtt",
        "paths": {"home": temp_dir},
        "outtmpl": {"default": "%(id)s.%(ext)s"},
        "noplaylist": True,
    }

    if cookies_file:
        options["cookiefile"] = cookies_file

    # Download subtitles
    with YoutubeDL(options) as ydl:
        ydl.download([url])

    # Find downloaded VTT files
    vtt_files = [
        os.path.join(temp_dir, f)
        for f in os.listdir(temp_dir)
        if f.lower().endswith(".vtt")
    ]

    if not vtt_files:
        raise RuntimeError("No subtitle files were downloaded")

    # Helper to extract language from filename
    def get_language_from_filename(filepath: str) -> Optional[str]:
        basename = os.path.basename(filepath)
        match = re.search(r"\.([a-z]{2,3}(?:-[A-Za-z]{2,4})?)\.vtt$", basename, re.I)
        return match.group(1).lower() if match else None

    # Select best matching subtitle file based on language preference
    chosen_file = None
    lowercase_languages = [lang.lower() for lang in languages]

    for preferred_lang in lowercase_languages:
        for vtt_file in vtt_files:
            if get_language_from_filename(vtt_file) == preferred_lang:
                chosen_file = vtt_file
                break
        if chosen_file:
            break

    # If no match found, use first available
    if not chosen_file:
        chosen_file = vtt_files[0]

    return parse_vtt_file(chosen_file)


@st.cache_data(show_spinner=False)
def get_youtube_captions(video_id: str, preferred_languages: List[str]) -> List[TranscriptSegment]:
    """Fetch captions using YouTube Transcript API"""
    try:
        # Try to get transcript in preferred language
        transcript_data = YouTubeTranscriptApi.get_transcript(
            video_id,
            languages=preferred_languages
        )
    except (NoTranscriptFound, TranscriptsDisabled):
        # Try alternative approach with transcript list
        try:
            transcript_list = YouTubeTranscriptApi.list_transcripts(video_id)

            # Try each preferred language
            for language_code in preferred_languages:
                try:
                    transcript = transcript_list.find_transcript([language_code])
                    transcript_data = transcript.fetch()
                    break
                except Exception:
                    continue
            else:
                # Last resort: try English
                transcript = transcript_list.find_transcript(["en"])
                transcript_data = transcript.fetch()
        except Exception:
            raise

    # Convert to our segment format
    segments = [
        TranscriptSegment(
            start=item["start"],
            duration=item.get("duration", 0.0),
            text=item["text"]
        )
        for item in transcript_data
    ]

    return segments


@st.cache_data(show_spinner=False)
def download_audio(url: str) -> str:
    """Download audio from YouTube video and return filepath"""
    temp_dir = tempfile.mkdtemp(prefix="yt_audio_")

    options = dict(YTDLP_AUDIO_OPTIONS)
    options["paths"] = {"home": temp_dir}

    with YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=True)
        video_title = info["title"]

        # Find the downloaded audio file
        audio_file = None
        for filename in os.listdir(temp_dir):
            if filename.startswith(video_title) and filename.endswith(".m4a"):
                audio_file = os.path.join(temp_dir, filename)
                break

        if not audio_file:
            raise RuntimeError("Audio download failed - file not found")

    return audio_file


@st.cache_data(show_spinner=True)
def transcribe_audio_with_groq(filepath: str, language: Optional[str] = None) -> List[TranscriptSegment]:
    """Transcribe audio file using Groq's Whisper API"""
    client = get_groq_client()
    groq_client = client

    with open(filepath, "rb") as audio_file:
        transcription = groq_client.audio.transcriptions.create(
            file=(os.path.basename(filepath), audio_file.read()),
            model=GROQ_WHISPER_MODEL,
            response_format="verbose_json",
            timestamp_granularities=["segment"],
            language=language,
            temperature=0.0,
        )

    segments = []

    # Extract segments from response
    segment_data = (
            getattr(transcription, "segments", None) or
            transcription.get("segments") or
            []
    )

    for seg in segment_data:
        segments.append(TranscriptSegment(
            start=float(seg["start"]),
            duration=float(seg["end"]) - float(seg["start"]),
            text=seg["text"].strip()
        ))

    # Fallback: if no segments, create them from full text
    if not segments:
        full_text = (
            transcription.text if hasattr(transcription, "text")
            else transcription.get("text", "")
        )

        # Split by sentences and estimate timing
        sentences = [s.strip() for s in full_text.split(". ") if s.strip()]
        current_time = 0.0

        for sentence in sentences:
            # Estimate duration based on text length (rough heuristic)
            estimated_duration = max(2.5, min(10.0, len(sentence) / 12))

            segments.append(TranscriptSegment(
                start=current_time,
                duration=estimated_duration,
                text=sentence
            ))

            current_time += estimated_duration

    return segments


def format_transcript_with_timestamps(segments: List[TranscriptSegment]) -> str:
    """Format segments into timestamped transcript text"""
    lines = []
    for segment in segments:
        timestamp = format_timestamp(segment.start)
        lines.append(f"[{timestamp}] {segment.text}")

    return "\n".join(lines)


def split_text_into_chunks(text: str, max_chars: int = 6000) -> List[str]:
    """Split text into chunks that fit within character limit"""
    chunks = []
    current_chunk = []
    current_length = 0

    for line in text.splitlines():
        line_length = len(line) + 1  # +1 for newline

        # If adding this line exceeds limit, save current chunk and start new one
        if current_length + line_length > max_chars and current_chunk:
            chunks.append("\n".join(current_chunk))
            current_chunk = []
            current_length = 0

        current_chunk.append(line)
        current_length += line_length

    # Don't forget the last chunk
    if current_chunk:
        chunks.append("\n".join(current_chunk))

    return chunks


def generate_notes_with_groq(transcript_chunks: List[str], video_title: str) -> str:
    """Generate structured notes from transcript using Groq LLM"""
    groq_client = Groq(api_key=os.environ.get("GROQ_API_KEY"))
    chunk_notes = []

    # Process each chunk separately
    for chunk_num, chunk_text in enumerate(transcript_chunks, 1):
        system_prompt = "You are a world-class note-taking assistant. Be precise, structured, and concise."

        user_prompt = textwrap.dedent(f"""
            Video Title: {video_title}

            You will receive a time-stamped transcript slice (format "[MM:SS] text").
            Write high-quality notes for JUST this slice:
            - Use hierarchical outline with bullet points
            - Keep key timestamps in [MM:SS] format where relevant
            - Extract definitions, formulas, metrics, and examples
            - Capture actionable steps and pitfalls
            - Avoid redundancy; no fluff

            Transcript slice #{chunk_num}:
            ---
            {chunk_text}
        """).strip()

        response = groq_client.chat.completions.create(
            model=GROQ_CHAT_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.2,
            max_completion_tokens=1800
        )

        chunk_notes.append(response.choices[0].message.content.strip())

    # Merge all chunk notes into final comprehensive notes
    merge_prompt = textwrap.dedent(f"""
        Merge the following per-chunk notes into a SINGLE final set of notes.

        Requirements:
        - Start with an executive summary (5-10 bullets)
        - Then create a hierarchical outline (H2/H3 headings + bullets)
        - Keep useful [MM:SS] timestamps from the inputs
        - Add a short glossary of key terms
        - End with 5-10 practical takeaways

        Title: {video_title}

        Per-chunk notes:
        ---
        {chr(10).join(chunk_notes)}
    """).strip()

    final_response = groq_client.chat.completions.create(
        model=GROQ_CHAT_MODEL,
        messages=[
            {"role": "system",
             "content": "You are a senior editor merging notes into a single, cohesive, non-redundant set."},
            {"role": "user", "content": merge_prompt}
        ],
        temperature=0.2,
        max_completion_tokens=2200
    )

    return final_response.choices[0].message.content.strip()


def generate_mindmap_with_groq(notes_markdown: str, video_title: str) -> str:
    """Convert notes into Mermaid mindmap format using Groq"""
    groq_client = Groq(api_key=os.environ.get("GROQ_API_KEY"))

    prompt = textwrap.dedent(f"""
        Convert the following notes into a Mermaid mindmap.

        Rules:
        - Respond with ONLY one fenced code block in this exact form:
          ```mermaid
          mindmap
            root(({video_title}))
            ...
          ```
        - Keep 3 levels maximum (root -> major topics -> details)
        - Use short phrases; no long sentences
        - Group logically; avoid duplicates

        Notes:
        ---
        {notes_markdown}
    """).strip()

    response = groq_client.chat.completions.create(
        model=GROQ_CHAT_MODEL,
        messages=[
            {"role": "system", "content": "You convert notes into a clean Mermaid mind map."},
            {"role": "user", "content": prompt}
        ],
        temperature=0.2,
        max_completion_tokens=1200
    )

    return response.choices[0].message.content.strip()


def extract_mermaid_code_block(text: str) -> Optional[str]:
    """Extract Mermaid code from markdown fenced code block"""
    # Look for ```mermaid ... ``` pattern
    match = re.search(r"```mermaid\s+([\s\S]*?)```", text, flags=re.IGNORECASE)

    if match:
        return "```mermaid\n" + match.group(1).strip() + "\n```"

    # Fallback: check if it starts with "mindmap" directly
    if text.strip().lower().startswith("mindmap"):
        return f"```mermaid\n{text.strip()}\n```"

    return None


def create_mermaid_html(mermaid_code: str) -> str:
    """Generate HTML to render Mermaid diagram"""
    # Escape special characters for safe embedding in JavaScript
    escaped_code = (
        mermaid_code
        .replace("\\", "\\\\")
        .replace("`", "\\`")
        .replace("</", "<\\/")  # Prevent early script termination
        .replace("\r", "")
    )

    html_template = f"""
    <div id="mermaid-container" style="min-height:520px; overflow:auto;"></div>
    <script>
      const mermaidCode = `{escaped_code}`;

      // Remove markdown fenced code block markers
      const cleanCode = mermaidCode
        .replace(/^\\s*```mermaid/i, "")
        .replace(/```\\s*$/, "")
        .replace(/```/g, "")
        .trim();

      function renderMermaidDiagram() {{
        const container = document.getElementById('mermaid-container');

        try {{
          mermaid.initialize({{ 
            startOnLoad: false, 
            securityLevel: 'loose' 
          }});

          mermaid.render('mermaid-graph', cleanCode)
            .then(result => {{
              container.innerHTML = result.svg;
              if (result.bindFunctions) {{
                result.bindFunctions(container);
              }}
            }})
            .catch(error => {{
              container.innerHTML = '<pre style="color:#c00">Mermaid render error: ' + 
                                   error.message + '</pre>';
            }});
        }} catch (error) {{
          container.innerHTML = '<pre style="color:#c00">Mermaid initialization error: ' + 
                               error.message + '</pre>';
        }}
      }}
    </script>
    <script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js" 
            onload="renderMermaidDiagram()"></script>
    """

    return html_template


# ============================================
# Streamlit Application
# ============================================

st.set_page_config(
    page_title="YouTube Notes & Mind Map Generator",
    page_icon="🧠",
    layout="wide"
)

st.title("🧠 YouTube → High-Quality Notes + Mind Map")
st.caption("Powered by Groq AI (Llama 3.3 & Whisper)")

# Sidebar configuration
with st.sidebar:
    st.header("⚙️ Settings")

    language_preference = st.selectbox(
        "Transcript Language",
        options=["auto", "en", "en-GB", "es", "fr", "de", "hi", "ta", "si"],
        index=0,
        help="Preferred language for transcription"
    )


# Main input
youtube_url = st.text_input(
    "Enter YouTube URL",
    placeholder="https://www.youtube.com/watch?v=...",
    help="Paste any YouTube video URL"
)

generate_button = st.button(
    "🚀 Generate Notes & Mind Map",
    type="primary",
    disabled=not youtube_url,
    use_container_width=True
)

# Main processing logic
if generate_button:
    try:
        # Check for API key
        if not os.environ.get("GROQ_API_KEY"):
            st.error("❌ Missing GROQ_API_KEY environment variable")
            st.stop()

        # Extract video ID
        video_id = extract_youtube_video_id(youtube_url)
        if not video_id:
            st.error("❌ Could not extract video ID from URL. Please check the URL format.")
            st.stop()

        # Fetch video metadata
        with st.spinner("Fetching video information..."):
            metadata = get_video_metadata(youtube_url)

        # Display video info
        info_col1, info_col2 = st.columns([1, 3])

        with info_col1:
            if metadata.get("thumbnail"):
                st.image(metadata["thumbnail"], use_container_width=True)

        with info_col2:
            st.subheader(metadata["title"])
            if metadata.get("uploader"):
                st.write(f"**Channel:** {metadata['uploader']}")
            if metadata.get("duration"):
                st.write(f"**Duration:** {format_timestamp(metadata['duration'])}")

        st.divider()

        # Step 1: Get transcript
        st.markdown("### 📝 Step 1: Obtaining Transcript")

        transcript_segments = []
        language_hint = None if language_preference == "auto" else language_preference
        preferred_langs = [language_hint] if language_hint else ["en", "en-GB", "en-US"]

        # Try method 1: YouTube Transcript API
        try:
            with st.spinner("Attempting to fetch captions via YouTube API..."):
                transcript_segments = get_youtube_captions(video_id, preferred_langs)
                st.success(f"✅ Found {len(transcript_segments)} caption segments via YouTube API")
        except Exception as e1:
            st.warning("YouTube API failed, trying alternative method...")

            # Try method 2: yt-dlp subtitles
            try:
                with st.spinner("Downloading subtitles via yt-dlp..."):
                    transcript_segments = download_subtitles_with_ytdlp(youtube_url, preferred_langs)
                    st.success(f"✅ Found {len(transcript_segments)} subtitle segments via yt-dlp")
            except Exception as e2:
                st.warning("No captions available. Transcribing audio...")

                # Try method 3: Audio transcription with Whisper
                with st.spinner("Downloading audio..."):
                    audio_file = download_audio(youtube_url)

                with st.spinner("Transcribing audio with Groq Whisper (this may take a moment)..."):
                    transcript_segments = transcribe_audio_with_groq(
                        audio_file,
                        language=language_hint
                    )

                st.success(f"✅ Transcribed {len(transcript_segments)} segments from audio")

        # Step 2: Generate notes
        st.markdown("### 📚 Step 2: Generating Structured Notes")

        formatted_transcript = format_transcript_with_timestamps(transcript_segments)
        text_chunks = split_text_into_chunks(formatted_transcript, max_chars=6000)

        with st.spinner(f"Analyzing transcript ({len(text_chunks)} chunks) with AI..."):
            final_notes = generate_notes_with_groq(text_chunks, metadata["title"])

        st.success("✅ Notes generated successfully!")

        # Display notes
        with st.expander("📄 View Generated Notes", expanded=True):
            st.markdown(final_notes)

        # Step 3: Generate mind map
        st.markdown("### 🗺️ Step 3: Creating Mind Map")

        with st.spinner("Converting notes to visual mind map..."):
            mindmap_raw = generate_mindmap_with_groq(final_notes, metadata["title"])
            mindmap_code = extract_mermaid_code_block(mindmap_raw)

            if not mindmap_code:
                raise RuntimeError("Failed to generate valid Mermaid mind map")

        st.success("✅ Mind map created!")

        # Render mind map
        components_html(
            create_mermaid_html(mindmap_code),
            height=520,
            scrolling=True
        )

        # Download section
        st.divider()
        st.markdown("### 💾 Download Your Files")

        download_col1, download_col2 = st.columns(2)

        with download_col1:
            st.download_button(
                label="📥 Download Notes (Markdown)",
                data=final_notes.encode("utf-8"),
                file_name=f"{video_id}_notes.md",
                mime="text/markdown",
                use_container_width=True
            )

        with download_col2:
            st.download_button(
                label="📥 Download Mind Map (.mmd)",
                data=mindmap_code.encode("utf-8"),
                file_name=f"{video_id}_mindmap.mmd",
                mime="text/plain",
                use_container_width=True
            )

        st.info(
            "💡 Tip: You can paste the .mmd file into [Mermaid Live Editor](https://mermaid.live) or commit it to GitHub for rendering.")

    except Exception as error:
        st.error(f"❌ An error occurred: {str(error)}")
        with st.expander("🔍 Error Details"):
            st.exception(error)
        st.stop()