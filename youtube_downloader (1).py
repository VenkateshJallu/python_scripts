import tkinter as tk
from tkinter import messagebox, ttk
from yt_dlp import YoutubeDL

# Global variable to store resolution-to-format mapping
resolution_to_format_id = {}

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
            # Filter for progressive MP4 formats (both video and audio)
            formats = [f for f in info['formats'] if f.get('ext') == 'mp4' and f.get('height') and f.get('vcodec') != 'none' and f.get('acodec') != 'none']
            if not formats:
                messagebox.showinfo("Info", "No progressive MP4 streams available for this video.")
                return
            # Create list of (resolution, format_id)
            resolution_format = [(str(f['height']) + 'p', f['format_id']) for f in formats]
            global resolution_to_format_id
            resolution_to_format_id = dict(resolution_format)
            # Populate combobox with resolutions
            resolutions = list(resolution_to_format_id.keys())
            resolution_combo['values'] = resolutions
            if resolutions:
                resolution_combo.current(0)
    except Exception as e:
        messagebox.showerror("Error", str(e))

def download_video():
    global resolution_to_format_id
    if not resolution_to_format_id:
        messagebox.showerror("Error", "Please fetch metadata first")
        return
    selected_resolution = resolution_combo.get()
    if not selected_resolution:
        messagebox.showerror("Error", "Please select a resolution")
        return
    format_id = resolution_to_format_id.get(selected_resolution)
    if not format_id:
        messagebox.showerror("Error", "Selected resolution not found")
        return
    link = link_entry.get()
    ydl_opts = {
        'format': format_id,
        'outtmpl': '%(title)s.%(ext)s',
        'quiet': True,
    }
    with YoutubeDL(ydl_opts) as ydl:
        try:
            ydl.download([link])
            messagebox.showinfo("Success", "Download completed")
        except Exception as e:
            messagebox.showerror("Error", str(e))

# Create the main window
root = tk.Tk()
root.title("YouTube Video Downloader")

# Labels and Entries
link_label = tk.Label(root, text="Enter YouTube link:")
link_label.pack()
link_entry = tk.Entry(root, width=50)
link_entry.pack()

title_label = tk.Label(root, text="Title: ")
title_label.pack()

resolution_label = tk.Label(root, text="Select Resolution:")
resolution_label.pack()
resolution_combo = ttk.Combobox(root)
resolution_combo.pack()

# Buttons
fetch_button = tk.Button(root, text="Fetch Metadata", command=fetch_metadata)
fetch_button.pack()

download_button = tk.Button(root, text="Download", command=download_video)
download_button.pack()

# Start the Tkinter main loop
root.mainloop()