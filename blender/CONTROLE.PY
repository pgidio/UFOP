import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from tkinter.scrolledtext import ScrolledText
import serial
import serial.tools.list_ports
import threading
import queue
import time
import math
import random
import numpy as np
import socket
import json
import os
from datetime import datetime

# ==========================================================================
# PALETA / TIPOGRAFIA
# ==========================================================================
COR_AZUL_METAL = "#005BC5"
COR_PRETA = "#1C1C1C"
COR_PRATA = "#C0C0C0"
COR_BRANCO = "#F5F5F5"
COR_AMARELO = "#FFCC00"
COR_VERMELHO = "#D32F2F"

BG = COR_PRETA
SURFACE = "#232323"
SURF2 = "#2E2E2E"
SURF3 = "#3C3C3C"
SURF4 = "#4A4A4A"
BORDER = COR_AZUL_METAL
TEXT = COR_BRANCO
TEXT_DIM = "#9A9A9A"
ACCENT = COR_AZUL_METAL
ACCENT_HOVER = "#1E76E0"
BLUE = COR_AZUL_METAL
YELLOW = COR_AMARELO
RED = COR_VERMELHO
GREEN = "#2ECC71"
ORANGE = "#F97316"
PURPLE = "#C084FC"
CYAN = "#22D3EE"

J_COLORS = ["#2E8BFF", "#F97316", "#22D3EE", "#C084FC", "#F43F5E", "#34D399", "#FBBF24", "#A78BFA"]

FONT_TITLE = ("Segoe UI", 17, "bold")
FONT_SUBTITLE = ("Segoe UI", 9)
FONT_SECTION = ("Segoe UI", 8, "bold")
FONT_HEAD = ("Segoe UI", 10, "bold")
FONT_BODY = ("Segoe UI", 10)
FONT_SMALL = ("Segoe UI", 9)
FONT_TINY = ("Segoe UI", 8)
FONT_MONO = ("Consolas", 10)
FONT_MONO_SM = ("Consolas", 9)
FONT_BIG = ("Segoe UI", 13, "bold")


# ==========================================================================
# UTILITÁRIOS DE UI
# ==========================================================================
def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(c))) for c in rgb)


def interpolar_cor(cor_a, cor_b, t):
    a = hex_to_rgb(cor_a)
    b = hex_to_rgb(cor_b)
    return rgb_to_hex(tuple(a[i] + (b[i] - a[i]) * t for i in range(3)))


class Tooltip:
    def __init__(self, widget, texto):
        self.widget = widget
        self.texto = texto
        self.tip = None
        widget.bind("<Enter>", self._mostrar)
        widget.bind("<Leave>", self._esconder)

    def _mostrar(self, _event=None):
        if self.tip or not self.texto:
            return
        x = self.widget.winfo_rootx() + 16
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        try:
            self.tip.wm_attributes("-topmost", True)
        except tk.TclError:
            pass
        self.tip.wm_geometry(f"+{x}+{y}")
        tk.Label(
            self.tip, text=self.texto, bg="#101010", fg=COR_BRANCO,
            font=FONT_TINY, padx=8, pady=4, relief="solid", bd=1,
            justify="left", wraplength=260
        ).pack()

    def _esconder(self, _event=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


def card(parent, **kw):
    kw.setdefault("bg", SURFACE)
    kw.setdefault("highlightbackground", SURF3)
    kw.setdefault("highlightthickness", 1)
    return tk.Frame(parent, **kw)


def flat_btn(parent, text, cmd, bg=SURF2, fg=TEXT, hover=None, tooltip=None, **kw):
    b = tk.Button(
        parent, text=text, command=cmd,
        bg=bg, fg=fg, relief="flat",
        activebackground=hover or SURF4, activeforeground=fg,
        font=kw.pop("font", FONT_BODY), cursor="hand2", bd=0,
        padx=kw.pop("padx", 12), pady=kw.pop("pady", 6), **kw
    )
    if tooltip:
        Tooltip(b, tooltip)
    return b


# ==========================================================================
# MODELO DE DADOS
# ==========================================================================
class ConfiguracaoManipulador:
    def __init__(self):
        self.nome = "Manipulador Genérico"
        self.n_juntas = 6
        self.juntas_controle = []
        self.dh_params_controle = []
        self.dh_params_dh = []
        self.blender_map = {}
        self.servo_limits = {}
        self.juntas_invertidas = [2]
        self.blender_offset = {}              # {idx: graus} offset aplicado só no Blender
        self.dh_entries_dh = []

    def to_dict(self):
        return {
            "nome": self.nome,
            "n_juntas": self.n_juntas,
            "juntas_controle": self.juntas_controle,
            "dh_params_controle": self.dh_params_controle,
            "dh_params_dh": self.dh_params_dh,
            "blender_map": self.blender_map,
            "servo_limits": {str(k): v for k, v in self.servo_limits.items()},
            "juntas_invertidas": self.juntas_invertidas,
            "blender_offset": {str(k): v for k, v in self.blender_offset.items()},
        }

    def from_dict(self, d):
        self.nome = d.get("nome", self.nome)
        self.n_juntas = d.get("n_juntas", self.n_juntas)
        self.juntas_controle = d.get("juntas_controle", self.juntas_controle)
        self.dh_params_controle = d.get("dh_params_controle", self.dh_params_controle)
        self.dh_params_dh = d.get("dh_params_dh", self.dh_params_dh)
        self.blender_map = d.get("blender_map", self.blender_map)
        self.servo_limits = {int(k): v for k, v in d.get("servo_limits", {}).items()}
        self.juntas_invertidas = d.get("juntas_invertidas", self.juntas_invertidas)
        self.blender_offset = {int(k): v for k, v in d.get("blender_offset", {}).items()}


# ==========================================================================
# CINEMÁTICA DIRETA
# ==========================================================================
def dh_transform(theta, L, d, alpha):
    theta_rad = math.radians(theta)
    alpha_rad = math.radians(alpha)
    ct, st = math.cos(theta_rad), math.sin(theta_rad)
    ca, sa = math.cos(alpha_rad), math.sin(alpha_rad)
    return np.array([
        [ct, -st * ca, st * sa, L * ct],
        [st, ct * ca, -ct * sa, L * st],
        [0, sa, ca, d],
        [0, 0, 0, 1]
    ])


def calcular_cinematica_direta(joint_angles, dh_params):
    if not dh_params:
        return 0.0, 0.0, 0.0, np.eye(4)
    T = np.eye(4)
    for i, params in enumerate(dh_params):
        theta_dh, L, d, alpha = params
        theta = joint_angles[i] if i < len(joint_angles) else theta_dh
        T = T @ dh_transform(theta, L, d, alpha)
    return T[0, 3], T[1, 3], T[2, 3], T


def cinematica_completa(joint_angles, dh_params):
    pontos = [(0.0, 0.0, 0.0)]
    if not dh_params:
        return pontos
    T = np.eye(4)
    for i, params in enumerate(dh_params):
        theta_dh, L, d, alpha = params
        theta = joint_angles[i] if i < len(joint_angles) else theta_dh
        T = T @ dh_transform(theta, L, d, alpha)
        pontos.append((T[0, 3], T[1, 3], T[2, 3]))
    return pontos


def alcance_maximo(dh_params):
    alcance = sum(abs(L) + abs(d) for _theta, L, d, _alpha in dh_params)
    return max(alcance, 50.0)


# ==========================================================================
# CLIENTE BLENDER
# ==========================================================================
class BlenderClient:
    def __init__(self, host="127.0.0.1", port=65432, timeout=5.0):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.socket = None
        self.connected = False
        self._lock = threading.Lock()
        self._ultimo_erro = ""
        self._recv_buf = b""

    def connect(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(self.timeout)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            s.connect((self.host, self.port))
            self.socket = s
            self.connected = True
            self._recv_buf = b""
            return True
        except (OSError, socket.timeout) as e:
            self.connected = False
            self._ultimo_erro = str(e)
            return False

    def _enviar_bytes(self, payload: bytes) -> bool:
        try:
            self.socket.sendall(payload)
            return True
        except (OSError, socket.timeout) as e:
            self.connected = False
            self._ultimo_erro = str(e)
            return False

    def _ler_linha(self, tipo_esperado: str | None = None) -> dict | None:
        try:
            while True:
                while b"\n" not in self._recv_buf:
                    chunk = self.socket.recv(4096)
                    if not chunk:
                        self.connected = False
                        return None
                    self._recv_buf += chunk
                linha, self._recv_buf = self._recv_buf.split(b"\n", 1)
                linha = linha.strip()
                if not linha:
                    continue
                try:
                    resp = json.loads(linha.decode("utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue
                if tipo_esperado and resp.get("type") != tipo_esperado:
                    continue
                return resp
        except (OSError, socket.timeout):
            self.connected = False
            return None

    def send(self, command, tipo_esperado: str | None = None):
        if not self.connected or not self.socket:
            return None
        with self._lock:
            payload = json.dumps(command).encode("utf-8") + b"\n"
            if not self._enviar_bytes(payload):
                return None
            return self._ler_linha(tipo_esperado)

    def send_nowait(self, command):
        if not self.connected or not self.socket:
            return False
        with self._lock:
            payload = json.dumps(command).encode("utf-8") + b"\n"
            return self._enviar_bytes(payload)

    def set_angle(self, joint, value):
        return self.send({"type": "set_angle", "joint": joint, "value": value})

    def set_angles(self, angles):
        return self.send({"type": "set_angles", "angles": angles})

    def set_angles_nowait(self, angles):
        return self.send_nowait({"type": "set_angles", "angles": angles, "no_reply": True})

    def get_angles(self):
        return self.send({"type": "get_angles"})

    def ping(self):
        return self.send({"type": "ping"}, tipo_esperado="pong")

    def close(self):
        if self.socket:
            try:
                self.socket.close()
            except OSError:
                pass
            self.socket = None
        self.connected = False


# ==========================================================================
# APLICAÇÃO PRINCIPAL
# ==========================================================================
class RobotArmApp:
    SERVO_VELOCIDADE_GRAUS_POR_SEG = 300.0
    MARGEM_DANCA_MS = 250

    BLENDER_SUBPASSOS_POR_TRANSICAO = 30
    BLENDER_INTERVALO_MIN_MS = 16

    def __init__(self, root):
        self.root = root
        self.config = ConfiguracaoManipulador()

        self.servo_vars = []
        self.ser = None
        self.blender_client = None
        self.modo_atual = "fisico"
        self.conectado_blender = False
        self.animando = False

        self.poses = []
        self.fila_eventos = queue.Queue()

        self._pulse_t = 0.0

        self.dancando = False
        self._danca_thread = None
        self._danca_stop = threading.Event()

        self.dancando_blender = False
        self._danca_blender_thread = None
        self._danca_blender_stop = threading.Event()

        self.dancando_sinc = False
        self._danca_sinc_thread = None
        self._danca_sinc_stop = threading.Event()

        self.monitorando_real = False
        self._monitor_thread = None
        self._monitor_stop = threading.Event()
        self._ultimo_angulos_lidos = None
        self._monitor_intervalo_ms = 50
        self._monitor_forcar_par = False
        self._blender_monitor_contador = 0

        self._construir_janela()
        self._construir_menu()
        self._construir_ui()
        self.configurar_padrao()

        self.root.protocol("WM_DELETE_WINDOW", self._ao_fechar)
        self.root.after(100, self._drenar_fila_eventos)
        self.root.after(200, self._animar_pulso_conexao)
        self.root.after(1000, self._atualizar_relogio)

        self.log("Aplicação iniciada.", "info")

    # ------------------------------------------------------------------
    # JANELA / SCROLL
    # ------------------------------------------------------------------
    def _construir_janela(self):
        self.root.title("Cinemática Direta · Denavit-Hartenberg")
        self.root.geometry("1420x820")
        self.root.configure(bg=BG)
        self.root.minsize(1100, 650)

        self.main_canvas = tk.Canvas(self.root, bg=BG, highlightthickness=0)
        v_scroll = tk.Scrollbar(self.root, orient="vertical", command=self.main_canvas.yview)
        self.main_canvas.configure(yscrollcommand=v_scroll.set)
        v_scroll.pack(side="right", fill="y")
        self.main_canvas.pack(side="left", fill="both", expand=True)

        self.scrollable_frame = tk.Frame(self.main_canvas, bg=BG)
        self.canvas_window = self.main_canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")

        self.scrollable_frame.bind("<Configure>", lambda e: self.main_canvas.configure(scrollregion=self.main_canvas.bbox("all")))
        self.main_canvas.bind("<Configure>", lambda e: self.main_canvas.itemconfig(self.canvas_window, width=e.width))
        self.main_canvas.bind_all("<MouseWheel>", lambda e: self.main_canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TCombobox", fieldbackground=SURF2, background=SURF2,
                         foreground=TEXT, selectbackground=SURF3, selectforeground=TEXT,
                         bordercolor=BORDER, arrowcolor=TEXT_DIM, relief="flat", padding=4)
        style.map("TCombobox", fieldbackground=[("readonly", SURF2)], background=[("readonly", SURF2)])
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=SURF2, foreground=TEXT_DIM, padding=[16, 9], font=FONT_HEAD)
        style.map("TNotebook.Tab", background=[("selected", SURFACE)], foreground=[("selected", TEXT)])

    def _construir_menu(self):
        menubar = tk.Menu(self.root, bg=SURFACE, fg=TEXT, activebackground=ACCENT, activeforeground="#fff", bd=0)

        m_arquivo = tk.Menu(menubar, tearoff=0, bg=SURFACE, fg=TEXT, activebackground=ACCENT, activeforeground="#fff")
        m_arquivo.add_command(label="Salvar configuração...", command=self.salvar_configuracao)
        m_arquivo.add_command(label="Carregar configuração...", command=self.carregar_configuracao)
        m_arquivo.add_separator()
        m_arquivo.add_command(label="Restaurar padrão de fábrica", command=self.configurar_padrao)
        m_arquivo.add_separator()
        m_arquivo.add_command(label="Sair", command=self._ao_fechar)
        menubar.add_cascade(label="Arquivo", menu=m_arquivo)

        m_poses = tk.Menu(menubar, tearoff=0, bg=SURFACE, fg=TEXT, activebackground=ACCENT, activeforeground="#fff")
        m_poses.add_command(label="Exportar poses...", command=self.exportar_poses)
        m_poses.add_command(label="Importar poses...", command=self.importar_poses)
        menubar.add_cascade(label="Poses", menu=m_poses)

        m_ajuda = tk.Menu(menubar, tearoff=0, bg=SURFACE, fg=TEXT, activebackground=ACCENT, activeforeground="#fff")
        m_ajuda.add_command(label="Sobre", command=lambda: messagebox.showinfo(
            "Sobre",
            "Painel de Controle · Cinemática Direta DH\n"
            "Controle de manipulador robótico via Hiwonder LSC e/ou Blender."))
        menubar.add_cascade(label="Ajuda", menu=m_ajuda)

        self.root.config(menu=menubar)

    def _construir_ui(self):
        self._construir_header()
        corpo = tk.Frame(self.scrollable_frame, bg=BG)
        corpo.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        self._construir_card_conexao(corpo)

        self.notebook = ttk.Notebook(corpo)
        self.notebook.pack(fill="both", expand=True, pady=8)

        self.aba_controle = tk.Frame(self.notebook, bg=BG)
        self.aba_dh = tk.Frame(self.notebook, bg=BG)
        self.aba_poses = tk.Frame(self.notebook, bg=BG)
        self.aba_danca = tk.Frame(self.notebook, bg=BG)
        self.aba_danca_blender = tk.Frame(self.notebook, bg=BG)
        self.aba_danca_sinc = tk.Frame(self.notebook, bg=BG)
        self.aba_monitor = tk.Frame(self.notebook, bg=BG)
        self.aba_log = tk.Frame(self.notebook, bg=BG)

        self.notebook.add(self.aba_controle, text="🎮  Controle")
        self.notebook.add(self.aba_dh, text="📐  Parâmetros DH")
        self.notebook.add(self.aba_poses, text="⭐  Poses Salvas")
        self.notebook.add(self.aba_danca, text="💃  Dancinhas (Robô)")
        self.notebook.add(self.aba_danca_blender, text="🕺  Dança Blender")
        self.notebook.add(self.aba_danca_sinc, text="💃🕺  Dança Sincronizada")
        self.notebook.add(self.aba_monitor, text="📡  Monitor Blender")
        self.notebook.add(self.aba_log, text="🗒  Log")

        self._construir_aba_controle(self.aba_controle)
        self._construir_aba_dh(self.aba_dh)
        self._construir_aba_poses(self.aba_poses)
        self._construir_aba_danca(self.aba_danca)
        self._construir_aba_danca_blender(self.aba_danca_blender)
        self._construir_aba_danca_sinc(self.aba_danca_sinc)
        self._construir_aba_monitor(self.aba_monitor)
        self._construir_aba_log(self.aba_log)
        self._construir_status_bar()

    def _construir_header(self):
        hdr_wrap = tk.Frame(self.scrollable_frame, bg=SURFACE, height=64)
        hdr_wrap.pack(fill="x")
        hdr_wrap.pack_propagate(False)

        grad = tk.Canvas(hdr_wrap, height=3, bg=SURFACE, highlightthickness=0)
        grad.pack(fill="x", side="top")

        def desenhar_gradiente(event=None):
            grad.delete("all")
            largura = grad.winfo_width() or 1400
            passos = 60
            for i in range(passos):
                t = i / passos
                cor = interpolar_cor(BLUE, CYAN, t)
                x0 = int(largura * i / passos)
                x1 = int(largura * (i + 1) / passos)
                grad.create_rectangle(x0, 0, x1, 3, fill=cor, width=0)

        grad.bind("<Configure>", desenhar_gradiente)

        conteudo = tk.Frame(hdr_wrap, bg=SURFACE)
        conteudo.pack(fill="both", expand=True)

        tk.Label(conteudo, text="🤖", font=("Segoe UI", 20), bg=SURFACE).pack(side="left", padx=(18, 8))
        titulo_frame = tk.Frame(conteudo, bg=SURFACE)
        titulo_frame.pack(side="left")
        tk.Label(titulo_frame, text="Cinemática Direta · Denavit-Hartenberg", font=FONT_TITLE,
                 bg=SURFACE, fg=TEXT).pack(anchor="w")
        self.subtitulo_var = tk.StringVar(value="Manipulador Genérico  ·  6 juntas")
        tk.Label(titulo_frame, textvariable=self.subtitulo_var, font=FONT_SUBTITLE,
                 bg=SURFACE, fg=TEXT_DIM).pack(anchor="w")

        self.pulso_canvas = tk.Canvas(conteudo, width=22, height=22, bg=SURFACE, highlightthickness=0)
        self.pulso_canvas.pack(side="right", padx=20)

    def _construir_card_conexao(self, parent):
        c_conn = card(parent, padx=18, pady=14)
        c_conn.pack(fill="x", pady=(12, 6))

        tk.Label(c_conn, text="CONEXÃO", font=FONT_SECTION, bg=SURFACE, fg=TEXT_DIM).grid(
            row=0, column=0, columnspan=9, sticky="w", pady=(0, 10))

        tk.Label(c_conn, text="Porta:", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(row=1, column=0, sticky="w")
        self.combo_portas = ttk.Combobox(c_conn, width=13, state="readonly")
        self.combo_portas.grid(row=1, column=1, padx=(6, 2))

        flat_btn(c_conn, "↺ Atualizar", self.listar_portas).grid(row=1, column=2, padx=5)
        flat_btn(c_conn, "Conectar", self.conectar, bg=ACCENT, fg="#fff", hover=ACCENT_HOVER).grid(row=1, column=3, padx=5)
        flat_btn(c_conn, "Desconectar", self.desconectar, bg=RED, fg="#fff").grid(row=1, column=4, padx=5)

        self.status_var = tk.StringVar(value="○ Desconectado")
        self.lbl_status = tk.Label(c_conn, textvariable=self.status_var, font=FONT_BODY, bg=SURFACE, fg=RED)
        self.lbl_status.grid(row=1, column=5, padx=(20, 0), sticky="w")

        self.dot_fisico = tk.Canvas(c_conn, width=14, height=14, bg=SURFACE, highlightthickness=0)
        self.dot_fisico.grid(row=1, column=6, padx=(6, 0))

        tk.Label(c_conn, text="Blender:", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(row=2, column=0, sticky="w", pady=(8, 0))
        flat_btn(c_conn, "Conectar", self.conectar_blender, bg=BLUE, fg="#fff", hover=ACCENT_HOVER).grid(row=2, column=1, padx=5, pady=(8, 0))
        flat_btn(c_conn, "Desconectar", self.desconectar_blender, bg=RED, fg="#fff").grid(row=2, column=2, padx=5, pady=(8, 0))

        self.status_blender_var = tk.StringVar(value="○ Desconectado do Blender")
        self.lbl_status_blender = tk.Label(c_conn, textvariable=self.status_blender_var, font=FONT_BODY, bg=SURFACE, fg=RED)
        self.lbl_status_blender.grid(row=2, column=3, padx=(20, 0), pady=(8, 0), sticky="w")

        self.dot_blender = tk.Canvas(c_conn, width=14, height=14, bg=SURFACE, highlightthickness=0)
        self.dot_blender.grid(row=2, column=4, padx=(6, 0), pady=(8, 0))

        self.modo_var = tk.StringVar(value="Robô Físico")
        for i, valor in enumerate(["Robô Físico", "Simulação Blender", "Ambos"]):
            tk.Radiobutton(
                c_conn, text=valor, variable=self.modo_var, value=valor, command=self.alternar_modo,
                bg=SURFACE, fg=TEXT, selectcolor=SURF2, activebackground=SURFACE,
                activeforeground=TEXT, font=FONT_BODY
            ).grid(row=2, column=6 + i, padx=5, pady=(8, 0))

        self.status_modo_var = tk.StringVar(value="Modo: Robô Físico")
        tk.Label(c_conn, textvariable=self.status_modo_var, font=FONT_BODY, bg=SURFACE, fg=ACCENT).grid(
            row=1, column=8, rowspan=2, padx=20)

    def _construir_aba_controle(self, parent):
        linha_sup = tk.Frame(parent, bg=BG)
        linha_sup.pack(fill="both", expand=True, pady=6)

        esquerda = tk.Frame(linha_sup, bg=BG)
        esquerda.pack(side="left", fill="both", expand=True)
        direita = tk.Frame(linha_sup, bg=BG)
        direita.pack(side="left", fill="y", padx=(10, 0))

        self.frame_sliders = card(esquerda, padx=18, pady=14)
        self.frame_sliders.pack(fill="x")

        c_pos = card(esquerda, padx=18, pady=14)
        c_pos.pack(fill="x", pady=6)
        tk.Label(c_pos, text="POSIÇÃO DO EFETUADOR (parâmetros DE CONTROLE)",
                 font=FONT_SECTION, bg=SURFACE, fg=TEXT_DIM).grid(row=0, column=0, columnspan=6, sticky="w", pady=(0, 8))

        self.pos_x_var = tk.StringVar(value="0.0")
        self.pos_y_var = tk.StringVar(value="0.0")
        self.pos_z_var = tk.StringVar(value="0.0")
        for col, (label, var, color) in enumerate([("X", self.pos_x_var, BLUE), ("Y", self.pos_y_var, ACCENT), ("Z", self.pos_z_var, YELLOW)]):
            f = tk.Frame(c_pos, bg=SURF2, padx=12, pady=8)
            f.grid(row=1, column=col, padx=8, sticky="ew")
            tk.Label(f, text=label + ":", font=FONT_HEAD, bg=SURF2, fg=TEXT_DIM).pack(side="left")
            tk.Label(f, textvariable=var, font=("Consolas", 14, "bold"), bg=SURF2, fg=color, width=8, anchor="e").pack(side="left", padx=(8, 0))
            tk.Label(f, text="mm", font=FONT_SMALL, bg=SURF2, fg=TEXT_DIM).pack(side="left", padx=(4, 0))
        c_pos.grid_columnconfigure(0, weight=1)
        c_pos.grid_columnconfigure(1, weight=1)
        c_pos.grid_columnconfigure(2, weight=1)

        c_tempo = card(esquerda, padx=18, pady=14)
        c_tempo.pack(fill="x", pady=6)
        tk.Label(c_tempo, text="TEMPO DE MOVIMENTO", font=FONT_SECTION, bg=SURFACE, fg=TEXT_DIM).grid(
            row=0, column=0, columnspan=6, sticky="w", pady=(0, 8))
        tk.Label(c_tempo, text="Duração:", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(row=1, column=0, sticky="w")
        self.tempo_var = tk.IntVar(value=3000)
        tk.Scale(c_tempo, variable=self.tempo_var, from_=100, to=5000, orient="horizontal",
                 resolution=100, length=320, showvalue=False, bg=SURFACE, fg=TEXT, troughcolor=SURF2,
                 activebackground=YELLOW, highlightthickness=0, sliderlength=20, bd=0, cursor="hand2"
                 ).grid(row=1, column=2, padx=8)
        t_frame = tk.Frame(c_tempo, bg=SURF2, padx=6, pady=2)
        t_frame.grid(row=1, column=4, padx=6)
        tk.Label(t_frame, textvariable=self.tempo_var, width=5, anchor="e", font=("Consolas", 11, "bold"),
                 bg=SURF2, fg=YELLOW).pack(side="left")
        tk.Label(t_frame, text=" ms", font=FONT_SMALL, bg=SURF2, fg=TEXT_DIM).pack(side="left")

        c_btns = tk.Frame(esquerda, bg=BG)
        c_btns.pack(pady=16)
        flat_btn(c_btns, "⌖  Centralizar", self.centralizar).pack(side="left", padx=8)
        self.btn_mover = tk.Button(
            c_btns, text="▶  MOVER BRAÇO", command=self.mover_confirmar,
            bg=ACCENT, fg="#fff", relief="flat", activebackground=ACCENT_HOVER, activeforeground="#fff",
            font=FONT_BIG, cursor="hand2", bd=0, padx=34, pady=12
        )
        self.btn_mover.pack(side="left", padx=8)
        flat_btn(c_btns, "💾  Salvar Pose", self.salvar_pose).pack(side="left", padx=8)

        c_vis = card(direita, padx=14, pady=14)
        c_vis.pack(fill="y")
        tk.Label(c_vis, text="VISUALIZAÇÃO AO VIVO", font=FONT_SECTION, bg=SURFACE, fg=TEXT_DIM).pack(anchor="w", pady=(0, 8))
        tk.Label(c_vis, text="Vista Lateral", font=FONT_SMALL, bg=SURFACE, fg=TEXT_DIM).pack(anchor="w")
        self.canvas_lateral = tk.Canvas(c_vis, width=280, height=230, bg="#161616", highlightthickness=1, highlightbackground=SURF3)
        self.canvas_lateral.pack(pady=(2, 12))
        tk.Label(c_vis, text="Vista de Topo", font=FONT_SMALL, bg=SURFACE, fg=TEXT_DIM).pack(anchor="w")
        self.canvas_topo = tk.Canvas(c_vis, width=280, height=230, bg="#161616", highlightthickness=1, highlightbackground=SURF3)
        self.canvas_topo.pack(pady=(2, 4))

    def _construir_aba_dh(self, parent):
        frame_dh = card(parent, padx=18, pady=14)
        frame_dh.pack(fill="both", expand=True, pady=6)

        tk.Label(frame_dh, text="PARÂMETROS DH - 6 ELOS FIXOS", font=FONT_SECTION, bg=SURFACE, fg=TEXT_DIM).grid(
            row=0, column=0, columnspan=6, sticky="w", pady=(0, 12))

        frame_dh_pos = tk.Frame(frame_dh, bg=SURFACE, padx=10, pady=8)
        frame_dh_pos.grid(row=1, column=0, columnspan=6, sticky="ew", pady=(0, 10))
        tk.Label(frame_dh_pos, text="POSIÇÃO DO EFETUADOR:", font=FONT_HEAD, bg=SURFACE, fg=TEXT_DIM).pack(side="left", padx=(0, 15))

        self.pos_x_dh_var = tk.StringVar(value="0.0")
        self.pos_y_dh_var = tk.StringVar(value="0.0")
        self.pos_z_dh_var = tk.StringVar(value="0.0")
        for label, var, color in [("X:", self.pos_x_dh_var, BLUE), ("Y:", self.pos_y_dh_var, ACCENT), ("Z:", self.pos_z_dh_var, YELLOW)]:
            tk.Label(frame_dh_pos, text=label, font=FONT_BODY, bg=SURFACE, fg=color).pack(side="left")
            tk.Label(frame_dh_pos, textvariable=var, font=("Consolas", 11, "bold"), bg=SURFACE, fg=color, width=6, anchor="e").pack(side="left", padx=(2, 10))
            tk.Label(frame_dh_pos, text="mm", font=FONT_SMALL, bg=SURFACE, fg=TEXT_DIM).pack(side="left", padx=(0, 15))

        self.frame_dh_tabela = tk.Frame(frame_dh, bg=SURFACE)
        self.frame_dh_tabela.grid(row=2, column=0, columnspan=6, sticky="nsew", pady=(0, 10))
        frame_dh.grid_rowconfigure(2, weight=1)
        frame_dh.grid_columnconfigure(0, weight=1)

        c_dh_controls = tk.Frame(frame_dh, bg=SURFACE)
        c_dh_controls.grid(row=3, column=0, columnspan=6, pady=10)
        flat_btn(c_dh_controls, "↻ Atualizar DH", self.atualizar_dh_fixo, bg=ACCENT, fg="#fff", hover=ACCENT_HOVER).pack(side="left", padx=4)
        tk.Label(c_dh_controls, text="(6 elos fixos - independente do Controle)", font=FONT_SMALL, bg=SURFACE, fg=TEXT_DIM).pack(side="left", padx=15)

    def _construir_aba_poses(self, parent):
        c = card(parent, padx=18, pady=14)
        c.pack(fill="both", expand=True, pady=6)
        tk.Label(c, text="POSES SALVAS", font=FONT_SECTION, bg=SURFACE, fg=TEXT_DIM).pack(anchor="w", pady=(0, 10))

        corpo = tk.Frame(c, bg=SURFACE)
        corpo.pack(fill="both", expand=True)

        lista_frame = tk.Frame(corpo, bg=SURFACE)
        lista_frame.pack(side="left", fill="both", expand=True)
        self.lista_poses = tk.Listbox(
            lista_frame, bg=SURF2, fg=TEXT, selectbackground=ACCENT, selectforeground="#fff",
            font=FONT_MONO_SM, height=16, activestyle="none", selectmode="extended",
            highlightthickness=0, bd=0
        )
        self.lista_poses.pack(side="left", fill="both", expand=True)
        scroll_poses = tk.Scrollbar(lista_frame, command=self.lista_poses.yview)
        scroll_poses.pack(side="left", fill="y")
        self.lista_poses.config(yscrollcommand=scroll_poses.set)

        botoes = tk.Frame(corpo, bg=SURFACE)
        botoes.pack(side="left", fill="y", padx=(16, 0))
        tk.Label(botoes, text="Nome da pose:", font=FONT_SMALL, bg=SURFACE, fg=TEXT_DIM).pack(anchor="w")
        self.nome_pose_var = tk.StringVar(value="")
        tk.Entry(botoes, textvariable=self.nome_pose_var, bg=SURF2, fg=TEXT, font=FONT_BODY,
                  relief="flat", insertbackground=TEXT, width=22).pack(pady=(2, 10))
        flat_btn(botoes, "💾  Salvar pose atual", self.salvar_pose, bg=ACCENT, fg="#fff", hover=ACCENT_HOVER).pack(fill="x", pady=3)
        flat_btn(botoes, "↩  Carregar selecionada", self.carregar_pose_selecionada).pack(fill="x", pady=3)
        flat_btn(botoes, "🗑  Excluir selecionada(s)", self.excluir_poses_selecionadas, bg=RED, fg="#fff").pack(fill="x", pady=3)
        tk.Frame(botoes, bg=SURF3, height=1).pack(fill="x", pady=10)
        flat_btn(botoes, "▶▶  Reproduzir sequência", self.reproduzir_sequencia, bg=PURPLE, fg="#1C1C1C").pack(fill="x", pady=3)
        tk.Frame(botoes, bg=SURF3, height=1).pack(fill="x", pady=10)
        flat_btn(botoes, "⬇  Exportar poses (.json)", self.exportar_poses).pack(fill="x", pady=3)
        flat_btn(botoes, "⬆  Importar poses (.json)", self.importar_poses).pack(fill="x", pady=3)

    def _construir_aba_danca(self, parent):
        c_ctrl = card(parent, padx=18, pady=14)
        c_ctrl.pack(fill="x", pady=6)
        tk.Label(c_ctrl, text="CONTROLE DE DANÇA · ROBÔ FÍSICO", font=FONT_SECTION, bg=SURFACE, fg=TEXT_DIM).grid(
            row=0, column=0, columnspan=8, sticky="w", pady=(0, 12))

        tk.Label(c_ctrl, text="Duração do passo:", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(row=2, column=0, sticky="w", pady=4)
        self.danca_tempo_var = tk.IntVar(value=1200)
        tk.Scale(c_ctrl, variable=self.danca_tempo_var, from_=300, to=5000, orient="horizontal",
                 resolution=100, length=260, showvalue=False, bg=SURFACE, fg=TEXT, troughcolor=SURF2,
                 activebackground=CYAN, highlightthickness=0, sliderlength=18, bd=0, cursor="hand2"
                 ).grid(row=2, column=1, columnspan=3, padx=8, sticky="w")
        t_frame = tk.Frame(c_ctrl, bg=SURF2, padx=6, pady=2)
        t_frame.grid(row=2, column=4, padx=8)
        tk.Label(t_frame, textvariable=self.danca_tempo_var, width=5, anchor="e",
                 font=("Consolas", 11, "bold"), bg=SURF2, fg=CYAN).pack(side="left")
        tk.Label(t_frame, text=" ms", font=FONT_SMALL, bg=SURF2, fg=TEXT_DIM).pack(side="left")

        tk.Label(c_ctrl, text="Amplitude:", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(row=4, column=0, sticky="w", pady=4)
        self.danca_amplitude_var = tk.IntVar(value=80)
        tk.Scale(c_ctrl, variable=self.danca_amplitude_var, from_=20, to=100, orient="horizontal",
                 resolution=5, length=260, showvalue=False, bg=SURFACE, fg=TEXT, troughcolor=SURF2,
                 activebackground=CYAN, highlightthickness=0, sliderlength=18, bd=0, cursor="hand2"
                 ).grid(row=4, column=1, columnspan=3, padx=8, sticky="w")
        a_frame = tk.Frame(c_ctrl, bg=SURF2, padx=6, pady=2)
        a_frame.grid(row=4, column=4, padx=8)
        tk.Label(a_frame, textvariable=self.danca_amplitude_var, width=5, anchor="e",
                 font=("Consolas", 11, "bold"), bg=SURF2, fg=CYAN).pack(side="left")
        tk.Label(a_frame, text=" %", font=FONT_SMALL, bg=SURF2, fg=TEXT_DIM).pack(side="left")

        tk.Label(c_ctrl, text="Repetições:", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(row=6, column=0, sticky="w", pady=4)
        self.danca_repeticoes_var = tk.StringVar(value="0 (infinito)")
        ttk.Combobox(c_ctrl, textvariable=self.danca_repeticoes_var, state="readonly", width=14,
                     values=["0 (infinito)", "10", "20", "30", "50", "100"]).grid(row=6, column=1, padx=8, pady=4, sticky="w")

        tk.Label(c_ctrl, text="Tipo de dança:", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(row=6, column=2, sticky="e", padx=(20, 4), pady=4)
        self.danca_tipo_var = tk.StringVar(value="Aleatória")
        ttk.Combobox(c_ctrl, textvariable=self.danca_tipo_var, state="readonly", width=18,
                     values=["Aleatória", "Suave (senoidal)", "Robótica", "Ondas", "Explosiva"]
                     ).grid(row=6, column=3, columnspan=2, padx=8, pady=4, sticky="w")

        b_frame = tk.Frame(c_ctrl, bg=SURFACE)
        b_frame.grid(row=7, column=0, columnspan=8, pady=(14, 0))
        self.btn_danca_start = tk.Button(
            b_frame, text="💃  INICIAR DANÇA (ROBÔ)", command=self.iniciar_danca,
            bg=PURPLE, fg="#1C1C1C", relief="flat", activebackground="#A855F7", activeforeground="#1C1C1C",
            font=FONT_BIG, cursor="hand2", bd=0, padx=30, pady=10
        )
        self.btn_danca_start.pack(side="left", padx=8)
        self.btn_danca_stop = tk.Button(
            b_frame, text="⏹  PARAR", command=self.parar_danca,
            bg=RED, fg="#fff", relief="flat", activebackground="#B71C1C", activeforeground="#fff",
            font=FONT_HEAD, cursor="hand2", bd=0, padx=24, pady=10, state="disabled"
        )
        self.btn_danca_stop.pack(side="left", padx=8)

        self.danca_status_var = tk.StringVar(value="○ Dança parada")
        self.lbl_danca_status = tk.Label(c_ctrl, textvariable=self.danca_status_var,
                                          font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM)
        self.lbl_danca_status.grid(row=8, column=0, columnspan=8, sticky="w", pady=(10, 0))

        c_log = card(parent, padx=18, pady=14)
        c_log.pack(fill="both", expand=True, pady=6)
        tk.Label(c_log, text="HISTÓRICO (ROBÔ)", font=FONT_SECTION, bg=SURFACE, fg=TEXT_DIM).pack(anchor="w", pady=(0, 8))
        self.texto_danca = ScrolledText(c_log, bg="#141414", fg=TEXT, font=FONT_MONO_SM, height=12,
                                         bd=0, insertbackground=TEXT, wrap="word", state="disabled")
        self.texto_danca.pack(fill="both", expand=True)
        self.texto_danca.tag_config("info", foreground=CYAN)
        self.texto_danca.tag_config("mov", foreground=GREEN)
        self.texto_danca.tag_config("aviso", foreground=YELLOW)
        self.texto_danca.tag_config("erro", foreground=RED)

    def _construir_aba_danca_blender(self, parent):
        c_ctrl = card(parent, padx=18, pady=14)
        c_ctrl.pack(fill="x", pady=6)
        tk.Label(c_ctrl, text="CONTROLE DE DANÇA · BLENDER (SUAVE)", font=FONT_SECTION,
                 bg=SURFACE, fg=TEXT_DIM).grid(row=0, column=0, columnspan=8, sticky="w", pady=(0, 12))

        tk.Label(c_ctrl, text="Envia muitas posições intermediárias — movimento contínuo, sem teletransporte.",
                 font=FONT_TINY, bg=SURFACE, fg=TEXT_DIM).grid(row=1, column=0, columnspan=8, sticky="w", pady=(0, 10))

        tk.Label(c_ctrl, text="Duração da transição:", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(row=2, column=0, sticky="w", pady=4)
        self.danca_blender_tempo_var = tk.IntVar(value=1500)
        tk.Scale(c_ctrl, variable=self.danca_blender_tempo_var, from_=300, to=5000, orient="horizontal",
                 resolution=100, length=260, showvalue=False, bg=SURFACE, fg=TEXT, troughcolor=SURF2,
                 activebackground=PURPLE, highlightthickness=0, sliderlength=18, bd=0, cursor="hand2"
                 ).grid(row=2, column=1, columnspan=3, padx=8, sticky="w")
        t_frame = tk.Frame(c_ctrl, bg=SURF2, padx=6, pady=2)
        t_frame.grid(row=2, column=4, padx=8)
        tk.Label(t_frame, textvariable=self.danca_blender_tempo_var, width=5, anchor="e",
                 font=("Consolas", 11, "bold"), bg=SURF2, fg=PURPLE).pack(side="left")
        tk.Label(t_frame, text=" ms", font=FONT_SMALL, bg=SURF2, fg=TEXT_DIM).pack(side="left")

        tk.Label(c_ctrl, text="Amplitude:", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(row=4, column=0, sticky="w", pady=4)
        self.danca_blender_amplitude_var = tk.IntVar(value=80)
        tk.Scale(c_ctrl, variable=self.danca_blender_amplitude_var, from_=20, to=100, orient="horizontal",
                 resolution=5, length=260, showvalue=False, bg=SURFACE, fg=TEXT, troughcolor=SURF2,
                 activebackground=PURPLE, highlightthickness=0, sliderlength=18, bd=0, cursor="hand2"
                 ).grid(row=4, column=1, columnspan=3, padx=8, sticky="w")
        a_frame = tk.Frame(c_ctrl, bg=SURF2, padx=6, pady=2)
        a_frame.grid(row=4, column=4, padx=8)
        tk.Label(a_frame, textvariable=self.danca_blender_amplitude_var, width=5, anchor="e",
                 font=("Consolas", 11, "bold"), bg=SURF2, fg=PURPLE).pack(side="left")
        tk.Label(a_frame, text=" %", font=FONT_SMALL, bg=SURF2, fg=TEXT_DIM).pack(side="left")

        tk.Label(c_ctrl, text="Repetições:", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(row=6, column=0, sticky="w", pady=4)
        self.danca_blender_repeticoes_var = tk.StringVar(value="0 (infinito)")
        ttk.Combobox(c_ctrl, textvariable=self.danca_blender_repeticoes_var, state="readonly", width=14,
                     values=["0 (infinito)", "10", "20", "30", "50", "100"]).grid(row=6, column=1, padx=8, pady=4, sticky="w")

        tk.Label(c_ctrl, text="Tipo de dança:", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(row=6, column=2, sticky="e", padx=(20, 4), pady=4)
        self.danca_blender_tipo_var = tk.StringVar(value="Suave (senoidal)")
        ttk.Combobox(c_ctrl, textvariable=self.danca_blender_tipo_var, state="readonly", width=18,
                     values=["Aleatória", "Suave (senoidal)", "Robótica", "Ondas", "Explosiva"]
                     ).grid(row=6, column=3, columnspan=2, padx=8, pady=4, sticky="w")

        b_frame = tk.Frame(c_ctrl, bg=SURFACE)
        b_frame.grid(row=7, column=0, columnspan=8, pady=(14, 0))
        self.btn_danca_blender_start = tk.Button(
            b_frame, text="🕺  INICIAR DANÇA (BLENDER)", command=self.iniciar_danca_blender,
            bg=PURPLE, fg="#1C1C1C", relief="flat", activebackground="#A855F7", activeforeground="#1C1C1C",
            font=FONT_BIG, cursor="hand2", bd=0, padx=30, pady=10
        )
        self.btn_danca_blender_start.pack(side="left", padx=8)
        self.btn_danca_blender_stop = tk.Button(
            b_frame, text="⏹  PARAR", command=self.parar_danca_blender,
            bg=RED, fg="#fff", relief="flat", activebackground="#B71C1C", activeforeground="#fff",
            font=FONT_HEAD, cursor="hand2", bd=0, padx=24, pady=10, state="disabled"
        )
        self.btn_danca_blender_stop.pack(side="left", padx=8)

        self.danca_blender_status_var = tk.StringVar(value="○ Dança parada")
        self.lbl_danca_blender_status = tk.Label(c_ctrl, textvariable=self.danca_blender_status_var,
                                                   font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM)
        self.lbl_danca_blender_status.grid(row=8, column=0, columnspan=8, sticky="w", pady=(10, 0))

        c_log = card(parent, padx=18, pady=14)
        c_log.pack(fill="both", expand=True, pady=6)
        tk.Label(c_log, text="HISTÓRICO (BLENDER)", font=FONT_SECTION, bg=SURFACE, fg=TEXT_DIM).pack(anchor="w", pady=(0, 8))
        self.texto_danca_blender = ScrolledText(c_log, bg="#141414", fg=TEXT, font=FONT_MONO_SM, height=12,
                                                  bd=0, insertbackground=TEXT, wrap="word", state="disabled")
        self.texto_danca_blender.pack(fill="both", expand=True)
        self.texto_danca_blender.tag_config("info", foreground=CYAN)
        self.texto_danca_blender.tag_config("mov", foreground=GREEN)
        self.texto_danca_blender.tag_config("aviso", foreground=YELLOW)
        self.texto_danca_blender.tag_config("erro", foreground=RED)

    def _construir_aba_danca_sinc(self, parent):
        c_info = card(parent, padx=18, pady=14)
        c_info.pack(fill="x", pady=6)
        tk.Label(c_info, text="DANÇA SINCRONIZADA · ROBÔ FÍSICO + BLENDER",
                 font=FONT_SECTION, bg=SURFACE, fg=TEXT_DIM).grid(
            row=0, column=0, columnspan=8, sticky="w", pady=(0, 8))

        tk.Label(c_info,
                 text="O robô físico recebe comandos moveServos (mesmo comportamento da aba 'Dancinhas (Robô)').\n"
                      "O Blender recebe a mesma pose final, mas animado por sub-passos interpolados (movimento suave).\n"
                      "Ambos executam a mesma sequência de poses, com o Blender 'alisado' no tempo.",
                 font=FONT_TINY, bg=SURFACE, fg=TEXT_DIM, justify="left").grid(
            row=1, column=0, columnspan=8, sticky="w", pady=(0, 10))

        c_ctrl = card(parent, padx=18, pady=14)
        c_ctrl.pack(fill="x", pady=6)

        tk.Label(c_ctrl, text="Duração do passo (robô):", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(
            row=2, column=0, sticky="w", pady=4)
        self.danca_sinc_tempo_var = tk.IntVar(value=1200)
        tk.Scale(c_ctrl, variable=self.danca_sinc_tempo_var, from_=300, to=5000, orient="horizontal",
                 resolution=100, length=260, showvalue=False, bg=SURFACE, fg=TEXT, troughcolor=SURF2,
                 activebackground=GREEN, highlightthickness=0, sliderlength=18, bd=0, cursor="hand2"
                 ).grid(row=2, column=1, columnspan=3, padx=8, sticky="w")
        t_frame = tk.Frame(c_ctrl, bg=SURF2, padx=6, pady=2)
        t_frame.grid(row=2, column=4, padx=8)
        tk.Label(t_frame, textvariable=self.danca_sinc_tempo_var, width=5, anchor="e",
                 font=("Consolas", 11, "bold"), bg=SURF2, fg=GREEN).pack(side="left")
        tk.Label(t_frame, text=" ms", font=FONT_SMALL, bg=SURF2, fg=TEXT_DIM).pack(side="left")

        tk.Label(c_ctrl, text="Sub-passos Blender:", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(
            row=3, column=0, sticky="w", pady=4)
        self.danca_sinc_subpassos_var = tk.IntVar(value=30)
        tk.Scale(c_ctrl, variable=self.danca_sinc_subpassos_var, from_=5, to=80, orient="horizontal",
                 resolution=1, length=260, showvalue=False, bg=SURFACE, fg=TEXT, troughcolor=SURF2,
                 activebackground=CYAN, highlightthickness=0, sliderlength=18, bd=0, cursor="hand2"
                 ).grid(row=3, column=1, columnspan=3, padx=8, sticky="w")
        sp_frame = tk.Frame(c_ctrl, bg=SURF2, padx=6, pady=2)
        sp_frame.grid(row=3, column=4, padx=8)
        tk.Label(sp_frame, textvariable=self.danca_sinc_subpassos_var, width=5, anchor="e",
                 font=("Consolas", 11, "bold"), bg=SURF2, fg=CYAN).pack(side="left")
        tk.Label(sp_frame, text=" passos", font=FONT_SMALL, bg=SURF2, fg=TEXT_DIM).pack(side="left")

        tk.Label(c_ctrl, text="Amplitude:", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(
            row=4, column=0, sticky="w", pady=4)
        self.danca_sinc_amplitude_var = tk.IntVar(value=80)
        tk.Scale(c_ctrl, variable=self.danca_sinc_amplitude_var, from_=20, to=100, orient="horizontal",
                 resolution=5, length=260, showvalue=False, bg=SURFACE, fg=TEXT, troughcolor=SURF2,
                 activebackground=GREEN, highlightthickness=0, sliderlength=18, bd=0, cursor="hand2"
                 ).grid(row=4, column=1, columnspan=3, padx=8, sticky="w")
        a_frame = tk.Frame(c_ctrl, bg=SURF2, padx=6, pady=2)
        a_frame.grid(row=4, column=4, padx=8)
        tk.Label(a_frame, textvariable=self.danca_sinc_amplitude_var, width=5, anchor="e",
                 font=("Consolas", 11, "bold"), bg=SURF2, fg=GREEN).pack(side="left")
        tk.Label(a_frame, text=" %", font=FONT_SMALL, bg=SURF2, fg=TEXT_DIM).pack(side="left")

        tk.Label(c_ctrl, text="Repetições:", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(
            row=6, column=0, sticky="w", pady=4)
        self.danca_sinc_repeticoes_var = tk.StringVar(value="0 (infinito)")
        ttk.Combobox(c_ctrl, textvariable=self.danca_sinc_repeticoes_var, state="readonly", width=14,
                     values=["0 (infinito)", "10", "20", "30", "50", "100"]).grid(
            row=6, column=1, padx=8, pady=4, sticky="w")

        tk.Label(c_ctrl, text="Tipo de dança:", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(
            row=6, column=2, sticky="e", padx=(20, 4), pady=4)
        self.danca_sinc_tipo_var = tk.StringVar(value="Suave (senoidal)")
        ttk.Combobox(c_ctrl, textvariable=self.danca_sinc_tipo_var, state="readonly", width=18,
                     values=["Aleatória", "Suave (senoidal)", "Robótica", "Ondas", "Explosiva"]
                     ).grid(row=6, column=3, columnspan=2, padx=8, pady=4, sticky="w")

        b_frame = tk.Frame(c_ctrl, bg=SURFACE)
        b_frame.grid(row=7, column=0, columnspan=8, pady=(14, 0))
        self.btn_danca_sinc_start = tk.Button(
            b_frame, text="💃🕺  INICIAR DANÇA SINCRONIZADA", command=self.iniciar_danca_sinc,
            bg=GREEN, fg="#0C0C0C", relief="flat", activebackground="#27AE60", activeforeground="#0C0C0C",
            font=FONT_BIG, cursor="hand2", bd=0, padx=30, pady=10
        )
        self.btn_danca_sinc_start.pack(side="left", padx=8)
        self.btn_danca_sinc_stop = tk.Button(
            b_frame, text="⏹  PARAR", command=self.parar_danca_sinc,
            bg=RED, fg="#fff", relief="flat", activebackground="#B71C1C", activeforeground="#fff",
            font=FONT_HEAD, cursor="hand2", bd=0, padx=24, pady=10, state="disabled"
        )
        self.btn_danca_sinc_stop.pack(side="left", padx=8)

        self.danca_sinc_status_var = tk.StringVar(value="○ Dança parada")
        self.lbl_danca_sinc_status = tk.Label(c_ctrl, textvariable=self.danca_sinc_status_var,
                                                font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM)
        self.lbl_danca_sinc_status.grid(row=8, column=0, columnspan=8, sticky="w", pady=(10, 0))

        c_log = card(parent, padx=18, pady=14)
        c_log.pack(fill="both", expand=True, pady=6)
        tk.Label(c_log, text="HISTÓRICO (SINCRONIZADO)", font=FONT_SECTION, bg=SURFACE, fg=TEXT_DIM).pack(
            anchor="w", pady=(0, 8))
        self.texto_danca_sinc = ScrolledText(c_log, bg="#141414", fg=TEXT, font=FONT_MONO_SM, height=12,
                                               bd=0, insertbackground=TEXT, wrap="word", state="disabled")
        self.texto_danca_sinc.pack(fill="both", expand=True)
        self.texto_danca_sinc.tag_config("info", foreground=CYAN)
        self.texto_danca_sinc.tag_config("mov", foreground=GREEN)
        self.texto_danca_sinc.tag_config("aviso", foreground=YELLOW)
        self.texto_danca_sinc.tag_config("erro", foreground=RED)

    def _construir_aba_monitor(self, parent):
        c_ctrl = card(parent, padx=18, pady=14)
        c_ctrl.pack(fill="x", pady=6)
        tk.Label(c_ctrl, text="MONITOR BLENDER · O BLENDER ACOMPANHA O ROBÔ REAL",
                 font=FONT_SECTION, bg=SURFACE, fg=TEXT_DIM).grid(
            row=0, column=0, columnspan=8, sticky="w", pady=(0, 12))

        tk.Label(c_ctrl,
                 text="Lê constantemente os ângulos reais do robô (get_angles) e replica no Blender.\n"
                      "Funciona durante qualquer movimento: manual, dança, sequência de poses, etc.",
                 font=FONT_TINY, bg=SURFACE, fg=TEXT_DIM, justify="left").grid(
            row=1, column=0, columnspan=8, sticky="w", pady=(0, 10))

        tk.Label(c_ctrl, text="Frequência de leitura (Hz):", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(
            row=2, column=0, sticky="w", pady=4)
        self.monitor_hz_var = tk.IntVar(value=20)
        tk.Scale(c_ctrl, variable=self.monitor_hz_var, from_=5, to=50, orient="horizontal",
                 resolution=1, length=260, showvalue=False, bg=SURFACE, fg=TEXT, troughcolor=SURF2,
                 activebackground=GREEN, highlightthickness=0, sliderlength=18, bd=0, cursor="hand2"
                 ).grid(row=2, column=1, columnspan=3, padx=8, sticky="w")
        hz_frame = tk.Frame(c_ctrl, bg=SURF2, padx=6, pady=2)
        hz_frame.grid(row=2, column=4, padx=8)
        tk.Label(hz_frame, textvariable=self.monitor_hz_var, width=5, anchor="e",
                 font=("Consolas", 11, "bold"), bg=SURF2, fg=GREEN).pack(side="left")
        tk.Label(hz_frame, text=" Hz", font=FONT_SMALL, bg=SURF2, fg=TEXT_DIM).pack(side="left")

        tk.Label(c_ctrl, text="Filtro (suavização):", font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM).grid(
            row=3, column=0, sticky="w", pady=4)
        self.monitor_filtro_var = tk.IntVar(value=30)
        tk.Scale(c_ctrl, variable=self.monitor_filtro_var, from_=0, to=90, orient="horizontal",
                 resolution=5, length=260, showvalue=False, bg=SURFACE, fg=TEXT, troughcolor=SURF2,
                 activebackground=GREEN, highlightthickness=0, sliderlength=18, bd=0, cursor="hand2"
                 ).grid(row=3, column=1, columnspan=3, padx=8, sticky="w")
        f_frame = tk.Frame(c_ctrl, bg=SURF2, padx=6, pady=2)
        f_frame.grid(row=3, column=4, padx=8)
        tk.Label(f_frame, textvariable=self.monitor_filtro_var, width=5, anchor="e",
                 font=("Consolas", 11, "bold"), bg=SURF2, fg=GREEN).pack(side="left")
        tk.Label(f_frame, text=" %", font=FONT_SMALL, bg=SURF2, fg=TEXT_DIM).pack(side="left")

        tk.Label(c_ctrl,
                 text="0% = replica exatamente o lido · 90% = movimento muito suave (mas mais atrasado)",
                 font=FONT_TINY, bg=SURFACE, fg=TEXT_DIM).grid(row=4, column=0, columnspan=8, sticky="w")

        b_frame = tk.Frame(c_ctrl, bg=SURFACE)
        b_frame.grid(row=5, column=0, columnspan=8, pady=(14, 0))
        self.btn_monitor_start = tk.Button(
            b_frame, text="📡  INICIAR MONITORAMENTO", command=self.iniciar_monitor,
            bg=GREEN, fg="#0C0C0C", relief="flat", activebackground="#27AE60", activeforeground="#0C0C0C",
            font=FONT_BIG, cursor="hand2", bd=0, padx=30, pady=10)
        self.btn_monitor_start.pack(side="left", padx=8)
        self.btn_monitor_stop = tk.Button(
            b_frame, text="⏹  PARAR", command=self.parar_monitor,
            bg=RED, fg="#fff", relief="flat", activebackground="#B71C1C", activeforeground="#fff",
            font=FONT_HEAD, cursor="hand2", bd=0, padx=24, pady=10, state="disabled")
        self.btn_monitor_stop.pack(side="left", padx=8)

        self.monitor_status_var = tk.StringVar(value="○ Monitoramento desligado")
        self.lbl_monitor_status = tk.Label(c_ctrl, textvariable=self.monitor_status_var,
                                            font=FONT_BODY, bg=SURFACE, fg=TEXT_DIM)
        self.lbl_monitor_status.grid(row=6, column=0, columnspan=8, sticky="w", pady=(10, 0))

        c_ang = card(parent, padx=18, pady=14)
        c_ang.pack(fill="x", pady=6)
        tk.Label(c_ang, text="ÂNGULOS LIDOS DO ROBÔ (AO VIVO)", font=FONT_SECTION,
                 bg=SURFACE, fg=TEXT_DIM).pack(anchor="w", pady=(0, 8))

        self.monitor_angulos_frame = tk.Frame(c_ang, bg=SURFACE)
        self.monitor_angulos_frame.pack(fill="x")
        self.monitor_angulos_labels = []

        c_log = card(parent, padx=18, pady=14)
        c_log.pack(fill="both", expand=True, pady=6)
        tk.Label(c_log, text="HISTÓRICO (MONITOR)", font=FONT_SECTION, bg=SURFACE, fg=TEXT_DIM).pack(
            anchor="w", pady=(0, 8))
        self.texto_monitor = ScrolledText(c_log, bg="#141414", fg=TEXT, font=FONT_MONO_SM, height=10,
                                           bd=0, insertbackground=TEXT, wrap="word", state="disabled")
        self.texto_monitor.pack(fill="both", expand=True)
        self.texto_monitor.tag_config("info", foreground=CYAN)
        self.texto_monitor.tag_config("mov", foreground=GREEN)
        self.texto_monitor.tag_config("aviso", foreground=YELLOW)
        self.texto_monitor.tag_config("erro", foreground=RED)

    def _escrever_log_monitor(self, nivel, mensagem):
        ts = datetime.now().strftime("%H:%M:%S")
        self.texto_monitor.config(state="normal")
        self.texto_monitor.insert("end", f"[{ts}] ", "info")
        self.texto_monitor.insert("end", f"{mensagem}\n", nivel)
        self.texto_monitor.see("end")
        self.texto_monitor.config(state="disabled")

    def _escrever_log_danca_sinc(self, nivel, mensagem):
        ts = datetime.now().strftime("%H:%M:%S")
        self.texto_danca_sinc.config(state="normal")
        self.texto_danca_sinc.insert("end", f"[{ts}] ", "info")
        self.texto_danca_sinc.insert("end", f"{mensagem}\n", nivel)
        self.texto_danca_sinc.see("end")
        self.texto_danca_sinc.config(state="disabled")

    def _atualizar_painel_angulos(self, angulos):
        n = len(angulos)
        while len(self.monitor_angulos_labels) < n:
            idx = len(self.monitor_angulos_labels)
            cor = J_COLORS[idx % len(J_COLORS)]
            f = tk.Frame(self.monitor_angulos_frame, bg=SURF2, padx=10, pady=6)
            f.pack(side="left", padx=4, pady=2)
            nome = self.config.juntas_controle[idx][0] if idx < len(self.config.juntas_controle) else f"J{idx+1}"
            tk.Label(f, text=nome, font=FONT_SMALL, bg=SURF2, fg=cor).pack()
            v = tk.StringVar(value="--")
            tk.Label(f, textvariable=v, font=("Consolas", 13, "bold"), bg=SURF2, fg=cor).pack()
            self.monitor_angulos_labels.append(v)

        for i, val in enumerate(angulos):
            if i < len(self.monitor_angulos_labels):
                self.monitor_angulos_labels[i].set(f"{int(round(val))}°")

    def iniciar_monitor(self):
        if self.monitorando_real:
            return
        if not self.ser:
            messagebox.showerror("Sem conexão", "Conecte-se ao robô físico primeiro.")
            return
        if not self.conectado_blender or not self.blender_client:
            messagebox.showerror("Sem conexão", "Conecte-se ao Blender primeiro.")
            return

        self.monitorando_real = True
        self._monitor_stop.clear()
        self.btn_monitor_start.config(state="disabled")
        self.btn_monitor_stop.config(state="normal")
        self.monitor_status_var.set("● Monitorando...")
        self.lbl_monitor_status.config(fg=GREEN)
        self._escrever_log_monitor("info", "Monitoramento iniciado.")
        self._ultimo_angulos_lidos = None

        self._monitor_thread = threading.Thread(target=self._loop_monitor, daemon=True)
        self._monitor_thread.start()

    def parar_monitor(self):
        if not self.monitorando_real:
            return
        self._monitor_stop.set()
        self.monitorando_real = False
        self.btn_monitor_start.config(state="normal")
        self.btn_monitor_stop.config(state="disabled")
        self.monitor_status_var.set("○ Monitoramento desligado")
        self.lbl_monitor_status.config(fg=TEXT_DIM)
        self._escrever_log_monitor("aviso", "Monitoramento interrompido pelo usuário.")

    def _enviar_pose_blender_monitor(self, angulos):
        if not self.conectado_blender or not self.blender_client:
            return False
        angles_b = {}
        for i in range(min(len(angulos), len(self.config.juntas_controle))):
            nome = self.config.juntas_controle[i][0]
            if nome in self.config.blender_map:
                angles_b[self.config.blender_map[nome]] = self._angulo_para_blender(i, angulos[i])
        ok = self.blender_client.set_angles_nowait(angles_b)
        if not ok and self.blender_client and not self.blender_client.connected:
            self.conectado_blender = False
            self.fila_eventos.put(("blender_status", False, "socket fechado pelo servidor"))
        return ok

    def _loop_monitor(self):
        while not self._monitor_stop.is_set():
            hz = max(1, self.monitor_hz_var.get())
            intervalo = 1.0 / hz

            angulos_reais = None
            if self.ser:
                try:
                    self.ser.write(b"LSC.getAngles()\r\n")
                    t0 = time.time()
                    linhas = []
                    while time.time() - t0 < 0.2:
                        if self.ser.in_waiting:
                            linha = self.ser.readline().decode(errors="ignore").strip()
                            if linha:
                                linhas.append(linha)
                                if "[" in linha and "]" in linha:
                                    break
                        else:
                            time.sleep(0.005)
                    for ln in linhas:
                        if "[" in ln and "]" in ln:
                            try:
                                valores = json.loads(ln)
                                if isinstance(valores, list) and len(valores) >= len(self.config.juntas_controle):
                                    angulos_reais = valores[:len(self.config.juntas_controle)]
                                    break
                            except json.JSONDecodeError:
                                pass
                except serial.SerialException as e:
                    self.fila_eventos.put(("monitor_log", "erro", f"Serial: {e}"))
                    self._monitor_stop.wait(0.5)
                    continue

            if angulos_reais is not None:
                angulos_graus = []
                for i, v in enumerate(angulos_reais):
                    if i >= len(self.config.juntas_controle):
                        break
                    servo_id = self.config.juntas_controle[i][4]
                    if servo_id in self.config.servo_limits:
                        min_s, max_s = self.config.servo_limits[servo_id]
                        min_a = self.config.juntas_controle[i][1]
                        max_a = self.config.juntas_controle[i][2]
                        if max_s - min_s != 0:
                            a = (v - min_s) / (max_s - min_s) * (max_a - min_a) + min_a
                        else:
                            a = min_a
                    else:
                        a = (v - 122) / (750 / 180) - 90
                    if i in self.config.juntas_invertidas:
                        a = -a
                    angulos_graus.append(a)

                filtro = self.monitor_filtro_var.get() / 100.0
                if self._ultimo_angulos_lidos is not None and len(self._ultimo_angulos_lidos) == len(angulos_graus):
                    angulos_suaves = [
                        self._ultimo_angulos_lidos[i] * filtro + angulos_graus[i] * (1 - filtro)
                        for i in range(len(angulos_graus))
                    ]
                else:
                    angulos_suaves = angulos_graus

                self._ultimo_angulos_lidos = angulos_suaves

                self.fila_eventos.put(("monitor_angulos", list(angulos_suaves)))
                self._enviar_pose_blender_monitor(angulos_suaves)

            self._monitor_stop.wait(intervalo)

        self._ultimo_angulos_lidos = None

    def _construir_aba_log(self, parent):
        c = card(parent, padx=18, pady=14)
        c.pack(fill="both", expand=True, pady=6)

        topo = tk.Frame(c, bg=SURFACE)
        topo.pack(fill="x")
        tk.Label(topo, text="LOG DE EVENTOS E COMANDOS", font=FONT_SECTION, bg=SURFACE, fg=TEXT_DIM).pack(side="left")
        flat_btn(topo, "Limpar", self._limpar_log).pack(side="right")

        self.texto_log = ScrolledText(
            c, bg="#141414", fg=TEXT, font=FONT_MONO_SM, height=24, bd=0,
            insertbackground=TEXT, wrap="word", state="disabled"
        )
        self.texto_log.pack(fill="both", expand=True, pady=(10, 0))
        self.texto_log.tag_config("info", foreground=CYAN)
        self.texto_log.tag_config("aviso", foreground=YELLOW)
        self.texto_log.tag_config("erro", foreground=RED)
        self.texto_log.tag_config("envio", foreground=GREEN)

    def _construir_status_bar(self):
        footer = tk.Frame(self.scrollable_frame, bg=SURFACE, height=32)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)

        tk.Label(footer, text="Cores do Robô: Azul Metalizado • Preto Fosco • Prata • Branco • Amarelo • Vermelho",
                 font=FONT_SMALL, bg=SURFACE, fg=TEXT_DIM).pack(side="left", padx=18)

        self.relogio_var = tk.StringVar(value="")
        tk.Label(footer, textvariable=self.relogio_var, font=FONT_MONO_SM, bg=SURFACE, fg=TEXT_DIM).pack(side="right", padx=18)

    # ==================================================================
    # LOG / FILA DE EVENTOS
    # ==================================================================
    def log(self, mensagem, nivel="info"):
        self.fila_eventos.put(("log", nivel, mensagem))

    def _drenar_fila_eventos(self):
        try:
            while True:
                item = self.fila_eventos.get_nowait()
                tipo = item[0]
                if tipo == "log":
                    _, nivel, msg = item
                    self._escrever_log(nivel, msg)
                elif tipo == "serial_status":
                    _, ok, msg = item
                    self._aplicar_status_serial(ok, msg)
                elif tipo == "blender_status":
                    _, ok, msg = item
                    self._aplicar_status_blender(ok, msg)
                elif tipo == "blender_resposta":
                    _, ok, msg = item
                    if ok:
                        messagebox.showinfo("Sucesso", msg)
                    else:
                        messagebox.showerror("Erro", msg)
                elif tipo == "danca_status":
                    _, texto, cor = item
                    self.danca_status_var.set(texto)
                    self.lbl_danca_status.config(fg=cor)
                elif tipo == "danca_log":
                    _, nivel, msg = item
                    self._escrever_log_danca(nivel, msg)
                elif tipo == "danca_pose":
                    _, angulos = item
                    self._aplicar_pose_interface(angulos)
                elif tipo == "danca_blender_status":
                    _, texto, cor = item
                    self.danca_blender_status_var.set(texto)
                    self.lbl_danca_blender_status.config(fg=cor)
                elif tipo == "danca_blender_log":
                    _, nivel, msg = item
                    self._escrever_log_danca_blender(nivel, msg)
                elif tipo == "danca_blender_pose":
                    _, angulos = item
                    self._aplicar_pose_interface(angulos)
                elif tipo == "danca_sinc_status":
                    _, texto, cor = item
                    self.danca_sinc_status_var.set(texto)
                    self.lbl_danca_sinc_status.config(fg=cor)
                elif tipo == "danca_sinc_log":
                    _, nivel, msg = item
                    self._escrever_log_danca_sinc(nivel, msg)
                elif tipo == "danca_sinc_pose":
                    _, angulos = item
                    self._aplicar_pose_interface(angulos)
                elif tipo == "monitor_log":
                    _, nivel, msg = item
                    self._escrever_log_monitor(nivel, msg)
                elif tipo == "monitor_angulos":
                    _, angulos = item
                    self._atualizar_painel_angulos(angulos)
        except queue.Empty:
            pass
        self.root.after(80, self._drenar_fila_eventos)

    def _escrever_log(self, nivel, mensagem):
        ts = datetime.now().strftime("%H:%M:%S")
        self.texto_log.config(state="normal")
        self.texto_log.insert("end", f"[{ts}] ", "info")
        self.texto_log.insert("end", f"{mensagem}\n", nivel)
        self.texto_log.see("end")
        self.texto_log.config(state="disabled")

    def _escrever_log_danca(self, nivel, mensagem):
        ts = datetime.now().strftime("%H:%M:%S")
        self.texto_danca.config(state="normal")
        self.texto_danca.insert("end", f"[{ts}] ", "info")
        self.texto_danca.insert("end", f"{mensagem}\n", nivel)
        self.texto_danca.see("end")
        self.texto_danca.config(state="disabled")

    def _escrever_log_danca_blender(self, nivel, mensagem):
        ts = datetime.now().strftime("%H:%M:%S")
        self.texto_danca_blender.config(state="normal")
        self.texto_danca_blender.insert("end", f"[{ts}] ", "info")
        self.texto_danca_blender.insert("end", f"{mensagem}\n", nivel)
        self.texto_danca_blender.see("end")
        self.texto_danca_blender.config(state="disabled")

    def _limpar_log(self):
        self.texto_log.config(state="normal")
        self.texto_log.delete("1.0", "end")
        self.texto_log.config(state="disabled")

    def _animar_pulso_conexao(self):
        self._pulse_t += 0.12
        raio = 3 + 2.2 * abs(math.sin(self._pulse_t))

        for canvas, ativo in ((self.dot_fisico, self.ser is not None), (self.dot_blender, self.conectado_blender)):
            canvas.delete("all")
            cor = GREEN if ativo else RED
            canvas.create_oval(7 - raio, 7 - raio, 7 + raio, 7 + raio, fill=cor, outline="")
            if ativo:
                canvas.create_oval(7 - 6, 7 - 6, 7 + 6, 7 + 6, outline=cor, width=1)

        self.pulso_canvas.delete("all")
        geral_ok = (self.ser is not None) or self.conectado_blender
        cor_geral = GREEN if geral_ok else TEXT_DIM
        self.pulso_canvas.create_oval(11 - raio, 11 - raio, 11 + raio, 11 + raio, fill=cor_geral, outline="")

        self.root.after(90, self._animar_pulso_conexao)

    def _atualizar_relogio(self):
        self.relogio_var.set(datetime.now().strftime("%d/%m/%Y  %H:%M:%S"))
        self.root.after(1000, self._atualizar_relogio)

    # ==================================================================
    # CONFIGURAÇÃO PADRÃO
    # ==================================================================
    def configurar_padrao(self):
        self.config.nome = "Manipulador Genérico"
        self.config.n_juntas = 6
        self.config.juntas_controle = [
            ["Base", -90, 90, 0, 6],
            ["Ombro", 0, 180, 90, 5],
            ["Cotovelo", -90, 90, 0, 4],
            ["Punho Rot.", -90, 90, 0, 3],
            ["Punho Incl.", -90, 90, 0, 2],
            ["Garra", -90, 90, 0, 1],
        ]
        self.config.dh_params_controle = [
            [0, 0, 69, 90],
            [0, 95, 0, 0],
            [0, 95, 0, 0],
            [0, 169, 0, -90],
        ]
        self.config.dh_params_dh = [[0, 0, 0, 0] for _ in range(6)]
        self.config.blender_map = {
            "Base": "BASE", "Ombro": "J1", "Cotovelo": "J2",
            "Punho Rot.": "J3", "Punho Incl.": "J4", "Garra": "J5",
        }
        self.config.servo_limits = {6: [122, 872], 5: [122, 872], 4: [122, 872],
                                     3: [122, 872], 2: [122, 872], 1: [122, 872]}
        self.config.juntas_invertidas = [2]
        self.config.blender_offset = {1: 180}   # Ombro +180° só no Blender
        self.subtitulo_var.set(f"{self.config.nome}  ·  {self.config.n_juntas} juntas")
        self._recriar_interface()
        self.log("Configuração padrão de fábrica carregada.", "info")

    def salvar_configuracao(self):
        caminho = filedialog.asksaveasfilename(
            title="Salvar configuração", defaultextension=".json",
            initialfile="config_manipulador.json", filetypes=[("JSON", "*.json")])
        if not caminho:
            return
        try:
            with open(caminho, "w", encoding="utf-8") as f:
                json.dump(self.config.to_dict(), f, ensure_ascii=False, indent=2)
            self.log(f"Configuração salva em: {caminho}", "info")
        except OSError as e:
            self.log(f"Falha ao salvar configuração: {e}", "erro")

    def carregar_configuracao(self):
        caminho = filedialog.askopenfilename(title="Carregar configuração", filetypes=[("JSON", "*.json")])
        if not caminho:
            return
        try:
            with open(caminho, "r", encoding="utf-8") as f:
                self.config.from_dict(json.load(f))
            self.subtitulo_var.set(f"{self.config.nome}  ·  {self.config.n_juntas} juntas")
            self._recriar_interface()
            self.log(f"Configuração carregada de: {caminho}", "info")
        except (OSError, json.JSONDecodeError, KeyError, ValueError) as e:
            self.log(f"Falha ao carregar configuração: {e}", "erro")

    def _recriar_interface(self):
        self._criar_sliders()
        self._criar_tabela_dh_fixa()
        self.root.after(80, self.atualizar_posicao_controle)
        self.root.after(80, self.atualizar_posicao_dh)

    # ==================================================================
    # SLIDERS
    # ==================================================================
    def _criar_sliders(self):
        self.servo_vars = []
        for widget in self.frame_sliders.winfo_children():
            widget.destroy()

        tk.Label(self.frame_sliders, text="CONTROLE DO MANIPULADOR", font=FONT_SECTION,
                 bg=SURFACE, fg=TEXT_DIM).grid(row=0, column=0, columnspan=8, sticky="w", pady=(0, 6))

        for i, (label, lo, hi, default, canal) in enumerate(self.config.juntas_controle):
            row = i + 2
            color = J_COLORS[i % len(J_COLORS)]

            pill = tk.Frame(self.frame_sliders, bg=color, width=4, height=24)
            pill.grid(row=row, column=0, sticky="w", pady=3, padx=(0, 6))

            marca = " ↺" if i in self.config.juntas_invertidas else ""
            if i in self.config.blender_offset:
                off = self.config.blender_offset[i]
                marca += f"  (Blender {off:+d}°)"
            tk.Label(self.frame_sliders, text=label + marca, width=15, anchor="w", font=FONT_HEAD,
                     bg=SURFACE, fg=color).grid(row=row, column=0, sticky="w", padx=(10, 0), pady=3)

            tk.Label(self.frame_sliders, text=f"{lo}°", font=FONT_SMALL, bg=SURFACE, fg=TEXT_DIM,
                     width=5, anchor="e").grid(row=row, column=1, padx=2)

            sv = tk.IntVar(value=default)
            self.servo_vars.append(sv)

            tk.Scale(
                self.frame_sliders, variable=sv, from_=lo, to=hi, orient="horizontal",
                resolution=1, length=250, showvalue=False, bg=SURFACE, fg=TEXT, troughcolor=SURF2,
                activebackground=color, highlightthickness=0, sliderlength=20, bd=0, cursor="hand2",
                command=lambda *_: self._on_slider_change()
            ).grid(row=row, column=2, padx=8)

            tk.Label(self.frame_sliders, text=f"{hi}°", font=FONT_SMALL, bg=SURFACE, fg=TEXT_DIM,
                     width=5, anchor="w").grid(row=row, column=3, padx=2)

            val_frame = tk.Frame(self.frame_sliders, bg=SURF2, padx=6, pady=2)
            val_frame.grid(row=row, column=4, padx=6)
            tk.Label(val_frame, textvariable=sv, width=5, anchor="e", font=("Consolas", 11, "bold"),
                     bg=SURF2, fg=color).pack(side="left")
            tk.Label(val_frame, text="°", font=FONT_SMALL, bg=SURF2, fg=TEXT_DIM).pack(side="left")

            tk.Label(self.frame_sliders, text=f"Servo {canal}", font=FONT_SMALL, bg=SURFACE, fg=TEXT_DIM,
                     width=8, anchor="center").grid(row=row, column=5, padx=6)

    def _on_slider_change(self):
        self.atualizar_posicao_controle()
        self.atualizar_posicao_dh()
        self._atualizar_visualizador()

    def _criar_tabela_dh_fixa(self):
        for widget in self.frame_dh_tabela.winfo_children():
            widget.destroy()
        headers = ["Elo", "θ (°)", "L (mm)", "d (mm)", "α (°)", "Transformação"]
        for col, header in enumerate(headers):
            tk.Label(self.frame_dh_tabela, text=header, font=FONT_HEAD, bg=SURFACE, fg=ACCENT,
                     width=12 if col < 5 else 14, anchor="center").grid(row=0, column=col, padx=4, pady=4, sticky="ew")

        while len(self.config.dh_params_dh) < 6:
            self.config.dh_params_dh.append([0, 0, 0, 0])

        self.config.dh_entries_dh = []
        for row in range(6):
            params = self.config.dh_params_dh[row]
            i = row + 1
            tk.Label(self.frame_dh_tabela, text=str(row + 1), font=FONT_BODY, bg=SURFACE, fg=TEXT).grid(row=i, column=0, padx=4, pady=2)

            entradas = {}
            for col, (chave, valor) in enumerate(zip(["theta", "L", "d", "alpha"], params), start=1):
                e = tk.Entry(self.frame_dh_tabela, width=10, bg=SURF2, fg=TEXT, font=FONT_MONO,
                             relief="flat", justify="center", insertbackground=TEXT)
                e.insert(0, str(valor))
                e.grid(row=i, column=col, padx=4, pady=2)
                entradas[chave] = e

            btn_frame = tk.Frame(self.frame_dh_tabela, bg=SURFACE)
            btn_frame.grid(row=i, column=5, padx=4, pady=2)
            flat_btn(btn_frame, "Ver T", lambda r=row: self.mostrar_transformacao_individual(r),
                     bg=SURF2, fg=TEXT, font=FONT_SMALL, padx=8, pady=2).pack()
            self.config.dh_entries_dh.append(entradas)

    def ler_valores_dh_fixos(self):
        houve_erro = False
        for i, entry_dict in enumerate(self.config.dh_entries_dh):
            if i >= len(self.config.dh_params_dh):
                continue
            valores = {}
            campo_invalido = False
            for chave, entry in entry_dict.items():
                texto = entry.get().strip()
                try:
                    valores[chave] = float(texto) if texto else 0.0
                    entry.config(highlightthickness=0)
                except ValueError:
                    campo_invalido = True
                    houve_erro = True
                    entry.config(highlightthickness=2, highlightbackground=RED, highlightcolor=RED)
            if not campo_invalido:
                self.config.dh_params_dh[i] = [valores["theta"], valores["L"], valores["d"], valores["alpha"]]
        return not houve_erro

    def atualizar_dh_fixo(self):
        if self.ler_valores_dh_fixos():
            self.atualizar_posicao_dh()
            self.log("Parâmetros DH atualizados.", "info")
        else:
            messagebox.showerror("Erro", "Corrija os campos inválidos (bordas vermelhas).")

    def mostrar_transformacao_individual(self, row_idx):
        try:
            self.ler_valores_dh_fixos()
            if row_idx >= len(self.config.dh_params_dh):
                return
            theta_dh, L, d, alpha = self.config.dh_params_dh[row_idx]
            angles = [sv.get() for sv in self.servo_vars[:len(self.config.dh_params_dh)]]
            theta = angles[row_idx] if row_idx < len(angles) else theta_dh
            Ti = dh_transform(theta, L, d, alpha)

            janela = tk.Toplevel(self.root)
            janela.title(f"Transformação - Elo {row_idx + 1}")
            janela.configure(bg=BG)
            janela.geometry("500x500")

            tk.Label(janela, text=f"Transformação do Elo {row_idx + 1}", font=FONT_TITLE, bg=BG, fg=TEXT).pack(pady=10)
            tk.Label(janela, text=f"θ = {theta:.1f}°  L = {L:.1f}  d = {d:.1f}  α = {alpha:.1f}°",
                     font=FONT_BODY, bg=BG, fg=ACCENT).pack(pady=5)

            fm = tk.Frame(janela, bg=SURFACE, padx=20, pady=20)
            fm.pack(pady=10)
            for r in range(4):
                for c in range(4):
                    tk.Label(fm, text=f"{Ti[r][c]:.3f}", font=("Consolas", 11), bg=SURFACE, fg=TEXT,
                             width=10, anchor="center", relief="solid", bd=1, padx=5, pady=5).grid(row=r, column=c, padx=2, pady=2)

            flat_btn(janela, "Fechar", janela.destroy, padx=20, pady=8).pack(pady=10)
        except Exception as e:
            messagebox.showerror("Erro", str(e))

    def atualizar_posicao_controle(self):
        if not self.config.dh_params_controle or not self.servo_vars:
            self.pos_x_var.set("0.0"); self.pos_y_var.set("0.0"); self.pos_z_var.set("0.0")
            return
        angles = [sv.get() for sv in self.servo_vars[:len(self.config.dh_params_controle)]]
        x, y, z, _ = calcular_cinematica_direta(angles, self.config.dh_params_controle)
        self.pos_x_var.set(f"{x:.1f}"); self.pos_y_var.set(f"{y:.1f}"); self.pos_z_var.set(f"{z:.1f}")

    def atualizar_posicao_dh(self):
        if not self.config.dh_params_dh or not self.servo_vars:
            self.pos_x_dh_var.set("0.0"); self.pos_y_dh_var.set("0.0"); self.pos_z_dh_var.set("0.0")
            return
        angles = [sv.get() for sv in self.servo_vars[:len(self.config.dh_params_dh)]]
        x, y, z, _ = calcular_cinematica_direta(angles, self.config.dh_params_dh)
        self.pos_x_dh_var.set(f"{x:.1f}"); self.pos_y_dh_var.set(f"{y:.1f}"); self.pos_z_dh_var.set(f"{z:.1f}")

    def _atualizar_visualizador(self):
        if not hasattr(self, "canvas_lateral") or not self.config.dh_params_controle or not self.servo_vars:
            return
        angles = [sv.get() for sv in self.servo_vars[:len(self.config.dh_params_controle)]]
        pontos = cinematica_completa(angles, self.config.dh_params_controle)
        alcance = alcance_maximo(self.config.dh_params_controle)
        self._desenhar_vista_lateral(pontos, alcance)
        self._desenhar_vista_topo(pontos, alcance)

    def _desenhar_vista_lateral(self, pontos, alcance):
        cv = self.canvas_lateral
        cv.delete("all")
        w, h = int(cv["width"]), int(cv["height"])
        ox, oy = 34, h - 24
        escala = (h - 55) / alcance
        cv.create_line(10, oy, w - 10, oy, fill=SURF3, dash=(2, 3))

        coords = []
        for (x, y, z) in pontos:
            r = math.hypot(x, y)
            coords.append((ox + r * escala, oy - z * escala))

        for i in range(len(coords) - 1):
            cor = J_COLORS[i % len(J_COLORS)]
            x0, y0 = coords[i]
            x1, y1 = coords[i + 1]
            cv.create_line(x0, y0, x1, y1, fill=cor, width=5, capstyle="round")
            cv.create_oval(x0 - 5, y0 - 5, x0 + 5, y0 + 5, fill=cor, outline="#0C0C0C", width=1)

        if coords:
            xe, ye = coords[-1]
            cv.create_oval(xe - 7, ye - 7, xe + 7, ye + 7, fill=YELLOW, outline="#0C0C0C", width=1)

    def _desenhar_vista_topo(self, pontos, alcance):
        cv = self.canvas_topo
        cv.delete("all")
        w, h = int(cv["width"]), int(cv["height"])
        ox, oy = w // 2, h // 2
        escala = (min(w, h) / 2 - 25) / alcance
        cv.create_line(ox, 10, ox, h - 10, fill="#1E1E1E")
        cv.create_line(10, oy, w - 10, oy, fill="#1E1E1E")

        coords = []
        for (x, y, _z) in pontos:
            coords.append((ox + x * escala, oy - y * escala))

        for i in range(len(coords) - 1):
            cor = J_COLORS[i % len(J_COLORS)]
            x0, y0 = coords[i]
            x1, y1 = coords[i + 1]
            cv.create_line(x0, y0, x1, y1, fill=cor, width=5, capstyle="round")
            cv.create_oval(x0 - 5, y0 - 5, x0 + 5, y0 + 5, fill=cor, outline="#0C0C0C", width=1)

        if coords:
            xe, ye = coords[-1]
            cv.create_oval(xe - 7, ye - 7, xe + 7, ye + 7, fill=YELLOW, outline="#0C0C0C", width=1)

    # ==================================================================
    # SERIAL
    # ==================================================================
    def angle_to_servo(self, angle, idx):
        if idx in self.config.juntas_invertidas:
            angle = -angle
        if idx < len(self.config.juntas_controle):
            servo_id = self.config.juntas_controle[idx][4]
            if servo_id in self.config.servo_limits:
                min_s, max_s = self.config.servo_limits[servo_id]
                min_a = self.config.juntas_controle[idx][1]
                max_a = self.config.juntas_controle[idx][2]
                if max_a - min_a != 0:
                    v = int((angle - min_a) / (max_a - min_a) * (max_s - min_s) + min_s)
                    return max(min_s, min(max_s, v))
        v = int((angle + 90) * (750 / 180) + 122)
        return max(122, min(872, v))

    # Aplica offset específico do Blender (ex.: Ombro +180°)
    def _angulo_para_blender(self, idx, valor):
        offset = self.config.blender_offset.get(idx, 0)
        return valor + offset

    def listar_portas(self):
        ports = [p.device for p in serial.tools.list_ports.comports()]
        self.combo_portas["values"] = ports
        if ports:
            self.combo_portas.current(0)
        else:
            self.combo_portas.set("")
        self.log(f"{len(ports)} porta(s) serial encontrada(s).", "info")

    def conectar(self):
        porta = self.combo_portas.get()
        if not porta:
            messagebox.showerror("Erro", "Selecione uma porta COM.")
            return

        def worker():
            try:
                s = serial.Serial(porta, 115200, timeout=1)
                time.sleep(2)
                self.ser = s
                self._enviar_serial_thread("from Hiwonder import LSC")
                self.fila_eventos.put(("serial_status", True, porta))
            except serial.SerialException as e:
                self.ser = None
                self.fila_eventos.put(("serial_status", False, str(e)))

        threading.Thread(target=worker, daemon=True).start()
        self.status_var.set(f"⏳ Conectando em {porta}...")
        self.lbl_status.config(fg=YELLOW)

    def _aplicar_status_serial(self, ok, msg):
        if ok:
            self.status_var.set(f"● Conectado em {msg}")
            self.lbl_status.config(fg=GREEN)
            self.log(f"Conectado à controladora em {msg}.", "info")
        else:
            self.status_var.set("○ Desconectado")
            self.lbl_status.config(fg=RED)
            self.log(f"Falha ao conectar: {msg}", "erro")

    def desconectar(self):
        if self.ser:
            try:
                self.ser.close()
            except serial.SerialException:
                pass
            self.ser = None
        self.status_var.set("○ Desconectado")
        self.lbl_status.config(fg=RED)
        self.log("Desconectado da controladora.", "info")

    def _enviar_serial_thread(self, cmd):
        if self.ser:
            try:
                self.ser.write((cmd + "\r\n").encode())
                self.log(f"Enviado: {cmd}", "envio")
            except serial.SerialException as e:
                self.log(f"Erro ao enviar serial: {e}", "erro")

    # ==================================================================
    # BLENDER
    # ==================================================================
    def conectar_blender(self):
        def worker():
            client = BlenderClient(timeout=5.0)
            if client.connect():
                self.blender_client = client
                self.conectado_blender = True
                self.fila_eventos.put(("blender_status", True, ""))
            else:
                self.blender_client = None
                self.conectado_blender = False
                self.fila_eventos.put(("blender_status", False, "Blender não encontrado"))

        if self.blender_client:
            self.blender_client.close()
        self.status_blender_var.set("⏳ Conectando ao Blender...")
        self.lbl_status_blender.config(fg=YELLOW)
        threading.Thread(target=worker, daemon=True).start()

    def _aplicar_status_blender(self, ok, msg):
        if ok:
            self.status_blender_var.set("● Conectado ao Blender")
            self.lbl_status_blender.config(fg=GREEN)
            self.log("Conectado ao Blender.", "info")
        else:
            self.status_blender_var.set(f"○ {msg or 'Erro na conexão'}")
            self.lbl_status_blender.config(fg=RED)
            self.log(f"Conexão com Blender encerrada: {msg}", "aviso")

    def desconectar_blender(self):
        if self.blender_client:
            self.blender_client.close()
            self.blender_client = None
        self.conectado_blender = False
        self.status_blender_var.set("○ Desconectado do Blender")
        self.lbl_status_blender.config(fg=RED)
        self.log("Desconectado do Blender.", "info")

    # ==================================================================
    # MOVIMENTO
    # ==================================================================
    def verificar_limites(self, x, y, z):
        if z < 0:
            return False, f"Z = {z:.1f} mm (não pode ser negativo!)"
        if x < 0 and -100 <= y <= 100 and 0 <= z <= 75:
            return False, f"Posição na caixa proibida! X={x:.1f} Y={y:.1f} Z={z:.1f}"
        ombro = self.servo_vars[1].get() if len(self.servo_vars) > 1 else 0
        cotovelo = self.servo_vars[2].get() if len(self.servo_vars) > 2 else 0
        if ombro >= 150:
            limite = 50 - (ombro - 150)
            if cotovelo > limite:
                return False, f"Ombro {ombro}° ≥ 150° → Cotovelo deve ser ≤ {limite:.0f}°"
        return True, "Posição válida"

    def mover_confirmar(self):
        if self.modo_atual == "fisico" and self.ser is None:
            messagebox.showerror("Sem conexão", "Conecte primeiro à controladora.")
            return
        if self.modo_atual in ("blender", "ambos") and not self.conectado_blender:
            messagebox.showerror("Sem conexão", "Conecte-se ao Blender primeiro.")
            return

        self.atualizar_posicao_controle()
        x, y, z = float(self.pos_x_var.get()), float(self.pos_y_var.get()), float(self.pos_z_var.get())
        ok, msg = self.verificar_limites(x, y, z)
        if not ok:
            messagebox.showerror("Posição Inválida", msg)
            return

        angles = [sv.get() for sv in self.servo_vars[:len(self.config.juntas_controle)]]
        angles_str = ", ".join(f"{self.config.juntas_controle[i][0]}={angles[i]}°" for i in range(len(angles)))
        modo_txt = {"fisico": "Robô Físico", "blender": "Blender", "ambos": "Ambos"}.get(self.modo_atual, "?")

        if messagebox.askyesno(
            "Confirmar Movimento",
            f"X={x:.1f} Y={y:.1f} Z={z:.1f}\nÂngulos: {angles_str}\nModo: {modo_txt}\nContinuar?"
        ):
            self.mover()

    def mover(self):
        if self.modo_atual == "fisico":
            self.mover_fisico()
        elif self.modo_atual == "blender":
            self.mover_blender()
        else:
            self.mover_fisico()
            self.mover_blender()

    def mover_fisico(self):
        cmds = []
        for i, sv in enumerate(self.servo_vars):
            if i < len(self.config.juntas_controle):
                canal = self.config.juntas_controle[i][4]
                valor = self.angle_to_servo(sv.get(), i)
                cmds.append(f"({canal},{valor})")
        t = self.tempo_var.get()
        cmd = f"LSC.moveServos(({','.join(cmds)}),{t})"
        threading.Thread(target=lambda: self._enviar_serial_thread(cmd), daemon=True).start()

    def mover_blender(self):
        if not self.conectado_blender or not self.blender_client:
            return
        angles_b = {}
        for i, sv in enumerate(self.servo_vars):
            if i < len(self.config.juntas_controle):
                nome = self.config.juntas_controle[i][0]
                if nome in self.config.blender_map:
                    angles_b[self.config.blender_map[nome]] = self._angulo_para_blender(i, sv.get())

        def worker():
            resp = self.blender_client.set_angles(angles_b)
            if resp and resp.get("status") == "success":
                self.log("Ângulos enviados para o Blender.", "envio")
            else:
                self.log("Falha ao enviar para o Blender.", "erro")
                if self.blender_client and not self.blender_client.connected:
                    self.conectado_blender = False
                    self.fila_eventos.put(("blender_status", False, "socket fechado pelo servidor"))
        threading.Thread(target=worker, daemon=True).start()

    def centralizar(self):
        for i, sv in enumerate(self.servo_vars):
            if i < len(self.config.juntas_controle):
                sv.set(self.config.juntas_controle[i][3])
        self.atualizar_posicao_controle()
        self.atualizar_posicao_dh()
        self._atualizar_visualizador()

    def alternar_modo(self):
        m = self.modo_var.get()
        if m == "Robô Físico":
            self.modo_atual = "fisico"
            self.btn_mover.config(text="▶  MOVER BRAÇO", bg=ACCENT)
        elif m == "Simulação Blender":
            self.modo_atual = "blender"
            self.btn_mover.config(text="▶  MOVER (BLENDER)", bg=BLUE)
            if not self.conectado_blender:
                self.conectar_blender()
        else:
            self.modo_atual = "ambos"
            self.btn_mover.config(text="▶  MOVER (AMBOS)", bg=PURPLE)
            if not self.conectado_blender:
                self.conectar_blender()
        self.status_modo_var.set(f"Modo: {m}")

    # ==================================================================
    # POSES
    # ==================================================================
    def salvar_pose(self):
        nome = (self.nome_pose_var.get().strip() if hasattr(self, "nome_pose_var") else "") or f"Pose {len(self.poses) + 1}"
        self.poses.append({"nome": nome, "angulos": [sv.get() for sv in self.servo_vars]})
        self._atualizar_lista_poses()
        self.nome_pose_var.set("")
        self.log(f"Pose '{nome}' salva.", "info")

    def _atualizar_lista_poses(self):
        if not hasattr(self, "lista_poses"):
            return
        self.lista_poses.delete(0, "end")
        for p in self.poses:
            self.lista_poses.insert("end", f"{p['nome']}   [{', '.join(str(a) for a in p['angulos'])}]")

    def _poses_selecionadas(self):
        return list(self.lista_poses.curselection())

    def carregar_pose_selecionada(self):
        sel = self._poses_selecionadas()
        if not sel:
            return
        self._animar_para_pose(self.poses[sel[0]]["angulos"])
        self.log(f"Pose '{self.poses[sel[0]]['nome']}' carregada.", "info")

    def excluir_poses_selecionadas(self):
        sel = self._poses_selecionadas()
        if not sel:
            return
        for i in sorted(sel, reverse=True):
            self.poses.pop(i)
        self._atualizar_lista_poses()

    def exportar_poses(self):
        caminho = filedialog.asksaveasfilename(title="Exportar poses", defaultextension=".json",
                                                 initialfile="poses.json", filetypes=[("JSON", "*.json")])
        if not caminho:
            return
        try:
            with open(caminho, "w", encoding="utf-8") as f:
                json.dump(self.poses, f, ensure_ascii=False, indent=2)
            self.log(f"{len(self.poses)} pose(s) exportada(s).", "info")
        except OSError as e:
            messagebox.showerror("Erro", str(e))

    def importar_poses(self):
        caminho = filedialog.askopenfilename(title="Importar poses", filetypes=[("JSON", "*.json")])
        if not caminho:
            return
        try:
            with open(caminho, "r", encoding="utf-8") as f:
                dados = json.load(f)
            if isinstance(dados, list):
                self.poses.extend(dados)
                self._atualizar_lista_poses()
                self.log(f"{len(dados)} pose(s) importada(s).", "info")
        except (OSError, json.JSONDecodeError, ValueError) as e:
            messagebox.showerror("Erro", str(e))

    def _animar_para_pose(self, alvo, passos=20, intervalo_ms=15, ao_concluir=None):
        if self.animando:
            return
        self.animando = True
        iniciais = [sv.get() for sv in self.servo_vars]
        n = min(len(iniciais), len(alvo))

        def passo(k):
            if k > passos:
                self.animando = False
                if ao_concluir:
                    ao_concluir()
                return
            t = k / passos
            for i in range(n):
                self.servo_vars[i].set(int(round(iniciais[i] + (alvo[i] - iniciais[i]) * t)))
            self._on_slider_change()
            self.root.after(intervalo_ms, lambda: passo(k + 1))
        passo(0)

    def reproduzir_sequencia(self):
        sel = self._poses_selecionadas()
        if not sel:
            return
        self._reproduzir_proxima(list(sel), 0)

    def _reproduzir_proxima(self, indices, k):
        if k >= len(indices):
            self.log("Sequência concluída.", "info")
            return
        pose = self.poses[indices[k]]

        def apos():
            self.mover()
            self.root.after(max(600, self.tempo_var.get()), lambda: self._reproduzir_proxima(indices, k + 1))
        self._animar_para_pose(pose["angulos"], ao_concluir=apos)

    # ==================================================================
    # GERADOR DE POSES / DANÇA
    # ==================================================================
    def _gerar_pose_aleatoria(self, tipo="Aleatória", amplitude_pct=None):
        if amplitude_pct is None:
            amplitude_pct = self.danca_amplitude_var.get() / 100.0
        angles = []
        for i, (label, lo, hi, default, _canal) in enumerate(self.config.juntas_controle):
            centro = (lo + hi) / 2
            meia_faixa = (hi - lo) / 2 * amplitude_pct
            v_min = max(lo, int(centro - meia_faixa))
            v_max = min(hi, int(centro + meia_faixa))

            if tipo == "Suave (senoidal)":
                valor = int(round(centro + meia_faixa * math.sin(random.uniform(0, 2 * math.pi))))
            elif tipo == "Robótica":
                valor = random.choice([v_min, int((v_min + v_max) / 2), v_max])
            elif tipo == "Ondas" and i > 0 and i % 2 == 1:
                c_ant = (self.config.juntas_controle[i - 1][1] + self.config.juntas_controle[i - 1][2]) / 2
                valor = int(centro - (angles[i - 1] - c_ant))
            elif tipo == "Explosiva":
                valor = random.choice([v_min, v_max])
            else:
                valor = random.randint(v_min, v_max)

            valor = max(lo, min(hi, valor))
            angles.append(valor)

        if len(angles) > 2 and angles[1] >= 150:
            limite = 50 - (angles[1] - 150)
            if angles[2] > limite:
                angles[2] = max(self.config.juntas_controle[2][1], int(limite))
        return angles

    def _pose_segura(self, angulos):
        try:
            n = min(len(angulos), len(self.config.dh_params_controle))
            x, y, z, _ = calcular_cinematica_direta(angulos[:n], self.config.dh_params_controle)
            ok, _ = self.verificar_limites(x, y, z)
            return ok
        except Exception:
            return True

    def _aplicar_pose_interface(self, angulos):
        n = min(len(self.servo_vars), len(angulos))
        for i in range(n):
            self.servo_vars[i].set(angulos[i])
        self._on_slider_change()

    def _tempo_viagem_estimado_ms(self, a, b):
        if not a or not b:
            return self.MARGEM_DANCA_MS
        n = min(len(a), len(b))
        delta_max = max(abs(b[i] - a[i]) for i in range(n)) if n else 0
        return (delta_max / self.SERVO_VELOCIDADE_GRAUS_POR_SEG) * 1000.0

    # ==================================================================
    # DANÇA DO ROBÔ FÍSICO
    # ==================================================================
    def iniciar_danca(self):
        if self.dancando or self.ser is None:
            if self.ser is None:
                messagebox.showerror("Sem conexão", "Conecte-se à controladora antes de dançar.")
            return

        self.modo_atual = "fisico"
        self.modo_var.set("Robô Físico")
        self.status_modo_var.set("Modo: Robô Físico (dança)")

        try:
            rep = int(self.danca_repeticoes_var.get().split()[0])
        except (ValueError, IndexError):
            rep = 0

        self.dancando = True
        self._danca_stop.clear()
        self.btn_danca_start.config(state="disabled")
        self.btn_danca_stop.config(state="normal")
        self.danca_status_var.set("● Dançando...")
        self.lbl_danca_status.config(fg=GREEN)
        self._escrever_log_danca("info", "Dança (robô) iniciada.")

        args = (rep, self.danca_tempo_var.get(), self.danca_amplitude_var.get() / 100.0, self.danca_tipo_var.get())
        self._danca_thread = threading.Thread(target=self._loop_danca_robo, args=args, daemon=True)
        self._danca_thread.start()

    def parar_danca(self):
        if not self.dancando:
            return
        self._danca_stop.set()
        self.dancando = False
        self.btn_danca_start.config(state="normal")
        self.btn_danca_stop.config(state="disabled")
        self.danca_status_var.set("○ Dança parada")
        self.lbl_danca_status.config(fg=TEXT_DIM)
        self._escrever_log_danca("aviso", "Dança (robô) interrompida.")

    def _loop_danca_robo(self, repeticoes, tempo_passo_ms, amplitude_pct, tipo):
        contador = 0
        while not self._danca_stop.is_set():
            if repeticoes > 0 and contador >= repeticoes:
                break
            pose = self._gerar_pose_aleatoria(tipo=tipo, amplitude_pct=amplitude_pct)

            self.fila_eventos.put(("danca_pose", pose))
            self.fila_eventos.put(("danca_log", "mov",
                                    f"Passo {contador + 1}: {', '.join(str(a) for a in pose)}"))

            cmds = []
            for i, ang in enumerate(pose):
                if i < len(self.config.juntas_controle):
                    canal = self.config.juntas_controle[i][4]
                    valor = self.angle_to_servo(ang, i)
                    cmds.append(f"({canal},{valor})")
            cmd = f"LSC.moveServos(({','.join(cmds)}),{tempo_passo_ms})"
            if self.ser:
                try:
                    self.ser.write((cmd + "\r\n").encode())
                except serial.SerialException as e:
                    self.fila_eventos.put(("danca_log", "erro", f"Serial: {e}"))
                    break

            self._danca_stop.wait(tempo_passo_ms / 1000.0)
            contador += 1

        self.fila_eventos.put(("danca_status", "○ Dança parada", TEXT_DIM))
        self.fila_eventos.put(("danca_log", "info", f"Dança (robô) encerrada após {contador} passo(s)."))
        self.dancando = False

    # ==================================================================
    # DANÇA DO BLENDER
    # ==================================================================
    def iniciar_danca_blender(self):
        if self.dancando_blender:
            return
        if not self.conectado_blender or not self.blender_client:
            messagebox.showerror("Sem conexão", "Conecte-se ao Blender antes de dançar.")
            return

        try:
            rep = int(self.danca_blender_repeticoes_var.get().split()[0])
        except (ValueError, IndexError):
            rep = 0

        self.dancando_blender = True
        self._danca_blender_stop.clear()
        self.btn_danca_blender_start.config(state="disabled")
        self.btn_danca_blender_stop.config(state="normal")
        self.danca_blender_status_var.set("● Dançando...")
        self.lbl_danca_blender_status.config(fg=GREEN)
        self._escrever_log_danca_blender("info", "Dança (Blender) iniciada.")

        args = (rep, self.danca_blender_tempo_var.get(),
                self.danca_blender_amplitude_var.get() / 100.0,
                self.danca_blender_tipo_var.get())
        self._danca_blender_thread = threading.Thread(
            target=self._loop_danca_blender, args=args, daemon=True)
        self._danca_blender_thread.start()

    def parar_danca_blender(self):
        if not self.dancando_blender:
            return
        self._danca_blender_stop.set()
        self.dancando_blender = False
        self.btn_danca_blender_start.config(state="normal")
        self.btn_danca_blender_stop.config(state="disabled")
        self.danca_blender_status_var.set("○ Dança parada")
        self.lbl_danca_blender_status.config(fg=TEXT_DIM)
        self._escrever_log_danca_blender("aviso", "Dança (Blender) interrompida.")

    def _enviar_pose_blender_suave(self, pose_atual, pose_alvo, duracao_ms, subpassos, stop_event):
        n_sub = max(1, subpassos)
        intervalo = max(self.BLENDER_INTERVALO_MIN_MS, int(duracao_ms / n_sub))
        for k in range(1, n_sub + 1):
            if stop_event.is_set():
                return False
            t = k / n_sub
            interp = [
                pose_atual[i] + (pose_alvo[i] - pose_atual[i]) * t
                for i in range(min(len(pose_atual), len(pose_alvo)))
            ]
            angles_b = {}
            for i, ang in enumerate(interp):
                if i < len(self.config.juntas_controle):
                    nome = self.config.juntas_controle[i][0]
                    if nome in self.config.blender_map:
                        angles_b[self.config.blender_map[nome]] = self._angulo_para_blender(i, ang)
            if self.blender_client:
                self.blender_client.set_angles_nowait(angles_b)
            stop_event.wait(intervalo / 1000.0)
        return True

    def _loop_danca_blender(self, repeticoes, tempo_passo_ms, amplitude_pct, tipo):
        pose_atual = [sv.get() for sv in self.servo_vars]
        contador = 0
        while not self._danca_blender_stop.is_set():
            if repeticoes > 0 and contador >= repeticoes:
                break
            pose_alvo = self._gerar_pose_aleatoria(tipo=tipo, amplitude_pct=amplitude_pct)
            self.fila_eventos.put(("danca_blender_pose", pose_alvo))
            self.fila_eventos.put(("danca_blender_log", "mov",
                                    f"Passo {contador + 1}: {', '.join(str(a) for a in pose_alvo)}"))
            ok = self._enviar_pose_blender_suave(
                pose_atual, pose_alvo, tempo_passo_ms,
                self.BLENDER_SUBPASSOS_POR_TRANSICAO, self._danca_blender_stop)
            if not ok:
                break
            pose_atual = pose_alvo
            contador += 1

        self.fila_eventos.put(("danca_blender_status", "○ Dança parada", TEXT_DIM))
        self.fila_eventos.put(("danca_blender_log", "info",
                                f"Dança (Blender) encerrada após {contador} passo(s)."))
        self.dancando_blender = False

    # ==================================================================
    # DANÇA SINCRONIZADA
    # ==================================================================
    def iniciar_danca_sinc(self):
        if self.dancando_sinc:
            return
        if not self.ser:
            messagebox.showerror("Sem conexão", "Conecte-se ao robô físico antes de dançar.")
            return
        if not self.conectado_blender or not self.blender_client:
            messagebox.showerror("Sem conexão", "Conecte-se ao Blender antes de dançar.")
            return

        try:
            rep = int(self.danca_sinc_repeticoes_var.get().split()[0])
        except (ValueError, IndexError):
            rep = 0

        self.dancando_sinc = True
        self._danca_sinc_stop.clear()
        self.btn_danca_sinc_start.config(state="disabled")
        self.btn_danca_sinc_stop.config(state="normal")
        self.danca_sinc_status_var.set("● Dançando (sincronizado)...")
        self.lbl_danca_sinc_status.config(fg=GREEN)
        self._escrever_log_danca_sinc("info", "Dança sincronizada iniciada.")

        args = (rep, self.danca_sinc_tempo_var.get(), self.danca_sinc_subpassos_var.get(),
                self.danca_sinc_amplitude_var.get() / 100.0, self.danca_sinc_tipo_var.get())
        self._danca_sinc_thread = threading.Thread(target=self._loop_danca_sinc, args=args, daemon=True)
        self._danca_sinc_thread.start()

    def parar_danca_sinc(self):
        if not self.dancando_sinc:
            return
        self._danca_sinc_stop.set()
        self.dancando_sinc = False
        self.btn_danca_sinc_start.config(state="normal")
        self.btn_danca_sinc_stop.config(state="disabled")
        self.danca_sinc_status_var.set("○ Dança parada")
        self.lbl_danca_sinc_status.config(fg=TEXT_DIM)
        self._escrever_log_danca_sinc("aviso", "Dança sincronizada interrompida.")

    def _loop_danca_sinc(self, repeticoes, tempo_passo_ms, subpassos, amplitude_pct, tipo):
        pose_atual = [sv.get() for sv in self.servo_vars]
        contador = 0
        while not self._danca_sinc_stop.is_set():
            if repeticoes > 0 and contador >= repeticoes:
                break
            pose_alvo = self._gerar_pose_aleatoria(tipo=tipo, amplitude_pct=amplitude_pct)
            self.fila_eventos.put(("danca_sinc_pose", pose_alvo))
            self.fila_eventos.put(("danca_sinc_log", "mov",
                                    f"Passo {contador + 1}: {', '.join(str(a) for a in pose_alvo)}"))

            cmds = []
            for i, ang in enumerate(pose_alvo):
                if i < len(self.config.juntas_controle):
                    canal = self.config.juntas_controle[i][4]
                    valor = self.angle_to_servo(ang, i)
                    cmds.append(f"({canal},{valor})")
            cmd = f"LSC.moveServos(({','.join(cmds)}),{tempo_passo_ms})"
            if self.ser:
                try:
                    self.ser.write((cmd + "\r\n").encode())
                except serial.SerialException as e:
                    self.fila_eventos.put(("danca_sinc_log", "erro", f"Serial: {e}"))
                    break

            def blender_worker(pa, pt, tpm, sp, st):
                self._enviar_pose_blender_suave(pa, pt, tpm, sp, st)

            th_b = threading.Thread(
                target=blender_worker,
                args=(pose_atual, pose_alvo, tempo_passo_ms, subpassos, self._danca_sinc_stop),
                daemon=True)
            th_b.start()

            self._danca_sinc_stop.wait(tempo_passo_ms / 1000.0)

            pose_atual = pose_alvo
            contador += 1

        self.fila_eventos.put(("danca_sinc_status", "○ Dança parada", TEXT_DIM))
        self.fila_eventos.put(("danca_sinc_log", "info",
                                f"Dança sincronizada encerrada após {contador} passo(s)."))
        self.dancando_sinc = False

    # ==================================================================
    # FECHAMENTO
    # ==================================================================
    def _ao_fechar(self):
        try:
            self._danca_stop.set()
        except Exception:
            pass
        try:
            self._danca_blender_stop.set()
        except Exception:
            pass
        try:
            self._danca_sinc_stop.set()
        except Exception:
            pass
        try:
            self._monitor_stop.set()
        except Exception:
            pass

        if self.blender_client:
            try:
                self.blender_client.close()
            except Exception:
                pass
        if self.ser:
            try:
                self.ser.close()
            except Exception:
                pass

        self.root.destroy()


# ==========================================================================
# ENTRY POINT
# ==========================================================================
def main():
    root = tk.Tk()
    app = RobotArmApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()