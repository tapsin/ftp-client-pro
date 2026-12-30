"""Check manual upload selection without connecting to an FTP server."""
import tkinter as tk
import unittest

from ftp_client import UploadDialog


class TestManualUpload(unittest.TestCase):
    def test_manual_choice_overrides_size(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.attributes("-alpha", 0)
        rows = [dict(target=f"/site/{i}", local_size=1, remote_size=1,
                     status=status, date_diff=False)
                for i, status in enumerate(["Eşit boyut", "Yeni", "Eşit boyut", "Farklı"])]
        dialog = UploadDialog(root, rows)
        dialog.dialog.attributes("-alpha", 0)
        root.update()
        self.assertEqual(dialog.keys, {"1", "3"})
        dialog.manual()
        self.assertFalse(dialog.size.get() or dialog.date.get())
        self.assertFalse(dialog.keys)
        for i in [0, 2, 3, 3]:
            x, y, _, _ = dialog.tree.bbox(str(i), "#1")
            dialog.tree.event_generate("<Button-1>", x=x+5, y=y+5)
            root.update()
        self.assertEqual(dialog.tree.set("0", "Seç"), "☑")
        self.assertEqual(dialog.tree.set("3", "Seç"), "☐")
        dialog.apply()
        self.assertEqual(dialog.result, {"/site/0", "/site/2"})
