import tkinter as tk
from tkinter import ttk

root = tk.Tk()
root.title("Dosya Çakışması - Çözüm")
root.geometry("750x430")
root.resizable(False, False)

# Üst bilgi
info_frame = ttk.Frame(root)
info_frame.pack(fill="x", padx=10, pady=10)
ttk.Label(info_frame, text="⚠️ Bazı dosyalar hedef konumda zaten var. Hangileri değiştirilsin?",
          font=("Arial", 10, "bold")).pack(anchor="w")

# Treeview - dosya listesi
tree_frame = ttk.Frame(root)
tree_frame.pack(fill="both", expand=True, padx=10, pady=5)

columns = ("Dosya Adı", "Yerel Boyut", "Uzak Boyut", "Yerel Tarih", "Uzak Tarih")
tree = ttk.Treeview(tree_frame, columns=columns, height=10, show="headings")

for col in columns:
    tree.heading(col, text=col)
    if col == "Dosya Adı":
        tree.column(col, width=200)
    else:
        tree.column(col, width=130)

# Örnek veriler
data = [
    ("image.png", "2.5 MB", "2.5 MB", "15.12.2026", "10.12.2026"),
    ("config.txt", "15 KB", "12 KB", "20.12.2026", "18.12.2026"),
    ("video.mp4", "450 MB", "450 MB", "08.12.2026", "08.12.2026"),
    ("data.json", "5 MB", "3 MB", "19.12.2026", "15.12.2026"),
]

selected_rows = {}

def on_row_click(event):
    item = tree.selection()[0] if tree.selection() else None
    if item:
        idx = tree.index(item)
        selected_rows[idx] = not selected_rows.get(idx, False)
        update_tree_colors()

def update_tree_colors():
    for idx, item in enumerate(tree.get_children()):
        if selected_rows.get(idx, False):
            tree.item(item, tags=("selected",))
        else:
            tree.item(item, tags=(""))
    tree.tag_configure("selected", background="#b3d9ff")

def select_all():
    for idx in selected_rows.keys():
        selected_rows[idx] = True
    update_tree_colors()

def deselect_all():
    for idx in selected_rows.keys():
        selected_rows[idx] = False
    update_tree_colors()

for idx, item in enumerate(data):
    tree.insert("", "end", values=item)
    selected_rows[idx] = False

tree.bind("<Button-1>", on_row_click)

scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
tree.configure(yscroll=scrollbar.set)
scrollbar.pack(side="right", fill="y")
tree.pack(fill="both", expand=True)

# Seçim seçenekleri
options_frame = ttk.LabelFrame(root, text="Karşılaştırma Kriterleri", padding=10)
options_frame.pack(fill="x", padx=10, pady=5)

check_var1 = tk.BooleanVar(value=True)
check_var2 = tk.BooleanVar(value=False)

ttk.Checkbutton(options_frame, text="📏 Boyutu Farklı Olanları Kontrol Et",
                variable=check_var1).pack(anchor="w", pady=2)
ttk.Checkbutton(options_frame, text="📅 Değiştirilme Tarihi Farklı Olanları Kontrol Et",
                variable=check_var2).pack(anchor="w", pady=2)

# Butonlar
button_frame = ttk.Frame(root)
button_frame.pack(fill="x", padx=10, pady=10)

# Sol taraf butonları
left_buttons = ttk.Frame(button_frame)
left_buttons.pack(side="left")

ttk.Button(left_buttons, text="☑️ Tümünü Seç", command=select_all).pack(side="left", padx=3)
ttk.Button(left_buttons, text="☐ Hiçbirini Seçme", command=deselect_all).pack(side="left", padx=3)

# Sağ taraf butonları
right_buttons = ttk.Frame(button_frame)
right_buttons.pack(side="right")

ttk.Button(right_buttons, text="✓ Seçilileri Yükle").pack(side="left", padx=3)
ttk.Button(right_buttons, text="⏭️ Sonrakine Geç").pack(side="left", padx=3)
ttk.Button(right_buttons, text="⏭️⏭️ Tümünü Geç").pack(side="left", padx=3)
ttk.Button(right_buttons, text="✕ İptal").pack(side="left", padx=3)

root.mainloop()
