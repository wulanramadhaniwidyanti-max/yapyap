import os
import re
import json
import hashlib
import datetime
import urllib.parse
import webbrowser
import tkinter as tk
from tkinter import messagebox, font as tkfont
import customtkinter as ctk

# ----------------------------------------------------------------- penyimpanan
BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("YAPYAP_DATA", os.path.join(BASE, "data"))
os.makedirs(DATA, exist_ok=True)
USERS_FILE = os.path.join(DATA, "users.json")
HIST_FILE = os.path.join(DATA, "riwayat.json")


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def hash_pw(pw):
    return hashlib.sha256(pw.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------- tema/warna
C = dict(bg="#FBF7F2", primary="#7B6EF6", hover="#6A5DE0", peach="#FFB59A",
         mint="#9ADFC3", lav="#EFEBFF", ink="#2D2B3A", muted="#8A8799",
         white="#FFFFFF", danger="#E5566D", line="#E4DFF5", sel="#C9C2FC")
FONT = "Arial"


def pick_font():
    """Pakai Poppins jika terpasang, jika tidak Segoe UI / Arial."""
    global FONT
    fams = set(tkfont.families())
    for name in ("Poppins", "Segoe UI", "Arial", "DejaVu Sans"):
        if name in fams:
            FONT = name
            return


def F(size=13, bold=False):
    return ctk.CTkFont(family=FONT, size=size, weight="bold" if bold else "normal")


# ------------------------------------------------------------------ logika hitung
def rupiah(n):
    return "Rp" + f"{int(round(n)):,}".replace(",", ".")


def bulat100(x):
    return int((x + 50) // 100 * 100)


def hitung(members, items, svc, tax, disc):
    """Hitung bagian tiap anggota.
    items : [{nama, harga, qty, owners:[...]}]
    disc  : {mode: none|umum|item, pct, max, items:[indeks]}
    """
    sub = {m: 0.0 for m in members}
    elig = {m: 0.0 for m in members}
    for i, it in enumerate(items):
        total = it["harga"] * it["qty"]
        share = total / len(it["owners"])          # item patungan dibagi rata
        for o in it["owners"]:
            sub[o] += share
            if disc["mode"] == "umum" or (disc["mode"] == "item" and i in disc["items"]):
                elig[o] += share
    base = sum(elig.values())
    d_total = base * disc["pct"] / 100 if disc["mode"] != "none" else 0.0
    if disc.get("max"):
        d_total = min(d_total, disc["max"])         # batas maksimal diskon
    rows = {}
    for m in members:
        d = d_total * elig[m] / base if base > 0 else 0.0   # diskon proporsional
        after = sub[m] - d
        s = after * svc / 100
        t = (after + s) * tax / 100
        net = after + s + t
        rows[m] = dict(subtotal=sub[m], diskon=d, service=s, pajak=t,
                       net=net, bayar=bulat100(net))
    return rows


def ket_transfer(rec):
    """Keterangan transfer otomatis: Transfer ke [nama] [bank/e-wallet] [nomor]."""
    p = rec.get("pay") or {}
    bagian = ["Transfer ke", rec.get("payer", ""), p.get("nama", ""), p.get("nomor", "")]
    return " ".join(x for x in bagian if x)


def norm_wa(s):
    """Normalisasi nomor WhatsApp ke format 62xxx. '' = kosong, None = tidak valid."""
    s = re.sub(r"[\s\-().]", "", s or "")
    if s.startswith("+"):
        s = s[1:]
    if not s:
        return ""
    if not s.isdigit() or not 8 <= len(s) <= 15:
        return None
    return "62" + s[1:] if s.startswith("0") else s


def migrate_user(u):
    """Pastikan struktur akun terbaru: rekening/e-wallet melekat pada tiap anggota."""
    ang = u.setdefault("anggota", [])
    for a in ang:
        a.setdefault("wa", "")
        a.setdefault("metode", [])
    lama = u.pop("metode", [])                      # format lama: daftar rekening milik pengguna
    if lama:
        own = next((a for a in ang if a["nama"].lower() == u.get("nama", "").lower()), None)
        if own is None:
            own = dict(nama=u.get("nama", ""), wa="", metode=[])
            ang.append(own)
        for m in lama:
            own["metode"].append(dict(jenis="E-Wallet" if m.get("jenis") == "E-Wallet" else "Rekening",
                                      nama=m["nama"], nomor=m["nomor"]))
    return u


def option(parent, var, values, command=None):
    return ctk.CTkOptionMenu(parent, variable=var, values=values, command=command, height=38,
                             corner_radius=12, fg_color=C["lav"], button_color=C["primary"],
                             button_hover_color=C["hover"], text_color=C["ink"], font=F(13),
                             dropdown_font=F(13))


def teks_hasil(rec):
    lines = ["YAPYAP - Patungan tanpa drama", f"Sesi    : {rec['nama']}",
             f"Tanggal : {rec['tanggal']}", ""]
    if rec["mode"] == "ditalangi":
        lines.append(f"{rec['payer']} menalangi seluruh tagihan.")
        lines.append(ket_transfer(rec) + ":")
        for m, r in rec["rows"].items():
            if m != rec["payer"]:
                lines.append(f"- {m}: {rupiah(r['bayar'])}")
    else:
        lines.append("Bagian masing-masing:")
        for m, r in rec["rows"].items():
            lines.append(f"- {m}: {rupiah(r['bayar'])}")
    lines += ["", f"Total: {rupiah(rec['total'])}"]
    return "\n".join(lines)


# --------------------------------------------------------------- komponen kecil
def entry(parent, ph="", show=None, width=None):
    kw = dict(placeholder_text=ph, height=40, corner_radius=12, fg_color=C["lav"],
              border_width=0, text_color=C["ink"], placeholder_text_color=C["muted"],
              font=F(13), show=show)
    if width:
        kw["width"] = width
    return ctk.CTkEntry(parent, **kw)


def button(parent, text, cmd, kind="primary", width=None, height=40):
    colors = dict(primary=(C["primary"], C["hover"], "white"),
                  mint=(C["mint"], "#84CFB0", C["ink"]),
                  peach=(C["peach"], "#F5A084", C["ink"]),
                  soft=(C["lav"], "#E2DCFF", C["primary"]),
                  danger=("#FDE7EB", "#FAD3DB", C["danger"]))[kind]
    kw = dict(text=text, command=cmd, height=height, corner_radius=12,
              fg_color=colors[0], hover_color=colors[1], text_color=colors[2], font=F(13, True))
    if width:
        kw["width"] = width
    return ctk.CTkButton(parent, **kw)


def label(parent, text, size=13, bold=False, color=None, **kw):
    return ctk.CTkLabel(parent, text=text, font=F(size, bold), text_color=color or C["ink"], **kw)


def card(parent, **kw):
    kw.setdefault("fg_color", C["white"])
    kw.setdefault("corner_radius", 20)
    return ctk.CTkFrame(parent, **kw)


def logo(parent, bg, scale=1.0):
    w, h = int(90 * scale), int(64 * scale)
    cv = tk.Canvas(parent, width=w, height=h, bg=bg, highlightthickness=0)
    s = scale
    cv.create_oval(4 * s, 4 * s, 56 * s, 48 * s, fill=C["primary"], outline="")
    cv.create_polygon(14 * s, 40 * s, 12 * s, 58 * s, 30 * s, 46 * s, fill=C["primary"], outline="")
    cv.create_oval(34 * s, 16 * s, 86 * s, 60 * s, fill=C["peach"], outline=bg, width=int(3 * s))
    cv.create_polygon(74 * s, 52 * s, 80 * s, 64 * s, 64 * s, 58 * s, fill=C["peach"], outline="")
    return cv


def avatar(parent, nama, size=56, bg=None):
    f = ctk.CTkFrame(parent, width=size, height=size, corner_radius=size // 2,
                     fg_color=C["peach"])
    f.pack_propagate(False)
    label(f, (nama or "?")[0].upper(), size // 2, True).place(relx=.5, rely=.5, anchor="center")
    return f


def tabel_hasil(parent, rec):
    """Tabel rincian pembayaran per anggota."""
    t = ctk.CTkFrame(parent, fg_color=C["lav"], corner_radius=16)
    heads = ["Anggota", "Subtotal", "Diskon", "Service", "Pajak", "Bayar"]
    for c, h in enumerate(heads):
        label(t, h, 12, True, C["primary"]).grid(row=0, column=c, padx=12, pady=(10, 4), sticky="w")
        t.grid_columnconfigure(c, weight=1)
    r = 1
    for m, v in rec["rows"].items():
        vals = [m, rupiah(v["subtotal"]), "-" + rupiah(v["diskon"]) if v["diskon"] else "-",
                rupiah(v["service"]), rupiah(v["pajak"]), rupiah(v["bayar"])]
        for c, val in enumerate(vals):
            label(t, val, 12, c in (0, 5)).grid(row=r, column=c, padx=12, pady=4, sticky="w")
        r += 1
    label(t, "Total", 13, True, C["primary"]).grid(row=r, column=0, padx=12, pady=(6, 10), sticky="w")
    label(t, rupiah(rec["total"]), 13, True, C["primary"]).grid(row=r, column=5, padx=12, pady=(6, 10), sticky="w")
    return t


# ================================================================== HALAMAN
class PwEntry(ctk.CTkFrame):
    """Kolom kata sandi dengan ikon mata: klik = tampil, klik lagi = tersembunyi (bulat-bulat)."""

    def __init__(self, parent, ph=""):
        super().__init__(parent, fg_color="transparent")
        self.e = entry(self, ph, show="•")
        self.e.pack(fill="x")
        self.visible = False
        self.eye = tk.Canvas(self, width=30, height=20, bg=C["lav"], highlightthickness=0, cursor="hand2")
        self.eye.place(relx=1.0, x=-14, rely=0.5, anchor="e")
        self.eye.bind("<Button-1>", lambda ev: self.toggle())
        self.draw()

    def draw(self):
        cv, col = self.eye, (C["primary"] if self.visible else C["muted"])
        cv.delete("all")
        cv.create_oval(2, 4, 28, 16, outline=col, width=2)
        cv.create_oval(10, 6, 20, 14, fill=col, outline=col)
        if not self.visible:                                 # mata tercoret = tersembunyi
            cv.create_line(5, 18, 25, 2, fill=col, width=2)

    def toggle(self):
        self.visible = not self.visible
        self.e.configure(show="" if self.visible else "•")
        self.draw()

    def get(self):
        return self.e.get()

    def delete(self, *a):
        self.e.delete(*a)

    def insert(self, *a):
        self.e.insert(*a)

    def focus(self):
        self.e.focus_set()

    def bind(self, seq, cmd, add="+"):
        self.e.bind(seq, cmd)


class ResetDialog(ctk.CTkToplevel):
    """Ganti kata sandi untuk pengguna yang lupa (verifikasi dengan nama lengkap akun)."""

    def __init__(self, master, uid, on_done):
        super().__init__(master)
        self.on_done = on_done
        self.title("Ganti kata sandi - YAPYAP")
        self.geometry("420x540")
        self.configure(fg_color=C["bg"])
        self.transient(master)
        self.protocol("WM_DELETE_WINDOW", self.close)
        label(self, "Ganti kata sandi", 18, True).pack(anchor="w", padx=28, pady=(22, 2))
        label(self, "Isi data akunmu. Nama lengkap dipakai untuk memastikan ini memang akunmu.", 11,
              color=C["muted"], wraplength=360, justify="left").pack(anchor="w", padx=28, pady=(0, 12))
        self.e_id = entry(self, "E-mail / Nomor HP")
        self.e_id.pack(fill="x", padx=28, pady=4)
        self.e_id.insert(0, uid)
        self.e_nama = entry(self, "Nama lengkap saat mendaftar")
        self.e_nama.pack(fill="x", padx=28, pady=4)
        self.e_pw = PwEntry(self, "Kata sandi baru")
        self.e_pw.pack(fill="x", padx=28, pady=4)
        self.e_pw2 = PwEntry(self, "Ulangi kata sandi baru")
        self.e_pw2.pack(fill="x", padx=28, pady=4)
        self.e_pw2.bind("<Return>", lambda e: self.simpan())
        button(self, "Simpan Kata Sandi Baru", self.simpan).pack(fill="x", padx=28, pady=(16, 6))
        button(self, "Batal", self.close, "soft").pack(fill="x", padx=28)
        self.after(200, self._grab)

    def _grab(self):
        try:
            self.grab_set()
            self.focus_force()
        except tk.TclError:
            pass

    def close(self):
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()

    def simpan(self):
        uid = self.e_id.get().strip().lower()
        users = load_json(USERS_FILE, {})
        u = users.get(uid)
        if u is None:
            return messagebox.showwarning("Akun belum terdaftar",
                                          "Akun belum terdaftar, buat akun terlebih dahulu", parent=self)
        if self.e_nama.get().strip().lower() != u.get("nama", "").strip().lower():
            return messagebox.showerror("Gagal", "Nama lengkap tidak cocok dengan data akun.", parent=self)
        pw = self.e_pw.get()
        if len(pw) < 6:
            return messagebox.showwarning("Oops", "Kata sandi baru minimal 6 karakter.", parent=self)
        if pw != self.e_pw2.get():
            return messagebox.showwarning("Oops", "Kata sandi tidak sama.", parent=self)
        u["pw"] = hash_pw(pw)
        save_json(USERS_FILE, users)
        messagebox.showinfo("Berhasil", "Kata sandi berhasil diganti. Silakan masuk dengan kata sandi baru.",
                            parent=self)
        self.close()
        self.on_done(uid)


class Page(ctk.CTkFrame):
    def __init__(self, app, **kw):
        super().__init__(app, fg_color=C["bg"], corner_radius=0, **kw)
        self.app = app


# ------------------------------------------------------------------- Login
class LoginPage(Page):
    def __init__(self, app):
        super().__init__(app)
        box = card(self, width=430, height=540, corner_radius=28)
        box.pack_propagate(False)
        box.place(relx=.5, rely=.47, anchor="center")
        inner = ctk.CTkFrame(box, fg_color="transparent")
        inner.pack(fill="x", padx=40, pady=30)

        logo(inner, C["white"]).pack()
        label(inner, "YAPYAP", 28, True, C["primary"]).pack(pady=(4, 0))
        label(inner, "Patungan tanpa drama", 13, color=C["muted"]).pack(pady=(0, 14))

        self.seg = ctk.CTkSegmentedButton(
            inner, values=["Masuk", "Daftar"], command=self.switch, font=F(13, True),
            fg_color=C["lav"], selected_color=C["sel"], selected_hover_color=C["sel"],
            unselected_color=C["lav"], unselected_hover_color="#E2DCFF",
            text_color=C["ink"], height=38, corner_radius=12)
        self.seg.set("Masuk")
        self.seg.pack(fill="x", pady=(0, 14))

        self.form = ctk.CTkFrame(inner, fg_color="transparent", width=340)
        self.form.pack(fill="x")
        self.f_nama = entry(self.form, "Nama lengkap")
        self.f_id = entry(self.form, "E-mail / Nomor HP")
        self.f_pw = PwEntry(self.form, "Kata sandi")
        self.f_pw2 = PwEntry(self.form, "Ulangi kata sandi")
        self.lupa = ctk.CTkButton(self.form, text="Lupa kata sandi?", command=self.lupa_sandi, height=24,
                                  fg_color="transparent", hover_color=C["white"], text_color=C["primary"],
                                  font=F(12, True), width=130, anchor="e")
        self.btn = button(inner, "Masuk", self.submit)
        self.btn.pack(fill="x", pady=(14, 0))
        self.f_pw2.bind("<Return>", lambda e: self.submit())
        self.f_pw.bind("<Return>", lambda e: self.submit())
        self.switch("Masuk")

        label(self, "Dibuat oleh  Wulan Ramadhani Widyanti  &  Mawadda", 12,
              color=C["muted"]).place(relx=.5, rely=.95, anchor="center")

    def switch(self, mode):
        for w in (self.f_nama, self.f_id, self.f_pw, self.f_pw2, self.lupa):
            w.pack_forget()
        if mode == "Daftar":
            self.f_nama.pack(fill="x", pady=4)
        self.f_id.pack(fill="x", pady=4)
        self.f_pw.pack(fill="x", pady=4)
        if mode == "Daftar":
            self.f_pw2.pack(fill="x", pady=4)
        else:
            self.lupa.pack(anchor="e")
        self.btn.configure(text="Buat Akun" if mode == "Daftar" else "Masuk")

    def lupa_sandi(self):
        ResetDialog(self.winfo_toplevel(), self.f_id.get().strip().lower(), self.setelah_reset)

    def setelah_reset(self, uid):
        self.seg.set("Masuk")
        self.switch("Masuk")
        self.f_id.delete(0, "end")
        self.f_id.insert(0, uid)
        self.f_pw.delete(0, "end")
        self.f_pw.focus()

    def submit(self):
        users = load_json(USERS_FILE, {})
        uid, pw = self.f_id.get().strip().lower(), self.f_pw.get()
        if not uid or not pw:
            return messagebox.showwarning("Oops", "E-mail/Nomor HP dan kata sandi wajib diisi.")
        if self.seg.get() == "Daftar":
            nama = self.f_nama.get().strip()
            if not nama:
                return messagebox.showwarning("Oops", "Nama lengkap wajib diisi.")
            if len(pw) < 6:
                return messagebox.showwarning("Oops", "Kata sandi minimal 6 karakter.")
            if pw != self.f_pw2.get():
                return messagebox.showwarning("Oops", "Kata sandi tidak sama.")
            if uid in users:
                return messagebox.showwarning("Oops", "Akun sudah terdaftar. Silakan masuk.")
            users[uid] = dict(nama=nama, id=uid, umur="", alamat="", pw=hash_pw(pw),
                              anggota=[])
            save_json(USERS_FILE, users)
            messagebox.showinfo("Selamat!", "Selamat, akun Anda aktif!")
            self.app.user = users[uid]
            self.app.show(MenuPage)
        else:
            u = users.get(uid)
            if u is None:                                   # a. belum terdaftar
                messagebox.showwarning("Akun belum terdaftar",
                                       "Akun belum terdaftar, buat akun terlebih dahulu")
                self.f_pw.delete(0, "end")
                self.seg.set("Daftar")
                self.switch("Daftar")
                self.f_nama.focus()
                return
            if u.get("pw") != hash_pw(pw):                  # b. kata sandi salah
                self.f_pw.delete(0, "end")
                self.f_pw.focus()
                if messagebox.askyesno("Gagal masuk", "Kata sandi salah.\n\n"
                                                      "Lupa kata sandi? Ganti sandi sekarang?"):
                    self.lupa_sandi()
                return
            migrate_user(u)                                 # c. berhasil masuk
            self.app.user = u
            self.app.show(MenuPage)


# -------------------------------------------------------------------- Menu
class MenuPage(Page):
    def __init__(self, app):
        super().__init__(app)
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=40, pady=(30, 0))
        avatar(head, app.user["nama"], 52).pack(side="left")
        t = ctk.CTkFrame(head, fg_color="transparent")
        t.pack(side="left", padx=14)
        label(t, f"Halo, {app.user['nama'].split()[0]}!", 22, True).pack(anchor="w")
        label(t, "Mau patungan apa hari ini?", 13, color=C["muted"]).pack(anchor="w")
        logo(head, C["bg"], .6).pack(side="right")

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="both", expand=True, padx=40, pady=30)
        items = [("Profil Pengguna", "Lihat dan ubah data akun serta kata sandi.", C["peach"], ProfilePage),
                 ("Split Bill", "Bagi tagihan makan atau belanja bareng teman.", C["primary"], SplitBillPage),
                 ("Riwayat Sesi", "Buka kembali hasil pembagian tagihan sebelumnya.", C["mint"], HistoryPage)]
        for i, (judul, desk, warna, page) in enumerate(items):
            row.grid_columnconfigure(i, weight=1, uniform="m")
            k = card(row, fg_color=C["white"])
            k.grid(row=0, column=i, padx=10, sticky="nsew")
            ctk.CTkFrame(k, height=10, corner_radius=5, fg_color=warna).pack(fill="x", padx=24, pady=(24, 0))
            label(k, judul, 18, True).pack(anchor="w", padx=24, pady=(18, 4))
            label(k, desk, 12, color=C["muted"], wraplength=210, justify="left").pack(anchor="w", padx=24)
            button(k, "Buka", lambda p=page: app.show(p), "primary" if page is SplitBillPage else "soft"
                   ).pack(side="bottom", fill="x", padx=24, pady=24)
        row.grid_rowconfigure(0, weight=1)

        button(self, "Keluar Aplikasi", app.quit_app, "danger", width=200).pack(pady=(0, 26))


# ------------------------------------------------------------------ Profil
class ProfilePage(Page):
    def __init__(self, app):
        super().__init__(app)
        topbar(self, app, "Profil Pengguna")
        k = card(self)
        k.pack(padx=40, pady=10, fill="both", expand=True)
        top = ctk.CTkFrame(k, fg_color="transparent")
        top.pack(fill="x", padx=30, pady=(26, 8))
        avatar(top, app.user["nama"], 70).pack(side="left")
        t = ctk.CTkFrame(top, fg_color="transparent")
        t.pack(side="left", padx=16)
        label(t, app.user["nama"], 20, True).pack(anchor="w")
        label(t, app.user["id"], 13, color=C["muted"]).pack(anchor="w")

        self.seg = ctk.CTkSegmentedButton(
            k, values=["Lihat Data", "Ubah Data", "Ubah Password", "Riwayat Metode Pembayaran"], command=self.render,
            font=F(13, True), fg_color=C["lav"], selected_color=C["sel"],
            selected_hover_color=C["sel"], unselected_color=C["lav"],
            unselected_hover_color="#E2DCFF", text_color=C["ink"], height=38)
        self.seg.set("Lihat Data")
        self.seg.pack(padx=30, pady=8, anchor="w")
        self.body = ctk.CTkFrame(k, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=30, pady=(4, 24))
        self.render("Lihat Data")

    def render(self, mode):
        for w in self.body.winfo_children():
            w.destroy()
        u = self.app.user
        if mode == "Lihat Data":
            for lab, key in (("Nama", "nama"), ("E-mail / Nomor HP", "id"), ("Umur", "umur"), ("Alamat", "alamat")):
                r = ctk.CTkFrame(self.body, fg_color=C["lav"], corner_radius=14)
                r.pack(fill="x", pady=4)
                label(r, lab, 12, color=C["muted"], width=150, anchor="w").pack(side="left", padx=16, pady=10)
                label(r, u.get(key) or "-", 13, True).pack(side="left")
        elif mode == "Ubah Data":
            self.e = {}
            for lab, key in (("Nama", "nama"), ("Umur", "umur"), ("Alamat", "alamat")):
                label(self.body, lab, 12, color=C["muted"]).pack(anchor="w", pady=(6, 0))
                e = entry(self.body)
                e.insert(0, u.get(key, ""))
                e.pack(fill="x", pady=2)
                self.e[key] = e
            button(self.body, "Simpan Perubahan", self.save_data, width=200).pack(anchor="w", pady=14)
        elif mode == "Ubah Password":
            self.p = {}
            for lab, key in (("Kata sandi lama", "old"), ("Kata sandi baru", "new")):
                label(self.body, lab, 12, color=C["muted"]).pack(anchor="w", pady=(6, 0))
                e = entry(self.body, show="•")
                e.pack(fill="x", pady=2)
                self.p[key] = e
            button(self.body, "Perbarui Kata Sandi", self.save_pw, width=220).pack(anchor="w", pady=14)
        else:
            self.render_pay()

    def render_pay(self):
        migrate_user(self.app.user)
        label(self.body, "Semua rekening & e-wallet anggota yang pernah kamu simpan. Tambahkan lewat "
              "Split Bill › Tahap 1 (tombol “Rekening / E-Wallet” di tiap anggota).", 11,
              color=C["muted"], wraplength=760, justify="left").pack(anchor="w", pady=(0, 6))
        self.pm_list = ctk.CTkScrollableFrame(self.body, fg_color=C["lav"], corner_radius=14, height=200,
                                              label_text="Riwayat metode pembayaran", label_font=F(12, True),
                                              label_text_color=C["primary"], label_fg_color=C["lav"])
        self.pm_list.pack(fill="both", expand=True)
        self.draw_pay()

    def draw_pay(self):
        for w in self.pm_list.winfo_children():
            w.destroy()
        rows = [(a, m) for a in self.app.user["anggota"] for m in a["metode"]]
        if not rows:
            label(self.pm_list, "Belum ada rekening atau e-wallet tersimpan.", 12, color=C["muted"]).pack(pady=24)
        for a, m in rows:
            r = ctk.CTkFrame(self.pm_list, fg_color=C["white"], corner_radius=12)
            r.pack(fill="x", padx=4, pady=3)
            t = ctk.CTkFrame(r, fg_color="transparent")
            t.pack(side="left", padx=10, pady=6)
            label(t, f"{a['nama']}  •  {m['jenis']}", 13, True, anchor="w").pack(anchor="w")
            label(t, f"{m['nama']}  {m['nomor']}", 11, color=C["muted"], anchor="w").pack(anchor="w")
            button(r, "Hapus", lambda a=a, m=m: self.del_pay(a, m), "danger", width=58, height=28
                   ).pack(side="right", padx=8)

    def del_pay(self, a, m):
        if messagebox.askyesno("Hapus", f"Hapus {m['jenis']} {m['nama']} {m['nomor']} milik {a['nama']}?"):
            a["metode"].remove(m)
            self.persist()
            self.draw_pay()

    def persist(self):
        users = load_json(USERS_FILE, {})
        users[self.app.user["id"]] = self.app.user
        save_json(USERS_FILE, users)

    def save_data(self):
        nama = self.e["nama"].get().strip()
        umur = self.e["umur"].get().strip()
        if not nama:
            return messagebox.showwarning("Oops", "Nama tidak boleh kosong.")
        if umur and (not umur.isdigit() or not 5 <= int(umur) <= 100):
            return messagebox.showwarning("Oops", "Umur harus berupa angka yang wajar.")
        self.app.user.update(nama=nama, umur=umur, alamat=self.e["alamat"].get().strip())
        self.persist()
        messagebox.showinfo("Tersimpan", "Data profil berhasil diperbarui.")
        self.app.show(ProfilePage)

    def save_pw(self):
        if hash_pw(self.p["old"].get()) != self.app.user["pw"]:
            return messagebox.showerror("Gagal", "Kata sandi lama salah.")
        if len(self.p["new"].get()) < 6:
            return messagebox.showwarning("Oops", "Kata sandi baru minimal 6 karakter.")
        self.app.user["pw"] = hash_pw(self.p["new"].get())
        self.persist()
        messagebox.showinfo("Tersimpan", "Kata sandi berhasil diperbarui.")
        self.app.show(ProfilePage)


def topbar(parent, app, title):
    bar = ctk.CTkFrame(parent, fg_color="transparent")
    bar.pack(fill="x", padx=40, pady=(24, 8))
    button(bar, "‹  Menu", lambda: app.show(MenuPage), "soft", width=96, height=36).pack(side="left")
    label(bar, title, 22, True).pack(side="left", padx=16)
    return bar


# ------------------------------------------------------- Dialog rekening/e-wallet
class MetodeDialog(ctk.CTkToplevel):
    """Kelola rekening & e-wallet satu anggota (tersimpan permanen)."""

    def __init__(self, master, nama, daftar, on_close):
        super().__init__(master)
        self.daftar, self.on_close = daftar, on_close
        self.title(f"Rekening / E-Wallet - {nama}")
        self.geometry("470x560")
        self.configure(fg_color=C["bg"])
        self.transient(master.winfo_toplevel())
        self.protocol("WM_DELETE_WINDOW", self.close)
        label(self, f"Rekening & e-wallet {nama}", 17, True).pack(anchor="w", padx=24, pady=(20, 2))
        label(self, "Tersimpan permanen, jadi tidak perlu input ulang saat anggota ini menalangi lagi.",
              11, color=C["muted"], wraplength=410, justify="left").pack(anchor="w", padx=24, pady=(0, 10))
        self.seg = ctk.CTkSegmentedButton(
            self, values=["Rekening", "E-Wallet"], command=self.ganti, font=F(13, True),
            fg_color=C["lav"], selected_color=C["sel"], selected_hover_color=C["sel"],
            unselected_color=C["lav"], unselected_hover_color="#E2DCFF", text_color=C["ink"], height=38)
        self.seg.set("Rekening")
        self.seg.pack(fill="x", padx=24, pady=(0, 8))
        self.e_nama = entry(self, "Nama bank (mis. BCA, BRI, Mandiri)")
        self.e_nama.pack(fill="x", padx=24, pady=3)
        self.e_no = entry(self, "Nomor rekening")
        self.e_no.pack(fill="x", padx=24, pady=3)
        button(self, "Tambah", self.tambah, "mint").pack(fill="x", padx=24, pady=(8, 10))
        self.lst = ctk.CTkScrollableFrame(self, fg_color=C["lav"], corner_radius=14, height=190,
                                          label_text="Tersimpan", label_font=F(12, True),
                                          label_text_color=C["primary"], label_fg_color=C["lav"])
        self.lst.pack(fill="both", expand=True, padx=24)
        button(self, "Selesai", self.close, width=140).pack(pady=14)
        self.draw()
        self.after(200, self._grab)

    def _grab(self):
        try:
            self.grab_set()
            self.focus_force()
        except tk.TclError:
            pass

    def ganti(self, v):
        if v == "Rekening":
            self.e_nama.configure(placeholder_text="Nama bank (mis. BCA, BRI, Mandiri)")
            self.e_no.configure(placeholder_text="Nomor rekening")
        else:
            self.e_nama.configure(placeholder_text="Nama e-wallet (mis. GoPay, OVO, DANA)")
            self.e_no.configure(placeholder_text="Nomor e-wallet")

    def tambah(self):
        nama = self.e_nama.get().strip()
        no = re.sub(r"[\s\-]", "", self.e_no.get())
        if not nama:
            return messagebox.showwarning("Oops", "Nama bank / e-wallet wajib diisi.", parent=self)
        if not no.isdigit() or not 5 <= len(no) <= 20:
            return messagebox.showwarning("Oops", "Nomor harus berupa angka (5-20 digit).", parent=self)
        jenis = self.seg.get()
        if any(m["jenis"] == jenis and m["nama"].lower() == nama.lower() and m["nomor"] == no
               for m in self.daftar):
            return messagebox.showwarning("Oops", "Data ini sudah tersimpan.", parent=self)
        self.daftar.append(dict(jenis=jenis, nama=nama, nomor=no))
        self.e_nama.delete(0, "end")
        self.e_no.delete(0, "end")
        self.draw()

    def hapus(self, m):
        self.daftar.remove(m)
        self.draw()

    def draw(self):
        for w in self.lst.winfo_children():
            w.destroy()
        if not self.daftar:
            label(self.lst, "Belum ada rekening atau e-wallet.", 12, color=C["muted"]).pack(pady=20)
        for m in self.daftar:
            r = ctk.CTkFrame(self.lst, fg_color=C["white"], corner_radius=12)
            r.pack(fill="x", padx=4, pady=3)
            t = ctk.CTkFrame(r, fg_color="transparent")
            t.pack(side="left", padx=10, pady=6)
            label(t, f"{m['nama']}  ({m['jenis']})", 13, True, anchor="w").pack(anchor="w")
            label(t, m["nomor"], 11, color=C["muted"], anchor="w").pack(anchor="w")
            button(r, "Hapus", lambda m=m: self.hapus(m), "danger", width=58, height=28
                   ).pack(side="right", padx=8)

    def close(self):
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
        self.on_close()


# ------------------------------------------------------------- Split Bill
class SplitBillPage(Page):
    STEPS = ["Sesi & Anggota", "Item", "Service & Pajak", "Diskon & Struk", "Hasil"]

    def __init__(self, app):
        super().__init__(app)
        self.s = dict(nama="", members=[], mode="langsung", payer="", items=[],
                      svc=5.0, tax=10.0, disc=dict(mode="none", pct=0, max=0, items=[]),
                      struk=0, edit=None, wa={}, pay=None)
        topbar(self, app, "Split Bill")
        self.stepbar = ctk.CTkFrame(self, fg_color="transparent")
        self.stepbar.pack(fill="x", padx=40, pady=(0, 6))
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=40, pady=(0, 20))
        self.go(0)

    def go(self, n):
        self.step = n
        for w in self.stepbar.winfo_children():
            w.destroy()
        for i, nm in enumerate(self.STEPS):
            aktif = i == n
            pill = ctk.CTkFrame(self.stepbar, corner_radius=14, height=30,
                                fg_color=C["primary"] if aktif else (C["mint"] if i < n else C["lav"]))
            pill.pack(side="left", padx=(0, 8))
            label(pill, f"{i + 1}. {nm}", 12, True, "white" if aktif else C["ink"]).pack(padx=14, pady=4)
        for w in self.body.winfo_children():
            w.destroy()
        [self.step1, self.step2, self.step3, self.step4, self.step5][n]()

    def nav(self, parent, back, nxt, nxt_text="Lanjut"):
        r = ctk.CTkFrame(parent, fg_color="transparent")
        r.pack(side="bottom", fill="x", padx=24, pady=(0, 20))
        if back is not None:
            button(r, "Kembali", back, "soft", width=120).pack(side="left")
        button(r, nxt_text, nxt, width=150).pack(side="right")

    # ---- langkah 1
    def step1(self):
        k = card(self.body)
        k.pack(fill="both", expand=True)
        self.nav(k, None, self.val1)
        form = ctk.CTkFrame(k, fg_color="transparent")
        form.pack(fill="both", expand=True, padx=24, pady=20)
        form.grid_columnconfigure((0, 1), weight=1, uniform="a")
        form.grid_rowconfigure(0, weight=1)
        self.name_entries, self.wa_entries, self.info_lbls, self.pm_cur = [], [], [], []
        migrate_user(self.app.user)
        self.mem_metode = {a["nama"].lower(): [dict(m) for m in a["metode"]]
                           for a in self.app.user["anggota"]}

        left = ctk.CTkScrollableFrame(form, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        label(left, "Nama sesi", 12, color=C["muted"]).pack(anchor="w")
        self.e_sesi = entry(left, "mis. Makan malam Warung Bu Tini")
        self.e_sesi.pack(fill="x", pady=(2, 10))
        self.e_sesi.insert(0, self.s["nama"])
        label(left, "Jumlah anggota (minimal 2)", 12, color=C["muted"]).pack(anchor="w")
        r = ctk.CTkFrame(left, fg_color="transparent")
        r.pack(fill="x", pady=(2, 10))
        self.e_n = entry(r, "2", width=90)
        self.e_n.pack(side="left")
        self.e_n.insert(0, str(len(self.s["members"]) or ""))
        button(r, "Atur anggota", self.make_members, "mint", width=140).pack(side="left", padx=10)
        label(left, "Mode pembayaran", 12, color=C["muted"]).pack(anchor="w")
        self.seg_mode = ctk.CTkSegmentedButton(
            left, values=["Langsung", "Ditalangi"], command=lambda v: self.refresh_payer(),
            font=F(13, True), fg_color=C["lav"], selected_color=C["sel"],
            selected_hover_color=C["sel"], unselected_color=C["lav"],
            unselected_hover_color="#E2DCFF", text_color=C["ink"], height=38)
        self.seg_mode.set(self.s["mode"].capitalize())
        self.seg_mode.pack(fill="x", pady=(2, 6))
        label(left, "Langsung: tiap orang bayar bagiannya.\nDitalangi: satu orang bayar dulu, lainnya transfer.",
              11, color=C["muted"], justify="left").pack(anchor="w")
        self.payer_lbl = label(left, "Siapa yang menalangi?", 12, color=C["muted"])
        self.payer_var = ctk.StringVar(value=self.s["payer"])
        self.payer_menu = option(left, self.payer_var, [" "], lambda v: self.refresh_payer())

        self.pm_lbl = label(left, "Pembayaran ke penalang lewat", 12, color=C["muted"])
        self.pm_seg = ctk.CTkSegmentedButton(
            left, values=["Rekening", "E-Wallet"], command=lambda v: self.refresh_payer(),
            font=F(13, True), fg_color=C["lav"], selected_color=C["sel"],
            selected_hover_color=C["sel"], unselected_color=C["lav"],
            unselected_hover_color="#E2DCFF", text_color=C["ink"], height=38)
        self.pm_seg.set("Rekening")
        self.pm_var = ctk.StringVar(value="")
        self.pm_menu = option(left, self.pm_var, [" "])
        self.pm_hint = label(left, "", 11, color=C["danger"], wraplength=300, justify="left")
        p = self.s["pay"]
        if p:                                                 # pulihkan pilihan sebelumnya
            self.pm_seg.set(p.get("jenis", "Rekening"))
            self.pm_var.set(f"{p['nama']} • {p['nomor']}")

        self.right = ctk.CTkScrollableFrame(form, fg_color=C["lav"], corner_radius=16,
                                            label_text="Anggota, WhatsApp & Rekening", label_font=F(12, True),
                                            label_text_color=C["primary"], label_fg_color=C["lav"])
        self.right.grid(row=0, column=1, sticky="nsew")
        if self.s["members"]:
            self.make_members(self.s["members"], [self.s["wa"].get(m, "") for m in self.s["members"]])
        else:
            label(self.right, "Isi jumlah anggota lalu klik\n“Atur anggota”.", 12, color=C["muted"]).pack(pady=40)
        self.refresh_payer()

    def metode_text(self, nama):
        ms = self.mem_metode.get(nama.strip().lower(), [])
        rek = sum(1 for m in ms if m["jenis"] == "Rekening")
        return f"{rek} rekening • {len(ms) - rek} e-wallet"

    def refresh_counts(self):
        for cb, lb in zip(self.name_entries, self.info_lbls):
            lb.configure(text=self.metode_text(cb.get()))

    def open_metode(self, cb):
        nm = cb.get().strip()
        if not nm:
            return messagebox.showwarning("Oops", "Isi nama anggota dulu.")
        daftar = self.mem_metode.setdefault(nm.lower(), [])
        MetodeDialog(self, nm, daftar, lambda: (self.simpan_metode(nm), self.refresh_payer()))

    def simpan_metode(self, nm):
        """Simpan permanen rekening/e-wallet anggota ke users.json."""
        ang = self.app.user.setdefault("anggota", [])
        for a in ang:
            if a["nama"].lower() == nm.lower():
                break
        else:
            a = dict(nama=nm, wa="", metode=[])
            ang.append(a)
        a["metode"] = [dict(m) for m in self.mem_metode.get(nm.lower(), [])]
        self.app.save_user()

    def make_members(self, preset=None, was=None):
        if preset is None:
            try:
                n = int(self.e_n.get())
            except ValueError:
                return messagebox.showwarning("Oops", "Jumlah anggota harus berupa angka.")
            if n < 2:
                return messagebox.showerror("Jumlah tidak valid", "Minimal 2 orang.")
            if n > 12:
                return messagebox.showwarning("Oops", "Maksimal 12 anggota per sesi.")
            old = [e.get() for e in self.name_entries]
            old_w = [e.get() for e in self.wa_entries]
            preset = (old + [""] * n)[:n]
            was = (old_w + [""] * n)[:n]
        was = was or [""] * len(preset)
        for w in self.right.winfo_children():
            w.destroy()
        self.name_entries, self.wa_entries, self.info_lbls = [], [], []
        riwayat = self.app.user.get("anggota", [])
        saved = {a["nama"].lower(): a.get("wa", "") for a in riwayat}
        names = [a["nama"] for a in riwayat]
        for i, nm in enumerate(preset):                      # perulangan i = 1..n
            box = ctk.CTkFrame(self.right, fg_color="transparent")
            box.pack(fill="x", padx=6, pady=(4, 6))
            label(box, f"Anggota {i + 1}", 11, color=C["muted"]).pack(anchor="w")
            r = ctk.CTkFrame(box, fg_color="transparent")
            r.pack(fill="x")
            r.grid_columnconfigure((0, 1), weight=1, uniform="w")
            cb = ctk.CTkComboBox(r, values=names, height=40, corner_radius=12, fg_color=C["white"],
                                 border_width=0, button_color=C["primary"], button_hover_color=C["hover"],
                                 text_color=C["ink"], font=F(13), dropdown_font=F(13))
            cb.set(nm)
            cb.grid(row=0, column=0, sticky="ew", padx=(0, 4))
            wa = entry(r, "No. WhatsApp (opsional)")
            wa.configure(fg_color=C["white"])
            wa.grid(row=0, column=1, sticky="ew", padx=(4, 0))
            if was[i]:
                wa.insert(0, was[i])
            r2 = ctk.CTkFrame(box, fg_color="transparent")
            r2.pack(fill="x", pady=(4, 0))
            button(r2, "Rekening / E-Wallet", lambda cb=cb: self.open_metode(cb), "soft",
                   width=150, height=28).pack(side="left")
            info = label(r2, self.metode_text(nm), 11, color=C["muted"])
            info.pack(side="left", padx=8)

            def pick(v, wa=wa):                              # pilih dari riwayat nama
                wa.delete(0, "end")
                wa.insert(0, saved.get(v.strip().lower(), ""))
                self.refresh_payer()

            def blur(_e=None, cb=cb, wa=wa):                 # ketik nama yang pernah tersimpan
                v = saved.get(cb.get().strip().lower())
                if v and not wa.get().strip():
                    wa.insert(0, v)
                self.refresh_payer()

            cb.configure(command=pick)
            cb.bind("<FocusOut>", blur)
            self.name_entries.append(cb)
            self.wa_entries.append(wa)
            self.info_lbls.append(info)

    def refresh_payer(self):
        self.refresh_counts()
        for w in (self.payer_lbl, self.payer_menu, self.pm_lbl, self.pm_seg, self.pm_menu, self.pm_hint):
            w.pack_forget()
        if self.seg_mode.get() != "Ditalangi":
            return
        names = [e.get().strip() for e in self.name_entries if e.get().strip()] or [" "]
        self.payer_menu.configure(values=names)
        if self.payer_var.get() not in names:
            self.payer_var.set(names[0])
        self.payer_lbl.pack(anchor="w", pady=(10, 0))
        self.payer_menu.pack(fill="x", pady=2)
        self.pm_lbl.pack(anchor="w", pady=(10, 0))
        self.pm_seg.pack(fill="x", pady=2)
        payer, jenis = self.payer_var.get().strip(), self.pm_seg.get()
        self.pm_cur = [m for m in self.mem_metode.get(payer.lower(), []) if m["jenis"] == jenis]
        if self.pm_cur:
            vals = [f"{m['nama']} • {m['nomor']}" for m in self.pm_cur]
            self.pm_menu.configure(values=vals)
            if self.pm_var.get() not in vals:
                self.pm_var.set(vals[0])
            self.pm_menu.pack(fill="x", pady=2)
        else:
            self.pm_hint.configure(text=f"{payer} belum punya {jenis}. Klik tombol “Rekening / E-Wallet” "
                                        f"di baris anggotanya untuk menambah (cukup sekali).")
            self.pm_hint.pack(anchor="w", pady=4)

    def val1(self):
        self.refresh_payer()
        nama = self.e_sesi.get().strip()
        names = [e.get().strip() for e in self.name_entries]
        was = [e.get().strip() for e in self.wa_entries]
        if not nama:
            return messagebox.showwarning("Oops", "Nama sesi wajib diisi.")
        if len(names) < 2:
            return messagebox.showerror("Jumlah tidak valid", "Minimal 2 orang. Isi jumlah lalu klik “Atur anggota”.")
        if "" in names:
            return messagebox.showwarning("Oops", "Semua nama anggota wajib diisi.")
        if len({n.lower() for n in names}) != len(names):
            return messagebox.showwarning("Oops", "Nama anggota tidak boleh sama.")
        wa = {}
        for n, w in zip(names, was):
            v = norm_wa(w)
            if v is None:
                return messagebox.showwarning("Oops", f"Nomor WhatsApp {n} tidak valid. Gunakan angka, mis. 0812xxxxxxx.")
            if v:
                wa[n] = v
        mode = self.seg_mode.get().lower()
        pay = None
        if mode == "ditalangi":
            payer = self.payer_var.get().strip()
            tags = [f"{m['nama']} • {m['nomor']}" for m in self.pm_cur]
            if self.pm_var.get() not in tags:
                return messagebox.showwarning(
                    "Oops", f"{payer} belum punya {self.pm_seg.get()} tersimpan.\n"
                            "Klik “Rekening / E-Wallet” di baris anggotanya, atau pilih jenis lain.")
            m = self.pm_cur[tags.index(self.pm_var.get())]
            pay = dict(jenis=m["jenis"], nama=m["nama"], nomor=m["nomor"])
        if self.s["members"] and names != self.s["members"]:
            self.s["items"] = []                              # anggota berubah -> item direset
        ang = self.app.user.setdefault("anggota", [])         # simpan ke riwayat nama anggota
        for n in names:
            for a in ang:
                if a["nama"].lower() == n.lower():
                    a["nama"] = n
                    if n in wa:
                        a["wa"] = wa[n]
                    break
            else:
                a = dict(nama=n, wa=wa.get(n, ""), metode=[])
                ang.append(a)
            a["metode"] = [dict(m) for m in self.mem_metode.get(n.lower(), [])]
        self.app.save_user()
        self.s.update(nama=nama, members=names, mode=mode, wa=wa, pay=pay,
                      payer=self.payer_var.get().strip() if mode == "ditalangi" else "")
        self.go(1)

    # ---- langkah 2
    def step2(self):
        k = card(self.body)
        k.pack(fill="both", expand=True)
        self.nav(k, lambda: self.go(0), self.val2)
        wrap = ctk.CTkFrame(k, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=24, pady=16)
        wrap.grid_columnconfigure(0, weight=4, uniform="b")
        wrap.grid_columnconfigure(1, weight=5, uniform="b")
        wrap.grid_rowconfigure(0, weight=1)

        form = ctk.CTkFrame(wrap, fg_color="transparent")
        form.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        label(form, "Nama item", 12, color=C["muted"]).pack(anchor="w")
        self.i_nama = entry(form, "mis. Nasi goreng")
        self.i_nama.pack(fill="x", pady=(2, 6))
        r = ctk.CTkFrame(form, fg_color="transparent")
        r.pack(fill="x")
        r.grid_columnconfigure((0, 1), weight=1)
        label(r, "Harga satuan (Rp)", 12, color=C["muted"]).grid(row=0, column=0, sticky="w")
        label(r, "Jumlah", 12, color=C["muted"]).grid(row=0, column=1, sticky="w", padx=(8, 0))
        self.i_harga = entry(r, "25000")
        self.i_harga.grid(row=1, column=0, sticky="ew", pady=(2, 6))
        self.i_qty = entry(r, "1")
        self.i_qty.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=(2, 6))
        self.i_qty.insert(0, "1")

        label(form, "Dibebankan ke", 12, color=C["muted"]).pack(anchor="w")
        self.seg_own = ctk.CTkSegmentedButton(
            form, values=["Pribadi", "Dibagi bersama"], command=self.own_toggle, font=F(12, True),
            fg_color=C["lav"], selected_color=C["sel"], selected_hover_color=C["sel"],
            unselected_color=C["lav"], unselected_hover_color="#E2DCFF", text_color=C["ink"], height=36)
        self.seg_own.set("Pribadi")
        self.seg_own.pack(fill="x", pady=(2, 6))
        self.own_box = ctk.CTkFrame(form, fg_color="transparent")
        self.own_box.pack(fill="x")
        self.own_var = ctk.StringVar(value=self.s["members"][0])
        self.own_menu = ctk.CTkOptionMenu(
            self.own_box, variable=self.own_var, values=self.s["members"], height=38, corner_radius=12,
            fg_color=C["lav"], button_color=C["primary"], button_hover_color=C["hover"],
            text_color=C["ink"], font=F(13), dropdown_font=F(13))
        self.chk = []
        self.chk_frame = ctk.CTkFrame(self.own_box, fg_color=C["lav"], corner_radius=12)
        for m in self.s["members"]:
            v = ctk.BooleanVar(value=True)
            ctk.CTkCheckBox(self.chk_frame, text=m, variable=v, font=F(12), text_color=C["ink"],
                            fg_color=C["primary"], hover_color=C["hover"], checkbox_width=18,
                            checkbox_height=18).pack(anchor="w", padx=12, pady=3)
            self.chk.append((m, v))
        self.own_toggle("Pribadi")
        self.btn_add = button(form, "Tambah Item", self.add_item, "mint")
        self.btn_add.pack(fill="x", pady=(12, 0))

        side = ctk.CTkFrame(wrap, fg_color="transparent")
        side.grid(row=0, column=1, sticky="nsew")
        self.list_frame = ctk.CTkScrollableFrame(side, fg_color=C["lav"], corner_radius=16, height=170,
                                                 label_text="Daftar item", label_font=F(12, True),
                                                 label_text_color=C["primary"], label_fg_color=C["lav"])
        self.list_frame.pack(fill="both", expand=True)
        self.sum_lbl = label(side, "", 12, color=C["muted"], justify="left", anchor="w")
        self.sum_lbl.pack(fill="x", pady=(8, 0))
        self.render_items()

    def own_toggle(self, v):
        self.own_menu.pack_forget()
        self.chk_frame.pack_forget()
        if v == "Pribadi":
            self.own_menu.pack(fill="x")
        else:
            self.chk_frame.pack(fill="x")

    def add_item(self):
        nama = self.i_nama.get().strip()
        try:
            harga = float(self.i_harga.get().replace(".", "").replace(",", "."))
            qty = int(self.i_qty.get())
        except ValueError:
            return messagebox.showerror("Input tidak valid", "Harga dan jumlah harus berupa angka.")
        if not nama:
            return messagebox.showwarning("Oops", "Nama item wajib diisi.")
        if harga <= 0 or qty <= 0:
            return messagebox.showerror("Input tidak valid", "Harga dan jumlah harus lebih dari 0.")
        if self.seg_own.get() == "Pribadi":
            owners = [self.own_var.get()]
        else:
            owners = [m for m, v in self.chk if v.get()]
            if not owners:
                return messagebox.showwarning("Oops", "Pilih minimal satu anggota pembagi.")
        item = dict(nama=nama, harga=harga, qty=qty, owners=owners)
        ed = self.s["edit"]
        if ed is None:
            self.s["items"].append(item)
        else:
            self.s["items"].insert(ed, item)
            self.s["edit"] = None
            self.btn_add.configure(text="Tambah Item")
        self.i_nama.delete(0, "end")
        self.i_harga.delete(0, "end")
        self.i_qty.delete(0, "end")
        self.i_qty.insert(0, "1")
        self.render_items()

    def edit_item(self, i):
        if self.s["edit"] is not None:
            return messagebox.showinfo("Info", "Selesaikan pengeditan item yang sedang berjalan dulu.")
        it = self.s["items"].pop(i)
        self.s["edit"] = i
        for e, val in ((self.i_nama, it["nama"]), (self.i_harga, str(int(it["harga"]))), (self.i_qty, str(it["qty"]))):
            e.delete(0, "end")
            e.insert(0, val)
        if len(it["owners"]) == 1:
            self.seg_own.set("Pribadi")
            self.own_var.set(it["owners"][0])
        else:
            self.seg_own.set("Dibagi bersama")
            for m, v in self.chk:
                v.set(m in it["owners"])
        self.own_toggle(self.seg_own.get())
        self.btn_add.configure(text="Simpan Perubahan")
        self.render_items()

    def del_item(self, i):
        if messagebox.askyesno("Hapus item", f"Hapus “{self.s['items'][i]['nama']}”?"):
            self.s["items"].pop(i)
            self.render_items()

    def render_items(self):
        for w in self.list_frame.winfo_children():
            w.destroy()
        if not self.s["items"]:
            label(self.list_frame, "Belum ada item.", 12, color=C["muted"]).pack(pady=24)
        for i, it in enumerate(self.s["items"]):
            r = ctk.CTkFrame(self.list_frame, fg_color=C["white"], corner_radius=12)
            r.pack(fill="x", padx=4, pady=3)
            t = ctk.CTkFrame(r, fg_color="transparent")
            t.pack(side="left", fill="x", expand=True, padx=10, pady=6)
            label(t, f"{it['nama']}  ×{it['qty']}", 13, True, anchor="w").pack(anchor="w")
            who = it["owners"][0] if len(it["owners"]) == 1 else "Bersama: " + ", ".join(it["owners"])
            label(t, f"{rupiah(it['harga'] * it['qty'])}  •  {who}", 11, color=C["muted"], anchor="w"
                  ).pack(anchor="w")
            button(r, "Hapus", lambda i=i: self.del_item(i), "danger", width=58, height=28).pack(side="right", padx=(0, 8))
            button(r, "Edit", lambda i=i: self.edit_item(i), "soft", width=50, height=28).pack(side="right", padx=4)
        if self.s["items"]:
            sub = {m: 0.0 for m in self.s["members"]}
            for it in self.s["items"]:
                for o in it["owners"]:
                    sub[o] += it["harga"] * it["qty"] / len(it["owners"])
            txt = "Ringkasan sementara:  " + "   ".join(f"{m} {rupiah(v)}" for m, v in sub.items())
            self.sum_lbl.configure(text=txt, wraplength=420)
        else:
            self.sum_lbl.configure(text="")

    def val2(self):
        if self.s["edit"] is not None:
            return messagebox.showinfo("Info", "Simpan dulu perubahan item yang sedang diedit.")
        if not self.s["items"]:
            return messagebox.showwarning("Oops", "Tambahkan minimal satu item.")
        self.go(2)

    # ---- langkah 3
    def step3(self):
        k = card(self.body)
        k.pack(fill="both", expand=True)
        self.nav(k, lambda: self.go(1), self.val3)
        f = ctk.CTkFrame(k, fg_color="transparent")
        f.pack(fill="both", expand=True, padx=40, pady=30)
        label(f, "Service dan pajak", 18, True).pack(anchor="w")
        label(f, "Isi sesuai yang tertera di struk. Kosongkan atau isi 0 jika tidak ada.", 12,
              color=C["muted"]).pack(anchor="w", pady=(0, 16))
        label(f, "Service (%)", 12, color=C["muted"]).pack(anchor="w")
        self.e_svc = entry(f, "5", width=200)
        self.e_svc.pack(anchor="w", pady=(2, 10))
        self.e_svc.insert(0, f"{self.s['svc']:g}")
        label(f, "Pajak (%)", 12, color=C["muted"]).pack(anchor="w")
        self.e_tax = entry(f, "10", width=200)
        self.e_tax.pack(anchor="w", pady=2)
        self.e_tax.insert(0, f"{self.s['tax']:g}")

    def val3(self):
        try:
            svc = float(self.e_svc.get().replace(",", ".") or 0)
            tax = float(self.e_tax.get().replace(",", ".") or 0)
        except ValueError:
            return messagebox.showerror("Input tidak valid", "Service dan pajak harus berupa angka.")
        if not (0 <= svc <= 100 and 0 <= tax <= 100):
            return messagebox.showerror("Input tidak valid", "Persentase harus antara 0 sampai 100.")
        self.s.update(svc=svc, tax=tax)
        self.go(3)

    # ---- langkah 4
    def step4(self):
        k = card(self.body)
        k.pack(fill="both", expand=True)
        self.nav(k, lambda: self.go(2), self.val4, "Hitung")
        f = ctk.CTkFrame(k, fg_color="transparent")
        f.pack(fill="both", expand=True, padx=40, pady=22)
        f.grid_columnconfigure((0, 1), weight=1, uniform="d")
        d = self.s["disc"]

        L = ctk.CTkFrame(f, fg_color="transparent")
        L.grid(row=0, column=0, sticky="new", padx=(0, 20))
        label(L, "Diskon", 18, True).pack(anchor="w", pady=(0, 6))
        self.seg_d = ctk.CTkSegmentedButton(
            L, values=["Tidak ada", "Umum", "Per item"], command=self.disc_toggle, font=F(12, True),
            fg_color=C["lav"], selected_color=C["sel"], selected_hover_color=C["sel"],
            unselected_color=C["lav"], unselected_hover_color="#E2DCFF", text_color=C["ink"], height=36)
        self.seg_d.set({"none": "Tidak ada", "umum": "Umum", "item": "Per item"}[d["mode"]])
        self.seg_d.pack(fill="x")
        self.d_box = ctk.CTkFrame(L, fg_color="transparent")
        self.d_box.pack(fill="x", pady=8)
        label(self.d_box, "Besaran diskon (%)", 12, color=C["muted"]).pack(anchor="w")
        self.e_dp = entry(self.d_box, "mis. 20")
        self.e_dp.pack(fill="x", pady=(2, 6))
        if d["pct"]:
            self.e_dp.insert(0, f"{d['pct']:g}")
        label(self.d_box, "Batas maksimal diskon (Rp, opsional)", 12, color=C["muted"]).pack(anchor="w")
        self.e_dm = entry(self.d_box, "mis. 30000")
        self.e_dm.pack(fill="x", pady=(2, 6))
        if d["max"]:
            self.e_dm.insert(0, str(int(d["max"])))
        self.d_items = ctk.CTkScrollableFrame(self.d_box, fg_color=C["lav"], corner_radius=12, height=90,
                                              label_text="Item yang kena diskon", label_font=F(11, True),
                                              label_text_color=C["primary"], label_fg_color=C["lav"])
        self.d_chk = []
        for i, it in enumerate(self.s["items"]):
            v = ctk.BooleanVar(value=i in d["items"])
            ctk.CTkCheckBox(self.d_items, text=it["nama"], variable=v, font=F(12), text_color=C["ink"],
                            fg_color=C["primary"], hover_color=C["hover"], checkbox_width=18,
                            checkbox_height=18).pack(anchor="w", padx=8, pady=2)
            self.d_chk.append(v)

        R = ctk.CTkFrame(f, fg_color="transparent")
        R.grid(row=0, column=1, sticky="new")
        label(R, "Cek struk (opsional)", 18, True).pack(anchor="w", pady=(0, 6))
        label(R, "Masukkan total di struk asli untuk dicocokkan dengan hitungan aplikasi.", 12,
              color=C["muted"], wraplength=330, justify="left").pack(anchor="w", pady=(0, 8))
        self.e_struk = entry(R, "Total struk (Rp)")
        self.e_struk.pack(fill="x")
        if self.s["struk"]:
            self.e_struk.insert(0, str(int(self.s["struk"])))
        self.disc_toggle(self.seg_d.get())

    def disc_toggle(self, v):
        for w in (self.d_box,):
            w.pack_forget() if v == "Tidak ada" else w.pack(fill="x", pady=8)
        self.d_items.pack_forget()
        if v == "Per item":
            self.d_items.pack(fill="x", pady=4)

    def val4(self):
        mode = {"Tidak ada": "none", "Umum": "umum", "Per item": "item"}[self.seg_d.get()]
        pct, mx, idx = 0.0, 0.0, []
        if mode != "none":
            try:
                pct = float(self.e_dp.get().replace(",", "."))
                mx = float(self.e_dm.get().replace(".", "")) if self.e_dm.get().strip() else 0.0
            except ValueError:
                return messagebox.showerror("Input tidak valid", "Diskon dan batas maksimal harus berupa angka.")
            if not 0 < pct <= 100:
                return messagebox.showerror("Input tidak valid", "Diskon harus lebih dari 0 dan maksimal 100%.")
            if mode == "item":
                idx = [i for i, v in enumerate(self.d_chk) if v.get()]
                if not idx:
                    return messagebox.showwarning("Oops", "Pilih minimal satu item yang kena diskon.")
        struk = 0.0
        if self.e_struk.get().strip():
            try:
                struk = float(self.e_struk.get().replace(".", ""))
            except ValueError:
                return messagebox.showerror("Input tidak valid", "Total struk harus berupa angka.")
        self.s["disc"] = dict(mode=mode, pct=pct, max=mx, items=idx)
        self.s["struk"] = struk
        self.go(4)

    # ---- langkah 5
    def step5(self):
        s = self.s
        rows = hitung(s["members"], s["items"], s["svc"], s["tax"], s["disc"])
        rec = dict(id=datetime.datetime.now().strftime("%Y%m%d%H%M%S"), user=self.app.user["id"],
                   nama=s["nama"], tanggal=datetime.datetime.now().strftime("%d-%m-%Y %H:%M"),
                   mode=s["mode"], payer=s["payer"], members=s["members"], items=s["items"],
                   svc=s["svc"], tax=s["tax"], disc=s["disc"], struk=s["struk"], wa=s["wa"], pay=s["pay"], rows=rows,
                   total=sum(r["bayar"] for r in rows.values()))
        hist = load_json(HIST_FILE, [])                     # simpan otomatis ke riwayat
        hist.append(rec)
        save_json(HIST_FILE, hist)
        self.rec = rec

        k = card(self.body)
        k.pack(fill="both", expand=True)
        r = ctk.CTkFrame(k, fg_color="transparent")
        r.pack(side="bottom", fill="x", padx=24, pady=(0, 20))
        share_controls(r, rec)
        button(r, "Salin Teks", lambda: self.app.copy(teks_hasil(rec)), "soft", width=120).pack(side="left", padx=10)
        button(r, "Selesai", lambda: self.app.show(MenuPage), width=130).pack(side="right")
        head = ctk.CTkFrame(k, fg_color="transparent")
        head.pack(fill="x", padx=24, pady=(18, 6))
        label(head, "Beres!", 24, True, C["primary"]).pack(side="left")
        label(head, f"   {s['nama']}  •  tersimpan di Riwayat Sesi", 12, color=C["muted"]).pack(side="left")
        tabel_hasil(k, rec).pack(fill="x", padx=24, pady=6)
        info = hasil_info(rec)
        label(k, info[0], 13, True, anchor="w", justify="left", wraplength=820).pack(fill="x", padx=26, pady=(8, 0))
        if info[1]:
            label(k, info[1], 12, True, C["danger"], anchor="w", justify="left", wraplength=820
                  ).pack(fill="x", padx=26, pady=(4, 0))


def hasil_info(rec):
    """Teks ringkasan mode pembayaran + peringatan selisih struk."""
    if rec["mode"] == "ditalangi":
        tf = [f"{m} → {rupiah(v['bayar'])}" for m, v in rec["rows"].items() if m != rec["payer"]]
        a = f"{rec['payer']} menalangi tagihan. {ket_transfer(rec)}:  " + ";  ".join(tf)
    else:
        a = "Mode langsung: tiap anggota membayar bagiannya masing-masing."
    b = ""
    if rec["struk"]:
        net = sum(v["net"] for v in rec["rows"].values())
        sel = net - rec["struk"]
        if abs(sel) >= 1:
            b = (f"Peringatan: hitungan aplikasi {rupiah(net)} berbeda {rupiah(abs(sel))} "
                 f"dari total struk {rupiah(rec['struk'])}. Cek kembali item, service, pajak, dan diskon.")
        else:
            b = ""
            a += "\nTotal sesuai dengan struk."
    return a, b


def share_wa(rec, target=None):
    """Buka WhatsApp (wa.me). Jika target punya nomor, langsung ke chat orang itu."""
    num = (rec.get("wa") or {}).get(target, "") if target else ""
    webbrowser.open(f"https://wa.me/{num}?text=" + urllib.parse.quote(teks_hasil(rec)))


class KirimSemuaDialog(ctk.CTkToplevel):
    """Daftar semua anggota bernomor: kirim hasil ke tiap orang satu per satu."""

    def __init__(self, master, rec, tujuan):
        super().__init__(master)
        self.rec, self.tujuan, self.sent, self.btns = rec, tujuan, set(), {}
        self.title("Bagikan ke semua - YAPYAP")
        self.geometry(f"460x{min(250 + 64 * len(tujuan), 600)}")
        self.configure(fg_color=C["bg"])
        self.transient(master)
        label(self, "Bagikan ke semua anggota", 17, True).pack(anchor="w", padx=24, pady=(20, 2))
        label(self, "Klik Kirim untuk membuka chat WhatsApp orang tersebut, tekan kirim di WhatsApp, "
              "lalu kembali ke sini untuk orang berikutnya.", 11, color=C["muted"],
              wraplength=410, justify="left").pack(anchor="w", padx=24, pady=(0, 10))
        lst = ctk.CTkScrollableFrame(self, fg_color=C["lav"], corner_radius=14)
        lst.pack(fill="both", expand=True, padx=24)
        for nama, num in tujuan:
            r = ctk.CTkFrame(lst, fg_color=C["white"], corner_radius=12)
            r.pack(fill="x", padx=4, pady=3)
            t = ctk.CTkFrame(r, fg_color="transparent")
            t.pack(side="left", padx=10, pady=6)
            label(t, nama, 13, True, anchor="w").pack(anchor="w")
            label(t, "+" + num, 11, color=C["muted"], anchor="w").pack(anchor="w")
            b = button(r, "Kirim", lambda n=nama, x=num: self.kirim(n, x), "primary", width=110, height=32)
            b.pack(side="right", padx=8)
            self.btns[nama] = b
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=24, pady=14)
        button(bar, "Kirim ke berikutnya", self.berikutnya, "mint", width=190).pack(side="left")
        button(bar, "Tutup", self.destroy, "soft", width=100).pack(side="right")

    def kirim(self, nama, num):
        webbrowser.open(f"https://wa.me/{num}?text=" + urllib.parse.quote(teks_hasil(self.rec)))
        self.sent.add(nama)
        self.btns[nama].configure(text="Terkirim ✓", fg_color=C["mint"], hover_color="#84CFB0",
                                  text_color=C["ink"])

    def berikutnya(self):
        for nama, num in self.tujuan:
            if nama not in self.sent:
                return self.kirim(nama, num)
        messagebox.showinfo("Selesai", "Semua anggota sudah dibuka chat-nya.", parent=self)


def share_semua(rec, parent):
    """Tampilkan daftar semua anggota yang nomornya tercantum."""
    wa = rec.get("wa") or {}
    tujuan = [(m, wa[m]) for m in rec["members"] if wa.get(m)]
    if not tujuan:
        return messagebox.showinfo("Info", "Belum ada nomor WhatsApp yang tercantum.")
    KirimSemuaDialog(parent.winfo_toplevel(), rec, tujuan)


def share_controls(parent, rec, text="Bagikan ke WhatsApp", bw=190, ow=170):
    umum = "Pilih kontak sendiri"
    wa = rec.get("wa") or {}
    punya = [m for m in rec["members"] if wa.get(m)]
    semua = f"Semua ({len(punya)} nomor)"
    opts = [umum] + ([semua] if len(punya) >= 2 else []) + punya
    var = ctk.StringVar(value=umum)

    def kirim():
        v = var.get()
        if v == umum:
            share_wa(rec)
        elif v == semua:
            share_semua(rec, parent)
        else:
            share_wa(rec, v)

    button(parent, text, kirim, "mint", width=bw).pack(side="left")
    if len(opts) > 1:
        o = option(parent, var, opts)
        o.configure(width=ow, height=40)
        o.pack(side="left", padx=(8, 0))


# ------------------------------------------------------------------ Riwayat
class HistoryPage(Page):
    def __init__(self, app):
        super().__init__(app)
        topbar(self, app, "Riwayat Sesi")
        self.data = [h for h in load_json(HIST_FILE, []) if h.get("user") == app.user["id"]][::-1]
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=40, pady=(0, 20))
        if not self.data:
            k = card(wrap)
            k.pack(fill="both", expand=True)
            label(k, "Belum ada riwayat sesi", 18, True).place(relx=.5, rely=.45, anchor="center")
            label(k, "Selesaikan satu sesi Split Bill dan hasilnya akan muncul di sini.", 12,
                  color=C["muted"]).place(relx=.5, rely=.55, anchor="center")
            return
        wrap.grid_columnconfigure(0, weight=3, uniform="h")
        wrap.grid_columnconfigure(1, weight=5, uniform="h")
        wrap.grid_rowconfigure(0, weight=1)
        self.lst = ctk.CTkScrollableFrame(wrap, fg_color=C["white"], corner_radius=20)
        self.lst.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        self.det = card(wrap)
        self.det.grid(row=0, column=1, sticky="nsew")
        self.rows = []
        for i, h in enumerate(self.data):
            b = ctk.CTkButton(self.lst, text=f"{h['nama']}\n{h['tanggal']}  •  {rupiah(h['total'])}",
                              command=lambda i=i: self.pick(i), anchor="w", height=56, corner_radius=14,
                              fg_color=C["lav"], hover_color="#E2DCFF", text_color=C["ink"], font=F(12, True))
            b.pack(fill="x", pady=4, padx=4)
            self.rows.append(b)
        self.pick(0)

    def pick(self, i):
        for j, b in enumerate(self.rows):
            b.configure(fg_color=C["primary"] if j == i else C["lav"],
                        text_color="white" if j == i else C["ink"])
        for w in self.det.winfo_children():
            w.destroy()
        h = self.data[i]
        r = ctk.CTkFrame(self.det, fg_color="transparent")
        r.pack(side="bottom", fill="x", padx=22, pady=(0, 18))
        share_controls(r, h, "Bagikan", 100, 110)
        button(r, "Salin", lambda: self.app.copy(teks_hasil(h)), "soft", width=90).pack(side="left", padx=8)
        button(r, "Hapus Sesi", lambda: self.delete(h), "danger", width=120).pack(side="right")
        label(self.det, h["nama"], 20, True, anchor="w").pack(fill="x", padx=22, pady=(18, 0))
        label(self.det, f"{h['tanggal']}  •  mode {h['mode']}  •  service {h['svc']:g}%  •  pajak {h['tax']:g}%",
              12, color=C["muted"], anchor="w").pack(fill="x", padx=22, pady=(0, 8))
        tabel_hasil(self.det, h).pack(fill="x", padx=22, pady=4)
        items = "Item: " + "; ".join(f"{it['nama']} ×{it['qty']}" for it in h["items"])
        label(self.det, items, 12, color=C["muted"], anchor="w", justify="left", wraplength=520
              ).pack(fill="x", padx=22, pady=(8, 0))
        label(self.det, hasil_info(h)[0], 12, True, anchor="w", justify="left", wraplength=520
              ).pack(fill="x", padx=22, pady=(6, 0))

    def delete(self, h):
        if messagebox.askyesno("Hapus sesi", f"Hapus sesi “{h['nama']}” dari riwayat?"):
            hist = [x for x in load_json(HIST_FILE, []) if x["id"] != h["id"]]
            save_json(HIST_FILE, hist)
            self.app.show(HistoryPage)


# ================================================================== APLIKASI
class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        pick_font()
        ctk.set_appearance_mode("light")
        self.title("YAPYAP - Patungan tanpa drama")
        self.geometry("980x690")
        self.minsize(900, 640)
        self.configure(fg_color=C["bg"])
        self.user = None
        self.page = None
        self.show(LoginPage)

    def show(self, page_cls):
        if self.page is not None:
            self.page.destroy()
        self.page = page_cls(self)
        self.page.pack(fill="both", expand=True)

    def save_user(self):
        if self.user:
            users = load_json(USERS_FILE, {})
            users[self.user["id"]] = self.user
            save_json(USERS_FILE, users)

    def copy(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)
        messagebox.showinfo("Tersalin", "Hasil pembagian sudah disalin. Tinggal tempel ke chat!")

    def quit_app(self):
        if messagebox.askyesno("Keluar", "Yakin ingin keluar dari YAPYAP?"):
            self.destroy()


if __name__ == "__main__":
    App().mainloop()