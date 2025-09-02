import tkinter as tk
from tkinter import messagebox, ttk, filedialog
from yt_dlp import YoutubeDL
import os

# Global variables
download_path = None
ydl = None

def choose_download_path():
    global download_path
    path = filedialog.askdirectory()
    if path:
        download_path = path
        path_label.config(text=f"Download Path: {path}")

def fetch_metadata():
    link = link_entry.get()
    if not link:
        messagebox.showerror("Error", "Please enter a YouTube link")
        return
    try:
        ydl_opts = {
            'quiet': True,
        }
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(link, download=False)
            title_label.config(text=f"Title: {info['title']}")
            # Get all video formats with height
            video_formats = [f for f in info['formats'] if f.get('height')]
            if not video_formats:
                messagebox.showinfo("Info", "No video streams available for this video.")
                return
            # Get unique heights and sort them
            heights = sorted(set(f['height'] for f in video_formats))
            resolutions = [str(h) + 'p' for h in heights]
            # Add "Best quality" at the beginning
            resolutions.insert(0, "Best quality")
            resolution_combo['values'] = resolutions
            if resolutions:
                resolution_combo.current(0)  # Select "Best quality" by default
    except Exception as e:
        messagebox.showerror("Error", str(e))

def progress_hook(status):
    if status['status'] == 'downloading':
        percent_str = status.get('_percent_str', '0.0%')
        try:
            percent = float(percent_str.replace('%', ''))
            progress_bar['value'] = percent
            root.update_idletasks()
        except ValueError:
            pass  # In case percent_str is not a number

def stop_download():
    global ydl
    if ydl:
        ydl.terminate()
        status_label.config(text="Status: Stopping...")

def download_video():
    global ydl, download_path
    selected = resolution_combo.get()
    if not selected:
        messagebox.showerror("Error", "Please select a resolution")
        return
    if not download_path:
        messagebox.showerror("Error", "Please select a download path")
        return
    link = link_entry.get()
    if selected == "Best quality":
        format_str = "bestvideo+bestaudio"
    else:
        # Extract height from selected, e.g., "1080p" -> 1080
        height = int(selected[:-1])
        format_str = f"bestvideo[height<={height}]+bestaudio"
    ydl_opts = {
        'format': format_str,
        'outtmpl': os.path.join(download_path, '%(title)s.%(ext)s'),
        'quiet': True,
        'progress_hooks': [progress_hook],
    }
    ydl = YoutubeDL(ydl_opts)
    stop_button.config(state="normal")
    status_label.config(text="Status: Downloading...")
    try:
        ydl.download([link])
        messagebox.showinfo("Success", "Download completed")
    except Exception as e:
        messagebox.showerror("Error", str(e))
    finally:
        stop_button.config(state="disabled")
        progress_bar['value'] = 0
        status_label.config(text="Status: Ready")

# Create the main window
root = tk.Tk()
root.title("YouTube Video Downloader")

# Widgets
link_label = tk.Label(root, text="Enter YouTube link:")
link_label.pack()
link_entry = tk.Entry(root, width=50)
link_entry.pack()

fetch_button = tk.Button(root, text="Fetch Metadata", command=fetch_metadata)
fetch_button.pack()

title_label = tk.Label(root, text="Title: ")
title_label.pack()

resolution_label = tk.Label(root, text="Select Resolution:")
resolution_label.pack()
resolution_combo = ttk.Combobox(root)
resolution_combo.pack()

path_label = tk.Label(root, text="Download Path: Not selected")
path_label.pack()
path_button = tk.Button(root, text="Choose Download Path", command=choose_download_path)
path_button.pack()

download_button = tk.Button(root, text="Download", command=download_video)
download_button.pack()

stop_button = tk.Button(root, text="Stop Download", command=stop_download, state="disabled")
stop_button.pack()

progress_bar = ttk.Progressbar(root, orient="horizontal", length=200, mode="determinate")
progress_bar.pack()

status_label = tk.Label(root, text="Status: Ready")
status_label.pack()

# Start the Tkinter main loop
root.mainloop()