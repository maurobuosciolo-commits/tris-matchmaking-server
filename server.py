import asyncio
import json
import os
import queue
import random
import ssl
import threading
import tkinter as tk
import uuid

try:
    import websockets
except ImportError:
    websockets = None

try:
    import certifi
except ImportError:
    certifi = None


# URL del server WebSocket su Render (wss:// per connessione sicura)
DEFAULT_SERVER_URL = "wss://tris-matchmaking-server.onrender.com"
UNIQUE_ID_FILE = os.path.expanduser("~/.tris_competitivo_id")

# Palette scura con X e O 3D
BG_MAIN = "#120c29"
BG_PANEL = "#1e163d"
BG_CELL = "#251c4a"
BG_CELL_HOVER = "#352869"
BG_WIN_CELL = "#1b3b48"
BG_PROG_TRACK = "#0b071c"

COLOR_TEXT = "#f8fafc"
COLOR_MUTED = "#a5b4fc"
COLOR_BTN = "#38bdf8"
COLOR_BTN_HOVER = "#7dd3fc"
COLOR_BTN_SEC = "#94a3b8"
COLOR_BTN_SEC_HOVER = "#cbd5e1"
COLOR_BTN_DISABLED = "#475569"
COLOR_BTN_TEXT = "#000000"
COLOR_RANK_ACCENT = "#fbbf24"
COLOR_PROG_FILL = "#22c55e"
COLOR_PROG_MAX = "#38bdf8"

RANK_TIERS = [
    (0, "Bronzo I"),
    (1, "Bronzo II"),
    (2, "Argento I"),
    (3, "Argento II"),
    (4, "Oro I"),
    (5, "Oro II"),
    (6, "Platino"),
    (7, "Diamante"),
    (8, "Maestro"),
    (9, "Gran Maestro"),
    (10, "Leggenda (100%)"),
]

COLOR_PRESETS = {
    "Azzurro": {
        "shadow": "#0369a1",
        "main": "#22d3ee",
        "highlight": "#cffafe",
    },
    "Rosso Corallo": {
        "shadow": "#9f1239",
        "main": "#f43f5e",
        "highlight": "#ffe4e6",
    },
    "Verde Fluorescente": {
        "shadow": "#15803d",
        "main": "#39ff14",
        "highlight": "#dcfce7",
    },
    "Oro": {
        "shadow": "#a16207",
        "main": "#facc15",
        "highlight": "#fef9c3",
    },
    "Viola": {
        "shadow": "#6b21a8",
        "main": "#c084fc",
        "highlight": "#f3e8ff",
    },
    "Arancione": {
        "shadow": "#c2410c",
        "main": "#fb923c",
        "highlight": "#ffedd5",
    },
    "Blu Elettrico": {
        "shadow": "#1d4ed8",
        "main": "#3b82f6",
        "highlight": "#dbeafe",
    },
    "Rosa Neon": {
        "shadow": "#be185d",
        "main": "#f472b6",
        "highlight": "#fce7f3",
    },
    "Bianco": {
        "shadow": "#64748b",
        "main": "#f8fafc",
        "highlight": "#ffffff",
    },
    "Lime": {
        "shadow": "#4d7c0f",
        "main": "#a3e635",
        "highlight": "#ecfccb",
    },
}

WIN_GLOW = "#38bdf8"


def load_or_create_unique_id():
    """Genera e conserva un ID univoco per il giocatore."""
    try:
        if os.path.exists(UNIQUE_ID_FILE):
            with open(UNIQUE_ID_FILE, "r", encoding="utf-8") as f:
                existing = f.read().strip()
                if existing:
                    return existing
    except OSError:
        pass

    new_id = f"USR-{uuid.uuid4().hex[:8].upper()}"
    try:
        with open(UNIQUE_ID_FILE, "w", encoding="utf-8") as f:
            f.write(new_id)
    except OSError:
        pass
    return new_id


def get_rank_name(streak):
    current_rank = RANK_TIERS[0][1]
    for threshold, name in RANK_TIERS:
        if streak >= threshold:
            current_rank = name
    return current_rank


class FlatBlackTextButton:
    """Pulsante basato su Canvas per garantire testo nero (#000000) anche su macOS."""

    def __init__(
        self,
        parent,
        text,
        command,
        width=155,
        height=34,
        bg=COLOR_BTN_SEC,
        hover_bg=COLOR_BTN_SEC_HOVER,
        fg=COLOR_BTN_TEXT,
        font=("Segoe UI", 9, "bold"),
    ):
        self.command = command
        self.width = width
        self.height = height
        self.bg = bg
        self.hover_bg = hover_bg
        self.fg = fg
        self.font = font
        self.enabled = True
        self.text = text

        self.canvas = tk.Canvas(
            parent,
            width=width,
            height=height,
            bg=BG_MAIN,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.rect_id = self.canvas.create_rectangle(
            0, 0, width, height, fill=self.bg, outline=""
        )
        self.text_id = self.canvas.create_text(
            width // 2,
            height // 2,
            text=self.text,
            fill=self.fg,
            font=self.font,
        )

        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Enter>", self._on_enter)
        self.canvas.bind("<Leave>", self._on_leave)

    def grid(self, **kwargs):
        self.canvas.grid(**kwargs)

    def set_text(self, text):
        self.text = text
        self.canvas.itemconfigure(self.text_id, text=text)

    def config(self, **kwargs):
        if "text" in kwargs:
            self.set_text(kwargs["text"])
        if "state" in kwargs:
            self.enabled = kwargs["state"] != "disabled"
            fill = self.bg if self.enabled else COLOR_BTN_DISABLED
            self.canvas.itemconfigure(self.rect_id, fill=fill)
            self.canvas.config(cursor="hand2" if self.enabled else "arrow")

    def _on_click(self, _event):
        if self.enabled and callable(self.command):
            self.command()

    def _on_enter(self, _event):
        if self.enabled:
            self.canvas.itemconfigure(self.rect_id, fill=self.hover_bg)

    def _on_leave(self, _event):
        if self.enabled:
            self.canvas.itemconfigure(self.rect_id, fill=self.bg)


class TrisGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Tris - Tic-Tac-Toe")
        self.root.configure(bg=BG_MAIN)
        self.root.resizable(False, False)

        # Modalità: "cpu", "local", "online" (casual), "ranked" (competitiva separata)
        self.mode = "cpu"
        self.human_player = "X"
        self.cpu_player = "O"
        self.scores = {"X": 0, "O": 0, "Draws": 0}
        self.board = [" "] * 9
        self.current_player = "X"
        self.game_over = False
        self.cpu_thinking = False
        self.winning_line = None

        # ID univoco persistente del giocatore
        self.unique_player_id = load_or_create_unique_id()

        # Progressione Modalità Competitiva: 10 vittorie di fila = 100% (ogni vittoria +10%, sconfitta azzera a 0%)
        self.target_streak = 10
        self.win_streak = 0
        self.best_streak = 0
        self.ranked_wins = 0
        self.ranked_losses = 0
        self.leaderboard = [
            {"id": self.unique_player_id, "streak": 0, "rank": get_rank_name(0), "is_self": True}
        ]

        # Selezione colori X e O (gestita tramite barra dei menu dell'applicazione)
        self.x_color_var = tk.StringVar(value="Azzurro")
        self.o_color_var = tk.StringVar(value="Rosso Corallo")

        # Stato Rete (Online Casual / Competitiva)
        self.server_url = DEFAULT_SERVER_URL
        self.active_network_mode = None  # "online" oppure "ranked"
        self.my_id = None
        self.opponent_id = None
        self.room_id = None
        self.online_symbol = None
        self.is_searching = False
        self.match_result_recorded = False
        self.outgoing_queue = queue.Queue()
        self.ws_thread = None
        self.ws_stop_event = threading.Event()

        # Barra dei menu superiore (Partita, Modalità, Colore X, Colore O)
        self.build_menu_bar()

        # Intestazione
        tk.Label(
            root,
            text="TRIS",
            font=("Segoe UI", 22, "bold"),
            bg=BG_MAIN,
            fg=COLOR_TEXT,
        ).pack(pady=(10, 0))

        self.id_label = tk.Label(
            root,
            text=f"ID Unico: {self.unique_player_id}  •  Locale",
            font=("Segoe UI", 9, "bold"),
            bg=BG_MAIN,
            fg=COLOR_PRESETS["Azzurro"]["main"],
        )
        self.id_label.pack()

        self.status_label = tk.Label(
            root,
            text="Turno di X  •  vs CPU (Medio)  •  Tu: X",
            font=("Segoe UI", 10),
            bg=BG_MAIN,
            fg=COLOR_MUTED,
            pady=3,
        )
        self.status_label.pack()

        # Pannello Modalità Competitiva (visibile in modalità "ranked", con barra di progresso 0% - 100%)
        self.ranked_panel = tk.Frame(root, bg=BG_PANEL, padx=12, pady=8, highlightthickness=1, highlightbackground="#3b2d73")

        ranked_top_row = tk.Frame(self.ranked_panel, bg=BG_PANEL)
        ranked_top_row.pack(fill="x")

        self.rank_badge_label = tk.Label(
            ranked_top_row,
            text=f"Grado: {get_rank_name(0)}",
            font=("Segoe UI", 9, "bold"),
            bg=BG_PANEL,
            fg=COLOR_RANK_ACCENT,
        )
        self.rank_badge_label.pack(side="left")

        self.progress_pct_label = tk.Label(
            ranked_top_row,
            text="0%  (0/10 vittorie di fila)",
            font=("Segoe UI", 9, "bold"),
            bg=BG_PANEL,
            fg=COLOR_TEXT,
        )
        self.progress_pct_label.pack(side="right")

        self.progress_width = 396
        self.progress_height = 18
        self.progress_canvas = tk.Canvas(
            self.ranked_panel,
            width=self.progress_width,
            height=self.progress_height,
            bg=BG_PROG_TRACK,
            highlightthickness=1,
            highlightbackground="#4c3a8f",
            bd=0,
        )
        self.progress_canvas.pack(pady=(6, 4))
        self.progress_fill_id = self.progress_canvas.create_rectangle(
            0, 0, 0, self.progress_height, fill=COLOR_PROG_FILL, outline=""
        )
        self.progress_text_id = self.progress_canvas.create_text(
            self.progress_width // 2,
            self.progress_height // 2,
            text="0%",
            fill=COLOR_TEXT,
            font=("Segoe UI", 9, "bold"),
        )

        self.leaderboard_label = tk.Label(
            self.ranked_panel,
            text=self._format_leaderboard_text(),
            font=("Segoe UI", 8, "bold"),
            bg=BG_PANEL,
            fg=COLOR_MUTED,
        )
        self.leaderboard_label.pack(anchor="w")

        # Schede punteggio
        score_frame = tk.Frame(root, bg=BG_MAIN)
        score_frame.pack(pady=(6, 6))

        self.x_score_val = self.create_score_card(score_frame, "VITTORIE X", COLOR_PRESETS["Azzurro"]["main"], 0)
        self.draw_score_val = self.create_score_card(score_frame, "PAREGGI", COLOR_MUTED, 1)
        self.o_score_val = self.create_score_card(score_frame, "VITTORIE O", COLOR_PRESETS["Rosso Corallo"]["main"], 2)

        # Griglia 3x3
        board_frame = tk.Frame(root, bg=BG_MAIN)
        board_frame.pack(padx=20, pady=4)

        self.cell_size = 96
        self.canvases = []
        for i in range(9):
            canvas = tk.Canvas(
                board_frame,
                width=self.cell_size,
                height=self.cell_size,
                bg=BG_CELL,
                highlightthickness=2,
                highlightbackground="#3b2d73",
                bd=0,
                cursor="hand2",
            )
            canvas.bind("<Button-1>", lambda e, idx=i: self.handle_click(idx))
            canvas.bind("<Enter>", lambda e, idx=i: self.on_hover_enter(idx))
            canvas.bind("<Leave>", lambda e, idx=i: self.on_hover_leave(idx))

            row = i // 3
            col = i % 3
            canvas.grid(row=row, column=col, padx=5, pady=5)
            self.canvases.append(canvas)

        # Barra controlli compatta (2 righe)
        controls_frame = tk.Frame(root, bg=BG_MAIN)
        controls_frame.pack(pady=(10, 14), padx=16)

        self.mode_btn = FlatBlackTextButton(
            controls_frame,
            text="Modalità: vs CPU",
            command=self.cycle_mode,
            width=155,
            height=34,
            bg=COLOR_BTN_SEC,
            hover_bg=COLOR_BTN_SEC_HOVER,
            fg=COLOR_BTN_TEXT,
        )
        self.mode_btn.grid(row=0, column=0, padx=4, pady=4)

        self.symbol_btn = FlatBlackTextButton(
            controls_frame,
            text=f"Simbolo: {self.human_player}",
            command=self.toggle_symbol,
            width=125,
            height=34,
            bg=COLOR_BTN_SEC,
            hover_bg=COLOR_BTN_SEC_HOVER,
            fg=COLOR_BTN_TEXT,
        )
        self.symbol_btn.grid(row=0, column=1, padx=4, pady=4)

        self.difficulty_var = tk.StringVar(value="Medio")
        self.difficulty_menu = tk.OptionMenu(
            controls_frame,
            self.difficulty_var,
            "Facile",
            "Medio",
            "Difficile",
            "Estremo",
            command=lambda _: self.reset_game(),
        )
        self.difficulty_menu.config(
            font=("Segoe UI", 9, "bold"),
            bg=COLOR_BTN_SEC,
            fg=COLOR_BTN_TEXT,
            activebackground=COLOR_BTN_SEC_HOVER,
            activeforeground=COLOR_BTN_TEXT,
            relief="flat",
            highlightthickness=0,
            padx=8,
            pady=4,
            cursor="hand2",
        )
        self.difficulty_menu["menu"].config(
            bg=BG_PANEL,
            fg=COLOR_TEXT,
            activebackground=COLOR_BTN,
            activeforeground=COLOR_BTN_TEXT,
        )
        self.difficulty_menu.grid(row=0, column=2, padx=4, pady=4)

        self.restart_btn = FlatBlackTextButton(
            controls_frame,
            text="Nuova partita",
            command=self.reset_game,
            width=288,
            height=34,
            bg=COLOR_BTN,
            hover_bg=COLOR_BTN_HOVER,
            fg=COLOR_BTN_TEXT,
        )
        self.restart_btn.grid(row=1, column=0, columnspan=2, sticky="ew", padx=4, pady=(6, 0))

        self.reset_score_btn = FlatBlackTextButton(
            controls_frame,
            text="Azzera punteggio",
            command=self.reset_scores,
            width=135,
            height=34,
            bg=COLOR_BTN_SEC,
            hover_bg=COLOR_BTN_SEC_HOVER,
            fg=COLOR_BTN_TEXT,
        )
        self.reset_score_btn.grid(row=1, column=2, sticky="ew", padx=4, pady=(6, 0))

        self.update_ranked_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def build_menu_bar(self):
        menubar = tk.Menu(self.root)

        game_menu = tk.Menu(menubar, tearoff=0)
        game_menu.add_command(label="Nuova partita", command=self.reset_game)
        game_menu.add_command(label="Azzera punteggio", command=self.reset_scores)
        game_menu.add_separator()
        game_menu.add_command(label="Esci", command=self.on_close)
        menubar.add_cascade(label="Partita", menu=game_menu)

        mode_menu = tk.Menu(menubar, tearoff=0)
        mode_menu.add_command(label="vs CPU", command=lambda: self.select_mode("cpu"))
        mode_menu.add_command(label="2 Giocatori", command=lambda: self.select_mode("local"))
        mode_menu.add_command(label="Online (Casual)", command=lambda: self.select_mode("online"))
        mode_menu.add_command(label="Competitiva (Classifica)", command=lambda: self.select_mode("ranked"))
        menubar.add_cascade(label="Modalità", menu=mode_menu)

        x_color_menu = tk.Menu(menubar, tearoff=0)
        for color_name in COLOR_PRESETS:
            x_color_menu.add_radiobutton(
                label=color_name,
                variable=self.x_color_var,
                value=color_name,
                command=self.on_color_change,
            )
        menubar.add_cascade(label="Colore X", menu=x_color_menu)

        o_color_menu = tk.Menu(menubar, tearoff=0)
        for color_name in COLOR_PRESETS:
            o_color_menu.add_radiobutton(
                label=color_name,
                variable=self.o_color_var,
                value=color_name,
                command=self.on_color_change,
            )
        menubar.add_cascade(label="Colore O", menu=o_color_menu)

        self.root.config(menu=menubar)

    # --- Sistema Competitivo, Classifica e Barra Progresso (0% - 100%) ---

    def get_progress_percentage(self):
        clamped = max(0, min(self.win_streak, self.target_streak))
        return int(round((clamped / self.target_streak) * 100))

    def _format_leaderboard_text(self):
        entries = [
            e for e in self.leaderboard if e.get("id") != self.unique_player_id
        ]
        entries.append(
            {
                "id": self.unique_player_id,
                "streak": self.win_streak,
                "rank": get_rank_name(self.win_streak),
                "is_self": True,
            }
        )
        entries.sort(key=lambda item: (-item.get("streak", 0), item.get("id", "")))
        top3 = entries[:3]
        parts = []
        for pos, item in enumerate(top3, start=1):
            tag = "Tu" if item.get("is_self") else item.get("id", "?")
            pct = int(round((max(0, min(item.get("streak", 0), self.target_streak)) / self.target_streak) * 100))
            parts.append(f"#{pos} {tag}: {item.get('rank', 'Bronzo I')} ({pct}%)")
        return "Classifica: " + "  |  ".join(parts) if parts else "Classifica: In attesa..."

    def update_ranked_ui(self):
        pct = self.get_progress_percentage()
        rank_name = get_rank_name(self.win_streak)
        fill_w = int(round((pct / 100) * self.progress_width))
        fill_color = COLOR_PROG_MAX if pct >= 100 else COLOR_PROG_FILL

        self.rank_badge_label.config(text=f"Grado: {rank_name}  (Record: {self.best_streak})")
        self.progress_pct_label.config(text=f"{pct}%  ({self.win_streak}/{self.target_streak} vittorie di fila)")
        self.progress_canvas.coords(self.progress_fill_id, 0, 0, fill_w, self.progress_height)
        self.progress_canvas.itemconfigure(self.progress_fill_id, fill=fill_color)
        self.progress_canvas.itemconfigure(self.progress_text_id, text=f"{pct}%")
        self.leaderboard_label.config(text=self._format_leaderboard_text())

    def record_ranked_outcome(self, won):
        if self.mode != "ranked" or self.match_result_recorded:
            return
        self.match_result_recorded = True

        if won:
            self.ranked_wins += 1
            if self.win_streak < self.target_streak:
                self.win_streak += 1
            if self.win_streak > self.best_streak:
                self.best_streak = self.win_streak
            pct = self.get_progress_percentage()
            self.update_ranked_ui()
            if pct >= 100:
                self.update_status(
                    "100%! 10 vittorie di fila raggiunte — Grado Leggenda!",
                    COLOR_PROG_MAX,
                )
            else:
                self.update_status(
                    f"Vittoria competitiva! Avanzi a {pct}% ({self.win_streak}/10)",
                    COLOR_PROG_FILL,
                )
        else:
            self.ranked_losses += 1
            self.win_streak = 0
            self.update_ranked_ui()
            self.update_status(
                "Sconfitta competitiva: ricominci dall'inizio (0% • Bronzo I)",
                COLOR_PRESETS["Rosso Corallo"]["main"],
            )

        if self.room_id:
            self.outgoing_queue.put(
                {
                    "type": "ranked_result",
                    "won": bool(won),
                    "streak": self.win_streak,
                    "progress_pct": self.get_progress_percentage(),
                    "rank": get_rank_name(self.win_streak),
                }
            )

    # --- Gestione Rete / Matchmaking (Online Casual & Competitiva) ---

    def _build_ssl_context(self):
        if not self.server_url.startswith("wss://"):
            return None
        if certifi is not None:
            return ssl.create_default_context(cafile=certifi.where())
        return ssl.create_default_context()

    def start_network_session(self, queue_mode):
        if websockets is None:
            self.update_status("Installa 'websockets' per giocare in rete", COLOR_PRESETS["Rosso Corallo"]["main"])
            return

        self.stop_network_session()
        self.ws_stop_event.clear()
        self.active_network_mode = queue_mode
        self.is_searching = True
        self.room_id = None
        self.opponent_id = None
        self.online_symbol = None
        self.match_result_recorded = False
        self.id_label.config(text=f"ID Unico: {self.unique_player_id}  •  Connessione...")
        self.update_status("Connessione al server di matchmaking...", COLOR_MUTED)

        self.ws_thread = threading.Thread(target=self._run_ws_loop, daemon=True)
        self.ws_thread.start()

    def stop_network_session(self):
        self.ws_stop_event.set()
        self.active_network_mode = None
        self.is_searching = False
        self.my_id = None
        self.opponent_id = None
        self.room_id = None
        self.online_symbol = None
        self.match_result_recorded = False
        while not self.outgoing_queue.empty():
            try:
                self.outgoing_queue.get_nowait()
            except queue.Empty:
                break
        self.id_label.config(text=f"ID Unico: {self.unique_player_id}  •  Locale")

    def _run_ws_loop(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._ws_client_task())
        finally:
            loop.close()

    async def _ws_client_task(self):
        ssl_ctx = self._build_ssl_context()
        connect_kwargs = {"open_timeout": 20}
        if ssl_ctx is not None:
            connect_kwargs["ssl"] = ssl_ctx

        req_mode = self.active_network_mode or "online"

        try:
            async with websockets.connect(self.server_url, **connect_kwargs) as ws:
                await ws.send(
                    json.dumps(
                        {
                            "type": "find_match",
                            "queue_mode": req_mode,
                            "unique_id": self.unique_player_id,
                            "streak": self.win_streak if req_mode == "ranked" else 0,
                            "rank": get_rank_name(self.win_streak) if req_mode == "ranked" else None,
                        }
                    )
                )

                async def sender():
                    while not self.ws_stop_event.is_set():
                        try:
                            msg = self.outgoing_queue.get_nowait()
                            await ws.send(json.dumps(msg))
                        except queue.Empty:
                            await asyncio.sleep(0.05)

                async def receiver():
                    async for raw in ws:
                        if self.ws_stop_event.is_set():
                            break
                        data = json.loads(raw)
                        self.root.after(0, lambda d=data: self._handle_server_message(d))

                sender_task = asyncio.create_task(sender())
                receiver_task = asyncio.create_task(receiver())
                _, pending = await asyncio.wait(
                    [sender_task, receiver_task],
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
        except Exception as exc:
            err_msg = f"Errore: {type(exc).__name__}: {exc}"
            self.root.after(0, lambda m=err_msg: self.update_status(m, COLOR_PRESETS["Rosso Corallo"]["main"]))

    def _handle_server_message(self, data):
        msg_type = data.get("type")

        if msg_type == "welcome":
            assigned_id = data.get("player_id")
            if assigned_id and str(assigned_id).startswith("USR-"):
                self.unique_player_id = str(assigned_id)
            self.my_id = self.unique_player_id
            mode_tag = "Competitiva" if self.mode == "ranked" else "Online"
            self.id_label.config(text=f"ID Unico: {self.my_id}  •  {mode_tag}")
            self.update_status(f"In coda ({mode_tag}) per il matchmaking...", COLOR_MUTED)

        elif msg_type == "queued":
            self.is_searching = True
            self.update_status("In attesa di un altro giocatore...", COLOR_MUTED)

        elif msg_type == "match_found":
            self.is_searching = False
            self.room_id = data.get("room_id")
            self.online_symbol = data.get("symbol")
            self.opponent_id = data.get("opponent_id") or f"OPP-{uuid.uuid4().hex[:6].upper()}"
            self.match_result_recorded = False
            mode_tag = "Competitiva" if self.mode == "ranked" else "Online"
            self.id_label.config(text=f"ID: {self.my_id}  vs  {self.opponent_id}  ({mode_tag})")
            self._prepare_board_only()
            self.update_status(
                f"Incontro trovato! Sei {self.online_symbol}  •  Turno di {self.current_player}",
                self.get_symbol_palette(self.online_symbol)["main"] if self.online_symbol == "X" else COLOR_MUTED,
            )

        elif msg_type == "opponent_move":
            idx = data.get("index")
            opp_symbol = "O" if self.online_symbol == "X" else "X"
            if isinstance(idx, int) and 0 <= idx <= 8 and self.board[idx] == " " and not self.game_over:
                self.make_move(idx, opp_symbol, send_remote=False)

        elif msg_type == "leaderboard_update":
            board_items = data.get("leaderboard")
            if isinstance(board_items, list):
                parsed = []
                for item in board_items:
                    if isinstance(item, dict):
                        parsed.append(
                            {
                                "id": str(item.get("id", "?")),
                                "streak": int(item.get("streak", 0)),
                                "rank": str(item.get("rank", get_rank_name(int(item.get("streak", 0))))),
                                "is_self": str(item.get("id", "")) == self.unique_player_id,
                            }
                        )
                if parsed:
                    self.leaderboard = parsed
                    self.update_ranked_ui()

        elif msg_type == "rematch_start":
            self.match_result_recorded = False
            self._prepare_board_only()
            self.update_status(f"Rivincita avviata! Sei {self.online_symbol}  •  Turno di X", COLOR_MUTED)

        elif msg_type == "opponent_left":
            if self.mode == "ranked" and not self.game_over and self.room_id and not self.match_result_recorded:
                self.record_ranked_outcome(won=True)
            self.game_over = True
            self.room_id = None
            self.opponent_id = None
            self.id_label.config(text=f"ID Unico: {self.my_id}" if self.my_id else f"ID Unico: {self.unique_player_id}")
            self.update_status("L'avversario ha lasciato la partita.", COLOR_PRESETS["Rosso Corallo"]["main"])

    def on_close(self):
        self.stop_network_session()
        self.root.destroy()

    # --- Grafica X e O 3D (senza parti bianche, con effetto incavato interno) ---

    def get_symbol_palette(self, symbol):
        if symbol == "X":
            name = self.x_color_var.get() if hasattr(self, "x_color_var") else "Azzurro"
            return COLOR_PRESETS.get(name, COLOR_PRESETS["Azzurro"])
        name = self.o_color_var.get() if hasattr(self, "o_color_var") else "Rosso Corallo"
        return COLOR_PRESETS.get(name, COLOR_PRESETS["Rosso Corallo"])

    def on_color_change(self):
        x_pal = self.get_symbol_palette("X")
        o_pal = self.get_symbol_palette("O")
        self.x_score_title.config(fg=x_pal["main"])
        self.o_score_title.config(fg=o_pal["main"])
        self.redraw_board()

    def create_score_card(self, parent, title, accent_color, column):
        card = tk.Frame(parent, bg=BG_PANEL, padx=14, pady=6)
        card.grid(row=0, column=column, padx=5)

        title_lbl = tk.Label(
            card,
            text=title,
            font=("Segoe UI", 8, "bold"),
            bg=BG_PANEL,
            fg=accent_color,
        )
        title_lbl.pack()
        if column == 0:
            self.x_score_title = title_lbl
        elif column == 2:
            self.o_score_title = title_lbl

        lbl_val = tk.Label(
            card,
            text="0",
            font=("Segoe UI", 16, "bold"),
            bg=BG_PANEL,
            fg=COLOR_TEXT,
        )
        lbl_val.pack()
        return lbl_val

    def draw_x(self, canvas, highlighted=False):
        canvas.delete("all")
        s = self.cell_size
        pad = 24
        thickness = 16
        pal = self.get_symbol_palette("X")

        if highlighted:
            canvas.create_oval(10, 10, s - 10, s - 10, fill="", outline=WIN_GLOW, width=3)

        # Ombra esterna 3D
        off = 4
        canvas.create_line(pad + off, pad + off, s - pad + off, s - pad + off, fill=pal["shadow"], width=thickness, capstyle="round")
        canvas.create_line(s - pad + off, pad + off, pad + off, s - pad + off, fill=pal["shadow"], width=thickness, capstyle="round")

        # Corpo principale
        canvas.create_line(pad, pad, s - pad, s - pad, fill=pal["main"], width=thickness, capstyle="round")
        canvas.create_line(s - pad, pad, pad, s - pad, fill=pal["main"], width=thickness, capstyle="round")

        # Effetto incavato 3D interno (senza parti bianche)
        groove_w = 5
        d_pad = pad + 4
        canvas.create_line(d_pad + 1, d_pad + 1, s - d_pad + 1, s - d_pad + 1, fill=pal["shadow"], width=groove_w + 2, capstyle="round")
        canvas.create_line(s - d_pad + 1, d_pad + 1, d_pad + 1, s - d_pad + 1, fill=pal["shadow"], width=groove_w + 2, capstyle="round")

        canvas.create_line(d_pad - 1, d_pad - 1, s - d_pad - 1, s - d_pad - 1, fill="#0b071c", width=groove_w, capstyle="round")
        canvas.create_line(s - d_pad + 1, d_pad - 1, d_pad - 1, s - d_pad + 1, fill="#0b071c", width=groove_w, capstyle="round")

    def draw_o(self, canvas, highlighted=False):
        canvas.delete("all")
        s = self.cell_size
        pad = 22
        thickness = 16
        pal = self.get_symbol_palette("O")

        if highlighted:
            canvas.create_oval(10, 10, s - 10, s - 10, fill="", outline=WIN_GLOW, width=3)

        # Ombra esterna 3D
        off = 4
        canvas.create_oval(pad + off, pad + off, s - pad + off, s - pad + off, fill="", outline=pal["shadow"], width=thickness)

        # Corpo principale
        canvas.create_oval(pad, pad, s - pad, s - pad, fill="", outline=pal["main"], width=thickness)

        # Effetto incavato 3D interno (senza parti bianche)
        d_pad = pad + 5
        canvas.create_oval(d_pad + 1, d_pad + 1, s - d_pad + 1, s - d_pad + 1, fill="", outline=pal["shadow"], width=6)
        canvas.create_oval(d_pad, d_pad, s - d_pad, s - d_pad, fill="", outline="#0b071c", width=5)

    def redraw_board(self):
        win_set = set(self.winning_line) if self.winning_line else set()
        for idx, val in enumerate(self.board):
            canvas = self.canvases[idx]
            is_win = idx in win_set

            if is_win:
                canvas.config(bg=BG_WIN_CELL, highlightbackground=WIN_GLOW)
            else:
                canvas.config(bg=BG_CELL, highlightbackground="#3b2d73")

            if val == "X":
                self.draw_x(canvas, highlighted=is_win)
            elif val == "O":
                self.draw_o(canvas, highlighted=is_win)
            else:
                canvas.delete("all")

    def on_hover_enter(self, idx):
        if not self.game_over and not self.cpu_thinking and self.board[idx] == " ":
            self.canvases[idx].config(bg=BG_CELL_HOVER)

    def on_hover_leave(self, idx):
        if not self.game_over and self.board[idx] == " ":
            self.canvases[idx].config(bg=BG_CELL)

    # --- Stato, Modalità e Turni ---

    def update_scores(self):
        self.x_score_val.config(text=str(self.scores["X"]))
        self.draw_score_val.config(text=str(self.scores["Draws"]))
        self.o_score_val.config(text=str(self.scores["O"]))

    def reset_scores(self):
        self.scores = {"X": 0, "O": 0, "Draws": 0}
        self.update_scores()

    def status_prefix(self):
        if self.mode == "local":
            return "2 Giocatori"
        if self.mode == "online":
            return f"Online (Tu: {self.online_symbol or '?'})"
        if self.mode == "ranked":
            return f"Competitiva {self.get_progress_percentage()}% (Tu: {self.online_symbol or '?'})"
        return f"vs CPU ({self.difficulty_var.get()})  •  Tu: {self.human_player}"

    def update_status(self, message, color=COLOR_MUTED):
        self.status_label.config(text=message, fg=color)

    def _apply_ranked_panel_visibility(self):
        if self.mode == "ranked":
            self.ranked_panel.pack(fill="x", padx=20, pady=(4, 4))
            self.update_ranked_ui()
        else:
            self.ranked_panel.pack_forget()

    def select_mode(self, target_mode):
        self.mode = target_mode
        self._apply_ranked_panel_visibility()

        if self.mode == "cpu":
            self.mode_btn.config(text="Modalità: vs CPU")
            self.difficulty_menu.config(state="normal")
            self.symbol_btn.config(state="normal")
            self.stop_network_session()
            self.reset_game()
        elif self.mode == "local":
            self.mode_btn.config(text="Modalità: 2 Giocatori")
            self.difficulty_menu.config(state="disabled")
            self.symbol_btn.config(state="disabled")
            self.stop_network_session()
            self.reset_game()
        elif self.mode == "online":
            self.mode_btn.config(text="Modalità: Online")
            self.difficulty_menu.config(state="disabled")
            self.symbol_btn.config(state="disabled")
            self._prepare_board_only()
            self.start_network_session("online")
        elif self.mode == "ranked":
            self.mode_btn.config(text="Modalità: Competitiva")
            self.difficulty_menu.config(state="disabled")
            self.symbol_btn.config(state="disabled")
            self._prepare_board_only()
            self.start_network_session("ranked")

    def cycle_mode(self):
        order = ["cpu", "local", "online", "ranked"]
        next_mode = order[(order.index(self.mode) + 1) % len(order)]
        self.select_mode(next_mode)

    def toggle_symbol(self):
        if self.human_player == "X":
            self.human_player = "O"
            self.cpu_player = "X"
        else:
            self.human_player = "X"
            self.cpu_player = "O"
        self.symbol_btn.config(text=f"Simbolo: {self.human_player}")
        self.reset_game()

    def _prepare_board_only(self):
        self.board = [" "] * 9
        self.current_player = "X"
        self.game_over = False
        self.cpu_thinking = False
        self.winning_line = None
        self.match_result_recorded = False
        self.redraw_board()

    def reset_game(self):
        if self.mode in ("online", "ranked"):
            if self.room_id:
                self.outgoing_queue.put({"type": "rematch"})
            else:
                self._prepare_board_only()
                self.start_network_session(self.mode)
            return

        self._prepare_board_only()
        self.update_status(f"Turno di {self.current_player}  •  {self.status_prefix()}")

        if self.mode == "cpu" and self.current_player == self.cpu_player:
            self.schedule_computer_turn()

    def schedule_computer_turn(self):
        self.cpu_thinking = True
        self.update_status(f"Il computer ({self.cpu_player}) sta pensando...")
        self.root.after(350, self.play_computer_turn)

    def play_computer_turn(self):
        if self.game_over:
            self.cpu_thinking = False
            return
        comp_move = self.get_computer_move()
        self.cpu_thinking = False
        if comp_move is not None:
            self.make_move(comp_move, self.cpu_player)

    def handle_click(self, idx):
        if self.game_over or self.cpu_thinking or self.board[idx] != " ":
            return

        if self.mode == "cpu":
            if self.current_player == self.cpu_player:
                return
            self.make_move(idx, self.current_player)
            if not self.game_over and self.current_player == self.cpu_player:
                self.schedule_computer_turn()

        elif self.mode == "local":
            self.make_move(idx, self.current_player)

        elif self.mode in ("online", "ranked"):
            if not self.room_id or self.current_player != self.online_symbol:
                return
            self.make_move(idx, self.online_symbol, send_remote=True)

    def make_move(self, idx, player, send_remote=False):
        self.board[idx] = player

        if self.mode in ("online", "ranked") and send_remote:
            self.outgoing_queue.put({"type": "move", "index": idx})

        winning_line = self.check_winner(player)
        if winning_line:
            self.game_over = True
            self.winning_line = winning_line
            self.scores[player] += 1
            self.update_scores()
            self.redraw_board()

            if self.mode == "ranked" and self.online_symbol in ("X", "O"):
                self.record_ranked_outcome(won=(player == self.online_symbol))
                return

            if self.mode == "cpu" and player == self.cpu_player:
                self.update_status(f"Il computer ({player}) ha vinto!", self.get_symbol_palette(player)["main"])
            else:
                self.update_status(f"Complimenti! Giocatore {player} ha vinto!", self.get_symbol_palette(player)["main"])
            return

        if self.is_draw():
            self.game_over = True
            self.scores["Draws"] += 1
            self.update_scores()
            self.redraw_board()
            self.update_status("La partita è finita in pareggio!", COLOR_TEXT)
            return

        self.redraw_board()
        self.current_player = "O" if player == "X" else "X"
        self.update_status(f"Turno di {self.current_player}  •  {self.status_prefix()}")

    # --- Logica di Gioco e IA ---

    def check_winner(self, player):
        win_combinations = [
            (0, 1, 2), (3, 4, 5), (6, 7, 8),
            (0, 3, 6), (1, 4, 7), (2, 5, 8),
            (0, 4, 8), (2, 4, 6),
        ]
        for a, b, c in win_combinations:
            if self.board[a] == player and self.board[b] == player and self.board[c] == player:
                return (a, b, c)
        return None

    def is_draw(self):
        return " " not in self.board

    def find_winning_move(self, target_player):
        win_combinations = [
            (0, 1, 2), (3, 4, 5), (6, 7, 8),
            (0, 3, 6), (1, 4, 7), (2, 5, 8),
            (0, 4, 8), (2, 4, 6),
        ]
        for a, b, c in win_combinations:
            line = [self.board[a], self.board[b], self.board[c]]
            indices = [a, b, c]
            if line.count(target_player) == 2 and line.count(" ") == 1:
                empty_pos = line.index(" ")
                return indices[empty_pos]
        return None

    def evaluate_board(self):
        if self.check_winner(self.cpu_player):
            return 1
        if self.check_winner(self.human_player):
            return -1
        if self.is_draw():
            return 0
        return None

    def minimax(self, is_maximizing):
        score = self.evaluate_board()
        if score is not None:
            return score

        if is_maximizing:
            best_score = -10
            for i in range(9):
                if self.board[i] == " ":
                    self.board[i] = self.cpu_player
                    value = self.minimax(False)
                    self.board[i] = " "
                    if value > best_score:
                        best_score = value
            return best_score
        else:
            best_score = 10
            for i in range(9):
                if self.board[i] == " ":
                    self.board[i] = self.human_player
                    value = self.minimax(True)
                    self.board[i] = " "
                    if value < best_score:
                        best_score = value
            return best_score

    def get_best_move(self):
        best_score = -10
        best_moves = []

        for i in range(9):
            if self.board[i] == " ":
                self.board[i] = self.cpu_player
                score = self.minimax(False)
                self.board[i] = " "

                if score > best_score:
                    best_score = score
                    best_moves = [i]
                elif score == best_score:
                    best_moves.append(i)

        return random.choice(best_moves) if best_moves else None

    def minimax_alpha_beta_depth(self, depth, is_maximizing, alpha, beta):
        if self.check_winner(self.cpu_player):
            return 10 - depth
        if self.check_winner(self.human_player):
            return -10 + depth
        if self.is_draw():
            return 0

        if is_maximizing:
            best_score = float("-inf")
            for i in range(9):
                if self.board[i] == " ":
                    self.board[i] = self.cpu_player
                    value = self.minimax_alpha_beta_depth(depth + 1, False, alpha, beta)
                    self.board[i] = " "
                    if value > best_score:
                        best_score = value
                    if best_score > alpha:
                        alpha = best_score
                    if beta <= alpha:
                        break
            return best_score
        else:
            best_score = float("inf")
            for i in range(9):
                if self.board[i] == " ":
                    self.board[i] = self.human_player
                    value = self.minimax_alpha_beta_depth(depth + 1, True, alpha, beta)
                    self.board[i] = " "
                    if value < best_score:
                        best_score = value
                    if best_score < beta:
                        beta = best_score
                    if beta <= alpha:
                        break
            return best_score

    def get_extreme_move(self):
        search_order = [4, 0, 2, 6, 8, 1, 3, 5, 7]
        best_score = float("-inf")
        best_move = None

        for i in search_order:
            if self.board[i] == " ":
                self.board[i] = self.cpu_player
                score = self.minimax_alpha_beta_depth(0, False, float("-inf"), float("inf"))
                self.board[i] = " "

                if score > best_score:
                    best_score = score
                    best_move = i

        return best_move

    def get_computer_move(self):
        available_moves = [i for i in range(9) if self.board[i] == " "]
        if not available_moves:
            return None

        level = self.difficulty_var.get()

        if level == "Facile":
            return random.choice(available_moves)

        if level == "Medio":
            move = self.find_winning_move(self.cpu_player)
            if move is not None:
                return move
            move = self.find_winning_move(self.human_player)
            if move is not None:
                return move
            return random.choice(available_moves)

        if level == "Difficile":
            return self.get_best_move()

        return self.get_extreme_move()


def main():
    root = tk.Tk()
    TrisGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
