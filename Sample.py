import tkinter as tk
from tkinter import ttk



window = tk.Tk()

window.geometry("750x600")
window.title("Zebra Custom CI CD Tool")

tabcontrol =ttk.Notebook(window)

tab1 =ttk.Frame(tabcontrol)
tab2 = ttk.Frame(tabcontrol)
tab3 = ttk.Frame(tabcontrol)
tab4 = ttk.Frame(tabcontrol)

tabcontrol.add(tab1,text="Gerrit",padding=5)
tabcontrol.add(tab2,text="GIT",padding=5)
tabcontrol.add(tab3,text="Aritfactory",padding=5)
tabcontrol.add(tab4,text="Jenkins",padding=5)


# Create a frame inside Tab 1
Gerrit_login_frame_in_tab1 = tk.LabelFrame(tab1, borderwidth=2,relief="groove",text="Login to Gerrit", padx=10, pady=10)
Gerrit_login_frame_in_tab1.pack(padx=5, pady=5 )

# Add some widgets to the frame in Tab 1
label = tk.Label(Gerrit_login_frame_in_tab1, text="This is inside a frame in Tab 1")
label.pack(pady=5)
button = tk.Button(Gerrit_login_frame_in_tab1, text="Click Me")
button.pack(pady=5)

tabcontrol.pack(expand=1, fill="both")



window.mainloop()