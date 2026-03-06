# 🎵 Music Marketing Bot

An automated Telegram bot that transforms long audio tracks into viral, short-form marketing clips for Instagram and YouTube. 

Send an audio file to the bot, and it automatically discovers the most engaging moments, generates videos complete with burned-in subtitles, and presents them for your approval. Approved clips are then automatically queued and posted to your linked social media channels.

## 🌟 Features

- **Audio Analysis & Scoring**: Analyzes uploaded audio files (tempo, energy, etc.) to identify the most engaging segments for social media.
- **Local Transcription (AI-Powered)**: Uses `faster-whisper` locally to accurately transcribe the selected audio clips.
- **Short-form Video Generation**: Uses `ffmpeg` to clip the audio and generate a short-form video with perfectly timed subtitle overlays.
- **Telegram Interface**: Entirely controlled via Telegram. The bot sends back the resulting clips with interactive inline keyboards for you to approve or reject them.
- **Automated Social Posting**: Includes an asynchronous queue backed by SQLite. Approved clips are silently posted in the background to Instagram and YouTube Data APIs.

## 🛠️ How it was Built

- **Frontend / Interface**: `python-telegram-bot` (v21.10+) provides an async, long-polling Telegram bot interface.
- **Audio Intelligence**: `librosa` and `numpy` analyze the audio to calculate energy, tempo, and other features that go into the segment scoring algorithm.
- **AI Speech-to-Text**: `faster-whisper` runs locally to accurately transcribe the clipped segments without relying on expensive cloud ASR APIs.
- **Video Rendering**: `ffmpeg-python` drives local FFmpeg to generate the final video clips and burn in `.srt` subtitles.
- **Database & Queueing**: `aiosqlite` powers a local concurrent database for logging user requests and handling the delayed posting queue.
- **Social Media Integrations**: Standard `requests` and `google-api-python-client` interact with the Instagram Graph API and YouTube Data API v3.

## 🚀 Setup Instructions

### 1. Requirements
- **Python 3.10+**
- **FFmpeg**: Must be installed on your system and available in your system's PATH.

### 2. Installation
Clone the repository, set up a virtual environment, and install the dependencies:
```bash
git clone <repository_url>
cd music-marketing-bot
python -m venv venv

# On Windows:
.\venv\Scripts\activate
# On Linux / macOS:
source venv/bin/activate

pip install -r requirements.txt
```

### 3. Configuration
Copy the supplied environment template and add your API keys:
```bash
cp .env.example .env
```
Open `.env` in a text editor and fill in your:
- Telegram Bot Token
- Admin Telegram Chat ID
- Instagram Access Token & Business ID
- YouTube API Credentials

### 4. Running the Bot
Once everything is configured, run the main entry point:
```bash
python main.py
```

The bot will print a startup summary to the console, initialize the SQLite database (`content_queue.db`), and begin concurrently polling for Telegram messages and pending social posts in the queue.

## 🤖 Usage
Message the bot on Telegram with `/start` for instructions. Start uploading `MP3`, `WAV`, or `OGG` files (or simply forward Voice Messages), and the bot will start generating clips for you!
