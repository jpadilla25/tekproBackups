# ui/schedule_panel.py
from __future__ import annotations
import customtkinter as ctk
from ui.theme import Theme

WEEKDAY_MAP = {
    "Monday": "mon", "Tuesday": "tue", "Wednesday": "wed",
    "Thursday": "thu", "Friday": "fri", "Saturday": "sat", "Sunday": "sun"
}
WEEKDAY_LABELS = list(WEEKDAY_MAP.keys())
HOURS_12 = [str(i) for i in range(1, 13)]
MINUTES = [f"{i:02d}" for i in range(0, 60, 5)]
AMPM = ["AM", "PM"]

class SchedulePanel(ctk.CTkFrame):
    def __init__(self, master, cfg, on_apply, on_run_now, *, title: str = "Automatic schedule", show_save: bool = True):
        # Estilo consistente con otras tarjetas en Settings
        super().__init__(master, corner_radius=16, fg_color=Theme.CARD)
        self.cfg = cfg
        self.on_apply = on_apply
        self.on_run_now = on_run_now
        self._autosave_job = None  # after() id for debounce
        self._title_text = title
        self._show_save = bool(show_save)
        
        # Map schedule freq (internal -> UI label)
        freq_map = {
            "hourly": "Hourly",
            "daily": "Daily",
            "weekly": "Weekly"
        }
        
        # UI value
        freq_value = freq_map.get(cfg.schedule_freq, "Daily")

        self.enabled_var = ctk.BooleanVar(value=cfg.schedule_enabled)
        self.freq_var = ctk.StringVar(value=freq_value)
        self.hour_var = ctk.StringVar(value=str(cfg.schedule_hour12))
        self.min_var = ctk.StringVar(value=f"{int(cfg.schedule_minute):02d}")
        self.ampm_var = ctk.StringVar(value=cfg.schedule_ampm)
        label = next((k for k, v in WEEKDAY_MAP.items() if v == (cfg.schedule_weekday or "mon")), "Monday")
        self.weekday_var = ctk.StringVar(value=label)
        self.monthday_var = ctk.StringVar(value=str(cfg.schedule_monthday or 1))

        self._extra_shown = False  # track si el frame extra está visible
        self._build()

    def _build(self):
        self.grid_columnconfigure(0, weight=1)

        # Header with icon
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 8))
        
        # Clock icon
        ctk.CTkLabel(header, 
                    text="⏰", 
                    font=("Segoe UI", 16),
                    text_color=Theme.ACCENT).pack(side="left", padx=(0, 10))
        
        # Title
        ctk.CTkLabel(header, 
                    text=self._title_text,
                    font=("Segoe UI", 16, "bold"), 
                    text_color=Theme.TEXT).pack(side="left")

        # Main container
        main_container = ctk.CTkFrame(self, fg_color=Theme.SUBCARD, corner_radius=12)
        main_container.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 16))
        main_container.grid_columnconfigure(0, weight=1)
        
        # Padded content
        content = ctk.CTkFrame(main_container, fg_color="transparent")
        content.grid(row=0, column=0, sticky="nsew", padx=16, pady=16)
        content.grid_columnconfigure(0, weight=1)

        # Enable row
        enable_row = ctk.CTkFrame(content, fg_color="transparent")
        enable_row.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        
        ctk.CTkCheckBox(enable_row, 
                       text="Enable scheduling", 
                       variable=self.enabled_var,
                       font=("Segoe UI", 12),
                       text_color=Theme.TEXT, 
                       command=self._on_change).pack(anchor="w")

        # Frequency and time row
        time_row = ctk.CTkFrame(content, fg_color="transparent")
        time_row.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        
        # Frequency
        ctk.CTkLabel(time_row, 
                    text="Frequency:", 
                    font=("Segoe UI", 12),
                    text_color=Theme.TEXT).grid(row=0, column=0, padx=(0, 8), pady=4, sticky="w")
        
        self.freq_dd = ctk.CTkComboBox(time_row, 
                                     values=["Hourly", "Daily", "Weekly"],
                                     variable=self.freq_var,
                                     width=140,
                                     font=("Segoe UI", 12),
                                     dropdown_font=("Segoe UI", 11),
                                     command=lambda *_: (self._toggle_extra_fields(), self._on_change()))
        self.freq_dd.grid(row=0, column=1, padx=(0, 20), pady=4, sticky="w")
        
        # Time
        ctk.CTkLabel(time_row, 
                    text="Time:", 
                    font=("Segoe UI", 12),
                    text_color=Theme.TEXT).grid(row=0, column=2, padx=(0, 8), pady=4, sticky="w")
        
        self.hour_dd = ctk.CTkComboBox(time_row, 
                                     values=HOURS_12, 
                                     variable=self.hour_var, 
                                     width=70,
                                     font=("Segoe UI", 12),
                                     command=lambda *_: self._on_change())
        self.hour_dd.grid(row=0, column=3, padx=(0, 4), pady=4, sticky="w")
        
        ctk.CTkLabel(time_row, 
                    text=":", 
                    font=("Segoe UI", 12),
                    text_color=Theme.TEXT).grid(row=0, column=4, pady=4)
        
        self.min_dd = ctk.CTkComboBox(time_row, 
                                    values=MINUTES, 
                                    variable=self.min_var, 
                                    width=70,
                                    font=("Segoe UI", 12),
                                    command=lambda *_: self._on_change())
        self.min_dd.grid(row=0, column=5, padx=(0, 8), pady=4, sticky="w")
        
        self.ampm_dd = ctk.CTkComboBox(time_row, 
                                     values=AMPM, 
                                     variable=self.ampm_var, 
                                     width=80,
                                     font=("Segoe UI", 12),
                                     command=lambda *_: self._on_change())
        self.ampm_dd.grid(row=0, column=6, pady=4, sticky="w")

        # Inline weekly day-of-week (only visible when Weekly)
        self.week_inline_label = ctk.CTkLabel(time_row,
                                             text="Day:",
                                             font=("Segoe UI", 12),
                                             text_color=Theme.TEXT)
        self.week_inline_dd = ctk.CTkComboBox(time_row,
                                             values=WEEKDAY_LABELS,
                                             variable=self.weekday_var,
                                             font=("Segoe UI", 12),
                                             width=120,
                                             command=lambda *_: self._on_change())

        # Next run info (updated by parent after applying schedule)
        self.next_run_label = ctk.CTkLabel(
            content,
            text="Next run: —",
            font=("Segoe UI", 11),
            text_color=Theme.SUBTEXT,
            anchor="w",
        )
        self.next_run_label.grid(row=2, column=0, sticky="ew", pady=(0, 10))

        # Extra frame (shown depending on frequency)
        self.extra_frame = ctk.CTkFrame(content, fg_color=Theme.MUTED, corner_radius=8)
        self.extra_frame.grid_columnconfigure(1, weight=1)
        
        # Extra controls
        # Legacy weekly/monthly controls (kept for layout compatibility; not used when Weekly inline is enabled)
        self.week_label = ctk.CTkLabel(self.extra_frame, 
                                     text="Day of week:",
                                     font=("Segoe UI", 12),
                                     text_color=Theme.TEXT)
        self.week_dd = ctk.CTkComboBox(self.extra_frame, 
                                     values=WEEKDAY_LABELS, 
                                     variable=self.weekday_var,
                                     font=("Segoe UI", 12),
                                     width=160,
                                     command=lambda *_: self._on_change())

        self.month_label = ctk.CTkLabel(self.extra_frame, 
                                      text="Day of month (1-31):",
                                      font=("Segoe UI", 12),
                                      text_color=Theme.TEXT)
        self.month_entry = ctk.CTkEntry(self.extra_frame, 
                                      textvariable=self.monthday_var, 
                                      width=80,
                                      font=("Segoe UI", 12))
        try:
            self.month_entry.bind("<KeyRelease>", lambda e: self._on_change())
            self.month_entry.bind("<FocusOut>", lambda e: self._on_change())
        except Exception:
            pass

        # Action buttons
        buttons = ctk.CTkFrame(content, fg_color="transparent")
        buttons.grid(row=4, column=0, sticky="e", pady=(12, 0))
        
        # Run now button (store reference)
        self.run_btn = ctk.CTkButton(buttons, 
                                     text="Run now", 
                                     command=self.on_run_now,
                                     width=140,
                                     height=36,
                                     corner_radius=8,
                                     font=("Segoe UI", 11, "bold"),
                                     fg_color=Theme.ACCENT, 
                                     hover_color=Theme.ACCENT_HOVER)
        self.run_btn.pack(side="right", padx=(12, 0))
        
        # Save button (optional)
        if self._show_save:
            save_btn = ctk.CTkButton(buttons, 
                                     text="Save", 
                                     command=self._apply,
                                     width=120,
                                     height=36,
                                     corner_radius=8,
                                     font=("Segoe UI", 11, "bold"),
                                     fg_color=Theme.ACCENT, 
                                     hover_color=Theme.ACCENT_HOVER)
            save_btn.pack(side="right")

        # Ajustar visibilidad inicial
        self._toggle_extra_fields()
        # Wire variable traces for autosave
        try:
            self.enabled_var.trace_add("write", lambda *_: self._on_change())
            self.freq_var.trace_add("write", lambda *_: self._on_change())
            self.hour_var.trace_add("write", lambda *_: self._on_change())
            self.min_var.trace_add("write", lambda *_: self._on_change())
            self.ampm_var.trace_add("write", lambda *_: self._on_change())
            self.weekday_var.trace_add("write", lambda *_: self._on_change())
            self.monthday_var.trace_add("write", lambda *_: self._on_change())
        except Exception:
            pass

    # ----- Show/hide extra frame based on frequency -----
    def _show_extra(self):
        if not self._extra_shown:
            self.extra_frame.grid(row=3, column=0, sticky="ew", pady=(0, 12))
            self._extra_shown = True

    def _hide_extra(self):
        if self._extra_shown:
            self.extra_frame.grid_forget()
            self._extra_shown = False

    def _toggle_extra_fields(self):
        # Hide inner controls first
        try:
            self.week_label.grid_remove(); self.week_dd.grid_remove()
            self.month_label.grid_remove(); self.month_entry.grid_remove()
        except Exception:
            pass

        f = self.freq_var.get()
        # Enable/disable hour/ampm depending on frequency
        try:
            if f == "Hourly":
                self.hour_dd.configure(state="disabled")
                self.ampm_dd.configure(state="disabled")
            else:
                self.hour_dd.configure(state="normal")
                self.ampm_dd.configure(state="normal")
        except Exception:
            pass
        if f == "Weekly":
            # Hide extra frame (not used for Weekly anymore)
            self._hide_extra()
            # Show inline day-of-week to the right of time selection
            try:
                self.week_inline_label.grid(row=0, column=7, padx=(16, 8), pady=4, sticky="w")
                self.week_inline_dd.grid(row=0, column=8, padx=(0, 0), pady=4, sticky="w")
            except Exception:
                pass
        else:
            # Daily → do not show empty panel
            self._hide_extra()
            # Hide inline Weekly controls
            try:
                self.week_inline_label.grid_forget()
                self.week_inline_dd.grid_forget()
            except Exception:
                pass

    # ----- Autosave debounce -----
    def _on_change(self, *_):
        try:
            if self._autosave_job:
                self.after_cancel(self._autosave_job)
        except Exception:
            pass
        # Debounce ~600ms like the Settings panel
        self._autosave_job = self.after(600, self._apply)

    def set_next_run(self, dt):
        """Update the Next run label with a datetime or None."""
        try:
            if dt is None:
                self.next_run_label.configure(text="Next run: —")
                return
            # Try to localize/format nicely
            local = dt.astimezone() if hasattr(dt, "astimezone") else dt
            hh = local.strftime("%I:%M %p").lstrip("0")
            date = local.strftime("%Y-%m-%d")
            self.next_run_label.configure(text=f"Next run: {date} at {hh}")
        except Exception:
            self.next_run_label.configure(text=f"Next run: {dt}")

    def _apply(self):
        # Normaliza valores
        try:
            monthday = max(1, min(31, int(self.monthday_var.get() or 1)))
        except Exception:
            monthday = 1
            
        # Map UI freq back to internal value
        freq_map = {
            "Hourly": "hourly",
            "Daily": "daily",
            "Weekly": "weekly"
        }
        
        freq = freq_map.get(self.freq_var.get(), "daily")

        settings = {
            "schedule_enabled": bool(self.enabled_var.get()),
            "schedule_freq": freq,
            "schedule_hour12": int(self.hour_var.get()),
            "schedule_minute": int(self.min_var.get()),
            "schedule_ampm": self.ampm_var.get(),
            "schedule_weekday": WEEKDAY_MAP.get(self.weekday_var.get(), "mon"),
            "schedule_monthday": monthday,
        }
        self.on_apply(settings)

    # ----- External control: reflect running state in button -----
    def set_running(self, running: bool):
        try:
            if running:
                self.run_btn.configure(text="Running…", state="disabled")
            else:
                self.run_btn.configure(text="Run now", state="normal")
        except Exception:
            pass
