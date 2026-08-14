#!/usr/bin/env python3
"""
Tractor MCU UNIT Dashboard
Professional Monitoring Dashboard for Tractor MCU UNIT with CAN Encryption
"""

import serial
import serial.tools.list_ports
import tkinter as tk
from tkinter import ttk, messagebox
import threading
import time
import re
from datetime import datetime
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
import numpy as np
import hashlib
import base64
import math
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

class CANEncryption:
    def __init__(self, password="TractorMCU2024"):
        self.password = password
        self.key = self.generate_key()
        self.cipher = Fernet(self.key)
        
    def generate_key(self):
        kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32,
                         salt=b'tractor_mcu_salt_2024', iterations=100000)
        return base64.urlsafe_b64encode(kdf.derive(self.password.encode()))
    
    def encrypt_message(self, message):
        try:
            return base64.urlsafe_b64encode(self.cipher.encrypt(message.encode())).decode()
        except Exception as e:
            return f"ENCRYPT_ERROR: {str(e)}"
    
    def decrypt_message(self, encrypted_message):
        try:
            return self.cipher.decrypt(base64.urlsafe_b64decode(encrypted_message.encode())).decode()
        except Exception as e:
            return f"DECRYPT_ERROR: {str(e)}"


class TractorMCUDashboard:
    def __init__(self, root):
        self.root = root
        self.root.title("🚜 Tractor MCU UNIT - Professional Dashboard")
        self.root.configure(bg='#1a1a2e')

        # Auto-fit to screen
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        # Use 95% of screen so taskbar is still visible
        win_w = int(sw * 0.95)
        win_h = int(sh * 0.92)
        x = (sw - win_w) // 2
        y = (sh - win_h) // 2
        self.root.geometry(f"{win_w}x{win_h}+{x}+{y}")
        self.root.minsize(900, 600)
        self.root.state('zoomed') if sw >= 1280 else None  # maximise on larger screens
        
        self.serial_port = None
        self.is_connected = False
        self.reading_thread = None
        self.running = False
        self.port_var = tk.StringVar()
        self.baud_rate_var = tk.StringVar(value="115200")
        self.baud_rates = ["9600","19200","38400","57600","115200","230400","460800","921600"]
        
        self.can_encryption = CANEncryption()
        self.encryption_enabled = tk.BooleanVar(value=True)
        
        self.max_data_points = 150
        self.battery_voltage_data = []
        self.battery_current_data = []
        self.power_data = []
        self.temperature_data = []
        self.engine_temperature_data = []
        self.pressure_data = []
        self.smoke_data = []
        self.fan_speed_data = []
        self.energy_data = []
        self.throttle_data = []
        
        self.warning_history = []
        self.max_warnings = 100
        self.warning_count = {
            'temperature_high':0,'engine_temp_high':0,'smoke_detected':0,
            'battery_low':0,'pressure_high':0,'pressure_low':0,'can_error':0
        }
        
        self.can_tx_messages = []
        self.can_rx_messages = []
        self.max_can_messages = 50
        self.encrypted_messages = []
        self.decrypted_messages = []
        
        self.throttle_angle = 0
        self.throttle_auto_mode = tk.BooleanVar(value=False)
        
        self.current_data = {
            'battery_voltage':0,'battery_current':0,'power':0,'energy':0,
            'temperature':0,'engine_temperature':0,'pressure':0,'pressure_bar':0,
            'smoke':0,'fan_speed':0,'throttle_angle':0,'can_status':'INACTIVE',
            'can_tx':0,'can_rx':0,'can_errors':0,'encryption_status':'DISABLED',
            'warning_active':False,'warning_message':'No warnings'
        }
        
        self.graph_data = []
        self.create_widgets()
        self.refresh_ports()
        self.update_timer()

    # ── helpers ──────────────────────────────────────────────────────────────
    def _card(self, parent, bg='#0f3460', **kw):
        f = tk.Frame(parent, bg=bg, relief=tk.RAISED, bd=0, **kw)
        return f

    # ── main layout ──────────────────────────────────────────────────────────
    def create_widgets(self):
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TNotebook', background='#1a1a2e', borderwidth=0)
        style.configure('TNotebook.Tab', background='#16213e', foreground='white', padding=[10,5])
        style.map('TNotebook.Tab', background=[('selected','#0f3460')])
        
        main_frame = tk.Frame(self.root, bg='#1a1a2e')
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Header
        header_frame = tk.Frame(main_frame, bg='#16213e', height=70)
        header_frame.pack(fill=tk.X, pady=(0,10))
        header_frame.pack_propagate(False)
        hc = tk.Frame(header_frame, bg='#16213e')
        hc.pack(fill=tk.BOTH, expand=True, padx=20)
        
        tk.Label(hc, text="🚜 TRACTOR MCU UNIT", font=('Segoe UI',24,'bold'),
                 fg='#00d2ff', bg='#16213e').pack(side=tk.LEFT)
        tk.Label(hc, text="Professional Monitoring Dashboard", font=('Segoe UI',12),
                 fg='#a8b2d1', bg='#16213e').pack(side=tk.LEFT, padx=15)
        
        self.warning_indicator = tk.Label(hc, text="✅ NO WARNINGS",
            font=('Segoe UI',11,'bold'), fg='#00b894', bg='#16213e')
        self.warning_indicator.pack(side=tk.RIGHT, padx=10)
        self.encryption_indicator = tk.Label(hc, text="🔒 ENCRYPTED",
            font=('Segoe UI',10,'bold'), fg='#00b894', bg='#16213e')
        self.encryption_indicator.pack(side=tk.RIGHT, padx=10)
        self.status_indicator = tk.Label(hc, text="● OFFLINE",
            font=('Segoe UI',12,'bold'), fg='#ff6b6b', bg='#16213e')
        self.status_indicator.pack(side=tk.RIGHT, padx=10)
        
        # Connection bar
        cf = tk.Frame(main_frame, bg='#1a1a2e')
        cf.pack(fill=tk.X, pady=(0,10))
        lf = tk.Frame(cf, bg='#1a1a2e'); lf.pack(side=tk.LEFT)
        
        for txt, var, vals, w in [
            ("📌 Port:", self.port_var, [], 14),
            ("⚡ Baud:", self.baud_rate_var, self.baud_rates, 10)
        ]:
            tk.Label(lf, text=txt, font=('Segoe UI',10,'bold'),
                     fg='#a8b2d1', bg='#1a1a2e').pack(side=tk.LEFT, padx=5)
            combo = ttk.Combobox(lf, textvariable=var, width=w, state='readonly',
                                 font=('Segoe UI',10))
            if vals: combo['values'] = vals
            combo.pack(side=tk.LEFT, padx=5)
            if txt.startswith("📌"): self.port_combo = combo
            else: self.baud_combo = combo
        
        tk.Label(lf, text="🔒 Encrypt:", font=('Segoe UI',10,'bold'),
                 fg='#a8b2d1', bg='#1a1a2e').pack(side=tk.LEFT, padx=5)
        self.enc_check = tk.Checkbutton(lf, variable=self.encryption_enabled,
            command=self.toggle_encryption, bg='#1a1a2e', fg='#00b894', selectcolor='#1a1a2e')
        self.enc_check.pack(side=tk.LEFT, padx=5)
        
        bf = tk.Frame(cf, bg='#1a1a2e'); bf.pack(side=tk.RIGHT)
        self.connect_btn = tk.Button(bf, text="▶ Connect", command=self.toggle_connection,
            bg='#00b894', fg='white', font=('Segoe UI',10,'bold'), padx=20, pady=6,
            relief=tk.FLAT, cursor='hand2')
        self.connect_btn.pack(side=tk.LEFT, padx=5)
        tk.Button(bf, text="🔄 Refresh", command=self.refresh_ports,
            bg='#0984e3', fg='white', font=('Segoe UI',10,'bold'), padx=15, pady=6,
            relief=tk.FLAT, cursor='hand2').pack(side=tk.LEFT, padx=5)
        tk.Button(bf, text="🗑️ Clear", command=self.clear_data,
            bg='#e17055', fg='white', font=('Segoe UI',10,'bold'), padx=15, pady=6,
            relief=tk.FLAT, cursor='hand2').pack(side=tk.LEFT, padx=5)
        
        # Tabs
        notebook = ttk.Notebook(main_frame)
        notebook.pack(fill=tk.BOTH, expand=True, pady=5)
        
        for txt, fn in [
            ("📊 Dashboard", self.create_dashboard_tab),
            ("📡 CAN Bus Monitor", self.create_can_tab),
            ("📈 Real-time Graphs", self.create_graphs_tab),
            ("⚠️ Warnings", self.create_warnings_tab),
            ("🎮 Throttle Control", self.create_throttle_tab),
        ]:
            tab = tk.Frame(notebook, bg='#1a1a2e')
            notebook.add(tab, text=txt)
            fn(tab)
        
        # Status bar
        sb = tk.Frame(self.root, bg='#16213e', height=35)
        sb.pack(fill=tk.X, side=tk.BOTTOM)
        sb.pack_propagate(False)
        self.status_label = tk.Label(sb, text="🟢 Ready - Select port and click Connect",
            font=('Segoe UI',10), fg='#a8b2d1', bg='#16213e')
        self.status_label.pack(side=tk.LEFT, padx=15)
        self.time_label = tk.Label(sb, text="", font=('Segoe UI',10),
            fg='#a8b2d1', bg='#16213e')
        self.time_label.pack(side=tk.RIGHT, padx=15)

    # ── Throttle tab (FIXED) ─────────────────────────────────────────────────
    def create_throttle_tab(self, parent):
        # Scrollable outer container so nothing gets clipped
        canvas_outer = tk.Canvas(parent, bg='#1a1a2e', highlightthickness=0)
        vsb = tk.Scrollbar(parent, orient=tk.VERTICAL, command=canvas_outer.yview)
        canvas_outer.configure(yscrollcommand=vsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        canvas_outer.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        main_frame = tk.Frame(canvas_outer, bg='#1a1a2e')
        win_id = canvas_outer.create_window((0,0), window=main_frame, anchor='nw')

        def _on_configure(e):
            canvas_outer.configure(scrollregion=canvas_outer.bbox('all'))
            canvas_outer.itemconfig(win_id, width=canvas_outer.winfo_width())
        main_frame.bind('<Configure>', _on_configure)
        canvas_outer.bind('<Configure>', lambda e: canvas_outer.itemconfig(win_id, width=e.width))

        # ── Title ──
        tk.Label(main_frame, text="🎮 Throttle Body Control",
                 font=('Segoe UI',20,'bold'), fg='#00d2ff', bg='#1a1a2e').pack(pady=(20,4))
        tk.Label(main_frame, text="Control the throttle position manually or automatically",
                 font=('Segoe UI',12), fg='#a8b2d1', bg='#1a1a2e').pack(pady=(0,16))

        # ── Top row: dial + numeric display ──
        top_row = tk.Frame(main_frame, bg='#1a1a2e')
        top_row.pack(fill=tk.X, padx=30, pady=(0,10))

        # Dial canvas
        dial_card = tk.Frame(top_row, bg='#16213e', relief=tk.RAISED, bd=2)
        dial_card.pack(side=tk.LEFT, padx=(0,20), pady=5)

        tk.Label(dial_card, text="Throttle Gauge", font=('Segoe UI',11,'bold'),
                 fg='#dfe6e9', bg='#16213e').pack(pady=(10,4))

        self.dial_canvas = tk.Canvas(dial_card, width=180, height=180,
                                     bg='#16213e', highlightthickness=0)
        self.dial_canvas.pack(padx=20, pady=10)
        tk.Label(dial_card, text="0° = Closed  |  180° = Fully Open",
                 font=('Segoe UI',9), fg='#b2bec3', bg='#16213e').pack(pady=(0,10))

        # Numeric + status
        right_card = tk.Frame(top_row, bg='#16213e', relief=tk.RAISED, bd=2)
        right_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, pady=5)

        tk.Label(right_card, text="Current Angle", font=('Segoe UI',13,'bold'),
                 fg='#dfe6e9', bg='#16213e').pack(pady=(18,4))

        self.throttle_display = tk.Label(right_card, text="0°",
            font=('Segoe UI',52,'bold'), fg='#00d2ff', bg='#16213e')
        self.throttle_display.pack(pady=(0,4))

        # Small status bar inside card
        self.throttle_status_bar = tk.Frame(right_card, bg='#0f3460', height=36)
        self.throttle_status_bar.pack(fill=tk.X, padx=16, pady=(0,10))
        self.throttle_status_bar.pack_propagate(False)
        self.throttle_status_lbl = tk.Label(self.throttle_status_bar,
            text="● CLOSED", font=('Segoe UI',11,'bold'), fg='#e17055', bg='#0f3460')
        self.throttle_status_lbl.pack(expand=True)

        # Quick-set buttons inside right card
        qf = tk.Frame(right_card, bg='#16213e')
        qf.pack(pady=(0,18))
        for txt, ang, col, fcol in [
            ("🔒 Close\n(0°)",   0,   '#e17055', 'white'),
            ("⏸ Half\n(90°)",   90,  '#fdcb6e', '#1a1a2e'),
            ("🔓 Open\n(180°)", 180, '#0984e3', 'white'),
        ]:
            tk.Button(qf, text=txt, command=lambda a=ang: self.set_throttle(a),
                bg=col, fg=fcol, font=('Segoe UI',10,'bold'),
                width=9, height=2, relief=tk.FLAT, cursor='hand2').pack(side=tk.LEFT, padx=6)

        # ── Slider section ──
        slider_card = tk.Frame(main_frame, bg='#16213e', relief=tk.RAISED, bd=2)
        slider_card.pack(fill=tk.X, padx=30, pady=(0,12))

        tk.Label(slider_card, text="🎚  Adjust Throttle Angle",
                 font=('Segoe UI',13,'bold'), fg='#dfe6e9', bg='#16213e').pack(pady=(14,4))

        # Tick labels row
        tick_frame = tk.Frame(slider_card, bg='#16213e')
        tick_frame.pack(fill=tk.X, padx=40)
        for ang in [0, 30, 60, 90, 120, 150, 180]:
            tk.Label(tick_frame, text=f"{ang}°", font=('Segoe UI',9),
                     fg='#b2bec3', bg='#16213e').pack(side=tk.LEFT, expand=True)

        self.throttle_slider = tk.Scale(
            slider_card, from_=0, to=180, orient=tk.HORIZONTAL,
            length=0,           # fill controlled by pack
            tickinterval=0,     # we drew our own ticks
            showvalue=True,
            resolution=1,
            bg='#16213e', fg='#00d2ff',
            troughcolor='#0f3460', activebackground='#00d2ff',
            highlightthickness=0, bd=0,
            font=('Segoe UI',11,'bold'),
            command=self._slider_moved
        )
        self.throttle_slider.pack(fill=tk.X, padx=30, pady=(0,10))

        apply_btn = tk.Button(slider_card, text="✅  Apply Angle",
            command=self.send_throttle_command,
            bg='#00b894', fg='white', font=('Segoe UI',12,'bold'),
            padx=40, pady=10, relief=tk.FLAT, cursor='hand2')
        apply_btn.pack(pady=(0,18))

        # ── Fine-tune row ──
        fine_card = tk.Frame(main_frame, bg='#16213e', relief=tk.RAISED, bd=2)
        fine_card.pack(fill=tk.X, padx=30, pady=(0,12))

        tk.Label(fine_card, text="🔧 Fine-Tune (±1°)",
                 font=('Segoe UI',12,'bold'), fg='#dfe6e9', bg='#16213e').pack(pady=(12,6))
        ff = tk.Frame(fine_card, bg='#16213e'); ff.pack(pady=(0,12))

        def _nudge(delta):
            cur = self.throttle_slider.get()
            self.throttle_slider.set(max(0, min(180, cur + delta)))

        for lbl, d, col in [("◀◀ -10°",-10,'#e17055'),("◀ -1°",-1,'#e17055'),
                             ("+1° ▶",1,'#00b894'),("+10° ▶▶",10,'#00b894')]:
            tk.Button(ff, text=lbl, command=lambda dd=d: _nudge(dd),
                bg=col, fg='white', font=('Segoe UI',10,'bold'),
                padx=14, pady=6, relief=tk.FLAT, cursor='hand2').pack(side=tk.LEFT, padx=5)

        # ── Auto-mode card ──
        auto_card = tk.Frame(main_frame, bg='#16213e', relief=tk.RAISED, bd=2)
        auto_card.pack(fill=tk.X, padx=30, pady=(0,20))

        tk.Label(auto_card, text="🤖 Auto Mode", font=('Segoe UI',13,'bold'),
                 fg='#dfe6e9', bg='#16213e').pack(pady=(14,2))
        tk.Label(auto_card, text="Automatically controls throttle based on engine temperature",
                 font=('Segoe UI',10), fg='#b2bec3', bg='#16213e').pack()
        tk.Checkbutton(auto_card, variable=self.throttle_auto_mode,
            command=self.toggle_auto_mode, text="  Enable Auto Mode",
            font=('Segoe UI',12,'bold'), fg='#00b894', bg='#16213e',
            selectcolor='#16213e').pack(pady=(6,16))

        self._draw_dial(0)

    def _draw_dial(self, angle):
        """Draw a semi-circular gauge for throttle position."""
        c = self.dial_canvas
        c.delete('all')
        W = c.winfo_width() or 180
        H = c.winfo_height() or 180
        cx, cy = W // 2, int(H * 0.72)
        r = min(W, H) * 0.42

        # Background arc (full 180° sweep, left→right bottom half)
        # tkinter arc: 0° = 3-o'clock, angles go counter-clockwise
        # We want 0° throttle = left (9-o'clock = 180°) to 180° throttle = right (0°)
        c.create_arc(cx-r, cy-r, cx+r, cy+r,
                     start=0, extent=180,
                     style=tk.ARC, outline='#2d3436', width=18)

        # Colored fill arc
        needle_start = 0
        needle_extent = angle  # 0..180
        if needle_extent > 0:
            # Color gradient: green→yellow→red
            if angle < 60:
                color = '#00b894'
            elif angle < 120:
                color = '#fdcb6e'
            else:
                color = '#e17055'
            c.create_arc(cx-r, cy-r, cx+r, cy+r,
                         start=0, extent=needle_extent,
                         style=tk.ARC, outline=color, width=14)

        # Tick marks
        for a in range(0, 181, 30):
            rad = math.radians(180 - a)   # map 0→left, 180→right
            x1 = cx + (r-8)  * math.cos(rad)
            y1 = cy - (r-8)  * math.sin(rad)
            x2 = cx + (r+4)  * math.cos(rad)
            y2 = cy - (r+4)  * math.sin(rad)
            c.create_line(x1, y1, x2, y2, fill='#636e72', width=2)
            lx = cx + (r+18) * math.cos(rad)
            ly = cy - (r+18) * math.sin(rad)
            c.create_text(lx, ly, text=str(a), fill='#b2bec3',
                          font=('Segoe UI',7,'bold'))

        # Needle
        rad_needle = math.radians(180 - angle)
        nx = cx + (r-10) * math.cos(rad_needle)
        ny = cy - (r-10) * math.sin(rad_needle)
        c.create_line(cx, cy, nx, ny, fill='#00d2ff', width=3, capstyle=tk.ROUND)
        c.create_oval(cx-6, cy-6, cx+6, cy+6, fill='#00d2ff', outline='')

        # Center text
        c.create_text(cx, cy+22, text=f"{angle}°",
                      fill='#ffffff', font=('Segoe UI',13,'bold'))

    def _slider_moved(self, val):
        angle = int(float(val))
        self._draw_dial(angle)
        self.throttle_display.config(text=f"{angle}°")
        if angle == 0:
            self.throttle_status_lbl.config(text="● CLOSED", fg='#e17055')
        elif angle == 180:
            self.throttle_status_lbl.config(text="● FULLY OPEN", fg='#00b894')
        elif angle < 60:
            self.throttle_status_lbl.config(text="● LOW THROTTLE", fg='#fdcb6e')
        elif angle < 120:
            self.throttle_status_lbl.config(text="● MID THROTTLE", fg='#fdcb6e')
        else:
            self.throttle_status_lbl.config(text="● HIGH THROTTLE", fg='#00b894')

    def set_throttle(self, angle):
        self.throttle_slider.set(angle)
        # _slider_moved fires automatically from Scale command

    def send_throttle_command(self):
        angle = int(self.throttle_slider.get())
        if not self.is_connected:
            messagebox.showwarning("Not Connected", "Please connect to the device first!")
            return
        try:
            self.serial_port.write(f"THROTTLE:{angle}\n".encode())
            self.current_data['throttle_angle'] = angle
            self.throttle_data.append(angle)
            if len(self.throttle_data) > self.max_data_points:
                self.throttle_data.pop(0)
            self.status_label.config(text=f"🎮 Throttle set to {angle}°")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to send throttle command: {e}")

    def toggle_auto_mode(self):
        if not self.is_connected:
            messagebox.showwarning("Not Connected","Please connect to the device first!")
            self.throttle_auto_mode.set(False)
            return
        try:
            self.serial_port.write(f"AUTO:{1 if self.throttle_auto_mode.get() else 0}\n".encode())
            self.status_label.config(
                text=f"🤖 Auto mode {'ENABLED' if self.throttle_auto_mode.get() else 'DISABLED'}")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to toggle auto mode: {e}")
            self.throttle_auto_mode.set(False)

    # ── Dashboard tab ─────────────────────────────────────────────────────────
    def create_dashboard_tab(self, parent):
        paned = tk.PanedWindow(parent, orient=tk.HORIZONTAL,
                               sashrelief=tk.RAISED, sashwidth=3, bg='#1a1a2e')
        paned.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        left_panel = tk.Frame(paned, bg='#1a1a2e')
        paned.add(left_panel, width=700)
        grid_frame = tk.Frame(left_panel, bg='#1a1a2e')
        grid_frame.pack(fill=tk.BOTH, expand=True, padx=5)
        for i in range(4): grid_frame.grid_columnconfigure(i, weight=1)
        for i in range(3): grid_frame.grid_rowconfigure(i, weight=1)
        
        data_items = [
            ("🔋 Battery Voltage","battery_voltage","V","{:.2f}",'#00d2ff','#0f3460'),
            ("⚡ Battery Current","battery_current","A","{:.2f}",'#fdcb6e','#0f3460'),
            ("💡 Power","power","W","{:.1f}",'#00b894','#0f3460'),
            ("🔋 Energy","energy","Wh","{:.2f}",'#6c5ce7','#0f3460'),
            ("🌡️ Ambient Temp","temperature","°C","{:.1f}",'#0984e3','#0f3460'),
            ("🔥 Engine Temp","engine_temperature","°C","{:.1f}",'#e17055','#0f3460'),
            ("📊 Pressure","pressure","kPa","{:.1f}",'#00cec9','#0f3460'),
            ("💨 Smoke","smoke","%","{:.1f}",'#fd79a8','#0f3460'),
            ("🌀 Fan Speed","fan_speed","%","{:d}",'#0984e3','#0f3460'),
            ("🎮 Throttle","throttle_angle","°","{:d}",'#fdcb6e','#0f3460'),
            ("📡 CAN Status","can_status","","{}",  '#00b894','#0f3460'),
            ("📤 CAN TX","can_tx","","{:d}",'#fdcb6e','#0f3460'),
        ]
        self.data_labels = {}
        row = col = 0
        for label, key, unit, fmt, color, bgc in data_items:
            card = tk.Frame(grid_frame, bg=bgc, relief=tk.RAISED, bd=0)
            card.grid(row=row, column=col, sticky='nsew', padx=4, pady=4)
            tk.Label(card, text=label, font=('Segoe UI',10,'bold'),
                     fg='#dfe6e9', bg=bgc).pack(pady=(8,0))
            vw = tk.Label(card, text="0.00", font=('Segoe UI',18,'bold'), fg=color, bg=bgc)
            vw.pack(pady=(5,0))
            if unit:
                tk.Label(card, text=unit, font=('Segoe UI',10), fg='#b2bec3', bg=bgc).pack(pady=(0,8))
            self.data_labels[key] = {'widget': vw, 'fmt': fmt, 'unit': unit}
            col += 1
            if col >= 3: col = 0; row += 1
        
        right_panel = tk.Frame(paned, bg='#1a1a2e')
        paned.add(right_panel, width=300)
        stats_frame = tk.Frame(right_panel, bg='#16213e', relief=tk.RAISED, bd=0)
        stats_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        tk.Label(stats_frame, text="📊 System Statistics", font=('Segoe UI',14,'bold'),
                 fg='#dfe6e9', bg='#16213e').pack(pady=10)
        self.conn_info = tk.Label(stats_frame, text="Status: Disconnected\nPort: None\nBaud: N/A",
            font=('Segoe UI',10), fg='#b2bec3', bg='#16213e', justify=tk.LEFT)
        self.conn_info.pack(pady=5, padx=10, anchor=tk.W)
        
        for title, attr, default in [
            ("📡 CAN Bus Statistics","can_stats","Status: INACTIVE\nTX: 0\nRX: 0\nErrors: 0"),
            ("🔒 Encryption","enc_stats","Status: DISABLED\nAlgorithm: AES-256\nKey: Active"),
            ("⚠️ Warning Status","warning_stats","Status: NO WARNINGS\nActive: 0\nTotal: 0"),
            ("💻 System Info","sys_info","Data Points: 0\nUptime: 0s"),
        ]:
            tk.Frame(stats_frame, bg='#2d3436', height=1).pack(fill=tk.X, padx=10, pady=8)
            tk.Label(stats_frame, text=title, font=('Segoe UI',12,'bold'),
                     fg='#dfe6e9', bg='#16213e').pack(pady=3)
            lbl = tk.Label(stats_frame, text=default, font=('Segoe UI',10),
                           fg='#b2bec3', bg='#16213e', justify=tk.LEFT)
            lbl.pack(pady=3, padx=10, anchor=tk.W)
            setattr(self, attr, lbl)

        self.can_status_indicator = tk.Label(stats_frame, text="", bg='#16213e')  # placeholder

    # ── CAN tab ───────────────────────────────────────────────────────────────
    def create_can_tab(self, parent):
        paned = tk.PanedWindow(parent, orient=tk.HORIZONTAL,
                               sashrelief=tk.RAISED, sashwidth=3, bg='#1a1a2e')
        paned.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        left = tk.Frame(paned, bg='#1a1a2e'); paned.add(left, width=800)
        mf = tk.Frame(left, bg='#16213e', relief=tk.RAISED, bd=0)
        mf.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        tk.Label(mf, text="📡 CAN Bus Messages", font=('Segoe UI',14,'bold'),
                 fg='#dfe6e9', bg='#16213e').pack(pady=10)
        
        df = tk.Frame(mf, bg='#16213e'); df.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        self.can_msg_display = tk.Text(df, height=20, bg='#0f3460', fg='#dfe6e9',
            font=('Consolas',10), relief=tk.FLAT, wrap=tk.WORD)
        self.can_msg_display.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb2 = tk.Scrollbar(df, command=self.can_msg_display.yview); sb2.pack(side=tk.RIGHT, fill=tk.Y)
        self.can_msg_display.config(yscrollcommand=sb2.set)
        self.msg_enc_status = tk.Label(mf, text="🔒 Messages are encrypted",
            font=('Segoe UI',10), fg='#00b894', bg='#16213e')
        self.msg_enc_status.pack(pady=5)
        tk.Button(mf, text="🗑️ Clear Messages", command=self.clear_can_messages,
            bg='#e17055', fg='white', font=('Segoe UI',10,'bold'),
            padx=15, pady=5, relief=tk.FLAT, cursor='hand2').pack(pady=10)
        
        right = tk.Frame(paned, bg='#1a1a2e'); paned.add(right, width=300)
        sf = tk.Frame(right, bg='#16213e', relief=tk.RAISED, bd=0)
        sf.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        tk.Label(sf, text="📊 CAN Statistics", font=('Segoe UI',14,'bold'),
                 fg='#dfe6e9', bg='#16213e').pack(pady=10)
        self.can_status_indicator = tk.Label(sf, text="● INACTIVE",
            font=('Segoe UI',12,'bold'), fg='#ff6b6b', bg='#16213e')
        self.can_status_indicator.pack(pady=5)
        self.can_tx_label = tk.Label(sf, text="📤 TX Messages: 0",
            font=('Segoe UI',11), fg='#fdcb6e', bg='#16213e')
        self.can_tx_label.pack(pady=3, anchor=tk.W, padx=20)
        self.can_rx_label = tk.Label(sf, text="📥 RX Messages: 0",
            font=('Segoe UI',11), fg='#0984e3', bg='#16213e')
        self.can_rx_label.pack(pady=3, anchor=tk.W, padx=20)
        self.can_err_label = tk.Label(sf, text="⚠️ Errors: 0",
            font=('Segoe UI',11), fg='#e17055', bg='#16213e')
        self.can_err_label.pack(pady=3, anchor=tk.W, padx=20)
        tk.Label(sf, text="🔒 Encryption Stats", font=('Segoe UI',12,'bold'),
                 fg='#dfe6e9', bg='#16213e').pack(pady=10)
        self.enc_tx_label = tk.Label(sf, text="🔐 Encrypted TX: 0",
            font=('Segoe UI',11), fg='#00b894', bg='#16213e')
        self.enc_tx_label.pack(pady=3, anchor=tk.W, padx=20)
        self.enc_rx_label = tk.Label(sf, text="🔓 Decrypted RX: 0",
            font=('Segoe UI',11), fg='#fdcb6e', bg='#16213e')
        self.enc_rx_label.pack(pady=3, anchor=tk.W, padx=20)
        tk.Label(sf, text="⚡ Speed: 500 kbps", font=('Segoe UI',11),
                 fg='#00b894', bg='#16213e').pack(pady=3, anchor=tk.W, padx=20)
        tk.Label(sf, text="🆔 CAN ID: 0x100", font=('Segoe UI',11),
                 fg='#6c5ce7', bg='#16213e').pack(pady=3, anchor=tk.W, padx=20)

    # ── Graphs tab ────────────────────────────────────────────────────────────
    def create_graphs_tab(self, parent):
        gn = ttk.Notebook(tk.Frame(parent, bg='#1a1a2e'))
        gn.master.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        gn.pack(fill=tk.BOTH, expand=True)
        
        for txt, dkeys, labels, colors in [
            ("⚡ Voltage & Current",
             ['battery_voltage_data','battery_current_data'],
             ['Voltage (V)','Current (A)'], ['#00d2ff','#fdcb6e']),
            ("💡 Power & Energy",
             ['power_data','energy_data'],
             ['Power (W)','Energy (Wh)'], ['#00b894','#6c5ce7']),
            ("🌡️ Temperatures",
             ['temperature_data','engine_temperature_data'],
             ['Ambient (°C)','Engine (°C)'], ['#0984e3','#e17055']),
            ("📊 Pressure & Smoke",
             ['pressure_data','smoke_data'],
             ['Pressure (kPa)','Smoke (%)'], ['#00cec9','#fd79a8']),
            ("🎮 Throttle & Fan",
             ['throttle_data','fan_speed_data'],
             ['Throttle (°)','Fan Speed (%)'], ['#fdcb6e','#0984e3']),
        ]:
            f = tk.Frame(gn, bg='#1a1a2e'); gn.add(f, text=txt)
            self.create_graph(f, txt.split(' ',1)[1], dkeys, labels, colors)

    def create_graph(self, parent, title, data_keys, labels, colors):
        fig = Figure(figsize=(6,4), dpi=100, facecolor='#1a1a2e')
        ax = fig.add_subplot(111, facecolor='#16213e')
        lines = []
        for i, key in enumerate(data_keys):
            line, = ax.plot([], [], label=labels[i], color=colors[i], linewidth=2.5)
            lines.append(line)
        ax.set_title(title, color='white', fontsize=14, fontweight='bold')
        ax.set_xlabel('Sample', color='white', fontsize=11)
        ax.set_ylabel('Value', color='white', fontsize=11)
        ax.tick_params(colors='white')
        ax.grid(True, alpha=0.15, color='gray')
        ax.legend(loc='upper left', facecolor='#16213e', labelcolor='white',
                  framealpha=0.8, edgecolor='none')
        ax.set_xlim(0, self.max_data_points); ax.set_ylim(0, 200)
        for spine in ax.spines.values(): spine.set_color('#2d3436')
        canvas = FigureCanvasTkAgg(fig, parent)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        self.graph_data.append({'fig':fig,'ax':ax,'canvas':canvas,
                                'lines':lines,'data_keys':data_keys})

    # ── Warnings tab ──────────────────────────────────────────────────────────
    def create_warnings_tab(self, parent):
        main_frame = tk.Frame(parent, bg='#1a1a2e')
        main_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        sf = tk.Frame(main_frame, bg='#16213e', relief=tk.RAISED, bd=0)
        sf.pack(fill=tk.X, padx=5, pady=5)
        tk.Label(sf, text="⚠️ Warning Summary", font=('Segoe UI',14,'bold'),
                 fg='#dfe6e9', bg='#16213e').pack(pady=10)
        cf2 = tk.Frame(sf, bg='#16213e'); cf2.pack(fill=tk.X, padx=10, pady=5)
        for i in range(3): cf2.grid_columnconfigure(i, weight=1)
        warning_types = [
            ("🌡️ Ambient High","temperature_high",'#e17055'),
            ("🔥 Engine High","engine_temp_high",'#e17055'),
            ("💨 Smoke Detected","smoke_detected",'#fd79a8'),
            ("🔋 Battery Low","battery_low",'#fdcb6e'),
            ("📊 Pressure High","pressure_high",'#e17055'),
            ("📊 Pressure Low","pressure_low",'#0984e3'),
            ("📡 CAN Error","can_error",'#e17055'),
        ]
        self.warning_counters = {}
        row = col = 0
        for label, key, color in warning_types:
            card = tk.Frame(cf2, bg='#0f3460', relief=tk.RAISED, bd=1)
            card.grid(row=row, column=col, sticky='nsew', padx=5, pady=5)
            tk.Label(card, text=label, font=('Segoe UI',10,'bold'),
                     fg='#dfe6e9', bg='#0f3460').pack(pady=(5,0))
            vw = tk.Label(card, text="0", font=('Segoe UI',18,'bold'), fg=color, bg='#0f3460')
            vw.pack(pady=(5,5))
            self.warning_counters[key] = vw
            col += 1
            if col >= 3: col = 0; row += 1
        
        tk.Frame(main_frame, bg='#2d3436', height=1).pack(fill=tk.X, padx=10, pady=10)
        tk.Label(main_frame, text="📜 Warning History", font=('Segoe UI',14,'bold'),
                 fg='#dfe6e9', bg='#1a1a2e').pack(pady=10)
        hf = tk.Frame(main_frame, bg='#1a1a2e')
        hf.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        self.warning_display = tk.Text(hf, height=15, bg='#0f3460', fg='#dfe6e9',
            font=('Consolas',10), relief=tk.FLAT, wrap=tk.WORD)
        self.warning_display.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb3 = tk.Scrollbar(hf, command=self.warning_display.yview); sb3.pack(side=tk.RIGHT, fill=tk.Y)
        self.warning_display.config(yscrollcommand=sb3.set)
        tk.Button(main_frame, text="🗑️ Clear Warnings", command=self.clear_warnings,
            bg='#e17055', fg='white', font=('Segoe UI',10,'bold'),
            padx=15, pady=5, relief=tk.FLAT, cursor='hand2').pack(pady=10)

    # ── Warning logic ─────────────────────────────────────────────────────────
    def add_warning(self, warning_type, message, severity='WARNING'):
        timestamp = datetime.now().strftime("%H:%M:%S")
        if warning_type in self.warning_count:
            self.warning_count[warning_type] += 1
            self.warning_counters[warning_type].config(text=str(self.warning_count[warning_type]))
        emoji = "⚠️" if severity=='WARNING' else "🚨" if severity=='CRITICAL' else "ℹ️"
        self.warning_display.insert(tk.END, f"[{timestamp}] {emoji} [{severity}] {message}\n")
        self.warning_display.see(tk.END)
        self.warning_history.append({'timestamp':timestamp,'type':warning_type,
                                     'message':message,'severity':severity})
        if len(self.warning_history) > self.max_warnings:
            self.warning_history.pop(0)
            self.warning_display.delete('1.0','2.0')
        self.update_warning_indicator()

    def update_warning_indicator(self):
        total = sum(self.warning_count.values())
        if total > 0:
            self.warning_indicator.config(text=f"⚠️ {total} WARNINGS", fg='#e17055')
            self.current_data['warning_active'] = True
        else:
            self.warning_indicator.config(text="✅ NO WARNINGS", fg='#00b894')
            self.current_data['warning_active'] = False

    def clear_warnings(self):
        self.warning_display.delete('1.0', tk.END)
        self.warning_history = []
        for k in self.warning_count:
            self.warning_count[k] = 0
            self.warning_counters[k].config(text="0")
        self.update_warning_indicator()

    # ── Encryption ────────────────────────────────────────────────────────────
    def toggle_encryption(self):
        on = self.encryption_enabled.get()
        self.encryption_indicator.config(
            text="🔒 ENCRYPTED" if on else "🔓 UNENCRYPTED",
            fg='#00b894' if on else '#e17055')
        self.status_label.config(text=f"🔒 Encryption {'enabled' if on else 'disabled'}")

    # ── CAN messages ──────────────────────────────────────────────────────────
    def add_can_message(self, msg_type, data, encrypted=False):
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        direction = "TX" if msg_type=="tx" else "RX"
        if encrypted:
            self.can_msg_display.insert(tk.END, f"[{ts}] 🔒 {direction} (ENCRYPTED): {data}\n")
            dec = self.can_encryption.decrypt_message(data)
            if "DECRYPT_ERROR" not in dec:
                self.can_msg_display.insert(tk.END, f"[{ts}] 🔓 {direction} (DECRYPTED): {dec}\n")
                self.decrypted_messages.append(dec)
            else:
                self.can_msg_display.insert(tk.END, f"[{ts}] ❌ Decryption failed\n")
        else:
            self.can_msg_display.insert(tk.END, f"[{ts}] {direction}: {data}\n")
        self.can_msg_display.see(tk.END)
        lines = self.can_msg_display.get('1.0', tk.END).split('\n')
        if len(lines) > self.max_can_messages:
            self.can_msg_display.delete('1.0', f'{len(lines)-self.max_can_messages}.0')

    def clear_can_messages(self):
        self.can_msg_display.delete('1.0', tk.END)
        self.encrypted_messages = []; self.decrypted_messages = []

    # ── Timer / update ────────────────────────────────────────────────────────
    def update_timer(self):
        if self.is_connected:
            self.update_data_display()
            self.update_graphs()
            self.update_stats()
            self.check_warnings()
        self.time_label.config(text=datetime.now().strftime("%H:%M:%S"))
        self.root.after(1000, self.update_timer)

    def update_data_display(self):
        for key, data in self.data_labels.items():
            if key in self.current_data:
                try: txt = data['fmt'].format(self.current_data[key])
                except: txt = str(self.current_data[key])
                data['widget'].config(text=txt)

    def update_stats(self):
        self.conn_info.config(
            text=f"Status: {'🟢 Connected' if self.is_connected else '🔴 Disconnected'}\n"
                 f"Port: {self.port_var.get() or 'None'}\nBaud: {self.baud_rate_var.get()}")
        self.can_stats.config(
            text=f"Status: {self.current_data['can_status']}\n"
                 f"TX: {self.current_data['can_tx']}\n"
                 f"RX: {self.current_data['can_rx']}\n"
                 f"Errors: {self.current_data['can_errors']}")
        self.can_tx_label.config(text=f"📤 TX Messages: {self.current_data['can_tx']}")
        self.can_rx_label.config(text=f"📥 RX Messages: {self.current_data['can_rx']}")
        self.can_err_label.config(text=f"⚠️ Errors: {self.current_data['can_errors']}")
        on = self.encryption_enabled.get()
        self.enc_stats.config(text=f"Status: {'ENABLED' if on else 'DISABLED'}\nAlgorithm: AES-256\nKey: Active")
        self.msg_enc_status.config(text=f"🔒 Messages are {'encrypted' if on else 'unencrypted'}")
        self.enc_tx_label.config(text=f"🔐 Encrypted TX: {len(self.encrypted_messages)}")
        self.enc_rx_label.config(text=f"🔓 Decrypted RX: {len(self.decrypted_messages)}")
        self.can_status_indicator.config(
            text="● ACTIVE" if self.current_data['can_status']=='ACTIVE' else "● INACTIVE",
            fg='#00b894' if self.current_data['can_status']=='ACTIVE' else '#ff6b6b')
        total = sum(self.warning_count.values())
        self.warning_stats.config(
            text=f"Status: {'⚠️ WARNINGS ACTIVE' if total else '✅ NO WARNINGS'}\n"
                 f"Active: {total}\nTotal: {len(self.warning_history)}")
        pts = len(self.battery_voltage_data)
        uptime = int((datetime.now()-self.start_time).total_seconds()) if hasattr(self,'start_time') else 0
        self.sys_info.config(text=f"Data Points: {pts}\nUptime: {uptime}s")
        self.status_indicator.config(
            text="● ONLINE" if self.is_connected else "● OFFLINE",
            fg='#00b894' if self.is_connected else '#ff6b6b')

    def update_graphs(self):
        for graph in self.graph_data:
            for i, line in enumerate(graph['lines']):
                data = getattr(self, graph['data_keys'][i], [])
                if data:
                    line.set_data(list(range(len(data))), data)
                    graph['ax'].set_ylim(0, max(max(data)*1.2, 20))
                    if len(data) > self.max_data_points:
                        graph['ax'].set_xlim(len(data)-self.max_data_points, len(data))
                    else:
                        graph['ax'].set_xlim(0, self.max_data_points)
            graph['canvas'].draw()

    def check_warnings(self):
        cd = self.current_data
        if cd['temperature'] > 65: self.add_warning('temperature_high',f"Engine overheating: {cd['temperature']:.1f}°C",'CRITICAL')
        elif cd['temperature'] > 55: self.add_warning('temperature_high',f"Temp warning: {cd['temperature']:.1f}°C",'WARNING')
        if cd['engine_temperature'] > 95: self.add_warning('engine_temp_high',f"Engine overheating: {cd['engine_temperature']:.1f}°C",'CRITICAL')
        elif cd['engine_temperature'] > 85: self.add_warning('engine_temp_high',f"Engine temp high: {cd['engine_temperature']:.1f}°C",'WARNING')
        if cd['smoke'] > 50: self.add_warning('smoke_detected',f"High smoke: {cd['smoke']:.1f}%",'CRITICAL')
        elif cd['smoke'] > 30: self.add_warning('smoke_detected',f"Smoke warning: {cd['smoke']:.1f}%",'WARNING')
        if 0 < cd['battery_voltage'] < 10.5: self.add_warning('battery_low',f"Critical battery: {cd['battery_voltage']:.2f}V",'CRITICAL')
        elif 0 < cd['battery_voltage'] < 11.0: self.add_warning('battery_low',f"Low battery: {cd['battery_voltage']:.2f}V",'WARNING')
        if cd['pressure'] > 90: self.add_warning('pressure_high',f"High pressure: {cd['pressure']:.1f} kPa",'CRITICAL')
        elif cd['pressure'] > 80: self.add_warning('pressure_high',f"Pressure warning: {cd['pressure']:.1f} kPa",'WARNING')
        if 0 < cd['pressure'] < 10: self.add_warning('pressure_low',f"Low pressure: {cd['pressure']:.1f} kPa",'WARNING')
        if cd['can_errors'] > 10: self.add_warning('can_error',f"Multiple CAN errors: {cd['can_errors']}",'CRITICAL')
        elif cd['can_errors'] > 0: self.add_warning('can_error',f"CAN error count: {cd['can_errors']}",'WARNING')

    # ── Serial ────────────────────────────────────────────────────────────────
    def parse_serial_data(self, line):
        try:
            if "Throttle Set to:" in line:
                m = re.search(r'Throttle Set to:\s*(\d+)°', line)
                if m:
                    angle = int(m.group(1))
                    self.current_data['throttle_angle'] = angle
                    self.throttle_data.append(angle)
                    if len(self.throttle_data) > self.max_data_points: self.throttle_data.pop(0)
                    self.throttle_display.config(text=f"{angle}°")
                    self.throttle_slider.set(angle)

            if self.encryption_enabled.get() and "ENCRYPTED:" in line:
                m = re.search(r'ENCRYPTED:\s*(.+)', line)
                if m:
                    enc = m.group(1).strip()
                    dec = self.can_encryption.decrypt_message(enc)
                    if "DECRYPT_ERROR" not in dec:
                        self.parse_decrypted_data(dec)
                        self.add_can_message('rx', enc, encrypted=True)
                        self.encrypted_messages.append(enc)
                        return

            for pattern, key, lst, typ in [
                (r'Battery V:\s*([\d.]+)\s*V','battery_voltage','battery_voltage_data',float),
                (r'Current:\s*([\d.]+)\s*A','battery_current','battery_current_data',float),
                (r'Power:\s*([\d.]+)\s*W','power','power_data',float),
                (r'Energy:\s*([\d.]+)\s*Wh','energy','energy_data',float),
                (r'Ambient Temp:\s*([\d.]+)\s*C','temperature','temperature_data',float),
                (r'Engine Temp:\s*([\d.]+)\s*C','engine_temperature','engine_temperature_data',float),
                (r'Pressure:\s*([\d.]+)\s*kPa','pressure','pressure_data',float),
                (r'Smoke:\s*([\d.]+)\s*%','smoke','smoke_data',float),
            ]:
                m = re.search(pattern, line)
                if m:
                    val = typ(m.group(1))
                    self.current_data[key] = val
                    data_list = getattr(self, lst)
                    data_list.append(val)
                    if len(data_list) > self.max_data_points: data_list.pop(0)

            m = re.search(r'Fan Speed:\s*(\d+)\s*\(([\d.]+)%\)', line)
            if m:
                v = float(m.group(2)); self.current_data['fan_speed'] = v
                self.fan_speed_data.append(v)
                if len(self.fan_speed_data) > self.max_data_points: self.fan_speed_data.pop(0)

            m = re.search(r'Throttle:\s*(\d+)°', line)
            if m:
                angle = int(m.group(1)); self.current_data['throttle_angle'] = angle
                self.throttle_data.append(angle)
                if len(self.throttle_data) > self.max_data_points: self.throttle_data.pop(0)
                self.throttle_display.config(text=f"{angle}°")
                self.throttle_slider.set(angle)

            if 'CAN Status: ACTIVE' in line: self.current_data['can_status'] = 'ACTIVE'
            elif 'CAN Status: INACTIVE' in line: self.current_data['can_status'] = 'INACTIVE'

            m = re.search(r'CAN TX:\s*(\d+)\s*\|\s*RX:\s*(\d+)', line)
            if m:
                tx, rx = int(m.group(1)), int(m.group(2))
                self.current_data['can_tx'] = tx; self.current_data['can_rx'] = rx
                for val, tag in [(tx,'tx'),(rx,'rx')]:
                    if val > 0:
                        msg = f"{tag.upper()}: {val} messages"
                        if self.encryption_enabled.get():
                            enc = self.can_encryption.encrypt_message(msg)
                            self.add_can_message(tag, enc, encrypted=True)
                            self.encrypted_messages.append(enc)
                        else:
                            self.add_can_message(tag, msg)

            m = re.search(r'Errors:\s*(\d+)', line)
            if m: self.current_data['can_errors'] = int(m.group(1))
        except Exception:
            pass

    def parse_decrypted_data(self, data):
        try:
            if data.startswith('{'):
                import json
                try:
                    for k, v in json.loads(data).items():
                        if k in self.current_data: self.current_data[k] = v
                except: pass
            else:
                self.parse_serial_data(data)
        except: pass

    def serial_reader(self):
        while self.running and self.serial_port and self.serial_port.is_open:
            try:
                if self.serial_port.in_waiting > 0:
                    line = self.serial_port.readline().decode('utf-8', errors='ignore').strip()
                    if line:
                        self.parse_serial_data(line)
                        if '--- TRACTOR DATA ---' in line:
                            self.root.after(0, lambda: self.status_label.config(
                                text=f"📊 Data updated: {datetime.now().strftime('%H:%M:%S')}"))
            except Exception as e:
                print(f"Serial read error: {e}"); break
            time.sleep(0.05)

    def toggle_connection(self):
        if self.is_connected: self.disconnect()
        else: self.connect()

    def connect(self):
        port = self.port_var.get()
        if not port:
            messagebox.showwarning("No Port","Please select a serial port first!"); return
        try:
            self.serial_port = serial.Serial(port, int(self.baud_rate_var.get()), timeout=1)
            self.is_connected = True; self.running = True
            self.start_time = datetime.now()
            self.connect_btn.config(text="⏹ Disconnect", bg='#e17055')
            self.status_label.config(text=f"🟢 Connected to {port} at {self.baud_rate_var.get()} baud")
            self.port_combo.config(state='disabled'); self.baud_combo.config(state='disabled')
            self.reading_thread = threading.Thread(target=self.serial_reader, daemon=True)
            self.reading_thread.start()
        except Exception as e:
            messagebox.showerror("Connection Error", f"Failed to connect: {e}"); self.disconnect()

    def disconnect(self):
        self.running = False; self.is_connected = False
        if self.serial_port and self.serial_port.is_open: self.serial_port.close()
        self.connect_btn.config(text="▶ Connect", bg='#00b894')
        self.status_label.config(text="🔴 Disconnected")
        self.port_combo.config(state='readonly'); self.baud_combo.config(state='readonly')

    def refresh_ports(self):
        ports = [p.device for p in serial.tools.list_ports.comports()]
        self.port_combo['values'] = ports
        self.port_combo.set(ports[0] if ports else '')

    def clear_data(self):
        if self.is_connected:
            messagebox.showinfo("Info","Disconnect first to clear data"); return
        for attr in ['battery_voltage_data','battery_current_data','power_data','temperature_data',
                     'engine_temperature_data','pressure_data','smoke_data','fan_speed_data',
                     'energy_data','throttle_data','encrypted_messages','decrypted_messages']:
            setattr(self, attr, [])
        for k in self.current_data:
            self.current_data[k] = ('INACTIVE' if k=='can_status' else 'DISABLED' if k=='encryption_status' else 0)
        self.update_data_display(); self.update_graphs()
        self._draw_dial(0); self.throttle_display.config(text="0°")
        self.status_label.config(text="🗑️ Data cleared")

    def on_closing(self):
        self.running = False
        if self.serial_port and self.serial_port.is_open: self.serial_port.close()
        self.root.destroy()


def main():
    root = tk.Tk()
    app = TractorMCUDashboard(root)
    root.protocol("WM_DELETE_WINDOW", app.on_closing)
    root.mainloop()

if __name__ == "__main__":
    main()
