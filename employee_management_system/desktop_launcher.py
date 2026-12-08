"""Windows desktop launcher for Employee Management System."""
import threading
import time
import urllib.request
import tkinter as tk
from tkinter import messagebox

import webview
from app import app, init_db

HOST = "127.0.0.1"
PORT = 5055
URL = f"http://{HOST}:{PORT}"


def start_server():
    app.run(host=HOST, port=PORT, debug=False, use_reloader=False, threaded=True)


def wait_until_ready(timeout=25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(URL, timeout=1) as response:
                if response.status < 500:
                    return True
        except Exception:
            time.sleep(0.35)
    return False


def show_error(title, message):
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror(title, message)
    root.destroy()


def main():
    init_db()
    threading.Thread(target=start_server, daemon=True).start()
    if not wait_until_ready():
        show_error(
            "Employee Management System",
            "The local application server did not start.\n\n"
            "Close any other running copy and try again. If the problem continues, "
            "contact your system administrator."
        )
        return
    webview.create_window(
        "Employee Management System",
        URL,
        width=1360,
        height=900,
        min_size=(1000, 650),
        text_select=True,
    )
    webview.start()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        show_error("Employee Management System", f"The desktop application could not open.\n\n{exc}")
