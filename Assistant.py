<<<<<<< HEAD
import speech_recognition as sr
from gtts import gTTS
from pydub import AudioSegment
from pydub.playback import play
import datetime
import subprocess
from dateutil.parser import parse as date_parse
from dateutil.relativedelta import relativedelta
import re
import requests
import wikipedia
import pyautogui
import random
from fuzzywuzzy import fuzz
# import pytesseract # Not used in this version, but keep if you plan to use it later
import webbrowser
import time
import threading
import os
import queue # NEW: Import queue for thread-safe communication
import tkinter as tk # NEW: Import tkinter for GUI
import math

# --- Firebase Admin SDK Imports ---
import firebase_admin
from firebase_admin import credentials
from firebase_admin import firestore


# --- Global Audio Control Variables ---
global_audio_process = None # To store the Popen object for the audio process
speaking_event = threading.Event() # A flag to indicate if Jarvis is speaking
listening_mode = True # Controls whether Jarvis is actively processing commands
recognizer = sr.Recognizer() # NEW: Global recognizer instance
microphone = sr.Microphone() # NEW: Global microphone instance
audio_queue = queue.Queue() # NEW: Thread-safe queue for recognized commands
current_listening_indicator = "" # To track what's currently displayed
post_speech_deaf_until_time = 0 # NEW: Timestamp until which Jarvis should ignore all input after speaking
visualizer_update_queue = None # NEW: Queue for sending state updates to the visualizer thread

# --- Configuration ---
TEMP_AUDIO_FILE = "temp_response.mp3"
CONTEXT_TIMEOUT_SECONDS = 30 # How long context persists (e.g., 30 seconds)
OPENWEATHER_API_KEY = "32c438dbbfa6409124103a67bb7407ea" # <<< IMPORTANT: REPLACE THIS
BASE_WEATHER_URL = "http://api.openweathermap.org/data/2.5/weather?"
OMDB_API_KEY = "4be87f01" # <<< ADD THIS LINE AND REPLACE WITH YOUR KEY
FUZZY_MATCH_THRESHOLD = 75 # Adjust this value (0-100). Higher means stricter match.
active_reminders = []
active_timers = []

# --- Firebase Initialization ---
# Path to your service account key file
# SERVICE_ACCOUNT_KEY_PATH = 'serviceAccountKey.json'

# Initialize Firebase Admin SDK
try:
    cred = credentials.Certificate("serviceKey.json") # Or "your-project-id-firebase-adminsdk-xxxxx-xxxxxxxxxx.json"
    firebase_admin.initialize_app(cred)
    db = firestore.client()
    print("[INFO] Firebase initialized successfully.")
except Exception as e:
    print(f"[ERROR] Failed to initialize Firebase: {e}")
    db = None

# --- Conversational Responses ---
GREETINGS = [
    "Hello there! It's lovely to connect with you. How can I assist you today?",
    "Hi! I'm here and ready to help. What can I do for you?",
    "Greetings! I'm Jarvis, your personal AI assistant. How may I be of service?",
    "Good day! I'm listening. What's on your mind?"
]
FAREWELLS = [
    "Goodbye for now! I'll be here if you need anything else.",
    "Farewell! Have a wonderful time.",
    "Until next time! Take care.",
    "It was a pleasure assisting you. See you soon!"
]
THANKS_RESPONSES = [
    "You're most welcome! It was my pleasure to help.",
    "Absolutely, anytime! Glad I could assist.",
    "No need to thank me, that's what I'm here for!",
    "It's truly my pleasure! Is there anything else I can do?"
]
APOLOGY_RESPONSES = [
    "No worries at all. We all have those moments!",
    "It's perfectly alright. Don't give it another thought.",
    "That's completely fine. How can I help you now?",
    "No problem! Let's move on. What's next?"
]
UNKNOWN_COMMAND_RESPONSES = [
    "I'm sorry, I didn't quite catch that. Could you please rephrase your request?",
    "My apologies, I'm still learning and that command isn't in my current understanding. Can you try saying it differently?",
    "I'm not entirely sure how to assist with that just yet. Perhaps we can try another approach?",
    "That's an interesting thought, but I don't have a specific function for it right now. Is there something else I can help with?",
    "I seem to be a bit puzzled by that. Would you mind clarifying what you mean?"
]

# --- Global Context Variables ---
current_context = {"intent": None, "data": None, "timestamp": 0}
context_timer = None

def clear_context():
    """Resets the global context and cancels any pending timer."""
    global current_context
    global context_timer
    if context_timer:
        context_timer.cancel()
        context_timer = None
    # print("[DEBUG] Context Cleared.")
    current_context = {"intent": None, "data": None, "timestamp": 0}

def set_context(intent, data=None):
    """Sets the global context and starts a timer to clear it."""
    global current_context
    global context_timer

    if context_timer:
        context_timer.cancel()

    current_context["intent"] = intent
    current_context["data"] = data
    current_context["timestamp"] = time.time()
    # print(f"[DEBUG] Context Set: {current_context['intent']} with data {current_context['data']}")

    context_timer = threading.Timer(CONTEXT_TIMEOUT_SECONDS, clear_context)
    context_timer.start()

# --- Helper Functions (Order them logically, e.g., STT/TTS first) ---

# --- Jarvis Visualizer Class (Minimal & Dynamic Look) ---
class JarvisVisualizer:
    def __init__(self, update_queue):
        self.root = tk.Tk()
        self.root.title("Jarvis Status")
        # self.root.geometry("600x400") # Initial fixed size - No longer needed for fullscreen
        self.root.resizable(True, True) # Still resizable if user exits fullscreen
        self.root.attributes('-topmost', True) # Keep window on top
        self.root.attributes('-fullscreen', True) # Set to fullscreen on launch

        self.update_queue = update_queue
        self.current_state = "idle"
        self.is_fullscreen = True # Track fullscreen state
        # self.is_hidden = False # Removed: Rely on winfo_viewable() instead

        # Define a minimal, high-contrast palette
        self.colors = {
            "background": "#000000", # Pure black
            "circle_outline_white": "#FFFFFF", # Pure white for all states
        }

        # Set the background of the root window to black to remove any bars
        self.root.config(bg=self.colors["background"])

        # Canvas for drawing - It will now dynamically resize with the window
        self.canvas = tk.Canvas(self.root, bg=self.colors["background"], highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True) # Make canvas fill entire window and expand

        # Initial dimensions for the circle (will be adjusted by _on_resize immediately)
        self.circle_base_radius = 50
        self.circle_center_x = 0 # Will be updated by _on_resize
        self.circle_center_y = 0 # Will be updated by _on_resize
        self.jarvis_circle = self.canvas.create_oval(
            0, 0, 0, 0, # Placeholder coords, will be set correctly on first resize event
            outline=self.colors["circle_outline_white"], width=4 # Thicker outline
        )

        # Animation variables
        self.current_radius = self.circle_base_radius
        self.scale_direction = 1 # 1 for growing, -1 for shrinking
        self.scale_speed = 0.5 # Pixels per frame
        self.max_scale_offset = 10 # Max deviation from base radius for animations
        self.animation_ids = {} # To store and cancel Tkinter after() IDs

        # Bind the <Configure> event to handle window resizing (and initial fullscreen sizing)
        self.root.bind("<Configure>", self._on_resize)
        
        # Bind keyboard shortcuts
        self.root.bind("<Escape>", self.toggle_fullscreen) # Escape key to toggle fullscreen
        self.root.bind("<Control-h>", self.toggle_hide) # Ctrl+H to hide/show

        # Start checking the queue for updates periodically from the main Tkinter thread
        self.root.after(100, self._check_queue)
        
        # Manually trigger a resize event to set initial circle position and size correctly for fullscreen
        self.root.update_idletasks() # Ensure window is fully rendered before getting dimensions
        self._on_resize(event=tk.Event()) # Pass a dummy event, as width/height will be read from canvas.winfo_width/height

    def _check_queue(self):
        """Checks the update queue for new states and updates the visualizer."""
        try:
            while True:
                state = self.update_queue.get_nowait()
                self._set_state(state)
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self._check_queue) # Re-schedule next check

    def _cancel_all_animations(self):
        """Cancels all pending Tkinter after() calls for animations."""
        for anim_id in self.animation_ids.values():
            if anim_id:
                self.root.after_cancel(anim_id)
        self.animation_ids.clear() # Clear the dictionary

        # Reset circle to base state and white outline
        self.current_radius = self.circle_base_radius
        self._update_circle_coords(self.current_radius)
        self.canvas.itemconfig(self.jarvis_circle, outline=self.colors["circle_outline_white"], width=4)


    def _set_state(self, state):
        """Internal method to update the visualizer's state."""
        if self.current_state == state:
            return # No change needed

        self._cancel_all_animations() # Stop current animations
        self.current_state = state
        
        # Reset animation parameters for new state
        self.scale_direction = 1 
        self.current_radius = self.circle_base_radius # Always start from base radius for new animation
        self._update_circle_coords(self.current_radius) # Ensure circle is reset visually

        # Set circle outline to white for all states
        self.canvas.itemconfig(self.jarvis_circle, outline=self.colors["circle_outline_white"])

        if state == "listening":
            self._animate_listening()
        elif state == "processing" or state == "thinking":
            self._animate_thinking()
        elif state == "speaking":
            self._animate_speaking()
        elif state == "sleeping":
            self._animate_sleeping()
        elif state == "idle":
            self._animate_idle()

    def _on_resize(self, event):
        """Handles window resize events to scale and re-center the circle."""
        # Get current canvas dimensions (which will be the window dimensions in fullscreen)
        current_width = self.canvas.winfo_width()
        current_height = self.canvas.winfo_height()

        # Only update if dimensions are valid (not 1 or 0 during initial setup)
        if current_width < 10 or current_height < 10: # Add a minimum size check
            return

        # Recalculate center
        self.circle_center_x = current_width / 2
        self.circle_center_y = current_height / 2

        # Recalculate base radius based on the smaller dimension of the canvas
        min_dim = min(current_width, current_height)
        new_base_radius = (min_dim / 2) * 0.5 

        # Update the base radius
        self.circle_base_radius = new_base_radius
        
        # Reset current radius to the new base radius to avoid weird jumps
        self.current_radius = self.circle_base_radius

        # Re-apply the current state to restart animations with new dimensions
        self._set_state(self.current_state)


    def _update_circle_coords(self, radius):
        """Helper to update the circle's coordinates based on new radius."""
        self.canvas.coords(
            self.jarvis_circle,
            self.circle_center_x - radius,
            self.circle_center_y - radius,
            self.circle_center_x + radius,
            self.circle_center_y + radius
        )

    def _animate_idle(self):
        """Slowly gets smaller and bigger (breathing effect)."""
        if self.current_state != "idle":
            return
        
        self.current_radius += self.scale_direction * (self.scale_speed / 2) # Slower speed
        
        # Reverse direction if limits reached
        if self.current_radius >= self.circle_base_radius + self.max_scale_offset / 3: # Smaller offset for idle
            self.scale_direction = -1
        elif self.current_radius <= self.circle_base_radius - self.max_scale_offset / 3:
            self.scale_direction = 1

        self._update_circle_coords(self.current_radius)
        self.animation_ids['idle'] = self.root.after(80, self._animate_idle) # Slower frame rate


    def _animate_listening(self):
        """Subtle pulsing for listening."""
        if self.current_state != "listening":
            return
        
        self.current_radius += self.scale_direction * self.scale_speed
        
        if self.current_radius >= self.circle_base_radius + self.max_scale_offset:
            self.scale_direction = -1
        elif self.current_radius <= self.circle_base_radius: # Only shrinks back to base
            self.scale_direction = 1
            self.current_radius = self.circle_base_radius # Ensure it doesn't go below base

        self._update_circle_coords(self.current_radius)
        self.animation_ids['listening'] = self.root.after(40, self._animate_listening) # Faster than idle


    def _animate_thinking(self):
        """Continuously gets bigger at a slow pace."""
        if self.current_state != "processing" and self.current_state != "thinking":
            return
        
        self.current_radius += (self.scale_speed / 4) # Very slow continuous growth
        
        # Set a reasonable upper limit for growth (e.g., 2.5 times max_scale_offset from base)
        if self.current_radius > self.circle_base_radius + self.max_scale_offset * 2.5:
            self.current_radius = self.circle_base_radius + self.max_scale_offset * 2.5 # Cap it
        
        self._update_circle_coords(self.current_radius)
        self.animation_ids['thinking'] = self.root.after(100, self._animate_thinking) # Slowest frame rate for smooth growth


    def _animate_speaking(self):
        """Circle moves with audio (simulated audio visualizer)."""
        if self.current_state != "speaking":
            return
        
        # Simulate audio input by randomizing radius slightly
        # This will make it "move with the audio"
        random_offset = random.uniform(-self.max_scale_offset * 2.0, self.max_scale_offset * 2.0) # Increased range for MORE pronounced effect
        self.current_radius = self.circle_base_radius + random_offset
        
        # Ensure radius stays within reasonable bounds
        self.current_radius = max(self.circle_base_radius - self.max_scale_offset * 2.0, 
                                  min(self.circle_base_radius + self.max_scale_offset * 2.0, self.current_radius))

        self._update_circle_coords(self.current_radius)
        self.animation_ids['speaking'] = self.root.after(30, self._animate_speaking) # Fast frame rate for reactivity


    def _animate_sleeping(self):
        """Subtle, very slow pulse for sleeping state."""
        if self.current_state != "sleeping":
            return

        self.current_radius += self.scale_direction * (self.scale_speed / 8) # Extremely slow speed
        
        if self.current_radius >= self.circle_base_radius + self.max_scale_offset / 4: # Very small pulse for sleeping
            self.scale_direction = -1
        elif self.current_radius <= self.circle_base_radius - self.max_scale_offset / 4:
            self.scale_direction = 1

        self._update_circle_coords(self.current_radius)
        self.animation_ids['sleeping'] = self.root.after(200, self._animate_sleeping) # Very slow frame rate

    # NEW: Toggle fullscreen mode
    def toggle_fullscreen(self, event=None):
        self.is_fullscreen = not self.is_fullscreen # Toggle the state
        self.root.attributes('-fullscreen', self.is_fullscreen)
        # If exiting fullscreen, set a default geometry
        if not self.is_fullscreen:
            self.root.geometry("800x600") # Set a reasonable default window size
        self.root.update_idletasks() # Update window to apply changes
        self._on_resize(event=tk.Event()) # Trigger resize to re-center/scale circle

    # NEW: Toggle hide/show window
    def toggle_hide(self, event=None):
        # Use winfo_viewable() to reliably check if the window is currently visible
        if self.root.winfo_viewable():
            self.root.withdraw() # Hide the window
            print("[INFO] Visualizer window hidden.")
        else:
            self.root.deiconify() # Show the window
            print("[INFO] Visualizer window shown.")

    def start_main_loop(self):
        """Starts the Tkinter main loop. MUST be called from the main thread."""
        self.root.mainloop()

    def close_window(self):
        """Closes the Tkinter window."""
        self.root.quit()
        self.root.destroy()



def display_listening_indicator(state):
    """
    Displays a listening indicator in the console and sends state to visualizer.
    States: "listening", "processing", "speaking", "sleeping", "idle".
    """
    global current_listening_indicator
    global visualizer_update_queue # Access the queue

    new_indicator = ""

    if state == "listening":
        new_indicator = "Listening..."
    elif state == "processing":
        new_indicator = "Processing your command..."
    elif state == "speaking":
        new_indicator = "Speaking..."
    elif state == "sleeping":
        new_indicator = "Sleeping (Say 'Jarvis' to wake)..."
    elif state == "idle": # For when it's done speaking and back to listening
        new_indicator = "Ready..."
    
    # Only print if the indicator has changed
    if new_indicator != current_listening_indicator:
        print(f"\n{new_indicator}") # Print on a new line for clarity
        current_listening_indicator = new_indicator
        
        # Send state to the visualizer queue
        if visualizer_update_queue:
            visualizer_update_queue.put(state)

def stop_speaking():
    """Terminates the currently playing audio process, if any."""
    global global_audio_process
    if global_audio_process and global_audio_process.poll() is None: # poll() returns None if process is still running
        print("[DEBUG] Interrupting current speech.")
        global_audio_process.terminate() # Request termination (more graceful than kill)
        global_audio_process.wait(timeout=1) # Wait briefly for it to terminate
        if global_audio_process.poll() is None: # If still running after terminate, force kill
            global_audio_process.kill()
            global_audio_process.wait()
    speaking_event.clear() # Clear the event, indicating Jarvis is no longer speaking
    # Clean up temp file if it still exists from a terminated process
    if os.path.exists(TEMP_AUDIO_FILE):
        try:
            os.remove(TEMP_AUDIO_FILE)
        except OSError as e:
            print(f"Error removing temp audio file after interrupt: {e}")

def speak_audio_in_thread(audio_file):
    """Internal function to play audio, intended to be run in a separate thread."""
    global global_audio_process
    global post_speech_deaf_until_time # Access new global variable
    speaking_event.set() # Set the event, indicating Jarvis is speaking
    display_listening_indicator("speaking") # NEW: Indicate speaking
    try:
        # Determine the appropriate command-line player based on OS
        player_command = []

        if os.name == 'nt': # Windows
            # Check if ffplay is available in PATH
            if subprocess.run(['where', 'ffplay'], capture_output=True, shell=True).returncode == 0:
                player_command = ['ffplay', '-nodisp', '-autoexit', '-i', audio_file]
            else:
                print("Error: ffplay not found for Windows. Please install FFmpeg and add it to your PATH.")
                print("Falling back to default player which might open a GUI. Consider installing FFmpeg.")
                # Fallback to 'start' is usually not desired, as it opens a new window.
                # It's better to fail or use a library that handles this gracefully if ffplay isn't present.
                # For this exercise, we'll make it a hard requirement or use `pydub.playback.play` as last resort (not recommended for non-blocking).
                # Let's just print a strong warning and exit if ffplay isn't there, or prompt user to install.
                speak("I cannot play audio without ffplay. Please install FFmpeg and add it to your system PATH.")
                speaking_event.clear()
                return # Exit early after warning

        elif os.name == 'posix': # Linux or macOS
            if subprocess.run(['which', 'ffplay'], capture_output=True).returncode == 0:
                player_command = ['ffplay', '-nodisp', '-autoexit', '-i', audio_file]
            elif subprocess.run(['which', 'aplay'], capture_output=True).returncode == 0: # For Linux
                 player_command = ['aplay', audio_file]
            elif subprocess.run(['which', 'afplay'], capture_output=True).returncode == 0: # For macOS
                 player_command = ['afplay', audio_file]
            else:
                 print("Error: No suitable command-line audio player (ffplay, aplay, afplay) found. Please install one.")
                 speak("I cannot play audio without a suitable command-line player. Please install ffplay, aplay, or afplay.")
                 speaking_event.clear()
                 return

        else:
            print("Unsupported OS for direct audio playback command.")
            speaking_event.clear()
            return

        # If we successfully determined a command-line player
        if player_command:
            # Use preexec_fn=os.setsid to make it a new process group on Unix-like systems
            # This helps in proper termination. For Windows, creationflags handles this.
            if os.name == 'posix':
                global_audio_process = subprocess.Popen(player_command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=os.setsid)
            elif os.name == 'nt':
                creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                global_audio_process = subprocess.Popen(player_command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=creationflags)
            
            global_audio_process.wait() # Wait for the audio to finish playing
            # print("[DEBUG] Audio playback finished.")

    except FileNotFoundError:
        print("Error: Command-line audio player not found. Ensure FFmpeg (ffplay) / aplay / afplay is installed and in your system's PATH.")
        if os.name == 'nt':
            print("On Windows, please install FFmpeg and make sure 'ffplay.exe' is accessible via PATH.")
        speak("I encountered an issue with my audio player. Please check console for details.")
    except Exception as e:
        print(f"Error playing audio in thread: {e}")
        speak("An error occurred while playing audio. Please check console for details.")
    finally:
        speaking_event.clear() # Clear the event when speaking finishes (or is interrupted)
        
        post_speech_deaf_until_time = time.time() + 0.75 # Ignore input for 0.75 seconds after speaking
        print(f"[DEBUG] Set post_speech_deaf_until_time to {post_speech_deaf_until_time}")
        
        # The indicator will be set back to listening/sleeping by the _check_queue in visualizer
        # after the deaf period, or by the main loop if no command is found.
        # For immediate feedback, we can set it here too, but the queue will manage it.
        display_listening_indicator("listening" if listening_mode else "sleeping") # Ensure this is called
        
        if os.path.exists(audio_file):
            try:
                os.remove(audio_file)
            except OSError as e:
                print(f"Error removing temp audio file: {e}")


def speak(text, lang='en'):
    """Converts text to speech and plays it in a separate thread."""
    print(f"AI Says: {text}")
    stop_speaking() # Ensure any previous speech is stopped before starting new
    try:
        tts = gTTS(text=text, lang=lang, slow=False)
        tts.save(TEMP_AUDIO_FILE)
        # Start playback in a new thread
        threading.Thread(target=speak_audio_in_thread, args=(TEMP_AUDIO_FILE,)).start()
    except Exception as e:
        print(f"Error in TTS: {e}")
        # As a last resort fallback if gTTS fails for some reason
        print("Falling back to text output due to TTS error.")
        # We don't speak here to avoid infinite recursion if speak() itself caused the error
        pass
def background_listen_callback(recognizer, audio):
    """
    Callback function for the background listener.
    Processes audio and puts recognized commands into the queue.
    Strictly enforces 'Jarvis' as the only interruption while speaking,
    and attempts to prevent recognition of Jarvis's own voice.
    """
    global listening_mode
    global speaking_event
    global audio_queue
    global post_speech_deaf_until_time # Access new global variable

    # Capture the state of speaking_event *before* recognition starts.
    jarvis_was_speaking_at_listen_start = speaking_event.is_set()

    # NEW: Check if we are in the post-speech deaf period
    if time.time() < post_speech_deaf_until_time:
        print(f"[DEBUG] Discarding input due to post-speech deaf period. Remaining: {post_speech_deaf_until_time - time.time():.2f}s")
        display_listening_indicator("listening" if listening_mode else "sleeping") # Ensure correct indicator
        return # Discard all input during this period

    # Indicate that audio has been detected and is being processed
    display_listening_indicator("processing")

    try:
        command = recognizer.recognize_google(audio).lower()
        print(f"You said: {command}")

        # --- Logic for when Jarvis is in Sleep Mode ---
        if not listening_mode:
            wake_phrases = ["jarvis", "jarvis come back", "jarvis are you there"]
            for phrase in wake_phrases:
                if fuzz.partial_ratio(phrase, command) >= 80:
                    listening_mode = True
                    speak(" I'm back and listening.")
                    print("[INFO] Jarvis is now in active listening mode.")
                    display_listening_indicator("listening")
                    return
            print("[DEBUG] Ignoring command in sleep mode (not a wake-up phrase).")
            display_listening_indicator("sleeping")
            return

        # --- Logic for when Jarvis is in Active Listening Mode ---

        # If Jarvis was speaking when the user started talking (or is currently speaking)
        if jarvis_was_speaking_at_listen_start:
            if fuzz.partial_ratio("jarvis", command) >= 80:
                stop_speaking()
                speak("Yes?")
                print("[DEBUG] Jarvis interrupted by 'Jarvis' command.")
                display_listening_indicator("listening")
                return
            else:
                print("[DEBUG] Discarding recognized command (Jarvis was speaking, not 'Jarvis' interruption):", command)
                display_listening_indicator("listening")
                return
        
        # If we reach here, it means Jarvis was NOT speaking when the audio capture began,
        # and it's in active listening mode. This is a legitimate command from the user.
        audio_queue.put(command)
        display_listening_indicator("listening")

    except sr.UnknownValueError:
        if not jarvis_was_speaking_at_listen_start and listening_mode:
            print("[DEBUG] Could not understand audio.")
        display_listening_indicator("listening")
        pass
    except sr.RequestError as e:
        print(f"Could not request results from Google Speech Recognition service; {e}")
        if listening_mode:
            speak("I'm sorry, I cannot access the speech recognition service right now.")
        display_listening_indicator("listening")
    except Exception as e:
        print(f"An unexpected error occurred in background listener: {e}")
        display_listening_indicator("listening")

def hide_visualizer_window():
    """Hides the Jarvis visualizer window."""
    global visualizer # Access the global visualizer instance
    if visualizer:
        visualizer.toggle_hide(event=None) # Call the visualizer's method
    else:
        speak("The visualizer is not active.")

def show_visualizer_window():
    """Shows the Jarvis visualizer window."""
    global visualizer # Access the global visualizer instance
    if visualizer:
        visualizer.toggle_hide(event=None) # Call the visualizer's method (it toggles)
    else:
        speak("The visualizer is not active.")
        
# Update go_to_sleep function
def go_to_sleep():
    """Puts Jarvis into sleep mode, where it only listens for wake-up commands."""
    global listening_mode
    listening_mode = False
    speak("Okay, I won't listen until you call me again.")
    print("[INFO] Jarvis is now in sleep mode.")
    display_listening_indicator("sleeping") # NEW: Set sleeping indicator

def get_movie_rating(movie_title):
    """Fetches the IMDb rating for a given movie title from OMDB API."""
    if not OMDB_API_KEY or OMDB_API_KEY == "YOUR_OMDB_API_KEY_HERE":
        speak("I cannot fetch movie ratings without a valid OMDB API key. Please set it up in my configuration.")
        print("[ERROR] OMDB API key is missing or not set.")
        return False

    base_url = "http://www.omdbapi.com/"
    params = {
        "t": movie_title, # Search by title
        "apikey": OMDB_API_KEY
    }

    speak(f"Searching for the rating of {movie_title}.")
    print(f"[Action: Searching OMDB for '{movie_title}']")

    try:
        response = requests.get(base_url, params=params)
        response.raise_for_status() # Raise an exception for HTTP errors (4xx or 5xx)
        data = response.json()

        if data.get("Response") == "True":
            title = data.get("Title")
            year = data.get("Year")
            imdb_rating = data.get("imdbRating")
            imdb_votes = data.get("imdbVotes")

            if imdb_rating and imdb_rating != "N/A":
                speak(f"The IMDb rating for {title} ({year}) is {imdb_rating} out of 10, based on {imdb_votes} votes.")
                print(f"[INFO] Movie: {title} ({year}), IMDb Rating: {imdb_rating}/10 ({imdb_votes} votes)")
            else:
                speak(f"I found {title}, but its IMDb rating is not available.")
                print(f"[INFO] Movie found: {title}, but rating N/A.")
        else:
            error_message = data.get("Error", "Movie not found.")
            speak(f"Sorry, I couldn't find any movie with the title {movie_title}. {error_message}")
            print(f"[INFO] Movie not found: {movie_title}. Error: {error_message}")
        return True

    except requests.exceptions.ConnectionError:
        speak("It seems like there's a network issue. Please check your internet connection.")
        print("[ERROR] Network connection error while trying to reach OMDB API.")
        return False
    except requests.exceptions.Timeout:
        speak("The request to the movie database timed out. Please try again.")
        print("[ERROR] OMDB API request timed out.")
        return False
    except requests.exceptions.RequestException as e:
        speak("Sorry, I encountered an error while trying to fetch movie ratings.")
        print(f"[ERROR] An unexpected request error occurred: {e}")
        return False
    except Exception as e:
        speak("An unexpected error occurred while processing the movie rating. Please check the logs.")
        print(f"[ERROR] An unexpected error occurred in get_movie_rating: {e}")
        return False
    
def get_wikipedia_summary(query, sentences=2):
    """
    Searches Wikipedia for the given query and returns a summary.
    Defaults to 2 sentences to keep responses concise.
    """
    try:
        # Set a language for Wikipedia search if needed, e.g., wikipedia.set_lang("en")
        # For general queries, try a broader search first.
        # This will search for a page, and if found, fetch its summary.
        summary = wikipedia.summary(query, sentences=sentences)
        return summary
    except wikipedia.exceptions.DisambiguationError as e:
        # If the query is ambiguous (e.g., "apple" could be fruit or company),
        # Wikipedia asks to choose from a list. We'll tell the user.
        options = ", ".join(e.options[:5]) # Show up to 5 options
        speak(f"Your query for '{query}' is ambiguous. It could refer to: {options}. Please be more specific.")
        print(f"[Wikipedia Disambiguation: {e.options}]")
        return None
    except wikipedia.exceptions.PageError:
        # If no page found for the query
        speak(f"Sorry, I couldn't find any information on Wikipedia for '{query}'.")
        print(f"[Wikipedia Page Not Found: '{query}']")
        return None
    except requests.exceptions.ConnectionError:
        speak("I'm having trouble connecting to Wikipedia. Please check your internet connection.")
        print("[Wikipedia Connection Error]")
        return None
    except Exception as e:
        speak(f"An unexpected error occurred while searching Wikipedia: {e}")
        print(f"[Wikipedia Error: {e}]")
        return None

def get_current_time():
    """Speaks the current time in a human-readable format."""
    now = datetime.datetime.now()
    current_time_str = now.strftime("The current time is %I:%M %p.")
    speak(current_time_str) # FIX APPLIED HERE

def get_current_date():
    """Returns the current date in a human-readable format."""
    now = datetime.datetime.now()
    current_date_str = now.strftime("Today's date is %A, %B %d, %Y.")
    speak(current_date_str) # Also updated this one for consistency

def extract_entity(command, keywords):
    """
    Extracts the relevant entity (e.g., application name, search query, location)
    from a command, by trying to identify the main subject after the command's trigger.
    """
    command_lower = command.lower()
    
    # Sort keywords by length descending to prioritize longer, more specific matches
    # for extraction. This helps with phrases like "what is" vs "what is the time".
    sorted_keywords = sorted(keywords, key=len, reverse=True)

    entity = ""
    for keyword in sorted_keywords:
        # We need to ensure the keyword is a distinct part of the command,
        # not just a partial match that's part of another word.
        # Add word boundaries or spaces to keyword search
        pattern = r"\b" + re.escape(keyword) + r"\b"
        match = re.search(pattern, command_lower)
        if match:
            start_index = match.end() # Start after the matched keyword
            entity = command_lower[start_index:].strip()
            break # Found the best keyword match for extraction

    # --- Refined cleanup of common filler words and question prefixes ---
    if entity:
        # Remove common question words/phrases if they ended up in the entity
        # This is particularly useful for "why does X Y" where "does" might be left
        entity = re.sub(r"^(does|is|are|do|can|will|should|could|would)\s+", "", entity).strip()
        entity = re.sub(r"^(the|an|a|my)\s+", "", entity).strip() # Remove common articles
        entity = re.sub(r"^(app|application|program|software)\s+", "", entity).strip() # App specific
        
        # Remove common trailing phrases/articles
        entity = re.sub(r"\s+(app|application|program|software)$", "", entity).strip()
        entity = re.sub(r"\s+for me$", "", entity).strip()
        entity = re.sub(r"\s+please$", "", entity).strip() 
        entity = re.sub(r"\s+window$", "", entity).strip()

        # Specific for "taste salty" - if "taste" is still at the beginning of the entity, remove it.
        # This handles "why does salt taste salty" -> entity "salt taste salty" -> remove "taste"
        # Be careful not to remove "taste" if it's actually part of the query (e.g., "taste of wine")
        if entity.startswith("taste "):
            entity = entity[len("taste "):].strip()

    # If the entity is still empty or too short after all extraction and cleanup,
    # it indicates a problem or a very simple query like "Wikipedia"
    # In such cases, we might want to return None to prompt for more input.
    if len(entity) < 2 and any(k in command_lower for k in keywords): # If a keyword matched, but entity is too short
        return None # Indicate that the argument couldn't be clearly extracted
    
    return entity.capitalize() # Capitalize for better presentation in search queries

def open_application(app_name):
    """Attempts to open a specified application by name or common path."""
    app_name_lower = app_name.lower()
    paths = {
        "notepad": r"C:\Windows\System32\notepad.exe",
        "calculator": r"C:\Windows\System32\calc.exe",
        "chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "firefox": r"C:\Program Files\Mozilla Firefox\firefox.exe",
        "cp": r"C:\Windows\System32\control.exe",
        "tm": r"C:\Windows\System32\Taskmgr.exe",
        "cmd" : r"C:\Windows\System32\cmd.exe",
        "brave" : r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        "youtube" : "https://www.youtube.com",
        "netflix" : "https://www.netflix.com",
 
        # Add more applications here based on their common installation paths
    }

    if app_name_lower in paths:
        try:
            os.startfile(paths[app_name_lower])
            speak(f"Opening {app_name}.")
            return True
        except FileNotFoundError:
            speak(f"Sorry, I couldn't find {app_name} at the specified path. Please check the path in my configuration.")
            return False
        except Exception as e:
            speak(f"An error occurred while trying to open {app_name}: {e}")
            return False
    else:
        try:
            # Attempt to open directly via shell if not in predefined paths
            # This often works for common apps in PATH or registered
            subprocess.Popen(app_name_lower, shell=True) 
            speak(f"Attempting to open {app_name}.")
            return True
        except FileNotFoundError:
            speak(f"I don't know the exact location of {app_name}. Please add its path to my settings or ensure it's in your system's PATH.")
            return False
        except Exception as e:
            speak(f"An error occurred while trying to open {app_name}: {e}")
            return False

def perform_web_search(query):
    """Opens the default web browser and searches Google for the given query."""
    search_url = f"https://www.google.com/search?q={query.replace(' ', '+')}"
    try:
        webbrowser.open(search_url)
        speak(f"Searching the web for {query}.")
        print(f"[Action: Opened browser for search: {search_url}]")
        return True
    except Exception as e:
        speak(f"Sorry, I couldn't open the web browser to search. Error: {e}")
        return False

def control_volume(action):
    """Controls system volume (up, down, mute) using keyboard shortcuts."""
    if action == "mute" or action == "unmute":
        pyautogui.press('volumemute') # This key is a toggle
        speak(f"Volume {'muted' if action == 'mute' else 'unmuted'}.")
    elif action == "up":
        pyautogui.press('volumeup')
        speak("Volume increased.")
    elif action == "down":
        pyautogui.press('volumedown')
        speak("Volume decreased.")
    else:
        speak("I can only mute, unmute, increase, or decrease the volume.")

def handle_power_command(action):
    """Handles system power commands (shutdown/restart) with confirmation."""
    if action == "shutdown":
        speak("Are you sure you want to shut down the computer? Say 'yes' to confirm.")
        confirmation = listen()
        if "yes" in confirmation:
            speak("Shutting down the computer.")
            print("[Action: Shutting down...]")
            os.system("shutdown /s /t 1")
        else:
            speak("Shutdown cancelled.")
    elif action == "restart":
        speak("Are you sure you want to restart the computer? Say 'yes' to confirm.")
        confirmation = listen()
        if "yes" in confirmation:
            speak("Restarting the computer.")
            print("[Action: Restarting...]")
            os.system("shutdown /r /t 1")
        else:
            speak("Restart cancelled.")
    else:
        speak("I can only perform shutdown or restart actions.")

def handle_smart_home_control(item, action):
    """Simulates controlling a smart home device."""
    if item == "lights":
        if action == "on":
            speak("Turning on the lights for you.")
            print("[Action: Simulated: Lights ON]")
        elif action == "off":
            speak("Turning off the lights.")
            print("[Action: Simulated: Lights OFF]")
        elif action == "toggle":
            speak("Adjusting the lights for you.")
            print("[Action: Simulated: Lights TOGGLED]")
        else:
            speak(f"I'm not sure how to {action} the {item}.")
    else:
        speak(f"I don't know how to control {item}s yet.")


def get_weather(location=None, time_frame="today"):
    """
    Fetches real-time weather information from OpenWeatherMap.
    Sets the context for follow-up questions.
    """
    if not OPENWEATHER_API_KEY or OPENWEATHER_API_KEY == "YOUR_OPENWEATHERMAP_API_KEY_HERE":
        speak("I cannot fetch weather information. My OpenWeatherMap API key is not configured.")
        print("Error: OpenWeatherMap API key is missing or not set.")
        return

    if not location:
        speak("Please tell me which location you want the weather for.")
        return

    full_url = f"{BASE_WEATHER_URL}q={location}&appid={OPENWEATHER_API_KEY}&units=metric" # units=metric for Celsius

    try:
        response = requests.get(full_url)
        response.raise_for_status() # Raises an HTTPError for bad responses (4xx or 5xx)
        weather_data = response.json()

        if weather_data.get("cod") == "404": # City not found error
            speak(f"Sorry, I couldn't find the weather for {location}. Please check the city name.")
            clear_context() # Clear context as location was invalid
            return

        # Extract relevant information
        city_name = weather_data["name"]
        temperature_celsius = weather_data["main"]["temp"]
        weather_description = weather_data["weather"][0]["description"]
        feels_like = weather_data["main"]["feels_like"]
        humidity = weather_data["main"]["humidity"]

        weather_report = f"The weather in {city_name} is currently {weather_description}, with a temperature of {temperature_celsius:.1f} degrees Celsius. It feels like {feels_like:.1f} degrees, and the humidity is {humidity} percent."

        if time_frame != "today":
            weather_report += f" (Note: For {time_frame}, I am providing current weather as detailed forecasts require a different API tier, but I'll remember the context for future improvements!)"

        speak(weather_report)
        print(f"[Action: Fetched real weather for {city_name} {time_frame}]")
        # Set context so subsequent questions know we were talking about weather in this location
        set_context("weather", {"location": city_name})

    except requests.exceptions.HTTPError as errh:
        speak(f"An HTTP error occurred while fetching weather: {errh}")
        print(f"HTTP Error: {errh}")
        clear_context()
    except requests.exceptions.ConnectionError as errc:
        speak(f"I'm having trouble connecting to the internet to get weather data.")
        print(f"Connection Error: {errc}")
        clear_context()
    except requests.exceptions.Timeout as errt:
        speak(f"The request to get weather data timed out.")
        print(f"Timeout Error: {errt}")
        clear_context()
    except requests.exceptions.RequestException as err:
        speak(f"An unknown error occurred while trying to get weather data.")
        print(f"Request Error: {err}")
        clear_context()
    except KeyError as ke:
        speak("I received an unexpected weather data format. Please try again.")
        print(f"KeyError in weather data: {ke} Data: {weather_data}")
        clear_context()
    except Exception as e:
        speak(f"An unexpected error occurred: {e}")
        print(f"General Error in get_weather: {e}")
        clear_context()

def save_alarm_to_firestore(alarm_time, message=""):
    """
    Saves alarm details to a Firestore collection.
    alarm_time should be a datetime object.
    """
    if db is None:
        print("[ERROR] Firestore client is not initialized. Cannot save alarm.")
        return False

    try:
        # Convert datetime object to a format suitable for Firestore (ISO 8601 string or timestamp)
        # Firestore natively supports datetime objects, but storing as ISO string can be useful for debugging
        # and compatibility across platforms.
        alarm_data = {
            "timestamp": alarm_time.isoformat(), # Store as ISO 8601 string
            "message": message if message else "Alarm",
            "created_at": datetime.datetime.now().isoformat(),
            "status": "active" # You can add a status field
        }
        
        # Add a new document to the 'alarms' collection
        # The document ID will be auto-generated by Firestore
        doc_ref = db.collection('alarms').add(alarm_data)
        print(f"[INFO] Alarm saved to Firestore with ID: {doc_ref[1].id}")
        return True
    except Exception as e:
        print(f"[ERROR] Failed to save alarm to Firestore: {e}")
        return False

# --- Reminder and Alarm Helper Functions ---

def parse_time_and_message(command):
    """
    Parses a command string to extract a time and an optional message.
    Uses dateutil for flexible time parsing and regex for relative durations.
    Returns (datetime_object, message_string) or (None, None) if parsing fails.
    """
    command_lower = command.lower()
    now = datetime.datetime.now()
    target_datetime = None
    message_content = ""

    minutes_found = 0
    hours_found = 0
    days_found = 0
    seconds_found = 0 # Added for more granular relative parsing

    # Step 1: Extract all relative durations first
    # Find seconds
    sec_matches = re.findall(r'(\d+)\s*(second|seconds)', command_lower)
    for value, unit in sec_matches:
        seconds_found += int(value)

    # Find minutes
    min_matches = re.findall(r'(\d+)\s*(minute|minutes)', command_lower)
    for value, unit in min_matches:
        minutes_found += int(value)

    # Find hours
    hour_matches = re.findall(r'(\d+)\s*(hour|hours)', command_lower)
    for value, unit in hour_matches:
        hours_found += int(value)

    # Find days
    day_matches = re.findall(r'(\d+)\s*(day|days)', command_lower)
    for value, unit in day_matches:
        days_found += int(value)

    if seconds_found > 0 or minutes_found > 0 or hours_found > 0 or days_found > 0:
        target_datetime = now + relativedelta(seconds=seconds_found, minutes=minutes_found, hours=hours_found, days=days_found)

        # Attempt to extract message by removing recognized time phrases
        message_content_temp = command_lower
        message_content_temp = re.sub(r'\d+\s*(second|seconds)', '', message_content_temp).strip() # Remove seconds
        message_content_temp = re.sub(r'\d+\s*(minute|minutes)', '', message_content_temp).strip()
        message_content_temp = re.sub(r'\d+\s*(hour|hours)', '', message_content_temp).strip()
        message_content_temp = re.sub(r'\d+\s*(day|days)', '', message_content_temp).strip()

        # Remove common reminder/alarm prefixes and "in" from the remaining message
        message_content = re.sub(r'^(remind me|set a reminder|set an alarm|alarm|wake me up)\s*(to|that|for)?\s*', '', message_content_temp, flags=re.IGNORECASE).strip()
        message_content = re.sub(r'\s*in\s*$', '', message_content).strip() # Remove trailing "in" or "in "
        message_content = message_content.replace(' and ', ' ').strip() # Clean up conjunctions if present after stripping times

        # If the command only contained the time, message might be empty or short, e.g., "wake me up in 5 minutes" -> "" or "wake me up"
        if not message_content or message_content.lower() in ["wake me up", "remind me", ""]:
            message_content = "Alarm" if "alarm" in command_lower or "wake me up" in command_lower else "Reminder" # Default message

    # Step 2: If no relative duration was found, try to parse absolute time
    if target_datetime is None:
        try:
            # Try to find a clear "at X time" or "on Y date at X time" structure
            # This regex captures explicit time phrases.
            time_phrase_match = re.search(r'(at|on|for)\s+([0-9:apmAPM\s]+|tomorrow|next\s+\w+|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\s*(\d{1,2}(:\d{2})?\s*(?:am|pm)?)?', command_lower)

            potential_time_str = ""
            if time_phrase_match:
                potential_time_str = time_phrase_match.group(2).strip()
                if time_phrase_match.group(3):
                    potential_time_str += " " + time_phrase_match.group(3).strip()

                # Extract message: everything before the time phrase match, after stripping command words
                pre_time_part = command_lower.split(time_phrase_match.group(0), 1)[0].strip()
                if pre_time_part:
                    message_content = re.sub(r'^(remind me|set a reminder|set an alarm|alarm|wake me up)\s*(to|that|for)?\s*', '', pre_time_part, flags=re.IGNORECASE).strip()
                    if len(message_content.split()) < 2: # If the message is too short (e.g., just "to" or "for")
                        message_content = ""

            if not potential_time_str:
                # If no explicit "at/on/for" phrase, try to parse the whole cleaned command
                cleaned_command = re.sub(r'^(remind me|set a reminder|set an alarm|alarm|wake me up)\s*(to|that|for)?\s*', '', command_lower, flags=re.IGNORECASE).strip()
                potential_time_str = cleaned_command

            if potential_time_str:
                # Use date_parse for flexible parsing of various date/time formats
                target_datetime = date_parse(potential_time_str, fuzzy=True, fuzzy_with_tokens=False)

                # Adjust time if it's in the past (e.g., "remind me at 9 AM" when it's 10 AM, should be 9 AM tomorrow)
                # Only do this if specific date/day words are NOT present, to avoid incorrectly jumping a day
                if target_datetime < now - datetime.timedelta(minutes=1) and \
                   not any(d in potential_time_str for d in ["tomorrow", "next", "another", "on", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]):
                    target_datetime += datetime.timedelta(days=1)
                    # print(f"[DEBUG] Adjusted time to next day: {target_datetime}")

            # If message was not extracted from pre_time_part, try from post_time_part
            if not message_content and time_phrase_match and time_phrase_match.end() < len(command_lower):
                post_time_part = command_lower[time_phrase_match.end():].strip()
                post_time_part = re.sub(r'^(to|that|about|a)\s+', '', post_time_part).strip()
                if post_time_part and len(post_time_part.split()) > 1: # Ensure it's a meaningful message
                    message_content = post_time_part

        except Exception as e:
            # print(f"[DEBUG] Error parsing absolute time or message: {e}")
            return None, None

    # Final cleanup of message
    if message_content:
        message_content = re.sub(r'^(to|that|about)\s+', '', message_content).strip()
        message_content = re.sub(r'\s*(reminder|alarm|timer)$', '', message_content).strip()
        # Capitalize the first letter of the message if it's not empty
        message_content = message_content[0].upper() + message_content[1:] if len(message_content) > 0 else ""

    # print(f"[DEBUG] Parsed - Time: {target_datetime}, Message: '{message_content}'")
    return target_datetime, message_content

def schedule_event(event_time, event_type, message=""):
    """Schedules a reminder or alarm using threading.Timer."""
    now = datetime.datetime.now()
    delay_seconds = (event_time - now).total_seconds()

    if delay_seconds <= 0:
        speak(f"The {event_type} time is in the past. Please provide a future time.")
        return

    def trigger_event():
        if event_type == "reminder":
            speak(f"Reminder: {message}" if message else "You have a reminder.")
        elif event_type == "alarm":
            speak(f"Alarm! {message}" if message else "Alarm!")
            # Optional: Play a specific alarm sound. You'd need an 'alarm_sound.mp3' file.
            if os.path.exists("alarm_sound.mp3"):
                subprocess.Popen(['ffplay', '-nodisp', '-autoexit', 'alarm_sound.mp3'],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
        # For simple one-off events, no further action needed.
        # For persistent reminders or a "list all reminders" feature,
        # you'd manage a persistent storage here (e.g., remove completed, load on startup).

    timer = threading.Timer(delay_seconds, trigger_event)
    timer.start()
    active_reminders.append(timer) # Keep track of the timer object
    
    speak_confirmation_message(event_type, event_time, message)
    # print(f"[DEBUG] {event_type.capitalize()} scheduled for {event_time}. Message: '{message}'")

    # --- NEW: Save alarm to Firestore if it's an alarm event ---
    if event_type == "alarm":
        save_alarm_to_firestore(event_time, message)

def parse_duration(command):
    """
    Parses a command string to extract a duration in seconds.
    Supports "X minutes", "X seconds", and "count to X" (defaults to seconds).
    Returns duration in seconds (int) or None if parsing fails.
    """
    command_lower = command.lower()
    total_seconds = 0

    # Try to find explicit units first
    min_match = re.search(r'(\d+)\s*(minute|minutes)', command_lower)
    if min_match:
        minutes = int(min_match.group(1))
        total_seconds += minutes * 60

    sec_match = re.search(r'(\d+)\s*(second|seconds)', command_lower)
    if sec_match:
        seconds = int(sec_match.group(1))
        total_seconds += seconds

    # Fallback: If no explicit unit found, check for "count to X" and assume seconds
    if total_seconds == 0:
        count_match = re.search(r'count to (\d+)', command_lower)
        if count_match:
            seconds_fallback = int(count_match.group(1))
            total_seconds += seconds_fallback
            # print(f"[DEBUG] Assuming '{seconds_fallback}' is in seconds from 'count to' phrase.")


    if total_seconds > 0:
        return total_seconds
    return None
def set_timer(duration_seconds):
    """Sets a countdown timer."""
    if duration_seconds <= 0:
        speak("I need a positive duration for the timer.")
        return

    def timer_trigger():
        speak("Time's up! Your timer has finished.")
        # Optionally play a distinct sound for the timer
        if os.path.exists("timer_end.wav"):
            subprocess.Popen(['ffplay', '-nodisp', '-autoexit', 'timer_end.mp3'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
    timer_obj = threading.Timer(duration_seconds, timer_trigger)
    timer_obj.start()
    active_timers.append(timer_obj) # Track active timers
    
    minutes = duration_seconds // 60
    seconds = duration_seconds % 60
    
    confirmation_message = "Okay, starting a timer for "
    if minutes > 0:
        confirmation_message += f"{minutes} minute{'s' if minutes != 1 else ''}"
    if seconds > 0:
        if minutes > 0:
            confirmation_message += " and "
        confirmation_message += f"{seconds} second{'s' if seconds != 1 else ''}"
    confirmation_message += "."
    
    speak(confirmation_message)
    print(f"[DEBUG] Timer set for {duration_seconds} seconds.")



def speak_confirmation_message(event_type, event_time, message):
    """Generates and speaks a confirmation message for scheduled events."""
    # Determine if it's for today, tomorrow, or a specific date
    today = datetime.datetime.now().date()
    if event_time.date() == today:
        friendly_date = "today"
    elif event_time.date() == today + datetime.timedelta(days=1):
        friendly_date = "tomorrow"
    else:
        friendly_date = event_time.strftime("on %A, %B %d")

    # Format time (e.g., "7:00 PM" instead of "07:00 PM")
    friendly_time = event_time.strftime("%I:%M %p").lstrip('0').replace(' 0', ' ')

    if event_type == "reminder":
        if message:
            speak(f"Okay, I'll remind you to {message} at {friendly_time} {friendly_date}.")
        else:
            speak(f"Alright, I've set a reminder for {friendly_time} {friendly_date}.")
    elif event_type == "alarm":
        if message:
            speak(f"Alarm set for {friendly_time} {friendly_date} with the message: {message}.")
        else:
            speak(f"Alarm set for {friendly_time} {friendly_date}.")




# ---
## Command Mapping

# This is your AI's brain! Each entry maps keywords to an action type and value.

# * `"function"`: Calls a Python function directly (e.g., `get_current_time`).
# * `"response"`: Speaks a fixed string.
# * `"dynamic_response"`: Speaks a random choice from a list of strings.
# * `"function_with_arg"`: Calls a function that needs an argument extracted from the command string (e.g., `open_application`).
# * `"function_with_arg_extended"`: Calls a function that needs a dictionary of arguments (e.g., `handle_smart_home_control`).
# * `"function_with_arg_weather"`: Specific handler for initial weather queries to extract location and set context.
# * `"function_with_context"`: Special type for commands that rely on a previously set context.

COMMAND_MAP = [
    # System Commands
    (["stop", "exit", "goodbye"], "function", "exit_program"),
    # Time and Date Commands
    (["what is the time", "what time is it", "tell me the time", "current time", "time now", "what time is it right now","Can I get the current time", "Get me the current time", "I needed the current time"], "function", get_current_time),
    (["what is the date", "what's the date today", "tell me the date", "current date", "date today","Can I get today's date", "I needed the current date"], "function", get_current_date),
    
    # Application Opening
    # General "open" command - extracts the app name from the rest of the command
    (["open", "launch", "start"], "function_with_arg", "open_application"), 
    # Specific commands for common apps (direct app name passed to open_application)
    (["open notepad", "launch notepad", "start notepad", "also get me notepad", "Needed the app notepad", "notepad"], "function_with_arg", "open_application", "notepad"),
    (["open calculator", "launch calculator", "start calculator", "calculator"], "function_with_arg", "open_application", "calculator"),
    (["open chrome", "launch chrome", "start chrome", "chrome"], "function_with_arg", "open_application", "chrome"),
    (["open firefox", "launch firefox", "start firefox", "firefox"], "function_with_arg", "open_application", "firefox"),
    (["needed the app youtube", "open youtube", "I wanna watch something on youtube", "I wanna watch some videos","videos"], "function_with_arg", "open_application", "youtube"),
    

    # Web Search
    (["search for", "google", "look up"], "function_with_arg", "perform_web_search"),

    # Volume Control
    (["mute volume"], "function_with_arg", "control_volume", "mute"),
    (["unmute volume"], "function_with_arg", "control_volume", "unmute"),
    (["increase volume", "volume up"], "function_with_arg", "control_volume", "up"),
    (["decrease volume", "volume down"], "function_with_arg", "control_volume", "down"),
    
    # Power Commands
    (["shutdown computer", "power off"], "function_with_arg", "handle_power_command", "shutdown"),
    (["restart computer"], "function_with_arg", "handle_power_command", "restart"),

    # Enhanced Light Control (Simulated Smart Home)
    (["turn on the light", "switch on the light", "activate lights"], "function_with_arg_extended", handle_smart_home_control, {"item": "lights", "action": "on"}),
    (["turn off the light", "switch off the light", "deactivate lights"], "function_with_arg_extended", handle_smart_home_control, {"item": "lights", "action": "off"}),
    # Contextual light commands
    (["why is it so dark", "will there be darkness forever", "i can't see", "it's dim in here"], "function_with_arg_extended", handle_smart_home_control, {"item": "lights", "action": "on"}),

    # Weather Commands (Initial Query - sets context)
    (["what is the weather like", "how is the weather"], "function_with_arg_weather", "get_weather_from_command"),
    (["weather in", "forecast for"], "function_with_arg_weather", "get_weather_from_command"),

    # Context-Dependent Follow-up Commands for Weather (uses existing context)
    (["what about tomorrow", "how about tomorrow", "forecast tomorrow"], "function_with_context", "weather", {"time_frame": "tomorrow"}),
    (["what about next week", "how about next week", "forecast next week"], "function_with_context", "weather", {"time_frame": "next week"}),
    (["what about today", "how about today", "forecast today"], "function_with_context", "weather", {"time_frame": "today"}),


    # Add these for movie ratings
    (["what is the rating of", "rating for", "imdb rating for", "what's the imdb rating of"], "function_with_arg", "get_movie_rating"),

    # Knowledge Base / Wikipedia Commands (IMPROVED!)
    (["who is", "what is", "tell me about", "wikipedia", "why is", "how does", "what makes", "explain", "describe", "can you tell me about"], "function_with_arg", "get_wikipedia_summary"),
    (["who was", "what was"], "function_with_arg", "get_wikipedia_summary"), # Historical context
    (["where is"], "function_with_arg", "get_wikipedia_summary"), # For locations
    (["define"], "function_with_arg", "get_wikipedia_summary"), # For definitions

    # Placeholder for Future Features
    (["who is this", "what is this on screen"], "response", "I understand you want me to identify something on your screen. This feature requires screen capturing and advanced image analysis, which we can build later."),

    # Reminders and Alarms (NEW)
    (["set a reminder", "remind me", "add reminder"], "schedule_event_command", "reminder"),
    (["set an alarm", "create alarm", "alarm", "wake me up", "I need to wake up", "I needed to wake up"], "schedule_event_command", "alarm"),

    # Timers
    (["set a timer", "start a timer", "timer for", "count to", "come back in","count"], "timer_command"),

    # Add this command for sleep mode
    (["don't listen to me right now", "go to sleep","shut your ears","close your ears","ignore my words for now", "Jarvis stop listening", "Jarvis go to sleep"], "function", go_to_sleep),

     # Visualizer Control (Voice-controlled)
    # CHANGE THESE FROM STRINGS TO DIRECT FUNCTION REFERENCES
    (["hide visualizer", "hide window", "jarvis hide display", "move out of the way", "get the fuck out of the way", ], "function", hide_visualizer_window),
    (["show visualizer", "show window", "jarvis show display", "bring back visualizer"], "function", show_visualizer_window),

    # General Greetings / Chit-chat
    (["hello", "hi"], "dynamic_response", GREETINGS),
    (["how are you"], "response", "I am functioning perfectly, thank you for asking!"),
    (["thank you", "thanks"], "dynamic_response", THANKS_RESPONSES),
    (["sorry", "my bad"], "dynamic_response", APOLOGY_RESPONSES),
    (["what is your name"], "response", "My name is Jarvis, your personal AI assistant."),
    (["who made you", "who created you"], "response", "I was created by a very dedicated programmer named Himan."),
    (["joke"], "response", "Why don't scientists trust atoms? Because they make up everything!"),

]


# ---
## Core Command Processing

# This is the central logic that interprets your voice commands using the `COMMAND_MAP` and manages context.

def process_command(command):
    """Processes the recognized command to determine intent and execute action."""
    global current_context

    display_listening_indicator("thinking") # NEW: Indicate thinking at start of processing

    command_lower = command.lower()
    best_match = None
    best_score = 0
    matched_entry = None
    matched_keywords = []

    # print(f"[DEBUG] Processing command: '{command_lower}'") # New debug print here

    # First, try to find the best matching command based on fuzzy logic
    for entry_idx, entry in enumerate(COMMAND_MAP): # Added enumerate for clarity
        keywords_list = entry[0]
        # Iterate through each keyword in the entry's keyword list
        for keyword_idx, keyword in enumerate(keywords_list): # Added enumerate for clarity
            # Check for direct presence first (fastest)
            if keyword in command_lower:
                score = 100 # Exact match is perfect
            else:
                # Use fuzzy matching if not a direct substring
                score = fuzz.partial_ratio(keyword, command_lower)

            # New debug print to show score for each keyword being tested
            # print(f"[DEBUG]   Testing Entry {entry_idx} (Keywords: {keywords_list}), Keyword '{keyword}': Score {score}, Current Best: {best_score}")

            if score > best_score and score >= FUZZY_MATCH_THRESHOLD:
                best_score = score
                best_match = command_lower # This is okay as is for now
                matched_entry = entry
                matched_keywords = keywords_list
                # New debug print when a new best match is found
                # print(f"[DEBUG]   --> New Best Match Found: Entry {entry_idx} (Keywords: {keywords_list}), Keyword '{keyword}', Score {score}")

    # New debug print to show the final decision before execution
    # print(f"[DEBUG] Final Decision: Best Score: {best_score}, Matched Entry: {matched_entry[0] if matched_entry else 'None'} ({matched_entry[1] if matched_entry else 'No Match'})")

    # Now, process the best found command
    if matched_entry:
        keywords = matched_entry[0]
        action_type = matched_entry[1]

        # --- Handle Context-Dependent Commands FIRST (Phase 1 logic) ---
        if action_type == "function_with_context":
            expected_context_intent = matched_entry[2]
            action_args_dict = matched_entry[3]

            if current_context["intent"] == expected_context_intent and \
               (time.time() - current_context["timestamp"] < CONTEXT_TIMEOUT_SECONDS):
                # Context matches, proceed with follow-up action
                if expected_context_intent == "weather":
                    location = current_context["data"].get("location")
                    time_frame = action_args_dict.get("time_frame", "today")

                    if location:
                        get_weather(location, time_frame)
                        return True # Command handled by context
                    else:
                        speak("I remember we were talking about weather, but I forgot the location. Could you tell me where?")
                        clear_context()
                        return True # Command handled by context, but needed more info
            
            # If it was a function_with_context command, but the context didn't match or expired,
            # we should still acknowledge it as an attempted command.
            # We don't clear context here, as another command might still be relevant.
            # Fall through to the general command processing if this wasn't a good context match.

        # --- Handle General Commands (Phase 2 logic) ---
        # Clear context if this is a new, distinct command (not a context-dependent follow-up that just matched and was handled)
        # We clear context AFTER potential context-dependent command processing,
        # but BEFORE processing a general command, to ensure context is fresh.
        if action_type != "function_with_context" or \
           (action_type == "function_with_context" and \
            (current_context["intent"] != matched_entry[2] or \
             time.time() - current_context["timestamp"] >= CONTEXT_TIMEOUT_SECONDS)):
            clear_context()
        

        if action_type == "function":
            action_value = matched_entry[2]
            if action_value == "exit_program":
                speak(random.choice(FAREWELLS))
                return False # Signal to exit the main loop
            else:
                # Call the function directly (assuming action_value is the function reference)
                if callable(action_value):
                    action_value() # This function now handles its own speaking
                else: 
                    speak(f"Error: Function '{action_value}' not callable or not correctly mapped.")
        
        elif action_type == "dynamic_response":
            action_value = matched_entry[2]
            speak(random.choice(action_value))
        
        elif action_type == "response":
            action_value = matched_entry[2]
            speak(action_value)
        
        elif action_type == "function_with_arg":
            action_function_name = matched_entry[2]
            # Determine the argument for the function
            func_arg = None
            if len(matched_entry) == 4: # Argument provided directly in COMMAND_MAP
                func_arg = matched_entry[3]
            else: # Argument needs to be extracted from the command
                # Use the matched keywords for extraction, as they define the start of the entity
                func_arg = extract_entity(command, matched_keywords) 

        

            if action_function_name == "open_application":
                if func_arg:
                    open_application(func_arg)
                else:
                    speak("What application do you want me to open?")
            # --- ADD THIS NEW ELIF BLOCK FOR WIKIPEDIA ---
            elif action_function_name == "get_wikipedia_summary":
                if func_arg:
                    summary = get_wikipedia_summary(func_arg)
                    if summary: # Only speak if a summary was successfully retrieved
                        speak(summary)
                else:
                    speak("What or whom would you like me to search for on Wikipedia?")
            # --- END OF NEW BLOCK ---
            # Add this new elif block for movie ratings
            elif action_function_name == "get_movie_rating":
                if func_arg:
                    get_movie_rating(func_arg)
                else:
                    speak("Which movie's rating are you looking for?")
            # ... existing elif blocks for other function_with_arg commands (e.g., 'open_application') ...
            elif action_function_name == "perform_web_search":
                if func_arg:
                    perform_web_search(func_arg)
                else:
                    speak("What would you like me to search for?")
            elif action_function_name == "control_volume":
                control_volume(func_arg) # func_arg here is already 'mute', 'up', etc.
            elif action_function_name == "handle_power_command":
                handle_power_command(func_arg) # func_arg here is 'shutdown' or 'restart'
            else:
                speak(f"Unknown function_with_arg: {action_function_name}") # Fallback for unhandled new types

        elif action_type == "function_with_arg_extended":
            func_to_call = matched_entry[2]
            func_args = matched_entry[3] # This is already a dictionary of arguments
            if func_to_call == handle_smart_home_control:
                handle_smart_home_control(func_args["item"], func_args["action"])
            else:
                speak(f"Unknown function_with_arg_extended: {func_to_call.__name__}")

        elif action_type == "function_with_arg_weather":
            # This type expects extract_entity to get the location
            location_entity = extract_entity(command, matched_keywords) # Use matched_keywords
            if location_entity:
                get_weather(location_entity)
            else:
                speak("Please tell me which location you want the weather for.")
        
         # --- NEW: Handle Schedule Event Command ---
        elif action_type == "schedule_event_command":
            event_type = matched_entry[2] # This will be "reminder" or "alarm"
            target_time, message = parse_time_and_message(command)
            
            if target_time:
                schedule_event(target_time, event_type, message)
            else:
                speak(f"Sorry, I couldn't understand the time for your {event_type}. Please try again, for example: 'set a reminder for 7 PM to call mom'.")

        # --- Handle Timer Command ---
        elif action_type == "timer_command":
            duration_seconds = parse_duration(command)
            if duration_seconds is not None and duration_seconds > 0:
                set_timer(duration_seconds)
            else:
                speak("Sorry, I couldn't understand the duration for the timer. Please tell me for how many minutes or seconds.")
        
        
        return True # A command was found and handled

    # If no command matched in the entire COMMAND_MAP with sufficient fuzzy score
    speak(random.choice(UNKNOWN_COMMAND_RESPONSES))
    return True # Continue listening


# ---
## Main Program Execution

# This is where your AI starts listening and keeps running.

if __name__ == "__main__":

    if os.name == 'posix':
        if not (subprocess.run(['which', 'ffplay'], capture_output=True).returncode == 0 or \
                subprocess.run(['which', 'aplay'], capture_output=True).returncode == 0 or \
                subprocess.run(['which', 'afplay'], capture_output=True).returncode == 0):
            print("\nWARNING: No suitable audio player found (ffplay, aplay, afplay).")
            print("Please install one for Jarvis to speak. E.g., 'sudo apt-get install ffmpeg' (Linux)")
            print("or 'brew install ffmpeg' (macOS) or refer to your OS package manager for 'aplay' or 'afplay'.\n")
            print("Jarvis may not be able to speak without a command-line audio player.")
    elif os.name == 'nt': # Also check for ffplay on Windows
        if subprocess.run(['where', 'ffplay'], capture_output=True, shell=True).returncode != 0:
            print("\nWARNING: ffplay.exe not found in your Windows PATH.")
            print("Please install FFmpeg and add its 'bin' directory to your system's PATH environment variable.")
            print("Without ffplay, Jarvis will not be able to speak.")
    # --- NEW: Initialize Visualizer ---
    visualizer_update_queue = queue.Queue() # Create the queue for visualizer updates
    visualizer = JarvisVisualizer(visualizer_update_queue)
    print("[INFO] Jarvis Visualizer initialized.")

    print("[INFO] Starting background listening...")
    with sr.Microphone() as source:
        recognizer.adjust_for_ambient_noise(source, duration=1)
    
    # Start the background listener for speech recognition
    stop_listening = recognizer.listen_in_background(microphone, background_listen_callback)
    print("[INFO] Jarvis is now continuously listening in the background.")

    speak("Hello, I am your personal AI assistant. How may I help you today?")
    
    display_listening_indicator("listening") # Initial listening indicator

    # --- Start the Tkinter main loop (this will block the main thread) ---
    # All other Jarvis logic will run in background threads (speech recognition, TTS).
    # The main loop will now primarily manage the GUI and check the audio_queue.
    try:
        # Define the function that periodically checks the audio_queue
        def check_audio_queue_and_process():
            try:
                command = audio_queue.get(timeout=0.01) # Very short timeout for responsiveness
                if command:
                    # Process the command. This will call speak() which runs TTS in a separate thread.
                    if not process_command(command):
                        # If process_command returns False (e.g., exit_program), close GUI
                        visualizer.close_window()
                        stop_listening(wait_for_stop=False)
                        return # Exit this function, allowing mainloop to end
            except queue.Empty:
                pass # No command, just continue
            except Exception as e:
                print(f"[ERROR] An unexpected error occurred in GUI loop command processing: {e}")
            
            # Re-schedule this function to run again
            visualizer.root.after(50, check_audio_queue_and_process) # Check queue every 50ms

        # Schedule the first check of the audio queue
        visualizer.root.after(50, check_audio_queue_and_process)

        # Start the Tkinter main loop. This line will block until the window is closed.
        # This MUST be called from the main thread.
        visualizer.start_main_loop()

    except KeyboardInterrupt:
        print("\n[INFO] Exiting Jarvis.")
        stop_listening(wait_for_stop=False)
        if visualizer.root:
            visualizer.close_window()
    except Exception as e:
        print(f"[ERROR] An unexpected error occurred in main GUI loop: {e}")
        if visualizer.root:
            visualizer.close_window()

    # Cleanup after mainloop exits
    for timer in active_reminders + active_timers:
        if timer.is_alive():
            timer.cancel()
    stop_speaking()
=======
import speech_recognition as sr
from gtts import gTTS
from pydub import AudioSegment
from pydub.playback import play
import datetime
import subprocess
from dateutil.parser import parse as date_parse
from dateutil.relativedelta import relativedelta
import re
import requests
import wikipedia
import pyautogui
import random
from fuzzywuzzy import fuzz
# import pytesseract # Not used in this version, but keep if you plan to use it later
import webbrowser
import time
import threading
import os
import queue # NEW: Import queue for thread-safe communication
import tkinter as tk # NEW: Import tkinter for GUI
import math

# --- Firebase Admin SDK Imports ---
import firebase_admin
from firebase_admin import credentials
from firebase_admin import firestore


# --- Global Audio Control Variables ---
global_audio_process = None # To store the Popen object for the audio process
speaking_event = threading.Event() # A flag to indicate if Jarvis is speaking
listening_mode = True # Controls whether Jarvis is actively processing commands
recognizer = sr.Recognizer() # NEW: Global recognizer instance
microphone = sr.Microphone() # NEW: Global microphone instance
audio_queue = queue.Queue() # NEW: Thread-safe queue for recognized commands
current_listening_indicator = "" # To track what's currently displayed
post_speech_deaf_until_time = 0 # NEW: Timestamp until which Jarvis should ignore all input after speaking
visualizer_update_queue = None # NEW: Queue for sending state updates to the visualizer thread

# --- Configuration ---
TEMP_AUDIO_FILE = "temp_response.mp3"
CONTEXT_TIMEOUT_SECONDS = 30 # How long context persists (e.g., 30 seconds)
OPENWEATHER_API_KEY = "32c438dbbfa6409124103a67bb7407ea" # <<< IMPORTANT: REPLACE THIS
BASE_WEATHER_URL = "http://api.openweathermap.org/data/2.5/weather?"
OMDB_API_KEY = "4be87f01" # <<< ADD THIS LINE AND REPLACE WITH YOUR KEY
FUZZY_MATCH_THRESHOLD = 75 # Adjust this value (0-100). Higher means stricter match.
active_reminders = []
active_timers = []

# --- Firebase Initialization ---
# Path to your service account key file
# SERVICE_ACCOUNT_KEY_PATH = 'serviceAccountKey.json'

# Initialize Firebase Admin SDK
try:
    cred = credentials.Certificate("serviceKey.json") # Or "your-project-id-firebase-adminsdk-xxxxx-xxxxxxxxxx.json"
    firebase_admin.initialize_app(cred)
    db = firestore.client()
    print("[INFO] Firebase initialized successfully.")
except Exception as e:
    print(f"[ERROR] Failed to initialize Firebase: {e}")
    db = None

# --- Conversational Responses ---
GREETINGS = [
    "Hello there! It's lovely to connect with you. How can I assist you today?",
    "Hi! I'm here and ready to help. What can I do for you?",
    "Greetings! I'm Jarvis, your personal AI assistant. How may I be of service?",
    "Good day! I'm listening. What's on your mind?"
]
FAREWELLS = [
    "Goodbye for now! I'll be here if you need anything else.",
    "Farewell! Have a wonderful time.",
    "Until next time! Take care.",
    "It was a pleasure assisting you. See you soon!"
]
THANKS_RESPONSES = [
    "You're most welcome! It was my pleasure to help.",
    "Absolutely, anytime! Glad I could assist.",
    "No need to thank me, that's what I'm here for!",
    "It's truly my pleasure! Is there anything else I can do?"
]
APOLOGY_RESPONSES = [
    "No worries at all. We all have those moments!",
    "It's perfectly alright. Don't give it another thought.",
    "That's completely fine. How can I help you now?",
    "No problem! Let's move on. What's next?"
]
UNKNOWN_COMMAND_RESPONSES = [
    "I'm sorry, I didn't quite catch that. Could you please rephrase your request?",
    "My apologies, I'm still learning and that command isn't in my current understanding. Can you try saying it differently?",
    "I'm not entirely sure how to assist with that just yet. Perhaps we can try another approach?",
    "That's an interesting thought, but I don't have a specific function for it right now. Is there something else I can help with?",
    "I seem to be a bit puzzled by that. Would you mind clarifying what you mean?"
]

# --- Global Context Variables ---
current_context = {"intent": None, "data": None, "timestamp": 0}
context_timer = None

def clear_context():
    """Resets the global context and cancels any pending timer."""
    global current_context
    global context_timer
    if context_timer:
        context_timer.cancel()
        context_timer = None
    # print("[DEBUG] Context Cleared.")
    current_context = {"intent": None, "data": None, "timestamp": 0}

def set_context(intent, data=None):
    """Sets the global context and starts a timer to clear it."""
    global current_context
    global context_timer

    if context_timer:
        context_timer.cancel()

    current_context["intent"] = intent
    current_context["data"] = data
    current_context["timestamp"] = time.time()
    # print(f"[DEBUG] Context Set: {current_context['intent']} with data {current_context['data']}")

    context_timer = threading.Timer(CONTEXT_TIMEOUT_SECONDS, clear_context)
    context_timer.start()

# --- Helper Functions (Order them logically, e.g., STT/TTS first) ---

# --- Jarvis Visualizer Class (Minimal & Dynamic Look) ---
class JarvisVisualizer:
    def __init__(self, update_queue):
        self.root = tk.Tk()
        self.root.title("Jarvis Status")
        # self.root.geometry("600x400") # Initial fixed size - No longer needed for fullscreen
        self.root.resizable(True, True) # Still resizable if user exits fullscreen
        self.root.attributes('-topmost', True) # Keep window on top
        self.root.attributes('-fullscreen', True) # Set to fullscreen on launch

        self.update_queue = update_queue
        self.current_state = "idle"
        self.is_fullscreen = True # Track fullscreen state
        # self.is_hidden = False # Removed: Rely on winfo_viewable() instead

        # Define a minimal, high-contrast palette
        self.colors = {
            "background": "#000000", # Pure black
            "circle_outline_white": "#FFFFFF", # Pure white for all states
        }

        # Set the background of the root window to black to remove any bars
        self.root.config(bg=self.colors["background"])

        # Canvas for drawing - It will now dynamically resize with the window
        self.canvas = tk.Canvas(self.root, bg=self.colors["background"], highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True) # Make canvas fill entire window and expand

        # Initial dimensions for the circle (will be adjusted by _on_resize immediately)
        self.circle_base_radius = 50
        self.circle_center_x = 0 # Will be updated by _on_resize
        self.circle_center_y = 0 # Will be updated by _on_resize
        self.jarvis_circle = self.canvas.create_oval(
            0, 0, 0, 0, # Placeholder coords, will be set correctly on first resize event
            outline=self.colors["circle_outline_white"], width=4 # Thicker outline
        )

        # Animation variables
        self.current_radius = self.circle_base_radius
        self.scale_direction = 1 # 1 for growing, -1 for shrinking
        self.scale_speed = 0.5 # Pixels per frame
        self.max_scale_offset = 10 # Max deviation from base radius for animations
        self.animation_ids = {} # To store and cancel Tkinter after() IDs

        # Bind the <Configure> event to handle window resizing (and initial fullscreen sizing)
        self.root.bind("<Configure>", self._on_resize)
        
        # Bind keyboard shortcuts
        self.root.bind("<Escape>", self.toggle_fullscreen) # Escape key to toggle fullscreen
        self.root.bind("<Control-h>", self.toggle_hide) # Ctrl+H to hide/show

        # Start checking the queue for updates periodically from the main Tkinter thread
        self.root.after(100, self._check_queue)
        
        # Manually trigger a resize event to set initial circle position and size correctly for fullscreen
        self.root.update_idletasks() # Ensure window is fully rendered before getting dimensions
        self._on_resize(event=tk.Event()) # Pass a dummy event, as width/height will be read from canvas.winfo_width/height

    def _check_queue(self):
        """Checks the update queue for new states and updates the visualizer."""
        try:
            while True:
                state = self.update_queue.get_nowait()
                self._set_state(state)
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self._check_queue) # Re-schedule next check

    def _cancel_all_animations(self):
        """Cancels all pending Tkinter after() calls for animations."""
        for anim_id in self.animation_ids.values():
            if anim_id:
                self.root.after_cancel(anim_id)
        self.animation_ids.clear() # Clear the dictionary

        # Reset circle to base state and white outline
        self.current_radius = self.circle_base_radius
        self._update_circle_coords(self.current_radius)
        self.canvas.itemconfig(self.jarvis_circle, outline=self.colors["circle_outline_white"], width=4)


    def _set_state(self, state):
        """Internal method to update the visualizer's state."""
        if self.current_state == state:
            return # No change needed

        self._cancel_all_animations() # Stop current animations
        self.current_state = state
        
        # Reset animation parameters for new state
        self.scale_direction = 1 
        self.current_radius = self.circle_base_radius # Always start from base radius for new animation
        self._update_circle_coords(self.current_radius) # Ensure circle is reset visually

        # Set circle outline to white for all states
        self.canvas.itemconfig(self.jarvis_circle, outline=self.colors["circle_outline_white"])

        if state == "listening":
            self._animate_listening()
        elif state == "processing" or state == "thinking":
            self._animate_thinking()
        elif state == "speaking":
            self._animate_speaking()
        elif state == "sleeping":
            self._animate_sleeping()
        elif state == "idle":
            self._animate_idle()

    def _on_resize(self, event):
        """Handles window resize events to scale and re-center the circle."""
        # Get current canvas dimensions (which will be the window dimensions in fullscreen)
        current_width = self.canvas.winfo_width()
        current_height = self.canvas.winfo_height()

        # Only update if dimensions are valid (not 1 or 0 during initial setup)
        if current_width < 10 or current_height < 10: # Add a minimum size check
            return

        # Recalculate center
        self.circle_center_x = current_width / 2
        self.circle_center_y = current_height / 2

        # Recalculate base radius based on the smaller dimension of the canvas
        min_dim = min(current_width, current_height)
        new_base_radius = (min_dim / 2) * 0.5 

        # Update the base radius
        self.circle_base_radius = new_base_radius
        
        # Reset current radius to the new base radius to avoid weird jumps
        self.current_radius = self.circle_base_radius

        # Re-apply the current state to restart animations with new dimensions
        self._set_state(self.current_state)


    def _update_circle_coords(self, radius):
        """Helper to update the circle's coordinates based on new radius."""
        self.canvas.coords(
            self.jarvis_circle,
            self.circle_center_x - radius,
            self.circle_center_y - radius,
            self.circle_center_x + radius,
            self.circle_center_y + radius
        )

    def _animate_idle(self):
        """Slowly gets smaller and bigger (breathing effect)."""
        if self.current_state != "idle":
            return
        
        self.current_radius += self.scale_direction * (self.scale_speed / 2) # Slower speed
        
        # Reverse direction if limits reached
        if self.current_radius >= self.circle_base_radius + self.max_scale_offset / 3: # Smaller offset for idle
            self.scale_direction = -1
        elif self.current_radius <= self.circle_base_radius - self.max_scale_offset / 3:
            self.scale_direction = 1

        self._update_circle_coords(self.current_radius)
        self.animation_ids['idle'] = self.root.after(80, self._animate_idle) # Slower frame rate


    def _animate_listening(self):
        """Subtle pulsing for listening."""
        if self.current_state != "listening":
            return
        
        self.current_radius += self.scale_direction * self.scale_speed
        
        if self.current_radius >= self.circle_base_radius + self.max_scale_offset:
            self.scale_direction = -1
        elif self.current_radius <= self.circle_base_radius: # Only shrinks back to base
            self.scale_direction = 1
            self.current_radius = self.circle_base_radius # Ensure it doesn't go below base

        self._update_circle_coords(self.current_radius)
        self.animation_ids['listening'] = self.root.after(40, self._animate_listening) # Faster than idle


    def _animate_thinking(self):
        """Continuously gets bigger at a slow pace."""
        if self.current_state != "processing" and self.current_state != "thinking":
            return
        
        self.current_radius += (self.scale_speed / 4) # Very slow continuous growth
        
        # Set a reasonable upper limit for growth (e.g., 2.5 times max_scale_offset from base)
        if self.current_radius > self.circle_base_radius + self.max_scale_offset * 2.5:
            self.current_radius = self.circle_base_radius + self.max_scale_offset * 2.5 # Cap it
        
        self._update_circle_coords(self.current_radius)
        self.animation_ids['thinking'] = self.root.after(100, self._animate_thinking) # Slowest frame rate for smooth growth


    def _animate_speaking(self):
        """Circle moves with audio (simulated audio visualizer)."""
        if self.current_state != "speaking":
            return
        
        # Simulate audio input by randomizing radius slightly
        # This will make it "move with the audio"
        random_offset = random.uniform(-self.max_scale_offset * 2.0, self.max_scale_offset * 2.0) # Increased range for MORE pronounced effect
        self.current_radius = self.circle_base_radius + random_offset
        
        # Ensure radius stays within reasonable bounds
        self.current_radius = max(self.circle_base_radius - self.max_scale_offset * 2.0, 
                                  min(self.circle_base_radius + self.max_scale_offset * 2.0, self.current_radius))

        self._update_circle_coords(self.current_radius)
        self.animation_ids['speaking'] = self.root.after(30, self._animate_speaking) # Fast frame rate for reactivity


    def _animate_sleeping(self):
        """Subtle, very slow pulse for sleeping state."""
        if self.current_state != "sleeping":
            return

        self.current_radius += self.scale_direction * (self.scale_speed / 8) # Extremely slow speed
        
        if self.current_radius >= self.circle_base_radius + self.max_scale_offset / 4: # Very small pulse for sleeping
            self.scale_direction = -1
        elif self.current_radius <= self.circle_base_radius - self.max_scale_offset / 4:
            self.scale_direction = 1

        self._update_circle_coords(self.current_radius)
        self.animation_ids['sleeping'] = self.root.after(200, self._animate_sleeping) # Very slow frame rate

    # NEW: Toggle fullscreen mode
    def toggle_fullscreen(self, event=None):
        self.is_fullscreen = not self.is_fullscreen # Toggle the state
        self.root.attributes('-fullscreen', self.is_fullscreen)
        # If exiting fullscreen, set a default geometry
        if not self.is_fullscreen:
            self.root.geometry("800x600") # Set a reasonable default window size
        self.root.update_idletasks() # Update window to apply changes
        self._on_resize(event=tk.Event()) # Trigger resize to re-center/scale circle

    # NEW: Toggle hide/show window
    def toggle_hide(self, event=None):
        # Use winfo_viewable() to reliably check if the window is currently visible
        if self.root.winfo_viewable():
            self.root.withdraw() # Hide the window
            print("[INFO] Visualizer window hidden.")
        else:
            self.root.deiconify() # Show the window
            print("[INFO] Visualizer window shown.")

    def start_main_loop(self):
        """Starts the Tkinter main loop. MUST be called from the main thread."""
        self.root.mainloop()

    def close_window(self):
        """Closes the Tkinter window."""
        self.root.quit()
        self.root.destroy()



def display_listening_indicator(state):
    """
    Displays a listening indicator in the console and sends state to visualizer.
    States: "listening", "processing", "speaking", "sleeping", "idle".
    """
    global current_listening_indicator
    global visualizer_update_queue # Access the queue

    new_indicator = ""

    if state == "listening":
        new_indicator = "Listening..."
    elif state == "processing":
        new_indicator = "Processing your command..."
    elif state == "speaking":
        new_indicator = "Speaking..."
    elif state == "sleeping":
        new_indicator = "Sleeping (Say 'Jarvis' to wake)..."
    elif state == "idle": # For when it's done speaking and back to listening
        new_indicator = "Ready..."
    
    # Only print if the indicator has changed
    if new_indicator != current_listening_indicator:
        print(f"\n{new_indicator}") # Print on a new line for clarity
        current_listening_indicator = new_indicator
        
        # Send state to the visualizer queue
        if visualizer_update_queue:
            visualizer_update_queue.put(state)

def stop_speaking():
    """Terminates the currently playing audio process, if any."""
    global global_audio_process
    if global_audio_process and global_audio_process.poll() is None: # poll() returns None if process is still running
        print("[DEBUG] Interrupting current speech.")
        global_audio_process.terminate() # Request termination (more graceful than kill)
        global_audio_process.wait(timeout=1) # Wait briefly for it to terminate
        if global_audio_process.poll() is None: # If still running after terminate, force kill
            global_audio_process.kill()
            global_audio_process.wait()
    speaking_event.clear() # Clear the event, indicating Jarvis is no longer speaking
    # Clean up temp file if it still exists from a terminated process
    if os.path.exists(TEMP_AUDIO_FILE):
        try:
            os.remove(TEMP_AUDIO_FILE)
        except OSError as e:
            print(f"Error removing temp audio file after interrupt: {e}")

def speak_audio_in_thread(audio_file):
    """Internal function to play audio, intended to be run in a separate thread."""
    global global_audio_process
    global post_speech_deaf_until_time # Access new global variable
    speaking_event.set() # Set the event, indicating Jarvis is speaking
    display_listening_indicator("speaking") # NEW: Indicate speaking
    try:
        # Determine the appropriate command-line player based on OS
        player_command = []

        if os.name == 'nt': # Windows
            # Check if ffplay is available in PATH
            if subprocess.run(['where', 'ffplay'], capture_output=True, shell=True).returncode == 0:
                player_command = ['ffplay', '-nodisp', '-autoexit', '-i', audio_file]
            else:
                print("Error: ffplay not found for Windows. Please install FFmpeg and add it to your PATH.")
                print("Falling back to default player which might open a GUI. Consider installing FFmpeg.")
                # Fallback to 'start' is usually not desired, as it opens a new window.
                # It's better to fail or use a library that handles this gracefully if ffplay isn't present.
                # For this exercise, we'll make it a hard requirement or use `pydub.playback.play` as last resort (not recommended for non-blocking).
                # Let's just print a strong warning and exit if ffplay isn't there, or prompt user to install.
                speak("I cannot play audio without ffplay. Please install FFmpeg and add it to your system PATH.")
                speaking_event.clear()
                return # Exit early after warning

        elif os.name == 'posix': # Linux or macOS
            if subprocess.run(['which', 'ffplay'], capture_output=True).returncode == 0:
                player_command = ['ffplay', '-nodisp', '-autoexit', '-i', audio_file]
            elif subprocess.run(['which', 'aplay'], capture_output=True).returncode == 0: # For Linux
                 player_command = ['aplay', audio_file]
            elif subprocess.run(['which', 'afplay'], capture_output=True).returncode == 0: # For macOS
                 player_command = ['afplay', audio_file]
            else:
                 print("Error: No suitable command-line audio player (ffplay, aplay, afplay) found. Please install one.")
                 speak("I cannot play audio without a suitable command-line player. Please install ffplay, aplay, or afplay.")
                 speaking_event.clear()
                 return

        else:
            print("Unsupported OS for direct audio playback command.")
            speaking_event.clear()
            return

        # If we successfully determined a command-line player
        if player_command:
            # Use preexec_fn=os.setsid to make it a new process group on Unix-like systems
            # This helps in proper termination. For Windows, creationflags handles this.
            if os.name == 'posix':
                global_audio_process = subprocess.Popen(player_command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=os.setsid)
            elif os.name == 'nt':
                creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                global_audio_process = subprocess.Popen(player_command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=creationflags)
            
            global_audio_process.wait() # Wait for the audio to finish playing
            # print("[DEBUG] Audio playback finished.")

    except FileNotFoundError:
        print("Error: Command-line audio player not found. Ensure FFmpeg (ffplay) / aplay / afplay is installed and in your system's PATH.")
        if os.name == 'nt':
            print("On Windows, please install FFmpeg and make sure 'ffplay.exe' is accessible via PATH.")
        speak("I encountered an issue with my audio player. Please check console for details.")
    except Exception as e:
        print(f"Error playing audio in thread: {e}")
        speak("An error occurred while playing audio. Please check console for details.")
    finally:
        speaking_event.clear() # Clear the event when speaking finishes (or is interrupted)
        
        post_speech_deaf_until_time = time.time() + 0.75 # Ignore input for 0.75 seconds after speaking
        print(f"[DEBUG] Set post_speech_deaf_until_time to {post_speech_deaf_until_time}")
        
        # The indicator will be set back to listening/sleeping by the _check_queue in visualizer
        # after the deaf period, or by the main loop if no command is found.
        # For immediate feedback, we can set it here too, but the queue will manage it.
        display_listening_indicator("listening" if listening_mode else "sleeping") # Ensure this is called
        
        if os.path.exists(audio_file):
            try:
                os.remove(audio_file)
            except OSError as e:
                print(f"Error removing temp audio file: {e}")


def speak(text, lang='en'):
    """Converts text to speech and plays it in a separate thread."""
    print(f"AI Says: {text}")
    stop_speaking() # Ensure any previous speech is stopped before starting new
    try:
        tts = gTTS(text=text, lang=lang, slow=False)
        tts.save(TEMP_AUDIO_FILE)
        # Start playback in a new thread
        threading.Thread(target=speak_audio_in_thread, args=(TEMP_AUDIO_FILE,)).start()
    except Exception as e:
        print(f"Error in TTS: {e}")
        # As a last resort fallback if gTTS fails for some reason
        print("Falling back to text output due to TTS error.")
        # We don't speak here to avoid infinite recursion if speak() itself caused the error
        pass
def background_listen_callback(recognizer, audio):
    """
    Callback function for the background listener.
    Processes audio and puts recognized commands into the queue.
    Strictly enforces 'Jarvis' as the only interruption while speaking,
    and attempts to prevent recognition of Jarvis's own voice.
    """
    global listening_mode
    global speaking_event
    global audio_queue
    global post_speech_deaf_until_time # Access new global variable

    # Capture the state of speaking_event *before* recognition starts.
    jarvis_was_speaking_at_listen_start = speaking_event.is_set()

    # NEW: Check if we are in the post-speech deaf period
    if time.time() < post_speech_deaf_until_time:
        print(f"[DEBUG] Discarding input due to post-speech deaf period. Remaining: {post_speech_deaf_until_time - time.time():.2f}s")
        display_listening_indicator("listening" if listening_mode else "sleeping") # Ensure correct indicator
        return # Discard all input during this period

    # Indicate that audio has been detected and is being processed
    display_listening_indicator("processing")

    try:
        command = recognizer.recognize_google(audio).lower()
        print(f"You said: {command}")

        # --- Logic for when Jarvis is in Sleep Mode ---
        if not listening_mode:
            wake_phrases = ["jarvis", "jarvis come back", "jarvis are you there"]
            for phrase in wake_phrases:
                if fuzz.partial_ratio(phrase, command) >= 80:
                    listening_mode = True
                    speak(" I'm back and listening.")
                    print("[INFO] Jarvis is now in active listening mode.")
                    display_listening_indicator("listening")
                    return
            print("[DEBUG] Ignoring command in sleep mode (not a wake-up phrase).")
            display_listening_indicator("sleeping")
            return

        # --- Logic for when Jarvis is in Active Listening Mode ---

        # If Jarvis was speaking when the user started talking (or is currently speaking)
        if jarvis_was_speaking_at_listen_start:
            if fuzz.partial_ratio("jarvis", command) >= 80:
                stop_speaking()
                speak("Yes?")
                print("[DEBUG] Jarvis interrupted by 'Jarvis' command.")
                display_listening_indicator("listening")
                return
            else:
                print("[DEBUG] Discarding recognized command (Jarvis was speaking, not 'Jarvis' interruption):", command)
                display_listening_indicator("listening")
                return
        
        # If we reach here, it means Jarvis was NOT speaking when the audio capture began,
        # and it's in active listening mode. This is a legitimate command from the user.
        audio_queue.put(command)
        display_listening_indicator("listening")

    except sr.UnknownValueError:
        if not jarvis_was_speaking_at_listen_start and listening_mode:
            print("[DEBUG] Could not understand audio.")
        display_listening_indicator("listening")
        pass
    except sr.RequestError as e:
        print(f"Could not request results from Google Speech Recognition service; {e}")
        if listening_mode:
            speak("I'm sorry, I cannot access the speech recognition service right now.")
        display_listening_indicator("listening")
    except Exception as e:
        print(f"An unexpected error occurred in background listener: {e}")
        display_listening_indicator("listening")

def hide_visualizer_window():
    """Hides the Jarvis visualizer window."""
    global visualizer # Access the global visualizer instance
    if visualizer:
        visualizer.toggle_hide(event=None) # Call the visualizer's method
    else:
        speak("The visualizer is not active.")

def show_visualizer_window():
    """Shows the Jarvis visualizer window."""
    global visualizer # Access the global visualizer instance
    if visualizer:
        visualizer.toggle_hide(event=None) # Call the visualizer's method (it toggles)
    else:
        speak("The visualizer is not active.")
        
# Update go_to_sleep function
def go_to_sleep():
    """Puts Jarvis into sleep mode, where it only listens for wake-up commands."""
    global listening_mode
    listening_mode = False
    speak("Okay, I won't listen until you call me again.")
    print("[INFO] Jarvis is now in sleep mode.")
    display_listening_indicator("sleeping") # NEW: Set sleeping indicator

def get_movie_rating(movie_title):
    """Fetches the IMDb rating for a given movie title from OMDB API."""
    if not OMDB_API_KEY or OMDB_API_KEY == "YOUR_OMDB_API_KEY_HERE":
        speak("I cannot fetch movie ratings without a valid OMDB API key. Please set it up in my configuration.")
        print("[ERROR] OMDB API key is missing or not set.")
        return False

    base_url = "http://www.omdbapi.com/"
    params = {
        "t": movie_title, # Search by title
        "apikey": OMDB_API_KEY
    }

    speak(f"Searching for the rating of {movie_title}.")
    print(f"[Action: Searching OMDB for '{movie_title}']")

    try:
        response = requests.get(base_url, params=params)
        response.raise_for_status() # Raise an exception for HTTP errors (4xx or 5xx)
        data = response.json()

        if data.get("Response") == "True":
            title = data.get("Title")
            year = data.get("Year")
            imdb_rating = data.get("imdbRating")
            imdb_votes = data.get("imdbVotes")

            if imdb_rating and imdb_rating != "N/A":
                speak(f"The IMDb rating for {title} ({year}) is {imdb_rating} out of 10, based on {imdb_votes} votes.")
                print(f"[INFO] Movie: {title} ({year}), IMDb Rating: {imdb_rating}/10 ({imdb_votes} votes)")
            else:
                speak(f"I found {title}, but its IMDb rating is not available.")
                print(f"[INFO] Movie found: {title}, but rating N/A.")
        else:
            error_message = data.get("Error", "Movie not found.")
            speak(f"Sorry, I couldn't find any movie with the title {movie_title}. {error_message}")
            print(f"[INFO] Movie not found: {movie_title}. Error: {error_message}")
        return True

    except requests.exceptions.ConnectionError:
        speak("It seems like there's a network issue. Please check your internet connection.")
        print("[ERROR] Network connection error while trying to reach OMDB API.")
        return False
    except requests.exceptions.Timeout:
        speak("The request to the movie database timed out. Please try again.")
        print("[ERROR] OMDB API request timed out.")
        return False
    except requests.exceptions.RequestException as e:
        speak("Sorry, I encountered an error while trying to fetch movie ratings.")
        print(f"[ERROR] An unexpected request error occurred: {e}")
        return False
    except Exception as e:
        speak("An unexpected error occurred while processing the movie rating. Please check the logs.")
        print(f"[ERROR] An unexpected error occurred in get_movie_rating: {e}")
        return False
    
def get_wikipedia_summary(query, sentences=2):
    """
    Searches Wikipedia for the given query and returns a summary.
    Defaults to 2 sentences to keep responses concise.
    """
    try:
        # Set a language for Wikipedia search if needed, e.g., wikipedia.set_lang("en")
        # For general queries, try a broader search first.
        # This will search for a page, and if found, fetch its summary.
        summary = wikipedia.summary(query, sentences=sentences)
        return summary
    except wikipedia.exceptions.DisambiguationError as e:
        # If the query is ambiguous (e.g., "apple" could be fruit or company),
        # Wikipedia asks to choose from a list. We'll tell the user.
        options = ", ".join(e.options[:5]) # Show up to 5 options
        speak(f"Your query for '{query}' is ambiguous. It could refer to: {options}. Please be more specific.")
        print(f"[Wikipedia Disambiguation: {e.options}]")
        return None
    except wikipedia.exceptions.PageError:
        # If no page found for the query
        speak(f"Sorry, I couldn't find any information on Wikipedia for '{query}'.")
        print(f"[Wikipedia Page Not Found: '{query}']")
        return None
    except requests.exceptions.ConnectionError:
        speak("I'm having trouble connecting to Wikipedia. Please check your internet connection.")
        print("[Wikipedia Connection Error]")
        return None
    except Exception as e:
        speak(f"An unexpected error occurred while searching Wikipedia: {e}")
        print(f"[Wikipedia Error: {e}]")
        return None

def get_current_time():
    """Speaks the current time in a human-readable format."""
    now = datetime.datetime.now()
    current_time_str = now.strftime("The current time is %I:%M %p.")
    speak(current_time_str) # FIX APPLIED HERE

def get_current_date():
    """Returns the current date in a human-readable format."""
    now = datetime.datetime.now()
    current_date_str = now.strftime("Today's date is %A, %B %d, %Y.")
    speak(current_date_str) # Also updated this one for consistency

def extract_entity(command, keywords):
    """
    Extracts the relevant entity (e.g., application name, search query, location)
    from a command, by trying to identify the main subject after the command's trigger.
    """
    command_lower = command.lower()
    
    # Sort keywords by length descending to prioritize longer, more specific matches
    # for extraction. This helps with phrases like "what is" vs "what is the time".
    sorted_keywords = sorted(keywords, key=len, reverse=True)

    entity = ""
    for keyword in sorted_keywords:
        # We need to ensure the keyword is a distinct part of the command,
        # not just a partial match that's part of another word.
        # Add word boundaries or spaces to keyword search
        pattern = r"\b" + re.escape(keyword) + r"\b"
        match = re.search(pattern, command_lower)
        if match:
            start_index = match.end() # Start after the matched keyword
            entity = command_lower[start_index:].strip()
            break # Found the best keyword match for extraction

    # --- Refined cleanup of common filler words and question prefixes ---
    if entity:
        # Remove common question words/phrases if they ended up in the entity
        # This is particularly useful for "why does X Y" where "does" might be left
        entity = re.sub(r"^(does|is|are|do|can|will|should|could|would)\s+", "", entity).strip()
        entity = re.sub(r"^(the|an|a|my)\s+", "", entity).strip() # Remove common articles
        entity = re.sub(r"^(app|application|program|software)\s+", "", entity).strip() # App specific
        
        # Remove common trailing phrases/articles
        entity = re.sub(r"\s+(app|application|program|software)$", "", entity).strip()
        entity = re.sub(r"\s+for me$", "", entity).strip()
        entity = re.sub(r"\s+please$", "", entity).strip() 
        entity = re.sub(r"\s+window$", "", entity).strip()

        # Specific for "taste salty" - if "taste" is still at the beginning of the entity, remove it.
        # This handles "why does salt taste salty" -> entity "salt taste salty" -> remove "taste"
        # Be careful not to remove "taste" if it's actually part of the query (e.g., "taste of wine")
        if entity.startswith("taste "):
            entity = entity[len("taste "):].strip()

    # If the entity is still empty or too short after all extraction and cleanup,
    # it indicates a problem or a very simple query like "Wikipedia"
    # In such cases, we might want to return None to prompt for more input.
    if len(entity) < 2 and any(k in command_lower for k in keywords): # If a keyword matched, but entity is too short
        return None # Indicate that the argument couldn't be clearly extracted
    
    return entity.capitalize() # Capitalize for better presentation in search queries

def open_application(app_name):
    """Attempts to open a specified application by name or common path."""
    app_name_lower = app_name.lower()
    paths = {
        "notepad": r"C:\Windows\System32\notepad.exe",
        "calculator": r"C:\Windows\System32\calc.exe",
        "chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "firefox": r"C:\Program Files\Mozilla Firefox\firefox.exe",
        "cp": r"C:\Windows\System32\control.exe",
        "tm": r"C:\Windows\System32\Taskmgr.exe",
        "cmd" : r"C:\Windows\System32\cmd.exe",
        "brave" : r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        "youtube" : "https://www.youtube.com",
        "netflix" : "https://www.netflix.com",
 
        # Add more applications here based on their common installation paths
    }

    if app_name_lower in paths:
        try:
            os.startfile(paths[app_name_lower])
            speak(f"Opening {app_name}.")
            return True
        except FileNotFoundError:
            speak(f"Sorry, I couldn't find {app_name} at the specified path. Please check the path in my configuration.")
            return False
        except Exception as e:
            speak(f"An error occurred while trying to open {app_name}: {e}")
            return False
    else:
        try:
            # Attempt to open directly via shell if not in predefined paths
            # This often works for common apps in PATH or registered
            subprocess.Popen(app_name_lower, shell=True) 
            speak(f"Attempting to open {app_name}.")
            return True
        except FileNotFoundError:
            speak(f"I don't know the exact location of {app_name}. Please add its path to my settings or ensure it's in your system's PATH.")
            return False
        except Exception as e:
            speak(f"An error occurred while trying to open {app_name}: {e}")
            return False

def perform_web_search(query):
    """Opens the default web browser and searches Google for the given query."""
    search_url = f"https://www.google.com/search?q={query.replace(' ', '+')}"
    try:
        webbrowser.open(search_url)
        speak(f"Searching the web for {query}.")
        print(f"[Action: Opened browser for search: {search_url}]")
        return True
    except Exception as e:
        speak(f"Sorry, I couldn't open the web browser to search. Error: {e}")
        return False

def control_volume(action):
    """Controls system volume (up, down, mute) using keyboard shortcuts."""
    if action == "mute" or action == "unmute":
        pyautogui.press('volumemute') # This key is a toggle
        speak(f"Volume {'muted' if action == 'mute' else 'unmuted'}.")
    elif action == "up":
        pyautogui.press('volumeup')
        speak("Volume increased.")
    elif action == "down":
        pyautogui.press('volumedown')
        speak("Volume decreased.")
    else:
        speak("I can only mute, unmute, increase, or decrease the volume.")

def handle_power_command(action):
    """Handles system power commands (shutdown/restart) with confirmation."""
    if action == "shutdown":
        speak("Are you sure you want to shut down the computer? Say 'yes' to confirm.")
        confirmation = listen()
        if "yes" in confirmation:
            speak("Shutting down the computer.")
            print("[Action: Shutting down...]")
            os.system("shutdown /s /t 1")
        else:
            speak("Shutdown cancelled.")
    elif action == "restart":
        speak("Are you sure you want to restart the computer? Say 'yes' to confirm.")
        confirmation = listen()
        if "yes" in confirmation:
            speak("Restarting the computer.")
            print("[Action: Restarting...]")
            os.system("shutdown /r /t 1")
        else:
            speak("Restart cancelled.")
    else:
        speak("I can only perform shutdown or restart actions.")

def handle_smart_home_control(item, action):
    """Simulates controlling a smart home device."""
    if item == "lights":
        if action == "on":
            speak("Turning on the lights for you.")
            print("[Action: Simulated: Lights ON]")
        elif action == "off":
            speak("Turning off the lights.")
            print("[Action: Simulated: Lights OFF]")
        elif action == "toggle":
            speak("Adjusting the lights for you.")
            print("[Action: Simulated: Lights TOGGLED]")
        else:
            speak(f"I'm not sure how to {action} the {item}.")
    else:
        speak(f"I don't know how to control {item}s yet.")


def get_weather(location=None, time_frame="today"):
    """
    Fetches real-time weather information from OpenWeatherMap.
    Sets the context for follow-up questions.
    """
    if not OPENWEATHER_API_KEY or OPENWEATHER_API_KEY == "YOUR_OPENWEATHERMAP_API_KEY_HERE":
        speak("I cannot fetch weather information. My OpenWeatherMap API key is not configured.")
        print("Error: OpenWeatherMap API key is missing or not set.")
        return

    if not location:
        speak("Please tell me which location you want the weather for.")
        return

    full_url = f"{BASE_WEATHER_URL}q={location}&appid={OPENWEATHER_API_KEY}&units=metric" # units=metric for Celsius

    try:
        response = requests.get(full_url)
        response.raise_for_status() # Raises an HTTPError for bad responses (4xx or 5xx)
        weather_data = response.json()

        if weather_data.get("cod") == "404": # City not found error
            speak(f"Sorry, I couldn't find the weather for {location}. Please check the city name.")
            clear_context() # Clear context as location was invalid
            return

        # Extract relevant information
        city_name = weather_data["name"]
        temperature_celsius = weather_data["main"]["temp"]
        weather_description = weather_data["weather"][0]["description"]
        feels_like = weather_data["main"]["feels_like"]
        humidity = weather_data["main"]["humidity"]

        weather_report = f"The weather in {city_name} is currently {weather_description}, with a temperature of {temperature_celsius:.1f} degrees Celsius. It feels like {feels_like:.1f} degrees, and the humidity is {humidity} percent."

        if time_frame != "today":
            weather_report += f" (Note: For {time_frame}, I am providing current weather as detailed forecasts require a different API tier, but I'll remember the context for future improvements!)"

        speak(weather_report)
        print(f"[Action: Fetched real weather for {city_name} {time_frame}]")
        # Set context so subsequent questions know we were talking about weather in this location
        set_context("weather", {"location": city_name})

    except requests.exceptions.HTTPError as errh:
        speak(f"An HTTP error occurred while fetching weather: {errh}")
        print(f"HTTP Error: {errh}")
        clear_context()
    except requests.exceptions.ConnectionError as errc:
        speak(f"I'm having trouble connecting to the internet to get weather data.")
        print(f"Connection Error: {errc}")
        clear_context()
    except requests.exceptions.Timeout as errt:
        speak(f"The request to get weather data timed out.")
        print(f"Timeout Error: {errt}")
        clear_context()
    except requests.exceptions.RequestException as err:
        speak(f"An unknown error occurred while trying to get weather data.")
        print(f"Request Error: {err}")
        clear_context()
    except KeyError as ke:
        speak("I received an unexpected weather data format. Please try again.")
        print(f"KeyError in weather data: {ke} Data: {weather_data}")
        clear_context()
    except Exception as e:
        speak(f"An unexpected error occurred: {e}")
        print(f"General Error in get_weather: {e}")
        clear_context()

def save_alarm_to_firestore(alarm_time, message=""):
    """
    Saves alarm details to a Firestore collection.
    alarm_time should be a datetime object.
    """
    if db is None:
        print("[ERROR] Firestore client is not initialized. Cannot save alarm.")
        return False

    try:
        # Convert datetime object to a format suitable for Firestore (ISO 8601 string or timestamp)
        # Firestore natively supports datetime objects, but storing as ISO string can be useful for debugging
        # and compatibility across platforms.
        alarm_data = {
            "timestamp": alarm_time.isoformat(), # Store as ISO 8601 string
            "message": message if message else "Alarm",
            "created_at": datetime.datetime.now().isoformat(),
            "status": "active" # You can add a status field
        }
        
        # Add a new document to the 'alarms' collection
        # The document ID will be auto-generated by Firestore
        doc_ref = db.collection('alarms').add(alarm_data)
        print(f"[INFO] Alarm saved to Firestore with ID: {doc_ref[1].id}")
        return True
    except Exception as e:
        print(f"[ERROR] Failed to save alarm to Firestore: {e}")
        return False

# --- Reminder and Alarm Helper Functions ---

def parse_time_and_message(command):
    """
    Parses a command string to extract a time and an optional message.
    Uses dateutil for flexible time parsing and regex for relative durations.
    Returns (datetime_object, message_string) or (None, None) if parsing fails.
    """
    command_lower = command.lower()
    now = datetime.datetime.now()
    target_datetime = None
    message_content = ""

    minutes_found = 0
    hours_found = 0
    days_found = 0
    seconds_found = 0 # Added for more granular relative parsing

    # Step 1: Extract all relative durations first
    # Find seconds
    sec_matches = re.findall(r'(\d+)\s*(second|seconds)', command_lower)
    for value, unit in sec_matches:
        seconds_found += int(value)

    # Find minutes
    min_matches = re.findall(r'(\d+)\s*(minute|minutes)', command_lower)
    for value, unit in min_matches:
        minutes_found += int(value)

    # Find hours
    hour_matches = re.findall(r'(\d+)\s*(hour|hours)', command_lower)
    for value, unit in hour_matches:
        hours_found += int(value)

    # Find days
    day_matches = re.findall(r'(\d+)\s*(day|days)', command_lower)
    for value, unit in day_matches:
        days_found += int(value)

    if seconds_found > 0 or minutes_found > 0 or hours_found > 0 or days_found > 0:
        target_datetime = now + relativedelta(seconds=seconds_found, minutes=minutes_found, hours=hours_found, days=days_found)

        # Attempt to extract message by removing recognized time phrases
        message_content_temp = command_lower
        message_content_temp = re.sub(r'\d+\s*(second|seconds)', '', message_content_temp).strip() # Remove seconds
        message_content_temp = re.sub(r'\d+\s*(minute|minutes)', '', message_content_temp).strip()
        message_content_temp = re.sub(r'\d+\s*(hour|hours)', '', message_content_temp).strip()
        message_content_temp = re.sub(r'\d+\s*(day|days)', '', message_content_temp).strip()

        # Remove common reminder/alarm prefixes and "in" from the remaining message
        message_content = re.sub(r'^(remind me|set a reminder|set an alarm|alarm|wake me up)\s*(to|that|for)?\s*', '', message_content_temp, flags=re.IGNORECASE).strip()
        message_content = re.sub(r'\s*in\s*$', '', message_content).strip() # Remove trailing "in" or "in "
        message_content = message_content.replace(' and ', ' ').strip() # Clean up conjunctions if present after stripping times

        # If the command only contained the time, message might be empty or short, e.g., "wake me up in 5 minutes" -> "" or "wake me up"
        if not message_content or message_content.lower() in ["wake me up", "remind me", ""]:
            message_content = "Alarm" if "alarm" in command_lower or "wake me up" in command_lower else "Reminder" # Default message

    # Step 2: If no relative duration was found, try to parse absolute time
    if target_datetime is None:
        try:
            # Try to find a clear "at X time" or "on Y date at X time" structure
            # This regex captures explicit time phrases.
            time_phrase_match = re.search(r'(at|on|for)\s+([0-9:apmAPM\s]+|tomorrow|next\s+\w+|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\s*(\d{1,2}(:\d{2})?\s*(?:am|pm)?)?', command_lower)

            potential_time_str = ""
            if time_phrase_match:
                potential_time_str = time_phrase_match.group(2).strip()
                if time_phrase_match.group(3):
                    potential_time_str += " " + time_phrase_match.group(3).strip()

                # Extract message: everything before the time phrase match, after stripping command words
                pre_time_part = command_lower.split(time_phrase_match.group(0), 1)[0].strip()
                if pre_time_part:
                    message_content = re.sub(r'^(remind me|set a reminder|set an alarm|alarm|wake me up)\s*(to|that|for)?\s*', '', pre_time_part, flags=re.IGNORECASE).strip()
                    if len(message_content.split()) < 2: # If the message is too short (e.g., just "to" or "for")
                        message_content = ""

            if not potential_time_str:
                # If no explicit "at/on/for" phrase, try to parse the whole cleaned command
                cleaned_command = re.sub(r'^(remind me|set a reminder|set an alarm|alarm|wake me up)\s*(to|that|for)?\s*', '', command_lower, flags=re.IGNORECASE).strip()
                potential_time_str = cleaned_command

            if potential_time_str:
                # Use date_parse for flexible parsing of various date/time formats
                target_datetime = date_parse(potential_time_str, fuzzy=True, fuzzy_with_tokens=False)

                # Adjust time if it's in the past (e.g., "remind me at 9 AM" when it's 10 AM, should be 9 AM tomorrow)
                # Only do this if specific date/day words are NOT present, to avoid incorrectly jumping a day
                if target_datetime < now - datetime.timedelta(minutes=1) and \
                   not any(d in potential_time_str for d in ["tomorrow", "next", "another", "on", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]):
                    target_datetime += datetime.timedelta(days=1)
                    # print(f"[DEBUG] Adjusted time to next day: {target_datetime}")

            # If message was not extracted from pre_time_part, try from post_time_part
            if not message_content and time_phrase_match and time_phrase_match.end() < len(command_lower):
                post_time_part = command_lower[time_phrase_match.end():].strip()
                post_time_part = re.sub(r'^(to|that|about|a)\s+', '', post_time_part).strip()
                if post_time_part and len(post_time_part.split()) > 1: # Ensure it's a meaningful message
                    message_content = post_time_part

        except Exception as e:
            # print(f"[DEBUG] Error parsing absolute time or message: {e}")
            return None, None

    # Final cleanup of message
    if message_content:
        message_content = re.sub(r'^(to|that|about)\s+', '', message_content).strip()
        message_content = re.sub(r'\s*(reminder|alarm|timer)$', '', message_content).strip()
        # Capitalize the first letter of the message if it's not empty
        message_content = message_content[0].upper() + message_content[1:] if len(message_content) > 0 else ""

    # print(f"[DEBUG] Parsed - Time: {target_datetime}, Message: '{message_content}'")
    return target_datetime, message_content

def schedule_event(event_time, event_type, message=""):
    """Schedules a reminder or alarm using threading.Timer."""
    now = datetime.datetime.now()
    delay_seconds = (event_time - now).total_seconds()

    if delay_seconds <= 0:
        speak(f"The {event_type} time is in the past. Please provide a future time.")
        return

    def trigger_event():
        if event_type == "reminder":
            speak(f"Reminder: {message}" if message else "You have a reminder.")
        elif event_type == "alarm":
            speak(f"Alarm! {message}" if message else "Alarm!")
            # Optional: Play a specific alarm sound. You'd need an 'alarm_sound.mp3' file.
            if os.path.exists("alarm_sound.mp3"):
                subprocess.Popen(['ffplay', '-nodisp', '-autoexit', 'alarm_sound.mp3'],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
        # For simple one-off events, no further action needed.
        # For persistent reminders or a "list all reminders" feature,
        # you'd manage a persistent storage here (e.g., remove completed, load on startup).

    timer = threading.Timer(delay_seconds, trigger_event)
    timer.start()
    active_reminders.append(timer) # Keep track of the timer object
    
    speak_confirmation_message(event_type, event_time, message)
    # print(f"[DEBUG] {event_type.capitalize()} scheduled for {event_time}. Message: '{message}'")

    # --- NEW: Save alarm to Firestore if it's an alarm event ---
    if event_type == "alarm":
        save_alarm_to_firestore(event_time, message)

def parse_duration(command):
    """
    Parses a command string to extract a duration in seconds.
    Supports "X minutes", "X seconds", and "count to X" (defaults to seconds).
    Returns duration in seconds (int) or None if parsing fails.
    """
    command_lower = command.lower()
    total_seconds = 0

    # Try to find explicit units first
    min_match = re.search(r'(\d+)\s*(minute|minutes)', command_lower)
    if min_match:
        minutes = int(min_match.group(1))
        total_seconds += minutes * 60

    sec_match = re.search(r'(\d+)\s*(second|seconds)', command_lower)
    if sec_match:
        seconds = int(sec_match.group(1))
        total_seconds += seconds

    # Fallback: If no explicit unit found, check for "count to X" and assume seconds
    if total_seconds == 0:
        count_match = re.search(r'count to (\d+)', command_lower)
        if count_match:
            seconds_fallback = int(count_match.group(1))
            total_seconds += seconds_fallback
            # print(f"[DEBUG] Assuming '{seconds_fallback}' is in seconds from 'count to' phrase.")


    if total_seconds > 0:
        return total_seconds
    return None
def set_timer(duration_seconds):
    """Sets a countdown timer."""
    if duration_seconds <= 0:
        speak("I need a positive duration for the timer.")
        return

    def timer_trigger():
        speak("Time's up! Your timer has finished.")
        # Optionally play a distinct sound for the timer
        if os.path.exists("timer_end.wav"):
            subprocess.Popen(['ffplay', '-nodisp', '-autoexit', 'timer_end.mp3'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
    timer_obj = threading.Timer(duration_seconds, timer_trigger)
    timer_obj.start()
    active_timers.append(timer_obj) # Track active timers
    
    minutes = duration_seconds // 60
    seconds = duration_seconds % 60
    
    confirmation_message = "Okay, starting a timer for "
    if minutes > 0:
        confirmation_message += f"{minutes} minute{'s' if minutes != 1 else ''}"
    if seconds > 0:
        if minutes > 0:
            confirmation_message += " and "
        confirmation_message += f"{seconds} second{'s' if seconds != 1 else ''}"
    confirmation_message += "."
    
    speak(confirmation_message)
    print(f"[DEBUG] Timer set for {duration_seconds} seconds.")



def speak_confirmation_message(event_type, event_time, message):
    """Generates and speaks a confirmation message for scheduled events."""
    # Determine if it's for today, tomorrow, or a specific date
    today = datetime.datetime.now().date()
    if event_time.date() == today:
        friendly_date = "today"
    elif event_time.date() == today + datetime.timedelta(days=1):
        friendly_date = "tomorrow"
    else:
        friendly_date = event_time.strftime("on %A, %B %d")

    # Format time (e.g., "7:00 PM" instead of "07:00 PM")
    friendly_time = event_time.strftime("%I:%M %p").lstrip('0').replace(' 0', ' ')

    if event_type == "reminder":
        if message:
            speak(f"Okay, I'll remind you to {message} at {friendly_time} {friendly_date}.")
        else:
            speak(f"Alright, I've set a reminder for {friendly_time} {friendly_date}.")
    elif event_type == "alarm":
        if message:
            speak(f"Alarm set for {friendly_time} {friendly_date} with the message: {message}.")
        else:
            speak(f"Alarm set for {friendly_time} {friendly_date}.")




# ---
## Command Mapping

# This is your AI's brain! Each entry maps keywords to an action type and value.

# * `"function"`: Calls a Python function directly (e.g., `get_current_time`).
# * `"response"`: Speaks a fixed string.
# * `"dynamic_response"`: Speaks a random choice from a list of strings.
# * `"function_with_arg"`: Calls a function that needs an argument extracted from the command string (e.g., `open_application`).
# * `"function_with_arg_extended"`: Calls a function that needs a dictionary of arguments (e.g., `handle_smart_home_control`).
# * `"function_with_arg_weather"`: Specific handler for initial weather queries to extract location and set context.
# * `"function_with_context"`: Special type for commands that rely on a previously set context.

COMMAND_MAP = [
    # System Commands
    (["stop", "exit", "goodbye"], "function", "exit_program"),
    # Time and Date Commands
    (["what is the time", "what time is it", "tell me the time", "current time", "time now", "what time is it right now","Can I get the current time", "Get me the current time", "I needed the current time"], "function", get_current_time),
    (["what is the date", "what's the date today", "tell me the date", "current date", "date today","Can I get today's date", "I needed the current date"], "function", get_current_date),
    
    # Application Opening
    # General "open" command - extracts the app name from the rest of the command
    (["open", "launch", "start"], "function_with_arg", "open_application"), 
    # Specific commands for common apps (direct app name passed to open_application)
    (["open notepad", "launch notepad", "start notepad", "also get me notepad", "Needed the app notepad", "notepad"], "function_with_arg", "open_application", "notepad"),
    (["open calculator", "launch calculator", "start calculator", "calculator"], "function_with_arg", "open_application", "calculator"),
    (["open chrome", "launch chrome", "start chrome", "chrome"], "function_with_arg", "open_application", "chrome"),
    (["open firefox", "launch firefox", "start firefox", "firefox"], "function_with_arg", "open_application", "firefox"),
    (["needed the app youtube", "open youtube", "I wanna watch something on youtube", "I wanna watch some videos","videos"], "function_with_arg", "open_application", "youtube"),
    

    # Web Search
    (["search for", "google", "look up"], "function_with_arg", "perform_web_search"),

    # Volume Control
    (["mute volume"], "function_with_arg", "control_volume", "mute"),
    (["unmute volume"], "function_with_arg", "control_volume", "unmute"),
    (["increase volume", "volume up"], "function_with_arg", "control_volume", "up"),
    (["decrease volume", "volume down"], "function_with_arg", "control_volume", "down"),
    
    # Power Commands
    (["shutdown computer", "power off"], "function_with_arg", "handle_power_command", "shutdown"),
    (["restart computer"], "function_with_arg", "handle_power_command", "restart"),

    # Enhanced Light Control (Simulated Smart Home)
    (["turn on the light", "switch on the light", "activate lights"], "function_with_arg_extended", handle_smart_home_control, {"item": "lights", "action": "on"}),
    (["turn off the light", "switch off the light", "deactivate lights"], "function_with_arg_extended", handle_smart_home_control, {"item": "lights", "action": "off"}),
    # Contextual light commands
    (["why is it so dark", "will there be darkness forever", "i can't see", "it's dim in here"], "function_with_arg_extended", handle_smart_home_control, {"item": "lights", "action": "on"}),

    # Weather Commands (Initial Query - sets context)
    (["what is the weather like", "how is the weather"], "function_with_arg_weather", "get_weather_from_command"),
    (["weather in", "forecast for"], "function_with_arg_weather", "get_weather_from_command"),

    # Context-Dependent Follow-up Commands for Weather (uses existing context)
    (["what about tomorrow", "how about tomorrow", "forecast tomorrow"], "function_with_context", "weather", {"time_frame": "tomorrow"}),
    (["what about next week", "how about next week", "forecast next week"], "function_with_context", "weather", {"time_frame": "next week"}),
    (["what about today", "how about today", "forecast today"], "function_with_context", "weather", {"time_frame": "today"}),


    # Add these for movie ratings
    (["what is the rating of", "rating for", "imdb rating for", "what's the imdb rating of"], "function_with_arg", "get_movie_rating"),

    # Knowledge Base / Wikipedia Commands (IMPROVED!)
    (["who is", "what is", "tell me about", "wikipedia", "why is", "how does", "what makes", "explain", "describe", "can you tell me about"], "function_with_arg", "get_wikipedia_summary"),
    (["who was", "what was"], "function_with_arg", "get_wikipedia_summary"), # Historical context
    (["where is"], "function_with_arg", "get_wikipedia_summary"), # For locations
    (["define"], "function_with_arg", "get_wikipedia_summary"), # For definitions

    # Placeholder for Future Features
    (["who is this", "what is this on screen"], "response", "I understand you want me to identify something on your screen. This feature requires screen capturing and advanced image analysis, which we can build later."),

    # Reminders and Alarms (NEW)
    (["set a reminder", "remind me", "add reminder"], "schedule_event_command", "reminder"),
    (["set an alarm", "create alarm", "alarm", "wake me up", "I need to wake up", "I needed to wake up"], "schedule_event_command", "alarm"),

    # Timers
    (["set a timer", "start a timer", "timer for", "count to", "come back in","count"], "timer_command"),

    # Add this command for sleep mode
    (["don't listen to me right now", "go to sleep","shut your ears","close your ears","ignore my words for now", "Jarvis stop listening", "Jarvis go to sleep"], "function", go_to_sleep),

     # Visualizer Control (Voice-controlled)
    # CHANGE THESE FROM STRINGS TO DIRECT FUNCTION REFERENCES
    (["hide visualizer", "hide window", "jarvis hide display", "move out of the way", "get the fuck out of the way", ], "function", hide_visualizer_window),
    (["show visualizer", "show window", "jarvis show display", "bring back visualizer"], "function", show_visualizer_window),

    # General Greetings / Chit-chat
    (["hello", "hi"], "dynamic_response", GREETINGS),
    (["how are you"], "response", "I am functioning perfectly, thank you for asking!"),
    (["thank you", "thanks"], "dynamic_response", THANKS_RESPONSES),
    (["sorry", "my bad"], "dynamic_response", APOLOGY_RESPONSES),
    (["what is your name"], "response", "My name is Jarvis, your personal AI assistant."),
    (["who made you", "who created you"], "response", "I was created by a very dedicated programmer named Himan."),
    (["joke"], "response", "Why don't scientists trust atoms? Because they make up everything!"),

]


# ---
## Core Command Processing

# This is the central logic that interprets your voice commands using the `COMMAND_MAP` and manages context.

def process_command(command):
    """Processes the recognized command to determine intent and execute action."""
    global current_context

    display_listening_indicator("thinking") # NEW: Indicate thinking at start of processing

    command_lower = command.lower()
    best_match = None
    best_score = 0
    matched_entry = None
    matched_keywords = []

    # print(f"[DEBUG] Processing command: '{command_lower}'") # New debug print here

    # First, try to find the best matching command based on fuzzy logic
    for entry_idx, entry in enumerate(COMMAND_MAP): # Added enumerate for clarity
        keywords_list = entry[0]
        # Iterate through each keyword in the entry's keyword list
        for keyword_idx, keyword in enumerate(keywords_list): # Added enumerate for clarity
            # Check for direct presence first (fastest)
            if keyword in command_lower:
                score = 100 # Exact match is perfect
            else:
                # Use fuzzy matching if not a direct substring
                score = fuzz.partial_ratio(keyword, command_lower)

            # New debug print to show score for each keyword being tested
            # print(f"[DEBUG]   Testing Entry {entry_idx} (Keywords: {keywords_list}), Keyword '{keyword}': Score {score}, Current Best: {best_score}")

            if score > best_score and score >= FUZZY_MATCH_THRESHOLD:
                best_score = score
                best_match = command_lower # This is okay as is for now
                matched_entry = entry
                matched_keywords = keywords_list
                # New debug print when a new best match is found
                # print(f"[DEBUG]   --> New Best Match Found: Entry {entry_idx} (Keywords: {keywords_list}), Keyword '{keyword}', Score {score}")

    # New debug print to show the final decision before execution
    # print(f"[DEBUG] Final Decision: Best Score: {best_score}, Matched Entry: {matched_entry[0] if matched_entry else 'None'} ({matched_entry[1] if matched_entry else 'No Match'})")

    # Now, process the best found command
    if matched_entry:
        keywords = matched_entry[0]
        action_type = matched_entry[1]

        # --- Handle Context-Dependent Commands FIRST (Phase 1 logic) ---
        if action_type == "function_with_context":
            expected_context_intent = matched_entry[2]
            action_args_dict = matched_entry[3]

            if current_context["intent"] == expected_context_intent and \
               (time.time() - current_context["timestamp"] < CONTEXT_TIMEOUT_SECONDS):
                # Context matches, proceed with follow-up action
                if expected_context_intent == "weather":
                    location = current_context["data"].get("location")
                    time_frame = action_args_dict.get("time_frame", "today")

                    if location:
                        get_weather(location, time_frame)
                        return True # Command handled by context
                    else:
                        speak("I remember we were talking about weather, but I forgot the location. Could you tell me where?")
                        clear_context()
                        return True # Command handled by context, but needed more info
            
            # If it was a function_with_context command, but the context didn't match or expired,
            # we should still acknowledge it as an attempted command.
            # We don't clear context here, as another command might still be relevant.
            # Fall through to the general command processing if this wasn't a good context match.

        # --- Handle General Commands (Phase 2 logic) ---
        # Clear context if this is a new, distinct command (not a context-dependent follow-up that just matched and was handled)
        # We clear context AFTER potential context-dependent command processing,
        # but BEFORE processing a general command, to ensure context is fresh.
        if action_type != "function_with_context" or \
           (action_type == "function_with_context" and \
            (current_context["intent"] != matched_entry[2] or \
             time.time() - current_context["timestamp"] >= CONTEXT_TIMEOUT_SECONDS)):
            clear_context()
        

        if action_type == "function":
            action_value = matched_entry[2]
            if action_value == "exit_program":
                speak(random.choice(FAREWELLS))
                return False # Signal to exit the main loop
            else:
                # Call the function directly (assuming action_value is the function reference)
                if callable(action_value):
                    action_value() # This function now handles its own speaking
                else: 
                    speak(f"Error: Function '{action_value}' not callable or not correctly mapped.")
        
        elif action_type == "dynamic_response":
            action_value = matched_entry[2]
            speak(random.choice(action_value))
        
        elif action_type == "response":
            action_value = matched_entry[2]
            speak(action_value)
        
        elif action_type == "function_with_arg":
            action_function_name = matched_entry[2]
            # Determine the argument for the function
            func_arg = None
            if len(matched_entry) == 4: # Argument provided directly in COMMAND_MAP
                func_arg = matched_entry[3]
            else: # Argument needs to be extracted from the command
                # Use the matched keywords for extraction, as they define the start of the entity
                func_arg = extract_entity(command, matched_keywords) 

        

            if action_function_name == "open_application":
                if func_arg:
                    open_application(func_arg)
                else:
                    speak("What application do you want me to open?")
            # --- ADD THIS NEW ELIF BLOCK FOR WIKIPEDIA ---
            elif action_function_name == "get_wikipedia_summary":
                if func_arg:
                    summary = get_wikipedia_summary(func_arg)
                    if summary: # Only speak if a summary was successfully retrieved
                        speak(summary)
                else:
                    speak("What or whom would you like me to search for on Wikipedia?")
            # --- END OF NEW BLOCK ---
            # Add this new elif block for movie ratings
            elif action_function_name == "get_movie_rating":
                if func_arg:
                    get_movie_rating(func_arg)
                else:
                    speak("Which movie's rating are you looking for?")
            # ... existing elif blocks for other function_with_arg commands (e.g., 'open_application') ...
            elif action_function_name == "perform_web_search":
                if func_arg:
                    perform_web_search(func_arg)
                else:
                    speak("What would you like me to search for?")
            elif action_function_name == "control_volume":
                control_volume(func_arg) # func_arg here is already 'mute', 'up', etc.
            elif action_function_name == "handle_power_command":
                handle_power_command(func_arg) # func_arg here is 'shutdown' or 'restart'
            else:
                speak(f"Unknown function_with_arg: {action_function_name}") # Fallback for unhandled new types

        elif action_type == "function_with_arg_extended":
            func_to_call = matched_entry[2]
            func_args = matched_entry[3] # This is already a dictionary of arguments
            if func_to_call == handle_smart_home_control:
                handle_smart_home_control(func_args["item"], func_args["action"])
            else:
                speak(f"Unknown function_with_arg_extended: {func_to_call.__name__}")

        elif action_type == "function_with_arg_weather":
            # This type expects extract_entity to get the location
            location_entity = extract_entity(command, matched_keywords) # Use matched_keywords
            if location_entity:
                get_weather(location_entity)
            else:
                speak("Please tell me which location you want the weather for.")
        
         # --- NEW: Handle Schedule Event Command ---
        elif action_type == "schedule_event_command":
            event_type = matched_entry[2] # This will be "reminder" or "alarm"
            target_time, message = parse_time_and_message(command)
            
            if target_time:
                schedule_event(target_time, event_type, message)
            else:
                speak(f"Sorry, I couldn't understand the time for your {event_type}. Please try again, for example: 'set a reminder for 7 PM to call mom'.")

        # --- Handle Timer Command ---
        elif action_type == "timer_command":
            duration_seconds = parse_duration(command)
            if duration_seconds is not None and duration_seconds > 0:
                set_timer(duration_seconds)
            else:
                speak("Sorry, I couldn't understand the duration for the timer. Please tell me for how many minutes or seconds.")
        
        
        return True # A command was found and handled

    # If no command matched in the entire COMMAND_MAP with sufficient fuzzy score
    speak(random.choice(UNKNOWN_COMMAND_RESPONSES))
    return True # Continue listening


# ---
## Main Program Execution

# This is where your AI starts listening and keeps running.

if __name__ == "__main__":

    if os.name == 'posix':
        if not (subprocess.run(['which', 'ffplay'], capture_output=True).returncode == 0 or \
                subprocess.run(['which', 'aplay'], capture_output=True).returncode == 0 or \
                subprocess.run(['which', 'afplay'], capture_output=True).returncode == 0):
            print("\nWARNING: No suitable audio player found (ffplay, aplay, afplay).")
            print("Please install one for Jarvis to speak. E.g., 'sudo apt-get install ffmpeg' (Linux)")
            print("or 'brew install ffmpeg' (macOS) or refer to your OS package manager for 'aplay' or 'afplay'.\n")
            print("Jarvis may not be able to speak without a command-line audio player.")
    elif os.name == 'nt': # Also check for ffplay on Windows
        if subprocess.run(['where', 'ffplay'], capture_output=True, shell=True).returncode != 0:
            print("\nWARNING: ffplay.exe not found in your Windows PATH.")
            print("Please install FFmpeg and add its 'bin' directory to your system's PATH environment variable.")
            print("Without ffplay, Jarvis will not be able to speak.")
    # --- NEW: Initialize Visualizer ---
    visualizer_update_queue = queue.Queue() # Create the queue for visualizer updates
    visualizer = JarvisVisualizer(visualizer_update_queue)
    print("[INFO] Jarvis Visualizer initialized.")

    print("[INFO] Starting background listening...")
    with sr.Microphone() as source:
        recognizer.adjust_for_ambient_noise(source, duration=1)
    
    # Start the background listener for speech recognition
    stop_listening = recognizer.listen_in_background(microphone, background_listen_callback)
    print("[INFO] Jarvis is now continuously listening in the background.")

    speak("Hello, I am your personal AI assistant. How may I help you today?")
    
    display_listening_indicator("listening") # Initial listening indicator

    # --- Start the Tkinter main loop (this will block the main thread) ---
    # All other Jarvis logic will run in background threads (speech recognition, TTS).
    # The main loop will now primarily manage the GUI and check the audio_queue.
    try:
        # Define the function that periodically checks the audio_queue
        def check_audio_queue_and_process():
            try:
                command = audio_queue.get(timeout=0.01) # Very short timeout for responsiveness
                if command:
                    # Process the command. This will call speak() which runs TTS in a separate thread.
                    if not process_command(command):
                        # If process_command returns False (e.g., exit_program), close GUI
                        visualizer.close_window()
                        stop_listening(wait_for_stop=False)
                        return # Exit this function, allowing mainloop to end
            except queue.Empty:
                pass # No command, just continue
            except Exception as e:
                print(f"[ERROR] An unexpected error occurred in GUI loop command processing: {e}")
            
            # Re-schedule this function to run again
            visualizer.root.after(50, check_audio_queue_and_process) # Check queue every 50ms

        # Schedule the first check of the audio queue
        visualizer.root.after(50, check_audio_queue_and_process)

        # Start the Tkinter main loop. This line will block until the window is closed.
        # This MUST be called from the main thread.
        visualizer.start_main_loop()

    except KeyboardInterrupt:
        print("\n[INFO] Exiting Jarvis.")
        stop_listening(wait_for_stop=False)
        if visualizer.root:
            visualizer.close_window()
    except Exception as e:
        print(f"[ERROR] An unexpected error occurred in main GUI loop: {e}")
        if visualizer.root:
            visualizer.close_window()

    # Cleanup after mainloop exits
    for timer in active_reminders + active_timers:
        if timer.is_alive():
            timer.cancel()
    stop_speaking()
>>>>>>> origin/main
    print("[INFO] Jarvis has shut down.")