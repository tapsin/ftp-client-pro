import tkinter as tk
from tkinter import ttk, messagebox, filedialog, scrolledtext
import ftplib
import os
import sys
import sqlite3
from pathlib import Path
from threading import Thread
from datetime import datetime
import stat
from collections import deque
import json
import urllib.request
import webbrowser
import shutil
import tempfile
import subprocess

APP_VERSION = "1.0.17"

try:
    from tkinterdnd2 import DND_FILES, ACTION_COPY, Tk as TkDND
    HAS_DND = True
except ImportError:
    HAS_DND = False
    TkDND = None

try:
    from pystray import Icon, Menu, MenuItem
    from PIL import Image
    HAS_TRAY = True
except ImportError:
    HAS_TRAY = False

# Determine app directory - use sys.executable parent for bundled exe
if getattr(sys, 'frozen', False):
    # Running as bundled exe
    APP_DIR = Path(sys.executable).parent
else:
    # Running as script
    APP_DIR = Path(__file__).parent

DB_PATH = APP_DIR / "ftp_connections.db"

class ConflictDialog:
    def __init__(self, parent, conflicts):
        self.conflicts = conflicts  # List of dicts: {name, local_size, remote_size, local_date, remote_date}
        self.selected = {c['name']: False for c in conflicts}
        self.result = None

        self.dialog = tk.Toplevel(parent)
        self.dialog.title("Dosya Çakışması - Çözüm")
        self.dialog.geometry("750x430")
        self.dialog.resizable(False, False)
        self.dialog.grab_set()

        self.setup_ui()

    def setup_ui(self):
        # Info
        info_frame = ttk.Frame(self.dialog)
        info_frame.pack(fill="x", padx=10, pady=10)
        ttk.Label(info_frame, text="⚠️ Bazı dosyalar hedef konumda zaten var. Hangileri değiştirilsin?",
                  font=("Arial", 10, "bold")).pack(anchor="w")

        # Tree
        tree_frame = ttk.Frame(self.dialog)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=5)

        columns = ("Dosya Adı", "Yerel Boyut", "Uzak Boyut", "Yerel Tarih", "Uzak Tarih")
        self.tree = ttk.Treeview(tree_frame, columns=columns, height=10, show="headings")

        for col in columns:
            self.tree.heading(col, text=col)
            if col == "Dosya Adı":
                self.tree.column(col, width=200)
            else:
                self.tree.column(col, width=130)

        for idx, conflict in enumerate(self.conflicts):
            self.tree.insert("", "end", iid=idx, values=(
                conflict['name'],
                conflict.get('local_size', 'N/A'),
                conflict.get('remote_size', 'N/A'),
                conflict.get('local_date', 'N/A'),
                conflict.get('remote_date', 'N/A')
            ))

        self.tree.bind("<Button-1>", self.on_row_click)

        scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscroll=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

        # Options
        options_frame = ttk.LabelFrame(self.dialog, text="Karşılaştırma Kriterleri", padding=10)
        options_frame.pack(fill="x", padx=10, pady=5)

        self.check_size = tk.BooleanVar(value=True)
        self.check_date = tk.BooleanVar(value=False)

        ttk.Checkbutton(options_frame, text="📏 Boyutu Farklı Olanları Kontrol Et",
                        variable=self.check_size).pack(anchor="w", pady=2)
        ttk.Checkbutton(options_frame, text="📅 Değiştirilme Tarihi Farklı Olanları Kontrol Et",
                        variable=self.check_date).pack(anchor="w", pady=2)

        # Buttons
        button_frame = ttk.Frame(self.dialog)
        button_frame.pack(fill="x", padx=10, pady=10)

        left_buttons = ttk.Frame(button_frame)
        left_buttons.pack(side="left")

        ttk.Button(left_buttons, text="☑️ Tümünü Seç", command=self.select_all).pack(side="left", padx=3)
        ttk.Button(left_buttons, text="☐ Hiçbirini Seçme", command=self.deselect_all).pack(side="left", padx=3)

        right_buttons = ttk.Frame(button_frame)
        right_buttons.pack(side="right")

        ttk.Button(right_buttons, text="✓ Seçilileri Yükle", command=self.apply_selected).pack(side="left", padx=3)
        ttk.Button(right_buttons, text="⏭️ Sonrakine Geç", command=self.skip_next).pack(side="left", padx=3)
        ttk.Button(right_buttons, text="⏭️⏭️ Tümünü Geç", command=self.skip_all).pack(side="left", padx=3)
        ttk.Button(right_buttons, text="✕ İptal", command=self.cancel).pack(side="left", padx=3)

    def on_row_click(self, event):
        item = self.tree.selection()[0] if self.tree.selection() else None
        if item:
            idx = int(item)
            filename = self.conflicts[idx]['name']
            self.selected[filename] = not self.selected.get(filename, False)
            self.update_tree_colors()

    def update_tree_colors(self):
        for idx, conflict in enumerate(self.conflicts):
            if self.selected.get(conflict['name'], False):
                self.tree.item(idx, tags=("selected",))
            else:
                self.tree.item(idx, tags=(""))
        self.tree.tag_configure("selected", background="#b3d9ff")

    def select_all(self):
        for name in self.selected:
            self.selected[name] = True
        self.update_tree_colors()

    def deselect_all(self):
        for name in self.selected:
            self.selected[name] = False
        self.update_tree_colors()

    def apply_selected(self):
        self.result = {name: selected for name, selected in self.selected.items() if selected}
        self.dialog.destroy()

    def skip_next(self):
        self.result = {}
        self.dialog.destroy()

    def skip_all(self):
        self.result = None
        self.dialog.destroy()

    def cancel(self):
        self.result = False
        self.dialog.destroy()

class FTPClient:
    def __init__(self, root):
        self.root = root
        self.root.title(f"FTP Client Pro v{APP_VERSION}")

        # Set window icon using APP_DIR (reliable for bundled exe)
        # Try owl_icon.ico first (baykus), fallback to icon.ico
        icon_ico = APP_DIR / "owl_icon.ico"
        if not icon_ico.exists():
            icon_ico = APP_DIR / "icon.ico"
        icon_png = APP_DIR / "icon.png"

        if icon_ico.exists():
            try:
                self.root.iconbitmap(default=str(icon_ico))
            except:
                pass
        elif icon_png.exists():
            try:
                icon = tk.PhotoImage(file=str(icon_png))
                self.root.iconphoto(False, icon)
            except:
                pass

        self.root.geometry("1400x900")
        self.ftp = None
        self.local_path = Path.home()
        self.remote_path = "/"
        self.transfer_queue = deque()

        # For sorting and filtering
        self.local_files_data = []
        self.ftp_files_data = []
        self.local_sort_column = "#0"
        self.local_sort_reverse = False
        self.ftp_sort_column = "#0"
        self.ftp_sort_reverse = False
        self.local_filter = ""
        self.ftp_filter = ""

        self.init_db()
        self.setup_ui()
        self.setup_drag_drop()
        self.setup_keyboard_shortcuts()
        self.center_window()
        self.check_for_updates()
        self.setup_tray()

    def setup_tray(self):
        if not HAS_TRAY:
            return

        icon_path = Path(__file__).parent / "icon.png"
        if not icon_path.exists():
            return

        try:
            img = Image.open(str(icon_path))
            menu = Menu(
                MenuItem("Aç", self.on_tray_open),
                MenuItem("Kapat", self.on_tray_quit)
            )
            self.tray_icon = Icon("FTP Client Pro", img, menu=menu)
            Thread(target=self.tray_icon.run, daemon=True).start()
        except:
            pass

    def on_tray_open(self):
        self.root.deiconify()
        self.root.lift()

    def on_tray_quit(self):
        self.root.quit()

    def setup_keyboard_shortcuts(self):
        # Ctrl+V - paste files from clipboard
        self.root.bind('<Control-v>', self.on_paste_files)
        self.log("✓ Keyboard shortcuts: Ctrl+V = paste file from clipboard")

    def on_paste_files(self, event=None):
        try:
            if not self.ftp:
                messagebox.showwarning("Uyarı", "FTP'ye bağlanmadınız")
                return

            import subprocess
            # Windows clipboard'dan dosya path'ini oku
            result = subprocess.run(['powershell', '-Command',
                '(Get-Clipboard) -join "`n"'],
                capture_output=True, text=True, timeout=2)

            if result.stdout:
                filepaths = result.stdout.strip().split('\n')
                self.log(f"📋 Clipboard paste: {len(filepaths)} file(s)")

                for filepath in filepaths:
                    filepath = filepath.strip()
                    if filepath and Path(filepath).exists() and Path(filepath).is_file():
                        self.log(f"⬆️ Uploading from clipboard: {Path(filepath).name}")
                        self.upload_from_path(filepath)
                    elif filepath:
                        self.log(f"⚠️ File not found: {filepath}")
        except subprocess.TimeoutExpired:
            self.log("✗ Clipboard read timeout")
        except Exception as e:
            self.log(f"✗ Paste error: {str(e)}")

    def setup_drag_drop(self):
        if not HAS_DND:
            self.log("⚠️ tkinterdnd2 not available - drag-drop disabled")
            return

        try:
            # Drop targets only - simpler and more reliable
            self.ftp_tree.drop_target_register(DND_FILES)
            self.ftp_tree.dnd_bind('<<Drop>>', self.on_drop_to_ftp)
            self.log("✓ FTP tree drag-drop registered")

            self.local_tree.drop_target_register(DND_FILES)
            self.local_tree.dnd_bind('<<Drop>>', self.on_drop_to_local)
            self.log("✓ Local tree drag-drop registered")

            self.root.drop_target_register(DND_FILES)
            self.root.dnd_bind('<<Drop>>', self.on_drop_to_window)
            self.log("✓ Window drag-drop registered")
        except Exception as e:
            self.log(f"✗ Drag-drop error: {str(e)}")

    def on_drop_to_ftp(self, event):
        try:
            # Files dropped to FTP tree = upload (from desktop to FTP server)
            if not self.ftp:
                messagebox.showwarning("Uyarı", "FTP'ye bağlanmadınız")
                return

            self.log(f"📥 Drop event: {event.data}")
            files = self.parse_drop_files(event.data)
            self.log(f"📥 Parsed files: {files}")

            for filepath in files:
                if Path(filepath).exists() and Path(filepath).is_file():
                    self.log(f"⬆️ Uploading: {filepath}")
                    self.upload_from_path(filepath)
        except Exception as e:
            self.log(f"✗ Drop error: {str(e)}")

    def on_drop_to_local(self, event):
        try:
            # Files dropped to local tree = navigate or show info
            self.log(f"📂 Local drop: {event.data}")
            files = self.parse_drop_files(event.data)
            if files:
                filepath = files[0]
                if Path(filepath).exists():
                    if Path(filepath).is_dir():
                        self.navigate_local(filepath)
                    else:
                        self.log(f"📄 Dosya: {Path(filepath).name}")
        except Exception as e:
            self.log(f"✗ Local drop error: {str(e)}")

    def on_drop_to_window(self, event):
        try:
            # Files dropped anywhere = auto-upload to FTP
            if not self.ftp:
                self.log("⚠️ FTP'ye bağlanmadınız")
                return

            self.log(f"📥 Window drop: {event.data}")
            files = self.parse_drop_files(event.data)
            self.log(f"📥 Parsed: {files}")

            for filepath in files:
                if Path(filepath).exists() and Path(filepath).is_file():
                    self.log(f"⬆️ Auto-upload: {filepath}")
                    self.upload_from_path(filepath)
        except Exception as e:
            self.log(f"✗ Window drop error: {str(e)}")

    def parse_drop_files(self, data):
        # Parse dropped files from tkinterdnd2 format
        files = []
        if not data:
            return files

        if isinstance(data, str):
            # Windows format: {file1} {file2} or file1 file2 or file1\nfile2
            # Try to handle various formats
            data_str = str(data).strip()

            # Handle brace format: {file1} {file2}
            if '{' in data_str:
                import re
                files = re.findall(r'\{([^}]+)\}', data_str)
            # Handle space-separated with quotes
            elif '"' in data_str:
                import shlex
                try:
                    files = shlex.split(data_str)
                except:
                    files = [data_str]
            # Handle newline-separated
            elif '\n' in data_str or '\r' in data_str:
                files = [f.strip() for f in data_str.split('\n') if f.strip()]
            # Handle space-separated
            else:
                files = [f.strip() for f in data_str.split() if f.strip()]

        # Validate files exist
        return [f for f in files if f]

    def upload_from_path(self, filepath):
        path = Path(filepath)
        if not path.exists() or not path.is_file():
            return

        self.check_remote_conflict(path.name, str(path))

    def center_window(self):
        self.root.update_idletasks()
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        win_width = 1400
        win_height = 900
        x = (screen_width - win_width) // 2
        y = (screen_height - win_height) // 2
        self.root.geometry(f"{win_width}x{win_height}+{x}+{y}")

    def center_dialog(self, dialog, width, height):
        dialog.update_idletasks()
        parent_x = self.root.winfo_x()
        parent_y = self.root.winfo_y()
        parent_width = self.root.winfo_width()
        parent_height = self.root.winfo_height()
        x = parent_x + (parent_width - width) // 2
        y = parent_y + (parent_height - height) // 2
        dialog.geometry(f"{width}x{height}+{x}+{y}")

    def init_db(self):
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute('''CREATE TABLE IF NOT EXISTS ftp_connections
                     (id INTEGER PRIMARY KEY, name TEXT UNIQUE, host TEXT, port INTEGER,
                      username TEXT, password TEXT, created_at TIMESTAMP)''')
        conn.commit()
        conn.close()

    def setup_ui(self):
        # Top Connection Frame
        top_frame = ttk.Frame(self.root)
        top_frame.pack(fill="x", padx=10, pady=10)

        # Logo on the left (ilrehberim icon 60x60)
        logo_path = Path(__file__).parent / "ilrehberim-icon250x250.png"
        self.logo_image = None
        logo_loaded = False

        if logo_path.exists():
            try:
                from PIL import ImageTk as PIL_ImageTk
                from PIL import Image as PIL_Image
                pil_img = PIL_Image.open(str(logo_path))
                pil_img = pil_img.resize((60, 60), PIL_Image.Resampling.LANCZOS)
                self.logo_image = PIL_ImageTk.PhotoImage(pil_img)
                logo_label = tk.Label(top_frame, image=self.logo_image, border=0)
                logo_label.pack(side="left", padx=5)
                logo_loaded = True
            except:
                pass

        if not logo_loaded:
            tk.Label(top_frame, text="📁", font=("Arial", 20), width=4).pack(side="left", padx=5)

        # Right frame with label, dropdown, and buttons
        right_frame = ttk.Frame(top_frame)
        right_frame.pack(side="right", padx=5)

        ttk.Label(right_frame, text="Bağlantılar:").pack(side="left", padx=5)

        self.conn_combo = ttk.Combobox(right_frame, width=20, state="readonly")
        self.conn_combo.pack(side="left", padx=5)
        self.conn_combo.bind("<<ComboboxSelected>>", self.on_connection_selected)

        # Connection Buttons
        ttk.Button(right_frame, text="➕ Yeni Bağlantı", command=self.add_connection).pack(side="left", padx=2)
        ttk.Button(right_frame, text="✏️ Düzenle", command=self.edit_connection).pack(side="left", padx=2)
        ttk.Button(right_frame, text="🗑️ Sil", command=self.delete_connection).pack(side="left", padx=2)
        ttk.Button(right_frame, text="🔗 Bağlan", command=self.connect).pack(side="left", padx=2)
        ttk.Button(right_frame, text="🔌 Kes", command=self.disconnect).pack(side="left", padx=2)

        self.status_label = ttk.Label(self.root, text="Bağlı değil", relief="sunken")
        self.status_label.pack(fill="x", padx=10, pady=2)

        # Main Content
        main_frame = ttk.Frame(self.root)
        main_frame.pack(fill="both", expand=True, padx=10, pady=10)

        # LEFT PANEL - Local Files
        left_frame = ttk.LabelFrame(main_frame, text="📁 Yerel Dosyalar", padding=5)
        left_frame.pack(side="left", fill="both", expand=True, padx=5)

        # Local Path Navigation
        path_nav = ttk.Frame(left_frame)
        path_nav.pack(fill="x", pady=5)

        ttk.Button(path_nav, text="⬆️ Yukarı", command=self.go_up_local, width=8).pack(side="left", padx=2)
        ttk.Button(path_nav, text="🏠 Home", command=self.go_home_local, width=8).pack(side="left", padx=2)
        ttk.Button(path_nav, text="...", width=3, command=self.browse_local).pack(side="left")

        self.local_path_var = tk.StringVar(value=str(self.local_path))
        self.local_path_entry = ttk.Entry(path_nav, textvariable=self.local_path_var)
        self.local_path_entry.pack(side="left", fill="x", expand=True, padx=5)
        self.local_path_entry.bind("<Return>", lambda e: self.navigate_local(self.local_path_var.get()))

        # Local Filter
        filter_frame = ttk.Frame(left_frame)
        filter_frame.pack(fill="x", pady=5)
        ttk.Label(filter_frame, text="🔍 Filtrele:").pack(side="left", padx=5)
        self.local_filter_var = tk.StringVar()
        self.local_filter_var.trace_add("write", self.on_local_filter_change)
        ttk.Entry(filter_frame, textvariable=self.local_filter_var, width=30).pack(side="left", fill="x", expand=True, padx=5)

        # Local File List (with columns)
        list_frame = ttk.Frame(left_frame)
        list_frame.pack(fill="both", expand=True, pady=5)

        self.local_tree = ttk.Treeview(list_frame, columns=("Size", "Modified", "Perms"), height=15)
        self.local_tree.heading("#0", text="Adı")
        self.local_tree.heading("Size", text="Boyut")
        self.local_tree.heading("Modified", text="Değişme Tarihi")
        self.local_tree.heading("Perms", text="Yetki")

        self.local_tree.column("#0", width=150)
        self.local_tree.column("Size", width=100)
        self.local_tree.column("Modified", width=140)
        self.local_tree.column("Perms", width=130)

        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.local_tree.yview)
        self.local_tree.config(yscrollcommand=scrollbar.set)

        self.local_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Bind heading clicks for sorting
        self.local_tree.heading("#0", command=lambda: self.sort_local_tree("#0"))
        self.local_tree.heading("Size", command=lambda: self.sort_local_tree("Size"))
        self.local_tree.heading("Modified", command=lambda: self.sort_local_tree("Modified"))
        self.local_tree.heading("Perms", command=lambda: self.sort_local_tree("Perms"))

        self.local_tree.bind("<Double-1>", self.on_local_double_click)
        self.local_tree.bind("<Button-3>", self.on_local_right_click)

        # Local Queue/Log
        queue_frame = ttk.LabelFrame(left_frame, text="⬆️ Yükleme Sırası", padding=5)
        queue_frame.pack(fill="x", pady=5)

        self.local_queue_text = tk.Listbox(queue_frame, height=4)
        self.local_queue_text.pack(fill="both", expand=True)

        # RIGHT PANEL - FTP Files
        right_frame = ttk.LabelFrame(main_frame, text="☁️ FTP Dosyaları", padding=5)
        right_frame.pack(side="right", fill="both", expand=True, padx=5)

        # FTP Path Navigation
        ftp_nav = ttk.Frame(right_frame)
        ftp_nav.pack(fill="x", pady=5)

        ttk.Button(ftp_nav, text="⬆️ Yukarı", command=self.go_up_ftp, width=8).pack(side="left", padx=2)
        ttk.Button(ftp_nav, text="🏠 Home", command=self.go_home_ftp, width=8).pack(side="left", padx=2)
        ttk.Button(ftp_nav, text="🔄 Yenile", command=self.refresh_ftp_files, width=8).pack(side="left", padx=2)

        self.ftp_path_var = tk.StringVar(value="/")
        self.ftp_path_entry = ttk.Entry(ftp_nav, textvariable=self.ftp_path_var)
        self.ftp_path_entry.pack(side="left", fill="x", expand=True, padx=5)
        self.ftp_path_entry.bind("<Return>", lambda e: self.navigate_ftp(self.ftp_path_var.get()))

        # FTP Filter
        ftp_filter_frame = ttk.Frame(right_frame)
        ftp_filter_frame.pack(fill="x", pady=5)
        ttk.Label(ftp_filter_frame, text="🔍 Filtrele:").pack(side="left", padx=5)
        self.ftp_filter_var = tk.StringVar()
        self.ftp_filter_var.trace_add("write", self.on_ftp_filter_change)
        ttk.Entry(ftp_filter_frame, textvariable=self.ftp_filter_var, width=30).pack(side="left", fill="x", expand=True, padx=5)

        # FTP File List
        ftp_list_frame = ttk.Frame(right_frame)
        ftp_list_frame.pack(fill="both", expand=True, pady=5)

        self.ftp_tree = ttk.Treeview(ftp_list_frame, columns=("Size", "Modified", "Perms"), height=15)
        self.ftp_tree.heading("#0", text="Adı")
        self.ftp_tree.heading("Size", text="Boyut")
        self.ftp_tree.heading("Modified", text="Değişme Tarihi")
        self.ftp_tree.heading("Perms", text="Yetki")

        self.ftp_tree.column("#0", width=150)
        self.ftp_tree.column("Size", width=100)
        self.ftp_tree.column("Modified", width=140)
        self.ftp_tree.column("Perms", width=130)

        ftp_scrollbar = ttk.Scrollbar(ftp_list_frame, orient="vertical", command=self.ftp_tree.yview)
        self.ftp_tree.config(yscrollcommand=ftp_scrollbar.set)

        self.ftp_tree.pack(side="left", fill="both", expand=True)
        ftp_scrollbar.pack(side="right", fill="y")

        # Bind heading clicks for sorting
        self.ftp_tree.heading("#0", command=lambda: self.sort_ftp_tree("#0"))
        self.ftp_tree.heading("Size", command=lambda: self.sort_ftp_tree("Size"))
        self.ftp_tree.heading("Modified", command=lambda: self.sort_ftp_tree("Modified"))
        self.ftp_tree.heading("Perms", command=lambda: self.sort_ftp_tree("Perms"))

        self.ftp_tree.bind("<Double-1>", self.on_ftp_double_click)
        self.ftp_tree.bind("<Button-3>", self.on_ftp_right_click)

        # FTP Log
        log_frame = ttk.LabelFrame(right_frame, text="📋 Loglar", padding=5)
        log_frame.pack(fill="x", pady=5)

        self.log_text = scrolledtext.ScrolledText(log_frame, height=4, state="disabled")
        self.log_text.pack(fill="both", expand=True)

        # Bottom Buttons
        btn_frame = ttk.Frame(self.root)
        btn_frame.pack(fill="x", padx=10, pady=10)

        ttk.Button(btn_frame, text="⬇️ İndir", command=self.download).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="⬆️ Yükle", command=self.upload).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="🗑️ Sil", command=self.delete_remote).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="📁 Yeni Klasör", command=self.create_folder).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="🧪 Test Yetki", command=lambda: self.change_permissions("test_file.txt")).pack(side="left", padx=5)

        self.progress_var = tk.DoubleVar()
        self.progress_bar = ttk.Progressbar(btn_frame, variable=self.progress_var, maximum=100)
        self.progress_bar.pack(side="left", fill="x", expand=True, padx=20)

        ttk.Button(btn_frame, text="❌ Çıkış", command=self.root.quit).pack(side="right", padx=5)

        # Refresh local files
        self.refresh_local_files()
        self.load_connections()

    def sort_local_tree(self, col):
        # Toggle sort direction
        if self.local_sort_column == col:
            self.local_sort_reverse = not self.local_sort_reverse
        else:
            self.local_sort_column = col
            self.local_sort_reverse = False

        # Sort data
        if col == "#0":
            # Sort by filename (index 0)
            self.local_files_data.sort(key=lambda x: x[0].lower().replace("📁 ", "").replace("📄 ", ""), reverse=self.local_sort_reverse)
        elif col == "Size":
            # Sort by size (index 1) - special handling for empty size
            self.local_files_data.sort(key=lambda x: (x[1] == "", x[1]), reverse=self.local_sort_reverse)
        elif col == "Modified":
            # Sort by modified date (index 2)
            self.local_files_data.sort(key=lambda x: x[2], reverse=self.local_sort_reverse)
        elif col == "Perms":
            # Sort by permissions (index 3)
            self.local_files_data.sort(key=lambda x: x[3], reverse=self.local_sort_reverse)

        # Rebuild tree
        self.rebuild_local_tree()

    def sort_ftp_tree(self, col):
        # Toggle sort direction
        if self.ftp_sort_column == col:
            self.ftp_sort_reverse = not self.ftp_sort_reverse
        else:
            self.ftp_sort_column = col
            self.ftp_sort_reverse = False

        # Sort data
        if col == "#0":
            # Sort by filename (index 0)
            self.ftp_files_data.sort(key=lambda x: x[0].lower().replace("📁 ", "").replace("📄 ", ""), reverse=self.ftp_sort_reverse)
        elif col == "Size":
            # Sort by size (index 1) - special handling for empty size
            self.ftp_files_data.sort(key=lambda x: (x[1] == "", x[1]), reverse=self.ftp_sort_reverse)
        elif col == "Modified":
            # Sort by modified date (index 2)
            self.ftp_files_data.sort(key=lambda x: x[2], reverse=self.ftp_sort_reverse)
        elif col == "Perms":
            # Sort by permissions (index 3)
            self.ftp_files_data.sort(key=lambda x: x[3], reverse=self.ftp_sort_reverse)

        # Rebuild tree
        self.rebuild_ftp_tree()

    def on_local_filter_change(self, var_name, index, mode):
        self.local_filter = self.local_filter_var.get().lower()
        self.rebuild_local_tree()

    def on_ftp_filter_change(self, var_name, index, mode):
        self.ftp_filter = self.ftp_filter_var.get().lower()
        self.rebuild_ftp_tree()

    def rebuild_local_tree(self):
        self.local_tree.delete(*self.local_tree.get_children())

        # Always add parent directory ".."
        self.local_tree.insert("", "end", text="📁 ..", values=("", "", ""))

        # Filter and display
        for item in self.local_files_data:
            name = item[0]
            # Check if name matches filter
            if self.local_filter and self.local_filter not in name.lower():
                continue
            self.local_tree.insert("", "end", text=name, values=(item[1], item[2], item[3]))

    def rebuild_ftp_tree(self):
        self.ftp_tree.delete(*self.ftp_tree.get_children())

        # Add parent directory ".." if not in root
        if self.remote_path != "/":
            self.ftp_tree.insert("", "end", text="📁 ..", values=("", "", ""))

        # Filter and display
        for item in self.ftp_files_data:
            name = item[0]
            # Check if name matches filter
            if self.ftp_filter and self.ftp_filter not in name.lower():
                continue
            self.ftp_tree.insert("", "end", text=name, values=(item[1], item[2], item[3]))

    def check_for_updates(self):
        def check():
            try:
                url = "https://api.github.com/repos/tapsin/ftp-client-pro/releases/latest"
                with urllib.request.urlopen(url, timeout=5) as response:
                    data = json.loads(response.read().decode())
                    latest_version = data.get('tag_name', '').replace('v', '')

                    # Semantic version comparison (not string comparison)
                    def parse_version(v):
                        try:
                            return tuple(map(int, v.split('.')))
                        except:
                            return (0, 0, 0)

                    if latest_version and parse_version(latest_version) > parse_version(APP_VERSION):
                        download_url = data.get('assets', [{}])[0].get('browser_download_url', '')
                        if download_url:
                            # Schedule GUI update in main thread
                            self.root.after(0, self.on_update_available, latest_version, download_url, data.get('html_url', ''))
            except Exception as e:
                # Silent fail but log error for debugging
                pass

        # Check in background
        Thread(target=check, daemon=True).start()

    def on_update_available(self, new_version, download_url, release_url):
        try:
            result = messagebox.askyesno(
                "Yeni Version Mevcut",
                f"FTP Client Pro {new_version} versiyonu mevcut.\n\n"
                f"Şu anda: v{APP_VERSION}\n\n"
                f"Otomatik güncelle ve yeniden başlat?"
            )
            if result:
                # Schedule download_and_update in main thread after messagebox closes
                self.root.after(100, self.download_and_update, download_url)
        except Exception as e:
            messagebox.showerror("Hata", f"Güncelleme başlatma hatası: {str(e)}")

    def download_and_update(self, download_url):
        import time
        log_file = Path.home() / "ftp_update.log"

        def write_log(msg):
            try:
                with open(log_file, 'a', encoding='utf-8') as f:
                    f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
            except:
                pass

        try:
            write_log("=== UPDATE START ===")
            write_log(f"Download URL: {download_url}")
            temp_dir = Path(tempfile.gettempdir()) / "ftp_client_update"
            temp_dir.mkdir(exist_ok=True)
            temp_exe = temp_dir / "ftp_client_new.exe"
            write_log(f"Temp dir: {temp_dir}")

            # Download new EXE
            write_log("Downloading new version...")
            messagebox.showinfo("Güncelleme", "Yeni version indiriliyor...")
            urllib.request.urlretrieve(download_url, str(temp_exe))
            write_log(f"Download completed. File exists: {temp_exe.exists()}")

            if not temp_exe.exists():
                write_log("ERROR: Download failed")
                messagebox.showerror("Hata", "İndirme başarısız oldu")
                return

            # Download icon files from release
            icon_files = ["icon.ico", "icon.png", "ilrehberim-icon.png", "ilrehberim-icon250x250.png"]
            release_base = download_url.rsplit('/', 1)[0]
            write_log(f"Downloading icons from: {release_base}")
            for icon_file in icon_files:
                try:
                    icon_url = f"{release_base}/{icon_file}"
                    urllib.request.urlretrieve(icon_url, str(temp_dir / icon_file))
                    write_log(f"Icon downloaded: {icon_file}")
                except Exception as e:
                    write_log(f"Icon download failed: {icon_file} - {str(e)}")

            # Get app directory
            current_exe = Path(sys.executable) if getattr(sys, 'frozen', False) else Path(__file__).parent / "ftp_client.exe"
            current_app_dir = current_exe.parent
            write_log(f"Current exe: {current_exe}")
            write_log(f"App dir: {current_app_dir}")

            # Show progress
            messagebox.showinfo("Güncelleme", "Güncelleme tamamlandı. Uygulama yeniden başlatılacak...")
            write_log("Restart dialog shown")

            # Close GUI
            self.root.withdraw()
            self.root.destroy()
            write_log("GUI closed")

            # Perform update in main process
            time.sleep(3)
            write_log("After 3-second wait")

            # Kill any remaining ftp_client processes
            write_log("Killing existing processes...")
            for i in range(10):
                result = os.system("taskkill /IM ftp_client.exe /F /T 2>nul")
                write_log(f"Kill attempt {i+1}: result={result}")
                time.sleep(2)

            # Copy new exe with retries
            write_log(f"Copying exe: {temp_exe} -> {current_exe}")
            max_retries = 5
            for attempt in range(max_retries):
                try:
                    shutil.copy2(str(temp_exe), str(current_exe))
                    write_log(f"Exe copied successfully (attempt {attempt+1})")
                    break
                except Exception as e:
                    write_log(f"Copy failed (attempt {attempt+1}): {str(e)}")
                    if attempt < max_retries - 1:
                        time.sleep(1)

            # Copy icon files
            write_log("Copying icon files...")
            for icon_file in icon_files:
                src = temp_dir / icon_file
                dst = current_app_dir / icon_file
                if src.exists():
                    try:
                        shutil.copy2(str(src), str(dst))
                        write_log(f"Icon copied: {icon_file}")
                    except Exception as e:
                        write_log(f"Icon copy failed: {icon_file} - {str(e)}")

            time.sleep(1)
            write_log("Starting new exe...")

            # Start new exe with proper cwd and environment
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            proc = subprocess.Popen(
                str(current_exe),
                cwd=str(current_app_dir),
                startupinfo=startupinfo,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
            )
            write_log(f"New process started: PID={proc.pid}")

            # Cleanup temp dir
            time.sleep(2)
            shutil.rmtree(str(temp_dir), ignore_errors=True)
            write_log("Temp dir cleaned")
            write_log("=== UPDATE SUCCESS ===")

            # Exit using os._exit to bypass Tkinter
            import os as os_module
            os_module._exit(0)

        except Exception as e:
            write_log(f"ERROR: {str(e)}")
            import traceback
            write_log(f"Traceback: {traceback.format_exc()}")
            try:
                messagebox.showerror("Hata", f"Güncelleme hatası: {str(e)}\n\nLog: {log_file}")
            except:
                pass

    def perform_update(self, temp_exe, temp_dir, current_exe, current_app_dir):
        try:
            import time

            # Wait for file handles to release
            time.sleep(3)

            # Kill any remaining ftp_client processes
            for _ in range(5):
                os.system("taskkill /IM ftp_client.exe /F 2>nul")
                time.sleep(1)

            # Copy new exe with retries
            max_retries = 5
            for attempt in range(max_retries):
                try:
                    shutil.copy2(str(temp_exe), str(current_exe))
                    break
                except:
                    if attempt < max_retries - 1:
                        time.sleep(1)
                    else:
                        pass

            # Copy icon files
            icon_files = ["icon.ico", "icon.png", "ilrehberim-icon.png", "ilrehberim-icon250x250.png"]
            for icon_file in icon_files:
                src = temp_dir / icon_file
                dst = current_app_dir / icon_file
                if src.exists():
                    try:
                        shutil.copy2(str(src), str(dst))
                    except:
                        pass

            time.sleep(1)

            # Start new exe with proper cwd and environment
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            subprocess.Popen(
                str(current_exe),
                cwd=str(current_app_dir),
                startupinfo=startupinfo,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
            )

            # Cleanup temp dir
            time.sleep(2)
            shutil.rmtree(str(temp_dir), ignore_errors=True)

            # Exit current process
            import sys
            sys.exit(0)

        except:
            import sys
            sys.exit(1)

    def log(self, message):
        self.log_text.config(state="normal")
        self.log_text.insert("end", f"[{datetime.now().strftime('%H:%M:%S')}] {message}\n")
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    def add_to_queue(self, item):
        self.local_queue_text.insert("end", item)

    def load_connections(self):
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT name FROM ftp_connections ORDER BY created_at DESC")
        connections = [row[0] for row in c.fetchall()]
        conn.close()

        self.conn_combo['values'] = connections
        if connections:
            self.conn_combo.current(0)

    def add_connection(self):
        self.show_connection_dialog()

    def edit_connection(self):
        name = self.conn_combo.get()
        if not name:
            messagebox.showwarning("Uyarı", "Düzenlemek için bağlantı seçiniz")
            return

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT host, port, username, password FROM ftp_connections WHERE name = ?", (name,))
        result = c.fetchone()
        conn.close()

        if result:
            host, port, user, pwd = result
            self.show_connection_dialog(name, host, port, user, pwd, is_edit=True)

    def show_connection_dialog(self, name="", host="", port=21, user="", pwd="", is_edit=False):
        dialog = tk.Toplevel(self.root)
        dialog.title("FTP Bağlantısı" + (" Düzenle" if is_edit else ""))
        dialog.geometry("500x320")
        self.center_dialog(dialog, 500, 320)
        dialog.grab_set()

        # Main content frame
        content_frame = ttk.Frame(dialog, padding=15)
        content_frame.pack(fill="both", expand=True)

        ttk.Label(content_frame, text="Bağlantı Adı:").grid(row=0, column=0, sticky="w", pady=8)
        name_entry = ttk.Entry(content_frame, width=35)
        name_entry.insert(0, name)
        name_entry.grid(row=0, column=1, sticky="ew", pady=8, padx=10)
        if is_edit:
            name_entry.config(state="readonly")

        ttk.Label(content_frame, text="Host:").grid(row=1, column=0, sticky="w", pady=8)
        host_entry = ttk.Entry(content_frame, width=35)
        host_entry.insert(0, host)
        host_entry.grid(row=1, column=1, sticky="ew", pady=8, padx=10)

        ttk.Label(content_frame, text="Port:").grid(row=2, column=0, sticky="w", pady=8)
        port_entry = ttk.Entry(content_frame, width=35)
        port_entry.insert(0, str(port))
        port_entry.grid(row=2, column=1, sticky="ew", pady=8, padx=10)

        ttk.Label(content_frame, text="Kullanıcı:").grid(row=3, column=0, sticky="w", pady=8)
        user_entry = ttk.Entry(content_frame, width=35)
        user_entry.insert(0, user)
        user_entry.grid(row=3, column=1, sticky="ew", pady=8, padx=10)

        ttk.Label(content_frame, text="Şifre:").grid(row=4, column=0, sticky="w", pady=8)
        pass_entry = ttk.Entry(content_frame, width=35, show="*")
        pass_entry.insert(0, pwd)
        pass_entry.grid(row=4, column=1, sticky="ew", pady=8, padx=10)

        content_frame.columnconfigure(1, weight=1)

        def save():
            name_val = name_entry.get()
            host_val = host_entry.get()
            port_val = port_entry.get()
            user_val = user_entry.get()
            pwd_val = pass_entry.get()

            if not all([name_val, host_val, user_val]):
                messagebox.showwarning("Uyarı", "Tüm alanları doldurunuz")
                return

            try:
                conn = sqlite3.connect(DB_PATH)
                c = conn.cursor()

                if is_edit:
                    c.execute("UPDATE ftp_connections SET host = ?, port = ?, username = ?, password = ? WHERE name = ?",
                             (host_val, int(port_val), user_val, pwd_val, name_val))
                else:
                    c.execute("INSERT INTO ftp_connections (name, host, port, username, password, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                             (name_val, host_val, int(port_val), user_val, pwd_val, datetime.now()))
                conn.commit()
                conn.close()
                self.load_connections()
                dialog.destroy()
                action = "Güncellendi" if is_edit else "Kaydedildi"
                messagebox.showinfo("Başarı", f"'{name_val}' bağlantısı {action}")
            except sqlite3.IntegrityError:
                messagebox.showerror("Hata", "Bu adda bağlantı zaten var")
            except Exception as e:
                messagebox.showerror("Hata", str(e))

        # Buttons frame
        btn_frame = ttk.Frame(dialog)
        btn_frame.pack(padx=15, pady=15, fill="both", expand=True)

        ttk.Button(btn_frame, text="✓ Kaydet", command=save).pack(side="left", padx=5, fill="both", expand=True)
        ttk.Button(btn_frame, text="✗ İptal", command=dialog.destroy).pack(side="left", padx=5, fill="both", expand=True)

    def delete_connection(self):
        name = self.conn_combo.get()
        if not name:
            messagebox.showwarning("Uyarı", "Silmek için bağlantı seçiniz")
            return

        if messagebox.askyesno("Onayla", f"'{name}' bağlantısını silmek istiyormusunuz?"):
            conn = sqlite3.connect(DB_PATH)
            c = conn.cursor()
            c.execute("DELETE FROM ftp_connections WHERE name = ?", (name,))
            conn.commit()
            conn.close()
            self.load_connections()

    def on_connection_selected(self, event):
        pass

    def connect(self):
        name = self.conn_combo.get()
        if not name:
            messagebox.showwarning("Uyarı", "Bağlantı seçiniz")
            return

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT host, port, username, password FROM ftp_connections WHERE name = ?", (name,))
        result = c.fetchone()
        conn.close()

        if not result:
            messagebox.showerror("Hata", "Bağlantı bulunamadı")
            return

        host, port, user, pwd = result

        try:
            self.ftp = ftplib.FTP()
            self.ftp.connect(host, port)
            self.ftp.login(user, pwd)
            self.remote_path = "/"
            self.ftp_path_var.set("/")
            self.status_label.config(text=f"✓ Bağlı: {name} ({host})")
            self.log(f"✓ FTP'ye bağlanıldı: {name}")
            self.refresh_ftp_files()
        except Exception as e:
            messagebox.showerror("Hata", f"Bağlantı başarısız: {str(e)}")
            self.status_label.config(text="✗ Bağlantı başarısız")
            self.log(f"✗ Bağlantı başarısız: {str(e)}")

    def disconnect(self):
        try:
            if self.ftp:
                self.ftp.quit()
            self.ftp = None
            self.status_label.config(text="Bağlı değil")
            self.ftp_tree.delete(*self.ftp_tree.get_children())
            self.log("✓ Bağlantı kesildi")
        except:
            pass

    def get_file_perms(self, path):
        try:
            mode = path.stat().st_mode
            # Unix style permissions
            perms_str = stat.filemode(mode)[1:]  # Skip first char (file type)
            # Octal representation
            octal = oct(stat.S_IMODE(mode))[2:].zfill(3)
            return f"{perms_str} {octal}"
        except:
            return "---------- 644"

    def perms_to_octal(self, perms_str):
        try:
            # Convert unix perms string like "drwxr-xr-x" to octal like "755"
            if len(perms_str) < 10:
                return "755"
            # Skip first char (file type d/-)
            mode_str = perms_str[1:]  # rwxr-xr-x

            octal = ""
            for i in range(0, 9, 3):
                group = mode_str[i:i+3]  # rwx, r-x, r-x
                val = 0
                if 'r' in group:
                    val += 4
                if 'w' in group:
                    val += 2
                if 'x' in group:
                    val += 1
                octal += str(val)

            return octal if octal else "755"
        except:
            return "755"

    def refresh_local_files(self):
        self.local_files_data = []
        self.local_filter = ""
        self.local_filter_var.set("")

        try:
            path = Path(self.local_path_var.get())
            if not path.exists():
                return

            for item in sorted(path.iterdir()):
                try:
                    if item.is_dir():
                        name = "📁 " + item.name
                        size = ""
                    else:
                        name = "📄 " + item.name
                        size = f"{item.stat().st_size / 1024:.1f} KB"

                    mtime = datetime.fromtimestamp(item.stat().st_mtime).strftime("%d.%m.%Y %H:%M")
                    perms = self.get_file_perms(item)

                    self.local_files_data.append((name, size, mtime, perms))
                except:
                    pass
        except:
            pass

        # Rebuild tree display
        self.rebuild_local_tree()

    def on_local_double_click(self, event):
        item = self.local_tree.selection()
        if not item:
            return

        name = self.local_tree.item(item, "text").replace("📁 ", "").replace("📄 ", "").strip()

        if name == "..":
            self.go_up_local()
        else:
            path = Path(self.local_path_var.get()) / name
            if path.is_dir():
                self.navigate_local(str(path))

    def on_local_right_click(self, event):
        item = self.local_tree.selection()
        if not item:
            return

        name = self.local_tree.item(item, "text").strip()
        if name == "📁 ..":
            return

        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="📤 Yükle", command=lambda: self.upload_selected_local())
        menu.add_separator()
        menu.add_command(label="🔍 Özellikler", command=lambda: self.show_properties(True))

        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def upload_selected_local(self):
        if not self.ftp:
            messagebox.showwarning("Uyarı", "FTP'ye bağlanmadınız")
            return

        selected_item = self.local_tree.selection()
        if not selected_item:
            messagebox.showwarning("Uyarı", "Dosya seçiniz")
            return

        filename_display = self.local_tree.item(selected_item, "text")
        filename_clean = filename_display.replace("📁 ", "").replace("📄 ", "").strip()
        current_path = self.local_path_var.get()
        filepath = str(Path(current_path) / filename_clean)

        if not Path(filepath).exists():
            messagebox.showerror("Hata", "Dosya bulunamadı")
            return

        filename = Path(filepath).name

        # Check for conflicts
        self.check_remote_conflict(filename, filepath)

    def navigate_local(self, path):
        try:
            p = Path(path)
            if p.exists() and p.is_dir():
                self.local_path = p
                self.local_path_var.set(str(p))
                self.refresh_local_files()
        except:
            messagebox.showerror("Hata", "Klasör açılamadı")

    def go_up_local(self):
        parent = self.local_path.parent
        if parent != self.local_path:
            self.navigate_local(str(parent))

    def go_home_local(self):
        self.navigate_local(str(Path.home()))

    def browse_local(self):
        folder = filedialog.askdirectory()
        if folder:
            self.navigate_local(folder)

    def refresh_ftp_files(self):
        if not self.ftp:
            messagebox.showwarning("Uyarı", "FTP'ye bağlanmadınız")
            return

        self.ftp_files_data = []
        self.ftp_filter = ""
        self.ftp_filter_var.set("")

        try:
            self.ftp.cwd(self.ftp_path_var.get())
            self.remote_path = self.ftp_path_var.get()

            try:
                listing = []
                try:
                    # Try LIST -a to include hidden files
                    self.ftp.dir('-a', listing.append)
                except:
                    # Fallback to standard LIST
                    self.ftp.dir(listing.append)

                for line in listing:
                    try:
                        parts = line.split()
                        if len(parts) >= 9:
                            # Parse FTP LIST response
                            is_dir = line[0] == 'd'
                            perms = parts[0]
                            size = parts[4]
                            month = parts[5]
                            day = parts[6]
                            time_year = parts[7]
                            filename = ' '.join(parts[8:])

                            if filename in ['.', '..']:
                                continue

                            if is_dir:
                                name = "📁 " + filename
                                size_display = ""
                            else:
                                name = "📄 " + filename
                                try:
                                    size_display = f"{int(size) / 1024:.1f} KB"
                                except:
                                    size_display = size

                            # Simple date parsing
                            date_str = f"{day}.{month} {time_year}"
                            # Convert unix perms to octal
                            octal = self.perms_to_octal(perms) if len(perms) >= 10 else "755"

                            self.ftp_files_data.append((name, size_display, date_str, f"{perms} {octal}"))
                    except:
                        pass
            except:
                # Fallback to NLST if MLSD not available
                files = self.ftp.nlst()
                for f in sorted(files):
                    if f not in ['.', '..']:
                        try:
                            self.ftp.cwd(self.remote_path)
                            self.ftp.cwd(f)
                            name = "📁 " + f
                            self.ftp_files_data.append((name, "", "", ""))
                            self.ftp.cwd(self.remote_path)
                        except:
                            name = "📄 " + f
                            self.ftp_files_data.append((name, "", "", ""))

            self.log(f"✓ Klasör listelendi: {self.remote_path}")
        except Exception as e:
            messagebox.showerror("Hata", f"Klasör açılamadı: {str(e)}")
            self.log(f"✗ Hata: {str(e)}")

        # Rebuild tree display
        self.rebuild_ftp_tree()

    def on_ftp_double_click(self, event):
        item = self.ftp_tree.selection()
        if not item:
            return

        name = self.ftp_tree.item(item, "text").replace("📁 ", "").replace("📄 ", "").strip()

        if name == "..":
            self.go_up_ftp()
        elif self.ftp_tree.item(item, "text").startswith("📁"):
            self.navigate_ftp(self.build_remote_path(name))

    def on_ftp_right_click(self, event):
        item = self.ftp_tree.selection()
        if not item:
            return

        name = self.ftp_tree.item(item, "text").strip()
        if name == "📁 ..":
            return

        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="📥 İndir", command=lambda: self.download_selected_ftp())
        menu.add_command(label="🗑️ Sil", command=self.delete_remote)
        menu.add_separator()
        menu.add_command(label="🔐 Yetki Değiştir", command=lambda: self.change_permissions())
        menu.add_command(label="🔍 Özellikler", command=lambda: self.show_properties(False))

        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def download_selected_ftp(self):
        if not self.ftp:
            messagebox.showwarning("Uyarı", "FTP'ye bağlanmadınız")
            return

        item = self.ftp_tree.selection()
        if not item:
            messagebox.showwarning("Uyarı", "Dosya seçiniz")
            return

        filename = self.ftp_tree.item(item, "text").replace("📁 ", "").replace("📄 ", "").strip()

        if self.ftp_tree.item(item, "text").startswith("📁"):
            messagebox.showwarning("Uyarı", "Klasörü indiremezsiniz")
            return

        # Ask for save location
        save_path = filedialog.asksaveasfilename(initialfile=filename)
        if not save_path:
            return

        # Check for local file conflict
        if Path(save_path).exists():
            local_stat = Path(save_path).stat()
            local_size = f"{local_stat.st_size / 1024:.1f} KB"
            local_date = datetime.fromtimestamp(local_stat.st_mtime).strftime("%d.%m.%Y %H:%M")

            # Get remote file info from tree
            values = self.ftp_tree.item(item, "values")
            remote_size = values[0] if len(values) > 0 else "N/A"
            remote_date = values[1] if len(values) > 1 else "N/A"

            conflicts = [{
                'name': filename,
                'local_size': local_size,
                'remote_size': remote_size,
                'local_date': local_date,
                'remote_date': remote_date
            }]

            dialog = ConflictDialog(self.root, conflicts)
            self.root.wait_window(dialog.dialog)

            if dialog.result is False:
                self.log(f"⏹️ İptal: {filename}")
                return
            elif dialog.result is None:
                self.log(f"⏭️ Atlandı: {filename}")
                return
            elif filename not in dialog.result:
                self.log(f"⏭️ Atlandı: {filename}")
                return

        self.do_download(filename, save_path)

    def navigate_ftp(self, path):
        try:
            if not self.ftp:
                return
            self.ftp.cwd(path)
            self.remote_path = path
            self.ftp_path_var.set(path)
            self.refresh_ftp_files()
        except Exception as e:
            messagebox.showerror("Hata", f"Klasör açılamadı: {str(e)}")

    def go_up_ftp(self):
        try:
            if self.remote_path == "/":
                return
            parent = self.remote_path.rsplit("/", 1)[0]
            if not parent:
                parent = "/"
            self.navigate_ftp(parent)
        except Exception as e:
            self.log(f"✗ Hata: {str(e)}")

    def go_home_ftp(self):
        try:
            self.navigate_ftp("/")
        except:
            pass

    def build_remote_path(self, folder):
        if self.remote_path.endswith("/"):
            return self.remote_path + folder
        return self.remote_path + "/" + folder

    def download(self):
        if not self.ftp:
            messagebox.showwarning("Uyarı", "FTP'ye bağlanmadınız")
            return

        item = self.ftp_tree.selection()
        if not item:
            messagebox.showwarning("Uyarı", "Dosya seçiniz")
            return

        filename = self.ftp_tree.item(item, "text").replace("📁 ", "").replace("📄 ", "").strip()

        if self.ftp_tree.item(item, "text").startswith("📁"):
            messagebox.showwarning("Uyarı", "Klasörü indiremezsiniz")
            return

        save_path = filedialog.asksaveasfilename(initialfile=filename)
        if not save_path:
            return

        # Check for local file conflict
        if Path(save_path).exists():
            local_stat = Path(save_path).stat()
            local_size = f"{local_stat.st_size / 1024:.1f} KB"
            local_date = datetime.fromtimestamp(local_stat.st_mtime).strftime("%d.%m.%Y %H:%M")

            # Get remote file info from tree
            values = self.ftp_tree.item(item, "values")
            remote_size = values[0] if len(values) > 0 else "N/A"
            remote_date = values[1] if len(values) > 1 else "N/A"

            conflicts = [{
                'name': filename,
                'local_size': local_size,
                'remote_size': remote_size,
                'local_date': local_date,
                'remote_date': remote_date
            }]

            dialog = ConflictDialog(self.root, conflicts)
            self.root.wait_window(dialog.dialog)

            if dialog.result is False:
                self.log(f"⏹️ İptal: {filename}")
                return
            elif dialog.result is None:
                self.log(f"⏭️ Atlandı: {filename}")
                return
            elif filename not in dialog.result:
                self.log(f"⏭️ Atlandı: {filename}")
                return

        self.do_download(filename, save_path)

    def do_download(self, filename, save_path):
        self.add_to_queue(f"⬇️ İndir: {filename}")

        def do_download_task():
            try:
                self.ftp.cwd(self.remote_path)
                with open(save_path, 'wb') as f:
                    self.ftp.retrbinary(f'RETR {filename}', f.write)
                self.progress_var.set(100)
                self.log(f"✓ İndirildi: {filename}")
                self.add_to_queue(f"✓ Tamamlandı: {filename}")
            except Exception as e:
                self.log(f"✗ Hata: {str(e)}")
                messagebox.showerror("Hata", f"İndirme hatası: {str(e)}")
            finally:
                self.progress_var.set(0)

        Thread(target=do_download_task, daemon=True).start()

    def upload(self):
        if not self.ftp:
            messagebox.showwarning("Uyarı", "FTP'ye bağlanmadınız")
            return

        # Try to get selected file from local tree first
        selected_item = self.local_tree.selection()
        filepath = None

        if selected_item:
            # Get selected file from tree
            filename_display = self.local_tree.item(selected_item, "text")
            # Remove emoji prefixes
            filename_clean = filename_display.replace("📁 ", "").replace("📄 ", "")
            current_path = self.local_path_var.get()
            filepath = str(Path(current_path) / filename_clean)

            # Check if it's a file (not a directory)
            if not Path(filepath).is_file():
                filepath = None

        # If no valid file selected from tree, use dialog
        if not filepath:
            filepath = filedialog.askopenfilename()
            if not filepath:
                return

        filename = Path(filepath).name

        # Check for conflicts
        self.check_remote_conflict(filename, filepath)

    def check_remote_conflict(self, filename, filepath):
        def do_check():
            try:
                self.ftp.cwd(self.remote_path)
                listing = []
                try:
                    # Try LIST -a to include hidden files
                    self.ftp.dir('-a', listing.append)
                except:
                    # Fallback to standard LIST
                    self.ftp.dir(listing.append)

                for line in listing:
                    try:
                        parts = line.split()
                        if len(parts) >= 9:
                            remote_filename = ' '.join(parts[8:])
                            if remote_filename == filename:
                                # File exists, show conflict dialog
                                local_stat = Path(filepath).stat()
                                local_size = f"{local_stat.st_size / 1024:.1f} KB"
                                local_date = datetime.fromtimestamp(local_stat.st_mtime).strftime("%d.%m.%Y %H:%M")

                                remote_size = f"{int(parts[4]) / 1024:.1f} KB" if parts[4].isdigit() else parts[4]
                                remote_date = f"{parts[6]}.{parts[5]} {parts[7]}"

                                conflicts = [{
                                    'name': filename,
                                    'local_size': local_size,
                                    'remote_size': remote_size,
                                    'local_date': local_date,
                                    'remote_date': remote_date
                                }]

                                dialog = ConflictDialog(self.root, conflicts)
                                self.root.wait_window(dialog.dialog)

                                if dialog.result is False:
                                    self.log(f"⏹️ İptal: {filename}")
                                    return
                                elif dialog.result is None:
                                    self.log(f"⏭️ Atlandı: {filename}")
                                    return
                                elif filename in dialog.result:
                                    self.do_upload(filepath, filename)
                                return
                    except:
                        pass

                # No conflict found, upload
                self.do_upload(filepath, filename)
            except Exception as e:
                self.log(f"✗ Hata: {str(e)}")

        Thread(target=do_check, daemon=True).start()

    def do_upload(self, filepath, filename):
        self.add_to_queue(f"⬆️ Yükle: {filename}")

        def do_upload_task():
            try:
                self.ftp.cwd(self.remote_path)
                with open(filepath, 'rb') as f:
                    self.ftp.storbinary(f'STOR {filename}', f)
                self.progress_var.set(100)
                self.log(f"✓ Yüklendi: {filename}")
                self.add_to_queue(f"✓ Tamamlandı: {filename}")
                self.refresh_ftp_files()
            except Exception as e:
                self.log(f"✗ Hata: {str(e)}")
                messagebox.showerror("Hata", f"Yükleme hatası: {str(e)}")
            finally:
                self.progress_var.set(0)

        Thread(target=do_upload_task, daemon=True).start()

    def delete_remote(self):
        if not self.ftp:
            messagebox.showwarning("Uyarı", "FTP'ye bağlanmadınız")
            return

        item = self.ftp_tree.selection()
        if not item:
            messagebox.showwarning("Uyarı", "Dosya seçiniz")
            return

        filename = self.ftp_tree.item(item, "text").replace("📁 ", "").replace("📄 ", "").strip()

        if not messagebox.askyesno("Onayla", f"Silmek istiyormusunuz: {filename}?"):
            return

        try:
            self.ftp.cwd(self.remote_path)
            if self.ftp_tree.item(item, "text").startswith("📁"):
                # Recursive delete for directory
                self.ftp.rmd(filename)
            else:
                self.ftp.delete(filename)
            self.log(f"✓ Silindi: {filename}")
            self.refresh_ftp_files()
        except Exception as e:
            self.log(f"✗ Hata: {str(e)}")
            messagebox.showerror("Hata", f"Silme hatası: {str(e)}")

    def create_folder(self):
        if not self.ftp:
            messagebox.showwarning("Uyarı", "FTP'ye bağlanmadınız")
            return

        dialog = tk.Toplevel(self.root)
        dialog.title("Yeni Klasör")
        dialog.geometry("300x100")
        self.center_dialog(dialog, 300, 100)
        dialog.grab_set()

        ttk.Label(dialog, text="Klasör Adı:").pack(pady=10, padx=10)
        entry = ttk.Entry(dialog, width=30)
        entry.pack(padx=10)

        def create():
            name = entry.get()
            if name:
                try:
                    self.ftp.cwd(self.remote_path)
                    self.ftp.mkd(name)
                    self.log(f"✓ Klasör oluşturuldu: {name}")
                    self.refresh_ftp_files()
                    dialog.destroy()
                except Exception as e:
                    messagebox.showerror("Hata", str(e))

        ttk.Button(dialog, text="Oluştur", command=create).pack(pady=10)

    def change_permissions(self, test_filename=None):
        if test_filename is None:
            item = self.ftp_tree.selection()
            if not item:
                return
            filename = self.ftp_tree.item(item, "text").replace("📁 ", "").replace("📄 ", "").strip()
        else:
            filename = test_filename

        dialog = tk.Toplevel(self.root)
        dialog.title("Yetki Değiştir")
        dialog.geometry("500x380")
        self.center_dialog(dialog, 500, 380)
        dialog.grab_set()

        # Title
        ttk.Label(dialog, text=f"Dosya: {filename}", font=("Arial", 10, "bold")).pack(pady=10, padx=10)

        # Octal Input Frame
        octal_frame = ttk.LabelFrame(dialog, text="Octal Yöntem (örn: 644, 755)", padding=10)
        octal_frame.pack(padx=10, pady=10, fill="x")

        octal_entry = ttk.Entry(octal_frame, width=15)
        octal_entry.insert(0, "644")
        octal_entry.pack(side="left", padx=5)
        ttk.Label(octal_frame, text="Octal değer girin").pack(side="left", padx=5)

        # Checkbox Method Frame
        check_frame = ttk.LabelFrame(dialog, text="Checkbox Yöntem", padding=10)
        check_frame.pack(padx=10, pady=10, fill="both", expand=True)

        # User permissions
        user_frame = ttk.Frame(check_frame)
        user_frame.pack(fill="x", pady=5)
        ttk.Label(user_frame, text="Kullanıcı:", width=12).pack(side="left")
        user_r = tk.BooleanVar()
        user_w = tk.BooleanVar()
        user_x = tk.BooleanVar()
        ttk.Checkbutton(user_frame, text="Oku (R)", variable=user_r).pack(side="left", padx=5)
        ttk.Checkbutton(user_frame, text="Yaz (W)", variable=user_w).pack(side="left", padx=5)
        ttk.Checkbutton(user_frame, text="Çalıştır (X)", variable=user_x).pack(side="left", padx=5)

        # Group permissions
        group_frame = ttk.Frame(check_frame)
        group_frame.pack(fill="x", pady=5)
        ttk.Label(group_frame, text="Grup:", width=12).pack(side="left")
        group_r = tk.BooleanVar()
        group_w = tk.BooleanVar()
        group_x = tk.BooleanVar()
        ttk.Checkbutton(group_frame, text="Oku (R)", variable=group_r).pack(side="left", padx=5)
        ttk.Checkbutton(group_frame, text="Yaz (W)", variable=group_w).pack(side="left", padx=5)
        ttk.Checkbutton(group_frame, text="Çalıştır (X)", variable=group_x).pack(side="left", padx=5)

        # Other permissions
        other_frame = ttk.Frame(check_frame)
        other_frame.pack(fill="x", pady=5)
        ttk.Label(other_frame, text="Diğerleri:", width=12).pack(side="left")
        other_r = tk.BooleanVar()
        other_w = tk.BooleanVar()
        other_x = tk.BooleanVar()
        ttk.Checkbutton(other_frame, text="Oku (R)", variable=other_r).pack(side="left", padx=5)
        ttk.Checkbutton(other_frame, text="Yaz (W)", variable=other_w).pack(side="left", padx=5)
        ttk.Checkbutton(other_frame, text="Çalıştır (X)", variable=other_x).pack(side="left", padx=5)

        # Recursive checkbox
        recursive_var = tk.BooleanVar()
        ttk.Checkbutton(dialog, text="📁 Alt klasörlere kadar uygula (Recursive)", variable=recursive_var).pack(padx=10, pady=5, anchor="w")

        # Buttons Frame
        btn_frame = ttk.Frame(dialog)
        btn_frame.pack(padx=10, pady=15, fill="both", expand=True)

        def get_perms_from_checkboxes():
            # Calculate octal from checkboxes
            user_val = (4 if user_r.get() else 0) + (2 if user_w.get() else 0) + (1 if user_x.get() else 0)
            group_val = (4 if group_r.get() else 0) + (2 if group_w.get() else 0) + (1 if group_x.get() else 0)
            other_val = (4 if other_r.get() else 0) + (2 if other_w.get() else 0) + (1 if other_x.get() else 0)
            return str(user_val) + str(group_val) + str(other_val)

        def change():
            # Get permissions from octal input or checkboxes
            perms = octal_entry.get().strip()

            if not perms:
                perms = get_perms_from_checkboxes()

            if not perms or len(perms) != 3 or not perms.isdigit():
                messagebox.showwarning("Uyarı", "Geçerli octal yetki girin (örn: 644, 755)")
                return

            if self.ftp:
                try:
                    self.ftp.cwd(self.remote_path)

                    if recursive_var.get():
                        self.apply_chmod_recursive(filename, perms)
                        self.log(f"✓ Yetki değiştirildi (recursive): {filename} -> {perms}")
                    else:
                        self.ftp.sendcmd(f"SITE CHMOD {perms} {filename}")
                        self.log(f"✓ Yetki değiştirildi: {filename} -> {perms}")

                    self.refresh_ftp_files()
                    dialog.destroy()
                except Exception as e:
                    messagebox.showerror("Hata", f"Yetki değiştirme hatası: {str(e)}")
            else:
                messagebox.showinfo("Test Modu", f"✓ Ayarlar Uygulanacak:\n\nDosya: {filename}\nYetki: {perms}\nRecursive: {'Evet' if recursive_var.get() else 'Hayır'}")
                dialog.destroy()

        ttk.Button(btn_frame, text="✓ Uygula", command=change).pack(side="left", padx=10, fill="both", expand=True)
        ttk.Button(btn_frame, text="✗ İptal", command=dialog.destroy).pack(side="left", padx=10, fill="both", expand=True)

    def apply_chmod_recursive(self, start_path, perms):
        """Recursively apply chmod to a directory and all contents"""
        try:
            self.ftp.cwd(self.remote_path + "/" + start_path if self.remote_path != "/" else "/" + start_path)

            # First apply chmod to the directory itself
            try:
                self.ftp.sendcmd(f"SITE CHMOD {perms} {start_path}")
            except:
                pass

            # List contents and apply to all files and subdirectories
            listing = []
            try:
                self.ftp.dir(listing.append)

                for line in listing:
                    try:
                        parts = line.split()
                        if len(parts) >= 9:
                            is_dir = line[0] == 'd'
                            filename = ' '.join(parts[8:])

                            if filename in ['.', '..']:
                                continue

                            self.ftp.sendcmd(f"SITE CHMOD {perms} {filename}")

                            # If it's a directory, recurse into it
                            if is_dir:
                                try:
                                    self.ftp.cwd(filename)
                                    self.apply_chmod_recursive(filename, perms)
                                    self.ftp.cwd("..")
                                except:
                                    pass
                    except:
                        pass
            except:
                pass

            self.ftp.cwd(self.remote_path)
        except Exception as e:
            self.log(f"✗ Recursive chmod hatası: {str(e)}")

    def show_properties(self, is_local):
        if is_local:
            item = self.local_tree.selection()
            if not item:
                return
            filename = self.local_tree.item(item, "text").replace("📁 ", "").replace("📄 ", "").strip()
            path = Path(self.local_path_var.get()) / filename

            if path.exists():
                stat_info = path.stat()
                info = f"Adı: {filename}\nYol: {path}\nBoyut: {stat_info.st_size} bytes\nDeğişme: {datetime.fromtimestamp(stat_info.st_mtime)}\nYetki: {self.get_file_perms(path)}"
                messagebox.showinfo("Özellikler", info)
        else:
            item = self.ftp_tree.selection()
            if not item:
                return
            filename = self.ftp_tree.item(item, "text").replace("📁 ", "").replace("📄 ", "").strip()
            values = self.ftp_tree.item(item, "values")
            info = f"Adı: {filename}\nBoyut: {values[0]}\nDeğişme: {values[1]}\nYetki: {values[2]}"
            messagebox.showinfo("Özellikler", info)

if __name__ == "__main__":
    if HAS_DND and TkDND:
        root = TkDND()
    else:
        root = tk.Tk()
    app = FTPClient(root)
    root.mainloop()
