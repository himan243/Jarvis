# 🤖 Jarvis – Personal Voice Assistant

Jarvis is a Python-based, always-listening desktop voice assistant with a minimal full-screen visual indicator, natural text-to-speech responses, and a growing set of voice-driven skills — from opening apps and checking the weather to setting reminders, alarms, and timers.

It works through **rule-based keyword and fuzzy-string matching** (via `fuzzywuzzy`), not machine learning or an LLM: each spoken command is compared against a fixed table of keyword patterns, and the best-matching entry triggers its corresponding function.

## ✨ Features

- **🎙️ Continuous Background Listening** – Uses `speech_recognition` to listen in the background without blocking the app, with a wake word (`"Jarvis"`) to interrupt while it's speaking.
- **🗣️ Natural Text-to-Speech** – Converts responses to speech with `gTTS` and plays them via `ffplay` / `aplay` / `afplay`, depending on OS.
- **🌓 Sleep / Wake Modes** – Say phrases like *"go to sleep"* to mute active listening, and *"Jarvis"* to wake it back up.
- **🖥️ Fullscreen Status Visualizer** – A borderless Tkinter window with an animated circle that changes behavior (breathing, pulsing, growing, jittering) to reflect Jarvis's state: idle, listening, processing, speaking, or sleeping.
- **🌦️ Live Weather Reports** – Fetches real-time weather via the OpenWeatherMap API, with basic conversational context so you can ask "what about tomorrow?" as a follow-up.
- **🎬 Movie Ratings** – Looks up IMDb ratings through the OMDB API.
- **📚 Wikipedia Lookups** – Answers "who is / what is / tell me about…" questions with concise Wikipedia summaries.
- **⏰ Reminders & Alarms** – Understands natural language time expressions ("in 10 minutes", "at 7 PM tomorrow") and schedules spoken reminders/alarms. Alarms are also persisted to **Firebase Firestore**.
- **⏱️ Timers** – Set simple countdown timers ("set a timer for 5 minutes").
- **🗂️ App Launching & Web Search** – Opens common applications (Notepad, Calculator, Chrome, Firefox, YouTube, etc.) and performs Google searches.
- **🔊 System Controls** – Volume up/down/mute and shutdown/restart (with voice confirmation).
- **💡 Simulated Smart Home** – Placeholder voice commands for turning lights on/off.
- **💬 Conversational Chit-Chat** – Canned greetings, thanks, apologies, jokes, and fallback responses for unrecognized commands, matched with fuzzy string matching so phrasing doesn't have to be exact (these are pre-written strings, not generated dynamically).

## 🧰 Tech Stack

| Component            | Technology                                              |
|----------------------|----------------------------------------------------------|
| Language             | Python 3                                                 |
| Speech-to-Text       | `speech_recognition` (Google Speech Recognition API)     |
| Text-to-Speech       | `gTTS` + `ffplay` / `aplay` / `afplay`                   |
| GUI / Visualizer     | `tkinter`                                                |
| Fuzzy Matching       | `fuzzywuzzy`                                             |
| Date/Time Parsing    | `python-dateutil`                                        |
| Weather Data         | [OpenWeatherMap API](https://openweathermap.org/api)     |
| Movie Ratings        | [OMDB API](https://www.omdbapi.com/)                     |
| Knowledge Lookups    | `wikipedia` package                                      |
| Cloud Storage        | Firebase Admin SDK (Firestore)                           |
| System Automation    | `pyautogui`, `subprocess`, `os`, `webbrowser`             |

## 📋 Prerequisites

- Python 3.8+
- A working microphone
- A command-line audio player installed and available on your `PATH`:
  - **Windows**: [`ffplay`](https://ffmpeg.org/) (from FFmpeg)
  - **macOS**: `afplay` (built-in) or `ffplay`
  - **Linux**: `aplay` or `ffplay`
- A Firebase project with Firestore enabled, plus a service account key
- API keys for:
  - [OpenWeatherMap](https://home.openweathermap.org/api_keys)
  - [OMDB](https://www.omdbapi.com/apikey.aspx)

## 📦 Installation

1. **Clone the repository**
   ```bash
   git clone <your-repo-url>
   cd <your-repo-folder>
   ```

2. **Install Python dependencies**
   ```bash
   pip install SpeechRecognition gTTS pydub python-dateutil requests wikipedia pyautogui fuzzywuzzy python-Levenshtein firebase-admin
   ```

3. **Install an audio player** (see Prerequisites above) and make sure it's on your system `PATH`.

4. **Set up Firebase**
   - Create a project in the [Firebase Console](https://console.firebase.google.com/) and enable Firestore.
   - Generate a service account key (Project Settings → Service Accounts → Generate new private key).
   - Save the downloaded JSON file in the project root as `serviceKey.json` (or update the path in the code).

5. **Configure API keys**
   - Open the main script and replace the placeholder values for:
     - `OPENWEATHER_API_KEY`
     - `OMDB_API_KEY`
   - ⚠️ For production use, move these into environment variables or a `.env` file instead of hardcoding them.

## ▶️ Usage

Run the assistant:

```bash
python jarvis.py
```

- On launch, a fullscreen visualizer window appears and Jarvis greets you out loud.
- Speak naturally — no need to press any buttons. Try commands like:
  - *"What time is it?"*
  - *"What's the weather in London?"*
  - *"Set a reminder to call mom in 20 minutes"*
  - *"Set an alarm for 7 AM tomorrow"*
  - *"Open Chrome"*
  - *"Search for the best pizza recipe"*
  - *"What is the rating of Inception?"*
  - *"Who is Marie Curie?"*
  - *"Go to sleep"* / say *"Jarvis"* to wake it back up
  - *"Stop"* or *"goodbye"* to exit

### Keyboard Shortcuts (Visualizer Window)
| Key            | Action                        |
|----------------|--------------------------------|
| `Esc`          | Toggle fullscreen / windowed  |
| `Ctrl + H`     | Hide / show the visualizer    |

## ⚙️ Configuration Notes

- `FUZZY_MATCH_THRESHOLD` controls how strictly spoken commands must match keywords (default `75`, scale 0–100).
- `CONTEXT_TIMEOUT_SECONDS` controls how long conversational context (e.g., a previously mentioned weather location) is remembered for follow-up questions (default `30` seconds).
- Application paths for `open_application()` are currently hardcoded for Windows (e.g., `notepad`, `calculator`, `chrome`, `firefox`, `brave`). Update these paths for your OS/installation.

## 🔒 Security

- **Never commit** `serviceKey.json` or your API keys to version control.
- Add both to `.gitignore`.
- Consider loading secrets from environment variables rather than hardcoding them in the script.

## 🛠️ Known Limitations

- Weather "forecast" queries beyond today currently return current conditions with a note, since the free OpenWeatherMap tier doesn't include multi-day forecasts.
- `open_application()` paths are Windows-specific by default.
- Requires an active internet connection for speech recognition, TTS, weather, movie ratings, and Wikipedia lookups.
- The visualizer must run on the main thread; all other logic runs in background threads.

## 📄 License

Add your preferred license here (e.g., MIT).
