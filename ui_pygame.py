"""
ui_pygame.py - Interface gráfica 2D com Pygame (Fase 3).

É mais uma implementação do contrato GameUI (como a TextUI e a RichUI): a lógica
(Game, Battle, Deck...) não sabe que existe uma janela. Cada método "choose_*"
corre o seu próprio ciclo de eventos e só volta quando o jogador decide, por isso
o resto do jogo (incluindo o RoomRecorder da gravação) funciona sem alterações.

Organização:
  - funções soltas: cores, quebra de texto, ícones desenhados por código;
  - Rain: o fundo de "código a cair";
  - PygameUI: ecrãs (menu, nome, recordes, ajuda), combate, recompensas, relíquias.

Todos os desenhos são feitos por código (formas e texto): não precisa de imagens.
Controlos: rato, ou teclado (1-9 para escolher, 0/Espaço para terminar o turno,
Esc para voltar atrás). F11 liga/desliga o ecrã inteiro.
"""
import ctypes
import math
import random
import re
import sys
from types import SimpleNamespace
from collections import deque

import pygame

import config
from audio import Audio
from cards import (BASIC_ATTACK, BASIC_DEFENSE, MUTATE_OPTION, REFACTOR_OPTION,
                   AttackCard, BuffCard, DebuffCard, DefenseCard, DrawCard,
                   EnergyCard, HealCard, JunkCard, ParryCard, RecoilAttackCard,
                   make_card)
from modes import MODES
from names import is_acceptable_name
from ui import GameUI, QuitGame, TextUI

W, H = 1280, 720
FONT_NAMES = "dejavusansmono,consolas,menlo,liberationmono,couriernew,monospace"

# ---------- paleta (tema "terminal") ----------
BG = (9, 13, 19)
PANEL = (17, 23, 32)
PANEL2 = (26, 34, 46)
BORDER = (52, 66, 86)
TEXT = (222, 230, 242)
DIM = (122, 134, 152)
WHITE = (255, 255, 255)
GREEN = (80, 220, 120)
RED = (240, 84, 84)
CYAN = (80, 200, 240)
YELLOW = (250, 200, 70)
MAGENTA = (200, 110, 240)
BLUE = (100, 150, 255)
ORANGE = (255, 150, 80)
MUT_COLOR = (190, 110, 255)

# Tipo de carta -> (nome, cor, ícone). A primeira que servir ganha.
CARD_KINDS = (
    (AttackCard, "ATAQUE", RED, "sword"),
    (DefenseCard, "DEFESA", CYAN, "shield"),
    (HealCard, "CURA", GREEN, "plus"),
    (ParryCard, "PARRY", YELLOW, "ring"),
    (BuffCard, "BUFF", MAGENTA, "up"),
    (DebuffCard, "DEBUFF", (170, 95, 225), "down"),
    (DrawCard, "COMPRA", BLUE, "stack"),
    (EnergyCard, "ENERGIA", (250, 220, 90), "bolt"),
    (JunkCard, "LIXO", (115, 124, 138), "x"),
)
RISKY = (RecoilAttackCard, EnergyCard)

# Intenção do inimigo -> (ícone, cor)
INTENT_LOOK = {"attack": ("sword", RED), "defend": ("shield", CYAN),
               "weaken": ("down", MAGENTA), "expose": ("down", MAGENTA),
               "heal": ("plus", GREEN), "poison": ("drop", GREEN),
               "drain": ("bolt", YELLOW), "spam": ("stack", DIM)}

# Inimigo -> (forma, cor). Só há 4 formas: as variações vêm da cor.
ENEMY_STYLES = {
    "Bug": ("blob", (110, 210, 110)), "Vírus": ("spiky", (225, 90, 150)),
    "Race Condition": ("blob", (240, 170, 60)), "Memory Leak": ("segments", (90, 200, 220)),
    "Trojan": ("spiky", (205, 140, 70)), "Worm": ("segments", (210, 120, 230)),
    "Keylogger": ("blob", (160, 160, 255)), "Adware": ("spiky", (250, 220, 80)),
    "Ransomware": ("blob", (240, 80, 80)), "O Rootkit": ("boss", (230, 50, 70)),
}

# Mensagens do jogo -> cor no registo (a primeira que coincidir ganha).
MESSAGE_COLORS = (
    ("VITÓRIA", GREEN), ("FIM DA RUN", RED), ("vida chegou a 0", RED),
    ("foi derrotado", GREEN), (">>>", CYAN), ("PARRY", YELLOW), ("REFACTOR", MAGENTA),
    ("MUTAÇÃO", MAGENTA), ("Combate retomado", DIM), ("exilada", DIM),
    ("rouba-te", YELLOW), ("envenena-te", GREEN), ("Relíquia obtida", BLUE),
    ("ataca!", RED), ("->", YELLOW), ("Recuperas", GREEN), ("cura-se", GREEN),
    ("veneno", GREEN),
)


MAX_SCALE = 3.0      # acima disto (ecrãs 5K+) a imagem é esticada em vez de desenhada maior


class _Draw:
    """
    Desenho independente da resolução. O jogo pensa numa grelha de 1280x720 "pontos";
    D multiplica tudo por S (pixéis por ponto) antes de chamar pygame.draw. S muda
    quando a janela muda de tamanho, por isso o desenho é sempre nítido.
    """
    S = 1.0

    def _r(self, rect):
        x, y, w, h = rect
        s = self.S
        return pygame.Rect(round(x * s), round(y * s), max(1, round(w * s)), max(1, round(h * s)))

    def _p(self, p):
        return (p[0] * self.S, p[1] * self.S)

    def _w(self, w):
        return 0 if w == 0 else max(1, round(w * self.S))

    def rect(self, surf, color, rect, width=0, **raios):
        raios = {k: (round(v * self.S) if v > 0 else v) for k, v in raios.items()}
        pygame.draw.rect(surf, color, self._r(rect), self._w(width), **raios)

    def circle(self, surf, color, centro, raio, width=0):
        pygame.draw.circle(surf, color, self._p(centro), max(1, round(raio * self.S)), self._w(width))

    def line(self, surf, color, a, b, width=1):
        pygame.draw.line(surf, color, self._p(a), self._p(b), self._w(width) or 1)

    def polygon(self, surf, color, pontos, width=0):
        pygame.draw.polygon(surf, color, [self._p(p) for p in pontos], self._w(width))

    def ellipse(self, surf, color, rect, width=0):
        pygame.draw.ellipse(surf, color, self._r(rect), self._w(width))

    def arc(self, surf, color, rect, inicio, fim, width=1):
        pygame.draw.arc(surf, color, self._r(rect), inicio, fim, self._w(width) or 1)


D = _Draw()


class Font:
    """Letra com tamanho em "pontos" lógicos: mede em pontos, desenha em pixéis reais."""

    def __init__(self, size, bold=False):
        self.px = size
        self._f = pygame.font.SysFont(FONT_NAMES, max(8, round(size * D.S)), bold=bold)

    def render(self, texto, aa, cor):
        return self._f.render(texto, aa, cor)

    def size(self, texto):
        w, h = self._f.size(texto)
        return (w / D.S, h / D.S)

    def get_linesize(self):
        return self._f.get_linesize() / D.S

    def get_height(self):
        return self._f.get_height() / D.S


# Estados: chave -> (ícone, cor, nome, o que faz)
STATUS_INFO = {
    "vulnerable": ("crack", ORANGE, "Vulnerável", "recebe +50% de dano"),
    "weak": ("down", MAGENTA, "Fraco", "causa -25% de dano"),
    "poison": ("drop", GREEN, "Envenenado",
               f"perde {config.POISON_DAMAGE} de vida por turno (o bloqueio não protege)"),
}

# Explicação de cada intenção (aparece ao passar o rato por cima dela)
INTENT_HELP = {
    "attack": "Ataque: o bloqueio absorve o dano. Um PARRY anula só o primeiro golpe.",
    "defend": "O inimigo ganha bloqueio. Veneno e ataques que ignoram o bloqueio passam na mesma.",
    "weaken": "Ficas Fraco: causas -25% de dano durante alguns turnos.",
    "expose": "Ficas Vulnerável: recebes +50% de dano durante alguns turnos.",
    "heal": "O inimigo recupera vida.",
    "poison": "Ficas Envenenado: perdes vida por turno e o bloqueio não te protege.",
    "drain": "Rouba-te a energia que tinhas guardada.",
    "spam": "Enche o teu descarte de cartas Spam (lixo que ocupa a mão).",
}

# Vitrina do menu: inimigo, descrição curta e o código real que o comanda (enemies.py, simplificado)
SHOWCASE = (
    ("Bug", "Ataca sempre. O primeiro teste à tua defesa.",
     'class Bug(Enemy):\n    NAME = "Bug"\n\n    def choose_action(self, turn):\n        return self._attack()'),
    ("Vírus", "Alterna entre golpes fortes e enfraquecer-te.",
     'class Virus(Enemy):\n    def choose_action(self, turn):\n        if turn % 2 == 1:\n'
     '            return self._attack(1.3)\n        return WeakenIntent(2)'),
    ("Race Condition", "Dois golpes seguidos: o parry só anula um.",
     'class RaceCondition(Enemy):\n    def choose_action(self, turn):\n        if turn % 3 == 0:\n'
     '            return DefendIntent(self.damage + 2)\n        return self._attack(0.8, hits=2)'),
    ("Memory Leak", "Defende, ataca com força e cura-se em ciclo.",
     'class MemoryLeak(Enemy):\n    def choose_action(self, turn):\n        fase = turn % 3\n        if fase == 1:\n'
     '            return DefendIntent(self.damage + 3)\n        if fase == 2:\n            return self._attack(1.6)\n'
     '        return HealIntent(3)'),
    ("Trojan", "Expõe-te (Vulnerável) e bate forte a seguir.",
     'class Trojan(Enemy):\n    def choose_action(self, turn):\n        if turn % 2 == 1:\n'
     '            return ExposeIntent(2)\n        return self._attack(1.4)'),
    ("Worm", "Três golpes fracos de cada vez.",
     'class Worm(Enemy):\n    def choose_action(self, turn):\n        if turn % 4 == 0:\n'
     '            return DefendIntent(self.damage + 2)\n        return self._attack(0.6, hits=3)'),
    ("Keylogger", "Envenena-te: o bloqueio não trava o veneno.",
     'class Keylogger(Enemy):\n    def choose_action(self, turn):\n        if turn % 3 == 1:\n'
     '            return PoisonIntent(3)\n        return self._attack()'),
    ("Adware", "Enche o teu descarte de Spam e ataca.",
     'class Adware(Enemy):\n    def choose_action(self, turn):\n        if turn % 2 == 1:\n'
     '            return SpamIntent(2)\n        return self._attack(1.2)'),
    ("Ransomware", "Rouba a energia que guardaste.",
     'class Ransomware(Enemy):\n    def choose_action(self, turn):\n        fase = turn % 3\n        if fase == 1:\n'
     '            return DrainIntent(2)\n        if fase == 2:\n            return self._attack(1.5)\n'
     '        return DefendIntent(self.damage + 3)'),
    ("O Rootkit", "O boss final: esconde as ações, mas segue um padrão.",
     'class Boss(Enemy):\n    NAME = "O Rootkit"\n\n    def choose_action(self, turn):\n        fase = turn % 3\n'
     '        if fase == 1:\n            return self._attack()\n        if fase == 2:\n            return WeakenIntent(2)\n'
     '        return self._attack(2.0)  # ???'),
)
SHOWCASE_PERIOD = 4.8       # segundos por inimigo
CODE_TOKENS = re.compile(r'(#.*$)|("[^"]*")|\b(class|def|return|if|else|for|in|import|self)\b|(\b\d+(?:\.\d+)?\b)'
                         r'|(\b[A-Z]\w*)|(\s+)|(\w+)|(.)')

_KEEP = object()


def highlight(linha):
    """Parte uma linha de código em (pedaço, cor) para o 'syntax highlighting' do menu."""
    saida = []
    for m in CODE_TOKENS.finditer(linha):
        texto = m.group(0)
        if m.group(1):
            cor = DIM
        elif m.group(2):
            cor = GREEN
        elif m.group(3):
            cor = MAGENTA
        elif m.group(4):
            cor = ORANGE
        elif m.group(5):
            cor = CYAN
        else:
            cor = TEXT
        saida.append((texto, cor))
    return saida


def predict_damage(player, enemy):
    """
    Quanta vida o jogador perde se terminar o turno agora, com o bloqueio e o parry atuais.
    Devolve (vida_perdida, tudo_anulado_por_parry) ou None se o inimigo não vai atacar
    (ou se as ações estão escondidas, como no boss).
    """
    intencao = enemy.intent
    if intencao is None or intencao.kind != "attack" or "???" in enemy.describe_intent():
        return None
    bloqueio, parry, perdida, golpes_ok = player.block, player.parry, 0, 0
    for _ in range(intencao.hits):
        if parry > 0:
            parry = 0                        # o parry anula o primeiro golpe
            continue
        golpes_ok += 1
        dano = intencao.value
        if player.vulnerable > 0:
            dano = int(dano * config.VULNERABLE_MULT)
        absorvido = min(bloqueio, dano)
        bloqueio -= absorvido
        perdida += dano - absorvido
    return perdida, golpes_ok == 0    # "ainda não há resposta": o ciclo de eventos continua


# ---------------------------------------------------------------------------
# Funções auxiliares (sem estado)
# ---------------------------------------------------------------------------
def shade(color, factor):
    return tuple(max(0, min(255, int(c * factor))) for c in color)


def lerp_color(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def hp_color(hp, max_hp):
    ratio = hp / max_hp if max_hp else 0
    return GREEN if ratio > 0.5 else YELLOW if ratio > 0.25 else RED


def card_kind(card):
    """(nome, cor, ícone) do tipo da carta."""
    for classe, nome, cor, icone in CARD_KINDS:
        if isinstance(card, classe):
            return nome, cor, icone
    return "CARTA", TEXT, "x"


def message_color(text):
    return next((cor for chave, cor in MESSAGE_COLORS if chave in text), TEXT)


def wrap(font, text, width):
    """Parte o texto em linhas que cabem em 'width' pixéis."""
    linhas = []
    for paragrafo in text.split("\n"):
        atual = ""
        for palavra in paragrafo.split():
            teste = f"{atual} {palavra}".strip()
            if font.size(teste)[0] <= width or not atual:
                atual = teste
            else:
                linhas.append(atual)
                atual = palavra
        linhas.append(atual)
    return linhas


def digit_of(event):
    """O dígito (0-9) de uma tecla, ou None."""
    texto = getattr(event, "unicode", "")
    return int(texto) if len(texto) == 1 and texto.isdigit() else None


def draw_icon(surf, name, center, size, color):
    """Ícones simples feitos com formas (espada, escudo, cruz...)."""
    cx, cy = center
    s = size
    w = max(2, int(s / 5))
    if name == "sword":
        D.line(surf, color, (cx - s * .8, cy + s * .8), (cx + s * .8, cy - s * .8), w)
        gx, gy = cx - s * .28, cy + s * .28
        D.line(surf, color, (gx - s * .35, gy - s * .35), (gx + s * .35, gy + s * .35), w)
    elif name == "shield":
        pts = [(cx - s * .8, cy - s * .8), (cx + s * .8, cy - s * .8), (cx + s * .8, cy),
               (cx, cy + s), (cx - s * .8, cy)]
        D.polygon(surf, shade(color, .45), pts)
        D.polygon(surf, color, pts, w)
    elif name == "crack":
        pts = [(cx - s * .8, cy - s * .8), (cx + s * .8, cy - s * .8), (cx + s * .8, cy),
               (cx, cy + s), (cx - s * .8, cy)]
        D.polygon(surf, shade(color, .4), pts)
        D.polygon(surf, color, pts, w)
        D.line(surf, WHITE, (cx + s * .1, cy - s * .8), (cx - s * .2, cy - s * .1), w)
        D.line(surf, WHITE, (cx - s * .2, cy - s * .1), (cx + s * .25, cy + s * .35), w)
    elif name == "plus":
        D.rect(surf, color, (cx - w, cy - s, 2 * w, 2 * s))
        D.rect(surf, color, (cx - s, cy - w, 2 * s, 2 * w))
    elif name == "ring":
        D.circle(surf, color, (cx, cy), int(s), w)
        D.line(surf, color, (cx - s * .7, cy + s * .7), (cx + s * .7, cy - s * .7), w)
    elif name in ("up", "down"):
        d = -1 if name == "up" else 1
        pts = [(cx, cy + d * s), (cx + s, cy - d * s * .1), (cx + s * .4, cy - d * s * .1),
               (cx + s * .4, cy - d * s), (cx - s * .4, cy - d * s), (cx - s * .4, cy - d * s * .1),
               (cx - s, cy - d * s * .1)]
        D.polygon(surf, color, pts)
    elif name == "stack":
        for i in range(3):
            r = pygame.Rect(0, 0, s * 1.4, s * 1.0)
            r.center = (cx + (i - 1) * s * .35, cy + (i - 1) * s * .3)
            D.rect(surf, shade(color, .5 + i * .25), r, border_radius=3)
            D.rect(surf, color, r, 2, border_radius=3)
    elif name == "bolt":
        pts = [(cx + s * .2, cy - s), (cx - s * .5, cy + s * .1), (cx, cy + s * .1),
               (cx - s * .2, cy + s), (cx + s * .6, cy - s * .2), (cx + s * .05, cy - s * .2)]
        D.polygon(surf, color, pts)
    elif name == "drop":
        D.circle(surf, color, (cx, cy + s * .25), int(s * .7))
        D.polygon(surf, color, [(cx, cy - s), (cx - s * .6, cy), (cx + s * .6, cy)])
    else:   # "x"
        D.line(surf, color, (cx - s * .7, cy - s * .7), (cx + s * .7, cy + s * .7), w)
        D.line(surf, color, (cx - s * .7, cy + s * .7), (cx + s * .7, cy - s * .7), w)


class Rain:
    """Fundo de 'código a cair' (tema de programação). Só decoração."""

    CHARS = "01{}[]<>/;=+*#$&|%"
    STEP = 16

    def __init__(self, get_font):
        self._get_font = get_font      # função: a letra muda com a escala
        self._glyphs = {}
        self._cols = [[i * 20 + 4, random.uniform(-H, H), random.uniform(40, 120),
                       random.randint(6, 14)] for i in range(W // 20)]

    def _glyph(self, char, level):
        chave = (char, level)
        if chave not in self._glyphs:
            cor = shade(GREEN, 0.07 + 0.22 * level / 4)
            self._glyphs[chave] = self._get_font().render(char, True, cor)
        return self._glyphs[chave]

    def clear(self):
        self._glyphs.clear()

    def update(self, dt):
        for col in self._cols:
            col[1] += col[2] * dt
            if col[1] - col[3] * self.STEP > H:
                col[1] = random.uniform(-200, 0)
                col[2] = random.uniform(40, 120)

    def draw(self, surf):
        for i, (x, y, _, comprimento) in enumerate(self._cols):
            linha_topo = int(y // self.STEP)
            for k in range(comprimento):
                linha = linha_topo - k
                py = linha * self.STEP
                if 0 <= py <= H:
                    char = self.CHARS[(i * 7 + linha * 13) % len(self.CHARS)]
                    surf.blit(self._glyph(char, max(0, 4 - k * 4 // comprimento)),
                              (round(x * D.S), round(py * D.S)))


# ---------------------------------------------------------------------------
# A interface
# ---------------------------------------------------------------------------
class PygameUI(GameUI):
    FPS = 60
    AUDIO = True        # False nos testes

    # posições fixas do ecrã de combate
    ENEMY_C = (470, 222)
    LOG_RECT = pygame.Rect(800, 48, 460, 372)
    PLAYER_RECT = pygame.Rect(20, 392, 420, 90)
    END_BTN = pygame.Rect(1050, 432, 210, 44)
    CARD_W, CARD_H, HAND_Y = 150, 210, 492

    def __init__(self):
        self._make_dpi_aware()
        pygame.init()
        pygame.display.set_caption("BackEnd Dungeons")
        self._window = pygame.display.set_mode(self._initial_window_size(), pygame.RESIZABLE)
        self._screen = None            # tela de desenho: tem o tamanho real da janela
        self._view = pygame.Rect(0, 0, W, H)    # onde a tela cai dentro da janela
        self._dim = self._edge = None
        self._clock = pygame.time.Clock()
        self.speed = 1.0               # 0 = sem pausas (testes)
        self._fonts = {}
        self._rain = Rain(lambda: self.font(14))
        self._fit()
        self._t = 0.0
        self._dt = 0.016
        # estado do combate
        self._player = self._enemy = None
        self._combat = False
        self._log = deque(maxlen=80)
        self._fx, self._particles = [], []
        self._banner = None            # [título, subtítulo, idade, duração]
        self._tracked = None           # inimigo cujas mudanças estamos a seguir
        self._prev, self._disp = {}, {}
        self._flash = self._shake = self._hurt = 0.0
        self._dead = False
        self._basic = None
        self._flights = []             # cartas a voar (jogada ou compra)
        self._hidden = set()           # cartas da mão escondidas até a animação de compra acabar
        self._chip_rects = []          # ícones de estado deste fotograma (para as dicas)
        self._typing = False           # a escrever o nome: o "M" não silencia
        self._last_hover = None
        self._hot_prev, self._hot_now = set(), set()    # elementos sob o rato (som de hover)
        self._menu_cache = (None, None)
        self._show_idx = -1
        self._audio = Audio(self.AUDIO)

    def close(self):
        self._audio.close()
        pygame.quit()

    def _sfx(self, nome, volume=1.0):
        self._audio.sfx(nome, volume)

    def _hot(self, chave, sob_rato):
        """Marca um elemento como "sob o rato" e toca o som de hover quando o rato chega a ele."""
        if sob_rato:
            self._hot_now.add(chave)
            if chave not in self._hot_prev:
                self._sfx("hover", 0.6)
        return sob_rato

    # ======================= janela e escala =======================
    @staticmethod
    def _make_dpi_aware():
        """No Windows, sem isto o sistema estica a janela (e fica desfocada em 4K/150%)."""
        if sys.platform == "win32":
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                try:
                    ctypes.windll.user32.SetProcessDPIAware()
                except Exception:
                    pass

    @staticmethod
    def _initial_window_size():
        """A maior janela 16:9 que cabe no monitor (com margem para a barra de tarefas)."""
        try:
            dw, dh = pygame.display.get_desktop_sizes()[0]
        except (pygame.error, IndexError):
            return W, H
        escala = min(dw * 0.94 / W, dh * 0.86 / H)
        return int(W * escala), int(H * escala)

    def _fit(self):
        """Ajusta a tela ao tamanho atual da janela (chamado a cada fotograma)."""
        ww, wh = pygame.display.get_surface().get_size()
        ajuste = max(0.2, min(ww / W, wh / H))          # pixéis por ponto que cabem na janela
        escala = min(ajuste, MAX_SCALE)
        tamanho = (max(1, round(W * escala)), max(1, round(H * escala)))
        if self._screen is None or self._screen.get_size() != tamanho:
            D.S = escala
            self._screen = pygame.Surface(tamanho)
            self._dim = pygame.Surface(tamanho, pygame.SRCALPHA)
            self._dim.fill((0, 0, 0, 175))
            self._edge = pygame.Surface(tamanho, pygame.SRCALPHA)
            D.rect(self._edge, (255, 40, 40, 255), (0, 0, W, H), 8)
            self._fonts.clear()
            self._rain.clear()
        vista = (round(W * ajuste), round(H * ajuste))
        self._view = pygame.Rect((ww - vista[0]) // 2, (wh - vista[1]) // 2, *vista)

    def _mouse(self):
        """Posição do rato nos pontos lógicos (1280x720), seja qual for o tamanho da janela."""
        return self._to_logical(pygame.mouse.get_pos())

    def _to_logical(self, pos):
        v = self._view
        return (int((pos[0] - v.x) * W / v.w), int((pos[1] - v.y) * H / v.h))

    def _present(self):
        """Põe a tela na janela, centrada (barras pretas se a proporção não for 16:9)."""
        janela = pygame.display.get_surface()
        janela.fill((0, 0, 0))
        img = self._screen
        if img.get_size() != self._view.size:           # só em ecrãs acima de MAX_SCALE
            img = pygame.transform.smoothscale(img, self._view.size)
        janela.blit(img, self._view)
        pygame.display.flip()

    # --- desenho em pixéis reais, a partir de pontos lógicos ---
    def _surface(self, w, h):
        return pygame.Surface((max(1, round(w * D.S)), max(1, round(h * D.S))), pygame.SRCALPHA)

    @staticmethod
    def _blit(surf, img, pos, area=None):
        if area is not None:
            area = D._r(area)
        surf.blit(img, (round(pos[0] * D.S), round(pos[1] * D.S)), area)

    # ======================= base: fontes, texto, ciclo =======================
    def font(self, size, bold=False):
        chave = (round(size, 1), bold)
        if chave not in self._fonts:
            self._fonts[chave] = Font(size, bold)
        return self._fonts[chave]

    def _text(self, surf, texto, font, cor, pos, anchor="topleft", shadow=False):
        if shadow:
            sombra = font.render(texto, True, (0, 0, 0))
            surf.blit(sombra, sombra.get_rect(**{anchor: (round((pos[0] + 2) * D.S), round((pos[1] + 2) * D.S))}))
        img = font.render(texto, True, cor)
        surf.blit(img, img.get_rect(**{anchor: (round(pos[0] * D.S), round(pos[1] * D.S))}))

    def _panel(self, surf, rect, border=BORDER, fill=PANEL, radius=10, width=2):
        D.rect(surf, fill, rect, border_radius=radius)
        D.rect(surf, border, rect, width, border_radius=radius)

    def _button(self, surf, rect, label, color=GREEN, font=None, hint=None):
        """Botão com realce ao passar o rato. Devolve True se o rato está em cima."""
        rect = pygame.Rect(rect)
        quente = self._hot(("b", rect.topleft, label), rect.collidepoint(self._mouse()))
        D.rect(surf, shade(color, .30 if quente else .16), rect, border_radius=8)
        D.rect(surf, color if quente else shade(color, .7), rect, 2, border_radius=8)
        font = font or self.font(18, True)
        while font.size(label)[0] > rect.w - 20 and font.px > 9:
            font = self.font(font.px * 0.88, True)
        self._text(surf, label, font, WHITE if quente else TEXT, rect.center, "center")
        if hint:
            self._text(surf, hint, self.font(12), DIM, (rect.centerx, rect.bottom + 10), "center")
        return quente

    def _bar(self, surf, rect, frac, color, label=None, loss=None):
        """Barra. 'loss' = (fração_depois, fração_agora, cor): troço a piscar (previsão de dano)."""
        rect = pygame.Rect(rect)
        D.rect(surf, (6, 8, 12), rect, border_radius=6)
        dentro = rect.inflate(-4, -4)
        largura = int(dentro.w * max(0.0, min(1.0, frac)))
        if largura > 0:
            D.rect(surf, color, (dentro.x, dentro.y, largura, dentro.h), border_radius=5)
        if loss:
            a, b, cor = loss
            x0 = dentro.x + int(dentro.w * max(0.0, a))
            x1 = dentro.x + int(dentro.w * max(0.0, min(1.0, b)))
            if x1 > x0:
                pisca = 0.55 + 0.45 * math.sin(self._t * 7)
                D.rect(surf, shade(cor, pisca), (x0, dentro.y, x1 - x0, dentro.h), border_radius=4)
                for lx in range(x0 - dentro.h, x1, 8):       # riscas diagonais
                    D.line(surf, shade(cor, .45), (max(x0, lx), dentro.y + dentro.h),
                           (min(x1, lx + dentro.h), dentro.y), 1)
        D.rect(surf, BORDER, rect, 2, border_radius=6)
        if label:
            self._text(surf, label, self.font(13, True), WHITE, rect.center, "center", shadow=True)

    def _tick(self):
        """Um fotograma: tempo, fundo animado, efeitos e seguimento do combate."""
        self._fit()
        ms = self._clock.tick(self.FPS)
        dt = min(ms / 1000.0, 0.05) if ms else 0.016
        self._dt, self._t = dt, self._t + dt
        self._rain.update(dt)
        self._audio.poll()
        self._hot_prev, self._hot_now = self._hot_now, set()
        for voo in self._flights:
            voo["idade"] += dt
        for voo in self._flights:
            if voo["idade"] >= voo["vida"]:
                self._hidden.discard(voo["carta"])
        self._flights = [v for v in self._flights if v["idade"] < v["vida"]]
        # enquanto uma carta voa para o alvo, o dano só "acontece" quando ela chega
        a_voar = any(v["joga"] and v["idade"] < v["vida"] * 0.8 for v in self._flights)
        if not a_voar:
            self._track()
        self._flash = max(0.0, self._flash - dt)
        self._shake = max(0.0, self._shake - dt)
        self._hurt = max(0.0, self._hurt - dt)
        for chave, real in (("e", getattr(self._enemy, "hp", 0)), ("p", getattr(self._player, "hp", 0))):
            if chave in self._disp and not a_voar:
                self._disp[chave] += (real - self._disp[chave]) * min(1.0, dt * 6)
        for fx in self._fx:
            fx[3] += dt
        self._fx = [fx for fx in self._fx if fx[3] < fx[4]]
        for p in self._particles:
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[3] += 420 * dt
            p[4] -= dt
        self._particles = [p for p in self._particles if p[4] > 0]
        if self._banner:
            self._banner[2] += dt
            if self._banner[2] >= self._banner[3]:
                self._banner = None

    def _loop(self, draw, on_event, done=None):
        """Ciclo de eventos de um ecrã. Devolve o que on_event devolver (≠ _KEEP)."""
        while True:
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    raise QuitGame
                if ev.type == pygame.KEYDOWN and ev.key == pygame.K_F11:
                    pygame.display.toggle_fullscreen()
                    continue
                if ev.type == pygame.KEYDOWN and ev.key == pygame.K_m and not self._typing:
                    self._audio.toggle_mute()
                    continue
                if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                    self._sfx("click", 0.8)
                elif ev.type == pygame.KEYDOWN and self._typing:      # a escrever o nome
                    if ev.key == pygame.K_BACKSPACE:
                        self._sfx("back")
                    elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        self._sfx("enter")
                    elif ev.unicode and ev.unicode.isprintable():
                        self._sfx(random.choice(("key1", "key2", "key3")))
                if hasattr(ev, "pos") and ev.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP,
                                                      pygame.MOUSEMOTION):
                    ev.pos = self._to_logical(ev.pos)
                resposta = on_event(ev)
                if resposta is not _KEEP:
                    if ev.type == pygame.KEYDOWN and not self._typing:
                        self._sfx("click", 0.8)
                    return resposta
            if done and done():
                return None
            self._tick()
            draw(self._screen)
            self._present()

    @staticmethod
    def _clicked(ev, rect=None):
        """Clique esquerdo (dentro de 'rect', se for dado)."""
        return (ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1
                and (rect is None or pygame.Rect(rect).collidepoint(ev.pos)))

    @staticmethod
    def _is_key(ev, *teclas):
        return ev.type == pygame.KEYDOWN and ev.key in teclas

    def _pause(self, ms):
        """Pausa curta a desenhar o ecrã (para dar tempo de ver o que aconteceu)."""
        if self.speed <= 0:
            return
        fim = pygame.time.get_ticks() + ms / self.speed
        skip = lambda ev: True if (self._clicked(ev) or self._is_key(
            ev, pygame.K_SPACE, pygame.K_RETURN)) else _KEEP
        self._loop(self._draw_scene, skip, done=lambda: pygame.time.get_ticks() >= fim)

    def _bg(self, surf):
        surf.fill(BG)
        self._rain.draw(surf)

    def _title(self, surf, texto, sub=None):
        self._text(surf, texto, self.font(34, True), GREEN, (W // 2, 46), "center", shadow=True)
        if sub:
            self._text(surf, sub, self.font(16), DIM, (W // 2, 82), "center")

    # ======================= efeitos =======================
    def _float(self, texto, pos, cor, big=False):
        self._fx.append([texto, pos[0], pos[1], 0.0, 1.1, cor, 30 if big else 18])

    def _burst(self, centro, cor):
        for _ in range(70):
            ang, vel = random.uniform(0, math.tau), random.uniform(80, 340)
            self._particles.append([centro[0], centro[1], math.cos(ang) * vel,
                                    math.sin(ang) * vel - 120, random.uniform(.6, 1.4),
                                    random.choice((cor, shade(cor, .6), WHITE)),
                                    random.randint(3, 8)])

    def _start_banner(self, titulo, sub="", duracao=1.0):
        self._banner = [titulo, sub, 0.0, duracao]

    def _track(self):
        """Compara a vida/bloqueio com o fotograma anterior e cria os efeitos."""
        p, e = self._player, self._enemy
        if not (self._combat and p is not None and e is not None):
            return
        if self._tracked is not e:             # inimigo novo: recomeça o seguimento
            self._tracked = e
            self._prev = {"e": e.hp, "eb": e.block, "p": p.hp, "pb": p.block}
            self._disp = {"e": float(e.hp), "p": float(p.hp)}
            self._dead = False
            return
        pr = self._prev
        if e.hp != pr["e"]:
            d = e.hp - pr["e"]
            self._float(f"{d:+d}", (self.ENEMY_C[0] + random.randint(-40, 40), self.ENEMY_C[1] - 70),
                        RED if d < 0 else GREEN, big=True)
            if d < 0:
                self._flash = self._shake = 0.25
                self._sfx("hit")
        if e.block > pr["eb"]:
            self._sfx("block", 0.8)
            self._float(f"+{e.block - pr['eb']} bloq.", (self.ENEMY_C[0] + 130, 340), CYAN)
        if p.hp != pr["p"]:
            d = p.hp - pr["p"]
            self._float(f"{d:+d}", (self.PLAYER_RECT.x + 300, self.PLAYER_RECT.y - 6),
                        RED if d < 0 else GREEN, big=True)
            if d < 0:
                self._hurt = 0.3
                self._sfx("hurt")
            else:
                self._sfx("heal", 0.8)
        if p.block > pr["pb"]:
            self._sfx("block", 0.8)
            self._float(f"+{p.block - pr['pb']} bloq.", (self.PLAYER_RECT.x + 150, self.PLAYER_RECT.y - 6), CYAN)
        pr.update(e=e.hp, eb=e.block, p=p.hp, pb=p.block)
        if e.hp <= 0 and not self._dead:
            self._dead = True
            self._sfx("boom")
            self._burst(self.ENEMY_C, ENEMY_STYLES.get(e.name, ("blob", GREEN))[1])

    def _card_image(self, card):
        """A carta desenhada numa imagem (para a animar a voar)."""
        img = self._surface(self.CARD_W, self.CARD_H)
        self._draw_card(img, card, pygame.Rect(0, 0, self.CARD_W, self.CARD_H), shadow=False)
        return img

    def _launch(self, card, de, para, joga=True):
        """Põe uma carta a voar de 'de' para 'para' (centros, em pontos lógicos)."""
        self._flights.append({"img": self._card_image(card), "de": de, "para": para,
                              "idade": 0.0, "vida": 0.38 if joga else 0.30,
                              "joga": joga, "carta": id(card)})
        if not joga:
            self._hidden.add(id(card))

    def _draw_flights(self, surf):
        for v in self._flights:
            t = min(1.0, v["idade"] / v["vida"])
            suave = 1 - (1 - t) ** 3                       # começa rápido e trava ao chegar
            x = v["de"][0] + (v["para"][0] - v["de"][0]) * suave
            y = v["de"][1] + (v["para"][1] - v["de"][1]) * suave
            if v["joga"]:
                y -= math.sin(math.pi * t) * 40                # pequeno arco
                escala = 1.0 - 0.55 * suave
                alfa = 255 if t < 0.7 else int(255 * (1 - (t - 0.7) / 0.3))
            else:
                escala = 0.6 + 0.4 * suave
                alfa = 255
            w, h = v["img"].get_size()
            tam = (max(2, int(w * escala)), max(2, int(h * escala)))
            img = pygame.transform.smoothscale(v["img"], tam)
            img.set_alpha(alfa)
            surf.blit(img, img.get_rect(center=(round(x * D.S), round(y * D.S))))

    def _draw_fx(self, surf):
        for p in self._particles:
            tam = max(1, int(p[6] * min(1.0, p[4] * 2)))
            D.rect(surf, p[5], (p[0], p[1], tam, tam))
        for texto, x, y, idade, vida, cor, tam in self._fx:
            img = self.font(tam, True).render(texto, True, cor)
            sombra = self.font(tam, True).render(texto, True, (0, 0, 0))
            alfa = int(255 * min(1.0, (vida - idade) / 0.35))
            for imagem, desvio in ((sombra, 2), (img, 0)):
                imagem.set_alpha(alfa)
                surf.blit(imagem, imagem.get_rect(center=(round((x + desvio) * D.S),
                                                          round((y - idade * 45 + desvio) * D.S))))
        if self._banner:
            titulo, sub, idade, vida = self._banner
            alfa = int(255 * max(0.0, min(1.0, idade / 0.2, (vida - idade) / 0.3)))
            for texto, fonte, y, cor in ((titulo, self.font(54, True), 262, WHITE),
                                         (sub, self.font(22), 312, GREEN)):
                if texto:
                    img = fonte.render(texto, True, cor)
                    sombra = fonte.render(texto, True, (0, 0, 0))
                    img.set_alpha(alfa)
                    sombra.set_alpha(alfa)
                    surf.blit(sombra, sombra.get_rect(center=(round((W // 2 + 3) * D.S), round((y + 3) * D.S))))
                    surf.blit(img, img.get_rect(center=(round(W // 2 * D.S), round(y * D.S))))

    # ======================= cartas =======================
    def _draw_card(self, surf, card, rect, dim=False, hover=False, shadow=True):
        """Uma carta: cabeçalho com custo e nome, ícone, tipo, efeito e mutação."""
        s = rect.w / 150
        w, h = rect.size
        nome, cor, icone = card_kind(card)
        mut = card.mutation
        borda = MUT_COLOR if mut else cor
        raio = max(4, int(12 * s))
        tmp = self._surface(w, h)
        D.rect(tmp, PANEL2, (0, 0, w, h), border_radius=raio)
        D.rect(tmp, shade(cor, .30), (0, 0, w, int(44 * s)),
                         border_top_left_radius=raio, border_top_right_radius=raio)
        D.rect(tmp, borda, (0, 0, w, h), max(2, int(2 * s)) + (1 if hover else 0),
                         border_radius=raio)
        # custo
        c = (int(23 * s), int(22 * s))
        D.circle(tmp, (8, 10, 14), c, int(16 * s))
        D.circle(tmp, YELLOW, c, int(16 * s), 2)
        self._text(tmp, str(card.cost), self.font(17 * s, True), YELLOW, c, "center")
        # nome (até 2 linhas)
        fonte = self.font(13 * s, True)
        linhas = wrap(fonte, card.display_name, w - int(52 * s))[:2]
        y0 = (int(44 * s) - len(linhas) * fonte.get_linesize()) // 2
        for i, linha in enumerate(linhas):
            self._text(tmp, linha, fonte, WHITE, (int(42 * s), y0 + i * fonte.get_linesize()))
        # ícone e tipo
        draw_icon(tmp, icone, (w // 2, int(78 * s)), 22 * s, cor)
        risco = isinstance(card, RISKY)
        self._text(tmp, nome + (" · RISCO" if risco else ""), self.font(10 * s, True),
                   ORANGE if risco else cor, (w // 2, int(107 * s)), "center")
        D.line(tmp, BORDER, (int(10 * s), int(120 * s)), (w - int(10 * s), int(120 * s)))
        # efeito (a mutação aparece à parte)
        descricao = card.description
        if mut:
            descricao = descricao[:descricao.rfind(" {")]
        fonte = self.font(11 * s)
        limite = h - int((26 if mut else 8) * s)
        y = int(126 * s)
        textos = [(descricao, TEXT)]
        if mut and s >= 1.25:
            textos.append((mut.description, MUT_COLOR))
        for texto, cor_texto in textos:
            for linha in wrap(fonte, texto, w - int(16 * s)):
                if y + fonte.get_linesize() > limite:
                    break
                self._text(tmp, linha, fonte, cor_texto, (int(8 * s), y))
                y += fonte.get_linesize()
            y += int(3 * s)
        if mut:
            faixa = pygame.Rect(int(6 * s), h - int(22 * s), w - int(12 * s), int(16 * s))
            D.rect(tmp, shade(MUT_COLOR, .45), faixa, border_radius=4)
            self._text(tmp, "◆ " + mut.name, self.font(10 * s, True), WHITE, faixa.center, "center")
        if dim:
            tmp.fill((115, 115, 125, 255), special_flags=pygame.BLEND_RGBA_MULT)
        if shadow:
            D.rect(surf, (3, 5, 8), rect.move(4, 6), border_radius=raio)
        self._blit(surf, tmp, rect.topleft)
        if hover:
            D.rect(surf, borda, rect.inflate(8, 8), 2, border_radius=raio + 3)

    def _draw_pile(self, surf, rect, titulo, sub, cor=BLUE, hover=False):
        """Uma 'carta virada para baixo' (usada na compra do baralho)."""
        self._panel(surf, rect, cor, PANEL2, 12, 3 if hover else 2)
        for i in range(3):
            D.rect(surf, shade(cor, .25 + i * .1), rect.inflate(-30 - i * 14, -30 - i * 14),
                             2, border_radius=8)
        draw_icon(surf, "stack", (rect.centerx, rect.centery - 20), 22, cor)
        self._text(surf, titulo, self.font(15, True), WHITE, (rect.centerx, rect.centery + 28), "center")
        self._text(surf, sub, self.font(12), DIM, (rect.centerx, rect.centery + 50), "center")

    def _basic_cards(self):
        if self._basic is None:
            self._basic = (make_card(BASIC_ATTACK), make_card(BASIC_DEFENSE))
        return self._basic

    def _hand_rects(self, n, y=None):
        y = self.HAND_Y if y is None else y
        passo = min(158, (1240 - self.CARD_W) / (n - 1)) if n > 1 else 0
        total = passo * (n - 1) + self.CARD_W
        x0 = (W - total) / 2
        return [pygame.Rect(int(x0 + i * passo), y, self.CARD_W, self.CARD_H) for i in range(n)]

    def _tooltip(self, surf, texto, pos, largura=280, below=False):
        fonte = self.font(13)
        linhas = wrap(fonte, texto, largura - 16)
        rect = pygame.Rect(0, 0, largura, 14 + len(linhas) * fonte.get_linesize())
        if below:
            rect.midtop = pos
        else:
            rect.midbottom = pos
        rect.clamp_ip(pygame.Rect(0, 0, W, H))
        self._panel(surf, rect, MUT_COLOR, (20, 14, 30))
        for i, linha in enumerate(linhas):
            self._text(surf, linha, fonte, TEXT, (rect.x + 8, rect.y + 7 + i * fonte.get_linesize()))

    # ======================= inimigo e jogador =======================
    def _draw_enemy(self, surf, enemy, cx, cy):
        forma, base = ENEMY_STYLES.get(enemy.name, ("blob", (120, 200, 120)))
        t = self._t
        SW, SH = 440, 340
        spr = self._surface(SW, SH)
        ox, oy = SW // 2, SH // 2 + int(math.sin(t * 2) * 6)
        cor = lerp_color(base, WHITE, min(1.0, self._flash / 0.25)) if self._flash > 0 else base
        escura = shade(cor, .5)
        aberto = (t % 3.2) > 0.18

        def olhos(x, y, sp, r):
            for dx in (-sp, sp):
                if aberto:
                    D.circle(spr, WHITE, (x + dx, y), r)
                    D.circle(spr, (10, 10, 20), (x + dx + int(math.sin(t) * r * .3), y + 2),
                                       max(2, int(r * .5)))
                else:
                    D.line(spr, (10, 10, 20), (x + dx - r, y), (x + dx + r, y), 3)

        if forma == "blob":
            D.ellipse(spr, escura, (ox - 82, oy - 46, 164, 112))
            D.ellipse(spr, cor, (ox - 74, oy - 56, 148, 106))
            for i in range(3):
                y = oy + 6 + i * 15
                ondula = math.sin(t * 6 + i) * 6
                D.line(spr, escura, (ox - 72, y), (ox - 108, y + ondula + 14), 5)
                D.line(spr, escura, (ox + 72, y), (ox + 108, y - ondula + 14), 5)
            for sinal in (-1, 1):
                D.line(spr, escura, (ox + sinal * 26, oy - 54), (ox + sinal * 46, oy - 92), 4)
                D.circle(spr, cor, (ox + sinal * 46, oy - 94), 7)
            olhos(ox, oy - 14, 32, 16)
            D.arc(spr, (10, 10, 20), (ox - 22, oy + 4, 44, 26), math.pi, math.tau, 3)
        elif forma == "spiky":
            n = 12
            for i in range(n):
                ang = t * 0.6 + i * math.tau / n
                tip = (ox + math.cos(ang) * 92, oy + math.sin(ang) * 92)
                a1 = (ox + math.cos(ang - .2) * 54, oy + math.sin(ang - .2) * 54)
                a2 = (ox + math.cos(ang + .2) * 54, oy + math.sin(ang + .2) * 54)
                D.polygon(spr, escura, [tip, a1, a2])
            D.circle(spr, cor, (ox, oy), 58)
            D.circle(spr, escura, (ox, oy), 58, 4)
            olhos(ox, oy - 8, 22, 13)
            D.line(spr, (10, 10, 20), (ox - 24, oy + 26), (ox + 24, oy + 26), 4)
        elif forma == "segments":
            for i in range(5, -1, -1):
                x = ox - 120 + i * 48
                y = oy + math.sin(t * 3 + i * .8) * 18
                r = 34 if i == 5 else 20 + i * 2
                D.circle(spr, escura, (x, y), r + 4)
                D.circle(spr, cor, (x, y), r)
            hx, hy = ox - 120 + 5 * 48, oy + math.sin(t * 3 + 4) * 18
            olhos(int(hx), int(hy) - 6, 12, 8)
        else:   # boss
            for i in range(4):
                ang = t * 1.2 + i * math.tau / 4
                D.rect(spr, escura, (ox + math.cos(ang) * 150 - 8, oy + math.sin(ang) * 112 - 8, 16, 16))
            pts = [(ox + math.cos(t * .3 + i * math.tau / 8) * 104,
                    oy + math.sin(t * .3 + i * math.tau / 8) * 104) for i in range(8)]
            D.polygon(spr, (20, 8, 14), pts)
            D.polygon(spr, cor, pts, 6)
            D.ellipse(spr, WHITE if aberto else escura, (ox - 56, oy - 36, 112, 72))
            pupila = 16 + int(math.sin(t * 3) * 4)
            D.circle(spr, cor, (ox, oy), pupila)
            D.circle(spr, (10, 0, 0), (ox, oy), pupila // 2)
            self._text(spr, "# root", self.font(16, True), shade(cor, .8), (ox, oy + 66), "center")
        dx = random.randint(-7, 7) if self._shake > 0 else 0
        dy = random.randint(-4, 4) if self._shake > 0 else 0
        x0, y0 = cx - SW // 2 + dx, cy - SH // 2 + dy
        if (t % 4.0) < 0.12 or self._flash > 0.1:     # "glitch": fatias deslocadas
            for fy in range(0, SH, 14):
                self._blit(surf, spr, (x0 + random.randint(-12, 12), y0 + fy), (0, fy, SW, 14))
        else:
            self._blit(surf, spr, (x0, y0))

    def _chips(self, surf, itens, x, y, centrar=False):
        """Fila de ícones de estado (ícone + número). Guarda os retângulos para as dicas."""
        larg, gap = 46, 6
        if centrar:
            x -= (len(itens) * (larg + gap) - gap) / 2
        for icone, cor, valor, dica in itens:
            rect = pygame.Rect(int(x), int(y), larg, 22)
            self._panel(surf, rect, cor, shade(cor, .16), 6, 1)
            draw_icon(surf, icone, (rect.x + 13, rect.centery), 6, cor)
            self._text(surf, str(valor), self.font(13, True), WHITE, (rect.x + 25, rect.y + 3))
            self._chip_rects.append((rect, dica))
            x += larg + gap

    @staticmethod
    def _status_items(char):
        """Estados ativos de uma personagem como itens para _chips."""
        itens = []
        for chave, (icone, cor, nome, efeito) in STATUS_INFO.items():
            turnos = getattr(char, chave)
            if turnos > 0:
                itens.append((icone, cor, turnos, f"{nome} ({turnos}): {efeito} durante {turnos} turnos."))
        return itens

    def _draw_player_panel(self, surf, player):
        r = self.PLAYER_RECT
        self._panel(surf, r, RED if self._hurt > 0 else BORDER)
        mx, my = r.x + 14, r.y + 14      # o "monitor" do programador
        D.rect(surf, CYAN, (mx, my, 80, 52), 3, border_radius=5)
        D.rect(surf, (6, 10, 14), (mx + 4, my + 4, 72, 44), border_radius=3)
        if int(self._t * 2) % 2 == 0:
            self._text(surf, ">_", self.font(20, True), GREEN, (mx + 40, my + 26), "center")
        else:
            self._text(surf, ">", self.font(20, True), GREEN, (mx + 40, my + 26), "center")
        D.rect(surf, CYAN, (mx + 34, my + 54, 12, 8))
        D.rect(surf, CYAN, (mx + 20, my + 62, 40, 4))
        x = r.x + 112
        self._text(surf, player.name, self.font(18, True), WHITE, (x, r.y + 8))
        vida = self._disp.get("p", player.hp)
        previsao = predict_damage(player, self._enemy) if self._enemy is not None else None
        perda = None
        if previsao and previsao[0] > 0:
            perda = (max(0, player.hp - previsao[0]) / player.max_hp, player.hp / player.max_hp, RED)
        self._bar(surf, (x, r.y + 34, 290, 20), vida / player.max_hp, hp_color(player.hp, player.max_hp),
                  f"{math.ceil(vida)}/{player.max_hp}", loss=perda)
        if previsao:                      # o que vais levar se terminares o turno agora
            lost, anulado = previsao
            if anulado:
                texto, cor = "PARRY: golpe anulado", YELLOW
            elif lost >= player.hp:
                texto, cor = (f"LETAL! -{lost}" if int(self._t * 3) % 2 == 0 else f"-{lost}"), RED
            elif lost > 0:
                texto, cor = f"Vais levar -{lost}", ORANGE
            else:
                texto, cor = "Bloqueado!", CYAN
            self._text(surf, texto, self.font(14, True), cor, (x + 290, r.y + 10), "topright")
        draw_icon(surf, "shield", (x + 10, r.y + 72), 8, CYAN)
        self._text(surf, str(player.block), self.font(15, True), CYAN, (x + 24, r.y + 63))
        itens = self._status_items(player)
        if player.parry:
            itens.append(("ring", YELLOW, player.parry, f"Parry: se o inimigo atacar neste turno, "
                          f"anula o 1.º golpe e devolve {player.parry} de dano."))
        if player.attack_bonus:
            itens.append(("up", MAGENTA, f"+{player.attack_bonus}",
                          f"Debug Mode: o teu próximo ataque causa +{player.attack_bonus} de dano."))
        self._chips(surf, itens, x + 62, r.y + 62)

    def _draw_intent(self, surf, enemy):
        texto = enemy.describe_intent()
        escondido = "???" in texto
        icone, cor = ("x", MAGENTA) if escondido else INTENT_LOOK.get(enemy.intent.kind, ("x", DIM))
        fonte = self.font(14)
        linhas = []
        for parte in texto.split("\n"):
            linhas += wrap(fonte, parte.strip(), 330)
        linhas = linhas[:5]
        h = max(62, 20 + len(linhas) * fonte.get_linesize())
        rect = pygame.Rect(0, 44, 420, h)
        rect.centerx = self.ENEMY_C[0]
        self._panel(surf, rect, cor, PANEL, 12)
        centro = (rect.x + 36, rect.centery)
        D.circle(surf, shade(cor, .25), centro, 24)
        if escondido:
            self._text(surf, "?", self.font(30, True), cor, centro, "center")
        else:
            draw_icon(surf, icone, centro, 13, cor)
        for i, linha in enumerate(linhas):
            self._text(surf, linha, fonte, WHITE if i == 0 else DIM,
                       (rect.x + 74, rect.y + 10 + i * fonte.get_linesize()))
        return rect

    def _draw_log(self, surf, rect, linhas=None):
        self._panel(surf, rect)
        self._text(surf, "REGISTO", self.font(12, True), DIM, (rect.x + 12, rect.y + 8))
        fonte = self.font(13)
        altura = fonte.get_linesize()
        y = rect.bottom - 10
        for texto, cor in reversed(list(linhas if linhas is not None else self._log)):
            partes = wrap(fonte, texto, rect.w - 28)
            y -= altura * len(partes)
            if y < rect.y + 26:
                break
            for i, parte in enumerate(partes):
                self._text(surf, parte, fonte, cor, (rect.x + 14, y + i * altura))

    # ======================= cenas =======================
    def _draw_scene(self, surf):
        if self._combat:
            self._draw_combat(surf)
        else:
            self._draw_neutral(surf)

    def _draw_neutral(self, surf):
        """Entre combates: fundo e registo das últimas mensagens."""
        self._bg(surf)
        self._draw_log(surf, pygame.Rect(W // 2 - 330, 440, 660, 220), list(self._log)[-8:])
        self._draw_fx(surf)

    def _draw_combat(self, surf, interactive=False):
        """Desenha o combate todo. Com interactive=True devolve o índice da carta sob o rato."""
        p, e = self._player, self._enemy
        self._bg(surf)
        # barra de cima
        D.rect(surf, PANEL, (0, 0, W, 36))
        D.line(surf, BORDER, (0, 36), (W, 36))
        self._text(surf, "BACKEND DUNGEONS", self.font(15, True), GREEN, (14, 9))
        self._text(surf, f"Sala {e.room}/{e.total_rooms}  ·  Turno {self._turn}",
                   self.font(15, True), WHITE, (W // 2 - 260, 9), "topleft")
        mouse = self._mouse()
        dica = None
        self._chip_rects = []
        x = W - 12
        for relic in reversed(p.relics):
            rect = pygame.Rect(0, 0, int(self.font(13, True).size(relic.name)[0]) + 16, 24)
            rect.topright = (x, 6)
            self._panel(surf, rect, BLUE, shade(BLUE, .15), 6, 1)
            self._text(surf, relic.name, self.font(13, True), BLUE, (rect.x + 8, rect.y + 4))
            if rect.collidepoint(mouse):
                dica = (relic.description, (rect.centerx, 70))
            x = rect.x - 8
        # inimigo
        if not self._dead:
            self._draw_enemy(surf, e, *self.ENEMY_C)
        caixa = self._draw_intent(surf, e)
        if caixa.collidepoint(mouse) and e.intent is not None and "???" not in e.describe_intent():
            dica = (INTENT_HELP.get(e.intent.kind, ""), (caixa.centerx, caixa.bottom + 6), 300, True)
        self._text(surf, e.name, self.font(19, True), WHITE, (self.ENEMY_C[0], 322), "center", shadow=True)
        barra = pygame.Rect(0, 340, 300, 20)
        barra.centerx = self.ENEMY_C[0]
        self._bar(surf, barra, self._disp.get("e", e.hp) / e.max_hp, hp_color(e.hp, e.max_hp),
                  f"{math.ceil(self._disp.get('e', e.hp))}/{e.max_hp}")
        if e.block:
            draw_icon(surf, "shield", (barra.right + 22, barra.centery), 8, CYAN)
            self._text(surf, str(e.block), self.font(15, True), CYAN, (barra.right + 36, barra.y + 1))
        self._chips(surf, self._status_items(e), barra.centerx, 366, centrar=True)
        # jogador, energia e pilhas
        self._draw_player_panel(surf, p)
        self._text(surf, f"ENERGIA {p.energy}/{config.MAX_ENERGY}", self.font(13, True), YELLOW, (470, 396))
        for i in range(config.MAX_ENERGY):
            centro = (484 + i * 34, 430)
            if i < p.energy:
                D.circle(surf, shade(YELLOW, .5), centro, 14)
                D.circle(surf, YELLOW, centro, 14, 3)
                draw_icon(surf, "bolt", centro, 6, YELLOW)
            else:
                D.circle(surf, DIM, centro, 14, 2)
        for i, (titulo, valor) in enumerate((("Baralho", p.deck.draw_pile_size),
                                             ("Descarte", p.deck.discard_size))):
            rect = pygame.Rect(470 + i * 160, 452, 150, 30)
            self._panel(surf, rect, BORDER, PANEL, 6, 1)
            self._text(surf, f"{titulo}: {valor}", self.font(14, True), TEXT, rect.center, "center")
        self._draw_log(surf, self.LOG_RECT)
        # mão
        mao = p.deck.hand
        hover = None
        rects = self._hand_rects(len(mao))
        if interactive:
            for i in reversed(range(len(rects))):
                if rects[i].union(rects[i].move(0, -40)).collidepoint(mouse):
                    hover = i
                    break
        if hover != self._last_hover and hover is not None:
            self._sfx("tick", 0.5)
        self._last_hover = hover
        for i, carta in enumerate(mao):
            if i == hover or id(carta) in self._hidden:
                continue
            self._draw_card(surf, carta, rects[i], dim=not p.can_afford(carta.cost))
        if hover is not None:
            self._draw_card(surf, mao[hover], rects[hover].move(0, -36),
                            dim=not p.can_afford(mao[hover].cost), hover=True)
            if mao[hover].mutation:
                dica = (str(mao[hover].mutation), (rects[hover].centerx, rects[hover].y - 44))
        self._draw_flights(surf)
        self._draw_fx(surf)
        for rect, texto in self._chip_rects:
            if rect.collidepoint(mouse):
                dica = (texto, (rect.centerx, rect.y - 6), 300, False)
        if self._hurt > 0:
            self._edge.set_alpha(int(110 * self._hurt / 0.3))
            surf.blit(self._edge, (0, 0))
        if dica:
            if len(dica) == 2:
                self._tooltip(surf, *dica)
            else:
                self._tooltip(surf, dica[0], dica[1], dica[2], below=dica[3])
        return hover

    # ======================= RunUI: mensagens e estado =======================
    @property
    def _turn(self):
        return getattr(self, "_turn_number", 1)

    def show_state(self, player, enemy, turn):
        self._player, self._enemy, self._turn_number = player, enemy, turn
        self._combat = True
        self._audio.music("boss" if enemy.name == "O Rootkit" else "combat")
        self._sfx("turn", 0.6)
        self._start_banner(f"TURNO {turn}", "", 0.9)

    def message(self, text):
        for linha in text.splitlines():
            if linha.strip():
                self._log.append((linha.strip(), message_color(linha)))
        t = text.strip()
        if not t:
            return
        if "===" in t and ("VITÓRIA" in t or "FIM DA RUN" in t):
            self._end_screen(t)
            return
        if t.startswith(">>>"):
            self._combat = False
            self._flights.clear()
            self._hidden.clear()
            titulo, _, sub = t.lstrip("> ").partition(": ")
            self._start_banner(titulo, sub, 1.1)
            self._pause(1100)
            return
        if t.startswith("Compraste:") and self._combat and self._player and self._player.deck.hand:
            mao = self._player.deck.hand
            destino = self._hand_rects(len(mao))[-1].center
            self._launch(mao[-1], (self.ENEMY_C[0] + 75, 467), destino, joga=False)
            self._sfx("draw")
        fim_combate = "foi derrotado" in t or "chegou a 0" in t
        self._pause(1000 if fim_combate else 380 if self._combat else 650)
        if fim_combate:
            self._combat = False

    def _end_screen(self, texto):
        linhas = [l.strip("= ").strip() for l in texto.splitlines() if l.strip()]
        titulo, detalhes = linhas[0], linhas[1:]
        vitoria = "VITÓRIA" in titulo
        self._combat = False
        self._flights.clear()
        self._hidden.clear()
        self._audio.music(None)
        self._sfx("win" if vitoria else "lose")
        botao = pygame.Rect(0, 520, 260, 54)
        botao.centerx = W // 2

        def draw(surf):
            self._bg(surf)
            cor = GREEN if vitoria else RED
            self._text(surf, titulo, self.font(52, True), cor, (W // 2, 230), "center", shadow=True)
            for i, linha in enumerate(detalhes):
                self._text(surf, linha, self.font(20), TEXT, (W // 2, 320 + i * 34), "center")
            self._button(surf, botao, "CONTINUAR", cor)

        def on_event(ev):
            if self._clicked(ev, botao) or self._is_key(ev, pygame.K_RETURN, pygame.K_SPACE, pygame.K_ESCAPE):
                return True
            return _KEEP
        self._loop(draw, on_event)

    # ======================= RunUI: perguntas fora do combate =======================
    def ask_name(self):
        nome, erro = "", ""

        def draw(surf):
            self._bg(surf)
            self._title(surf, "NOVA RUN")
            self._text(surf, "Como se chama o programador?", self.font(24), TEXT, (W // 2, 270), "center")
            caixa = pygame.Rect(0, 310, 460, 56)
            caixa.centerx = W // 2
            self._panel(surf, caixa, GREEN, PANEL)
            cursor = "_" if int(self._t * 2) % 2 == 0 else " "
            self._text(surf, nome + cursor, self.font(28, True), WHITE, caixa.center, "center")
            if erro:
                self._text(surf, erro, self.font(16), RED, (W // 2, 390), "center")
            self._text(surf, f"Máximo {config.PLAYER_NAME_MAX} letras  ·  Enter para confirmar",
                       self.font(14), DIM, (W // 2, 430), "center")

        def on_event(ev):
            nonlocal nome, erro
            if ev.type != pygame.KEYDOWN:
                return _KEEP
            if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                candidato = nome.strip()
                if not candidato:
                    erro = "O nome não pode estar vazio."
                elif not is_acceptable_name(candidato):
                    erro = "Esse nome não é permitido. Escolhe outro."
                else:
                    return candidato
            elif ev.key == pygame.K_BACKSPACE:
                nome = nome[:-1]
            elif ev.unicode and ev.unicode.isprintable() and len(nome) < config.PLAYER_NAME_MAX:
                nome += ev.unicode
                erro = ""
            return _KEEP
        self._typing = True
        try:
            return self._loop(draw, on_event)
        finally:
            self._typing = False

    def confirm(self, question):
        sim = pygame.Rect(W // 2 - 190, 420, 170, 50)
        nao = pygame.Rect(W // 2 + 20, 420, 170, 50)

        def draw(surf):
            self._draw_scene(surf)
            surf.blit(self._dim, (0, 0))
            caixa = pygame.Rect(0, 240, 700, 260)
            caixa.centerx = W // 2
            self._panel(surf, caixa, YELLOW, PANEL)
            for i, linha in enumerate(wrap(self.font(20), question, 640)):
                self._text(surf, linha, self.font(20), WHITE, (W // 2, 285 + i * 28), "center")
            self._button(surf, sim, "SIM [S]", GREEN)
            self._button(surf, nao, "NÃO [N]", RED)

        def on_event(ev):
            if self._clicked(ev, sim) or (ev.type == pygame.KEYDOWN and ev.unicode.lower() in ("s", "y")):
                return True
            if self._clicked(ev, nao) or self._is_key(ev, pygame.K_ESCAPE) or (
                    ev.type == pygame.KEYDOWN and ev.unicode.lower() == "n"):
                return False
            return _KEEP
        return self._loop(draw, on_event)

    # ======================= GameUI: menus =======================
    def _spaced(self, surf, texto, font, cor, pos, espaco=2.0):
        """Texto com espaço extra entre letras (etiquetas pequenas, aspeto de interface)."""
        x, y = pos
        for letra in texto:
            self._text(surf, letra, font, cor, (x, y))
            x += font.size(letra)[0] + espaco

    def _window_frame(self, surf, rect, titulo):
        """Uma 'janela' de terminal: barra de título com 3 pontos e o nome do ficheiro."""
        self._panel(surf, rect, BORDER, (7, 10, 15), 10)
        D.rect(surf, PANEL2, (rect.x + 2, rect.y + 2, rect.w - 4, 26),
               border_top_left_radius=8, border_top_right_radius=8)
        for i, cor in enumerate((RED, YELLOW, GREEN)):
            D.circle(surf, shade(cor, .85), (rect.x + 18 + i * 16, rect.y + 15), 4)
        self._text(surf, titulo, self.font(12), DIM, (rect.centerx, rect.y + 8), "center")

    def _draw_code(self, surf, rect, codigo, nome_ficheiro, chars):
        """Código com realce de sintaxe a ser 'escrito' (chars = quantos caracteres já aparecem)."""
        self._window_frame(surf, rect, nome_ficheiro)
        fonte = self.font(14)
        altura = fonte.get_linesize() + 3
        restantes = chars
        y = rect.y + 42
        fim_x = rect.x + 44
        for i, linha in enumerate(codigo.split("\n")):
            y = rect.y + 42 + i * altura
            self._text(surf, f"{i + 1:>2}", fonte, shade(DIM, .6), (rect.x + 14, y))
            x = rect.x + 44
            for pedaco, cor in highlight(linha):
                if restantes <= 0:
                    break
                visivel = pedaco[:restantes]
                restantes -= len(pedaco)
                self._text(surf, visivel, fonte, cor, (x, y))
                x += fonte.size(visivel)[0]
            fim_x = x
            if restantes <= 0:
                break
            restantes -= 1                       # o "enter" no fim da linha
        if int(self._t * 2.5) % 2 == 0:          # cursor a piscar
            D.rect(surf, GREEN, (fim_x + 1, y + 1, 8, fonte.get_linesize()))

    def _draw_showcase(self, surf, rect):
        """Vitrina: um inimigo de cada vez, com a descrição e o código que o comanda."""
        idx = int(self._t / SHOWCASE_PERIOD) % len(SHOWCASE)
        if idx != self._show_idx:                # inimigo novo: flash e "glitch" de transição
            self._show_idx = idx
            self._flash = 0.18
        nome, texto, codigo = SHOWCASE[idx]
        cor = ENEMY_STYLES[nome][1]
        self._window_frame(surf, rect, "bestiary.exe  -  inimigos")
        for i in range(len(SHOWCASE)):           # indicador: um quadrado por inimigo
            quadrado = (rect.right - 20 - (len(SHOWCASE) - i) * 14, rect.y + 11, 8, 8)
            D.rect(surf, ENEMY_STYLES[SHOWCASE[i][0]][1] if i == idx else shade(BORDER, .9), quadrado)
        self._draw_enemy(surf, SimpleNamespace(name=nome), rect.centerx, rect.y + 190)
        self._text(surf, nome, self.font(26, True), cor, (rect.centerx, rect.y + 332), "center", shadow=True)
        self._text(surf, texto, self.font(15), DIM, (rect.centerx, rect.y + 362), "center")
        idade = self._t - idx * SHOWCASE_PERIOD
        return codigo, int(max(0.0, idade - 0.3) * 42)

    def main_menu(self, has_save=False):
        self._combat = False
        self._audio.music("menu")
        opcoes = []
        for m in MODES.values():
            opcoes.append((m.key, f"Jogar · {m.label.split(' (')[0]}",
                           f"{m.rooms} salas · boss {m.boss_hp} HP", GREEN))
        if has_save:
            opcoes.append(("continue", "Continuar", "retoma a run onde ficou", YELLOW))
        opcoes += [("hall", "Recordes", "as melhores pontuações", BLUE),
                   ("help", "Como jogar", "regras e dicas", CYAN),
                   ("quit", "Sair", "", RED)]
        rects = [pygame.Rect(60, 292 + i * 52, 470, 46) for i in range(len(opcoes))]
        estado = {"sel": 0, "rato": None}

        def painel_esquerdo():
            """Fundo escuro semitransparente por trás das opções (cache: só muda com a escala)."""
            if self._menu_cache[0] != D.S:
                img = self._surface(580, H)
                img.fill((7, 10, 15, 218))
                D.rect(img, GREEN, (578, 0, 2, H))
                self._menu_cache = (D.S, img)
            return self._menu_cache[1]

        def draw(surf):
            self._bg(surf)
            # ---- esquerda: título e opções ----
            self._blit(surf, painel_esquerdo(), (0, 0))
            glitch = (self._t % 3.5) < 0.1
            dx = random.randint(-6, 6) if glitch else 0
            self._text(surf, "BACKEND", self.font(70, True), WHITE, (60 + dx, 62), shadow=True)
            self._text(surf, "DUNGEONS", self.font(70, True), GREEN, (60 - dx, 134), shadow=True)
            if glitch:
                self._text(surf, "DUNGEONS", self.font(70, True), (255, 60, 90), (66, 132))
            D.rect(surf, GREEN, (62, 214, 130, 4))
            self._text(surf, "Limpa o sistema infetado, sala a sala.", self.font(17), TEXT, (60, 228))
            cursor = "_" if int(self._t * 2) % 2 == 0 else " "
            self._text(surf, f'> ./clean.sh --target "O Rootkit"{cursor}', self.font(13), shade(GREEN, .65), (60, 254))
            rato = self._mouse()
            if rato != estado["rato"]:           # só o movimento do rato muda a seleção
                estado["rato"] = rato
                for i, rect in enumerate(rects):
                    if rect.collidepoint(rato):
                        estado["sel"] = i
            for i, ((chave, texto, sub, cor), rect) in enumerate(zip(opcoes, rects)):
                self._hot(("m", i), rect.collidepoint(rato))
                ativa = i == estado["sel"]
                if ativa:
                    D.rect(surf, shade(cor, .17), rect, border_radius=6)
                    D.rect(surf, cor, (rect.x, rect.y + 5, 4, rect.h - 10), border_radius=2)
                D.rect(surf, cor if ativa else BORDER, rect, 1, border_radius=6)
                crachá = pygame.Rect(rect.x + 14, rect.y + 11, 24, 24)
                D.rect(surf, shade(cor, .35 if ativa else .18), crachá, border_radius=4)
                self._text(surf, str(i + 1), self.font(14, True), WHITE if ativa else cor, crachá.center, "center")
                self._text(surf, texto, self.font(19, True), WHITE if ativa else TEXT,
                           (rect.x + 54 + (6 if ativa else 0), rect.y + 11))
                if sub:
                    self._text(surf, sub, self.font(12), cor if ativa else DIM, (rect.right - 14, rect.centery), "midright")
            som = ("sem placa de som" if not self._audio.ok
                   else "som desligado" if self._audio.muted else "som ligado")
            self._text(surf, f"M: {som}   ·   F11: ecrã inteiro   ·   setas + Enter", self.font(12), DIM, (60, 690))
            # ---- direita: vitrina e código ----
            codigo, chars = self._draw_showcase(surf, pygame.Rect(620, 40, 620, 410))
            self._draw_code(surf, pygame.Rect(620, 468, 620, 214), codigo, "enemies.py", chars)
            self._draw_fx(surf)

        def on_event(ev):
            if self._clicked(ev):
                for (chave, *_), rect in zip(opcoes, rects):
                    if rect.collidepoint(ev.pos):
                        return chave
            elif ev.type == pygame.KEYDOWN:
                d = digit_of(ev)
                if d is not None and 1 <= d <= len(opcoes):
                    return opcoes[d - 1][0]
                if ev.key in (pygame.K_UP, pygame.K_DOWN):
                    estado["sel"] = (estado["sel"] + (1 if ev.key == pygame.K_DOWN else -1)) % len(opcoes)
                    self._sfx("tick")
                elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                    return opcoes[estado["sel"]][0]
            return _KEEP
        return self._loop(draw, on_event)

    def _back_button(self):
        return pygame.Rect(30, H - 70, 190, 44)

    def _is_back(self, ev):
        return self._clicked(ev, self._back_button()) or self._is_key(
            ev, pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_BACKSPACE)

    def show_help(self):
        fonte = self.font(16)
        linhas = []
        for linha in TextUI.help_text().splitlines():
            ident = len(linha) - len(linha.lstrip())
            partes = wrap(fonte, linha.strip(), 1060 - ident * 8)
            linhas += [(None, ident, p) for p in partes]
        area = pygame.Rect(90, 110, 1100, H - 200)
        passo = fonte.get_linesize() + 3
        maximo = max(0, len(linhas) * passo - area.h + 10)
        estado = {"y": 0}

        def draw(surf):
            self._bg(surf)
            self._title(surf, "COMO JOGAR", "Roda do rato ou ↑ ↓ para ver mais")
            self._panel(surf, area.inflate(20, 10))
            clip = surf.get_clip()
            surf.set_clip(D._r(area))
            for i, (_, ident, texto) in enumerate(linhas):
                self._text(surf, texto, fonte, TEXT if not texto.startswith("-") else WHITE,
                           (area.x + ident * 8, area.y + 6 + i * passo - estado["y"]))
            surf.set_clip(clip)
            self._button(surf, self._back_button(), "VOLTAR", CYAN)

        def on_event(ev):
            if ev.type == pygame.MOUSEWHEEL:
                estado["y"] = max(0, min(maximo, estado["y"] - ev.y * 40))
            elif self._is_key(ev, pygame.K_DOWN):
                estado["y"] = min(maximo, estado["y"] + 40)
            elif self._is_key(ev, pygame.K_UP):
                estado["y"] = max(0, estado["y"] - 40)
            elif self._is_back(ev):
                return True
            return _KEEP
        self._loop(draw, on_event)

    def show_hall(self, tables, warning=""):
        aba = {"i": 0}
        tabs = [pygame.Rect(W // 2 - 260 + i * 270, 110, 250, 42) for i in range(len(tables))]
        medalhas = {1: YELLOW, 2: (210, 214, 224), 3: (205, 127, 50)}

        def draw(surf):
            self._bg(surf)
            self._title(surf, "RECORDES", f"(aviso: {warning})" if warning else None)
            for i, (rect, (titulo, _)) in enumerate(zip(tabs, tables)):
                self._button(surf, rect, titulo, GREEN if i == aba["i"] else DIM)
            titulo, entradas = tables[aba["i"]]
            quadro = pygame.Rect(W // 2 - 340, 175, 680, 440)
            self._panel(surf, quadro)
            for texto, x in (("#", 30), ("NOME", 90), ("PONTOS", 360), ("RESULTADO", 500)):
                self._text(surf, texto, self.font(14, True), DIM, (quadro.x + x, quadro.y + 14))
            if not entradas:
                self._text(surf, "Ainda não há recordes.", self.font(18), DIM, quadro.center, "center")
            for i, e in enumerate(entradas, 1):
                y = quadro.y + 46 + (i - 1) * 38
                cor = medalhas.get(i, TEXT)
                self._text(surf, str(i), self.font(19, True), cor, (quadro.x + 30, y))
                self._text(surf, e.name, self.font(19, True), cor, (quadro.x + 90, y))
                self._text(surf, str(e.score), self.font(19), cor, (quadro.x + 360, y))
                self._text(surf, "VITÓRIA" if e.won else f"sala {e.rooms}", self.font(19, True),
                           GREEN if e.won else RED, (quadro.x + 500, y))
            self._button(surf, self._back_button(), "VOLTAR", CYAN)

        def on_event(ev):
            if self._clicked(ev):
                for i, rect in enumerate(tabs):
                    if rect.collidepoint(ev.pos):
                        aba["i"] = i
            if self._is_key(ev, pygame.K_LEFT, pygame.K_RIGHT) and len(tables) > 1:
                aba["i"] = (aba["i"] + (1 if ev.key == pygame.K_RIGHT else -1)) % len(tables)
            if self._is_back(ev):
                return True
            return _KEEP
        self._loop(draw, on_event)

    # ======================= RunUI: decisões do combate =======================
    def choose_purchase(self, can_draw_deck):
        ataque, defesa = self._basic_cards()
        cartas = [("attack", ataque, "1 · ATAQUE básico"), ("defense", defesa, "2 · DEFESA básica")]
        if can_draw_deck:
            cartas.append(("deck", None, "3 · do teu BARALHO"))
        larg, gap = 195, 50
        total = len(cartas) * larg + (len(cartas) - 1) * gap
        rects = [pygame.Rect((W - total) // 2 + i * (larg + gap), 170, larg, 273) for i in range(len(cartas))]
        p = self._player

        def draw(surf):
            if self._combat:
                self._draw_combat(surf)
            else:
                self._bg(surf)
            surf.blit(self._dim, (0, 0))
            self._text(surf, "COMPRA DO TURNO", self.font(30, True), GREEN, (W // 2, 100), "center", shadow=True)
            self._text(surf, "Escolhe 1 carta para a tua mão", self.font(17), DIM, (W // 2, 138), "center")
            pos = self._mouse()
            for (chave, carta, rotulo), rect in zip(cartas, rects):
                quente = self._hot(("c", rect.topleft), rect.collidepoint(pos))
                r = rect.move(0, -14) if quente else rect
                if carta is None:
                    n = p.deck.available_to_draw if p else 0
                    self._draw_pile(surf, r, "BARALHO", f"{n} cartas disponíveis", hover=quente)
                else:
                    self._draw_card(surf, carta, r, hover=quente)
                self._text(surf, rotulo, self.font(16, True), YELLOW if quente else TEXT,
                           (rect.centerx, rect.bottom + 28), "center")

        def on_event(ev):
            if self._clicked(ev):
                for (chave, _, _), rect in zip(cartas, rects):
                    if rect.collidepoint(ev.pos):
                        return chave
            elif ev.type == pygame.KEYDOWN:
                d = digit_of(ev)
                if d is not None and 1 <= d <= len(cartas):
                    return cartas[d - 1][0]
            return _KEEP
        return self._loop(draw, on_event)

    def choose_card(self, player, hand):
        self._player = player
        def draw(surf):
            self._draw_combat(surf, interactive=True)
            self._button(surf, self.END_BTN, "TERMINAR TURNO [0]", YELLOW)
            if not any(player.can_afford(c.cost) for c in hand):
                self._text(surf, "Sem energia para nenhuma carta", self.font(13), DIM,
                           (self.END_BTN.centerx, self.END_BTN.y - 12), "center")

        def on_event(ev):
            rects = self._hand_rects(len(hand))

            def jogar(i):
                if player.can_afford(hand[i].cost):
                    alvo = (self.ENEMY_C if isinstance(hand[i], (AttackCard, DebuffCard))
                            else self.PLAYER_RECT.center)
                    self._launch(hand[i], rects[i].move(0, -36).center, alvo)
                    self._sfx("whoosh")
                    return i
                self._float("Sem energia!", (rects[i].centerx, rects[i].y - 20), RED)
                self._sfx("error")
                return _KEEP
            if self._clicked(ev):
                if self.END_BTN.collidepoint(ev.pos):
                    return None
                for i in reversed(range(len(rects))):
                    if rects[i].union(rects[i].move(0, -40)).collidepoint(ev.pos):
                        return jogar(i)
            elif ev.type == pygame.KEYDOWN:
                d = digit_of(ev)
                if d == 0 or ev.key in (pygame.K_SPACE, pygame.K_RETURN):
                    return None
                if d is not None and d <= len(hand):
                    return jogar(d - 1)
            return _KEEP
        return self._loop(draw, on_event)

    def choose_discard(self, hand):
        rects = self._hand_rects(len(hand), y=260)

        def draw(surf):
            self._draw_scene(surf)
            surf.blit(self._dim, (0, 0))
            self._text(surf, f"A mão passou de {config.HAND_LIMIT} cartas!", self.font(28, True), RED,
                       (W // 2, 110), "center", shadow=True)
            self._text(surf, "Escolhe uma carta para descartar", self.font(18), TEXT, (W // 2, 150), "center")
            pos = self._mouse()
            for carta, rect in zip(hand, rects):
                quente = self._hot(("c", rect.topleft), rect.collidepoint(pos))
                self._draw_card(surf, carta, rect.move(0, -14) if quente else rect, hover=quente)

        def on_event(ev):
            if self._clicked(ev):
                for i, rect in enumerate(rects):
                    if rect.collidepoint(ev.pos):
                        return i
            elif ev.type == pygame.KEYDOWN:
                d = digit_of(ev)
                if d is not None and 1 <= d <= len(hand):
                    return d - 1
            return _KEEP
        return self._loop(draw, on_event)

    # ======================= RunUI: recompensas e relíquias =======================
    def choose_reward(self, options, can_upgrade=False, mutation=None):
        self._sfx("reward")
        proximo = len(options) + 1
        refactor = proximo if can_upgrade else None
        mutar = proximo + (1 if can_upgrade else 0) if mutation is not None else None
        larg, gap = 195, 45
        total = len(options) * larg + (len(options) - 1) * gap
        rects = [pygame.Rect((W - total) // 2 + i * (larg + gap), 120, larg, 273) for i in range(len(options))]
        botoes = []     # (rect, rótulo, cor, resultado, número)
        y = 440
        if refactor:
            botoes.append(("REFACTOR: melhora uma carta do teu baralho", MAGENTA, REFACTOR_OPTION, refactor))
        if mutar:
            botoes.append((f"MUTAÇÃO ({mutation.name}): {mutation.description}", MUT_COLOR, MUTATE_OPTION, mutar))
        botoes.append(("Nenhuma (mantém o baralho pequeno)", DIM, None, 0))
        lista = []
        for rotulo, cor, resultado, numero in botoes:
            lista.append((pygame.Rect(W // 2 - 460, y, 920, 46), f"[{numero}] {rotulo}", cor, resultado, numero))
            y += 56

        def draw(surf):
            self._bg(surf)
            self._title(surf, "RECOMPENSA!", "Escolhe uma carta para o baralho (ou outra opção)")
            pos = self._mouse()
            for i, (carta, rect) in enumerate(zip(options, rects), 1):
                quente = self._hot(("c", rect.topleft), rect.collidepoint(pos))
                self._draw_card(surf, carta, rect.move(0, -12) if quente else rect, hover=quente)
                self._text(surf, f"[{i}]", self.font(15, True), YELLOW if quente else DIM,
                           (rect.centerx, rect.bottom + 18), "center")
            for rect, rotulo, cor, _, _ in lista:
                self._button(surf, rect, rotulo, cor, self.font(16, True))

        def on_event(ev):
            if self._clicked(ev):
                for carta, rect in zip(options, rects):
                    if rect.collidepoint(ev.pos):
                        return carta
                for rect, _, _, resultado, _ in lista:
                    if rect.collidepoint(ev.pos):
                        return resultado
            elif ev.type == pygame.KEYDOWN:
                d = digit_of(ev)
                if d is not None:
                    if 1 <= d <= len(options):
                        return options[d - 1]
                    for _, _, _, resultado, numero in lista:
                        if numero == d:
                            return resultado
            return _KEEP
        return self._loop(draw, on_event)

    def _pick_pair(self, titulo, sub, pares):
        """Grelha das cartas atuais; ao passar o rato mostra 'agora → depois'."""
        cw, ch, gap, cols = 112, 158, 8, 6
        rects = [pygame.Rect(30 + (i % cols) * (cw + gap), 112 + (i // cols) * (ch + gap), cw, ch)
                 for i in range(len(pares))]
        voltar = self._back_button()

        def draw(surf):
            self._bg(surf)
            self._title(surf, titulo, sub)
            pos = self._mouse()
            sel = None
            for i, (par, rect) in enumerate(zip(pares, rects)):
                quente = self._hot(("c", rect.topleft), rect.collidepoint(pos))
                if quente:
                    sel = i
                self._draw_card(surf, par[0], rect.move(0, -6) if quente else rect, hover=quente)
                if i < 9:
                    self._text(surf, str(i + 1), self.font(13, True), YELLOW, (rect.x + 5, rect.bottom - 18))
            self._panel(surf, pygame.Rect(790, 112, 460, 440))
            if sel is None:
                self._text(surf, "Passa o rato por cima de uma carta", self.font(16), DIM, (1020, 330), "center")
            else:
                antes, depois = pares[sel]
                self._text(surf, "AGORA", self.font(16, True), DIM, (905, 135), "center")
                self._text(surf, "DEPOIS", self.font(16, True), GREEN, (1135, 135), "center")
                self._draw_card(surf, antes, pygame.Rect(830, 170, 150, 210))
                self._text(surf, "→", self.font(40, True), GREEN, (1020, 275), "center")
                self._draw_card(surf, depois, pygame.Rect(1060, 170, 150, 210), hover=True)
            self._button(surf, voltar, "VOLTAR [0]", CYAN)

        def on_event(ev):
            if self._clicked(ev, voltar) or self._is_key(ev, pygame.K_ESCAPE, pygame.K_BACKSPACE):
                return -1
            if self._clicked(ev):
                for i, rect in enumerate(rects):
                    if rect.collidepoint(ev.pos):
                        return i
            elif ev.type == pygame.KEYDOWN:
                d = digit_of(ev)
                if d == 0:
                    return -1
                if d is not None and d <= len(pares):
                    return d - 1
            return _KEEP
        indice = self._loop(draw, on_event)
        return None if indice == -1 else indice

    def choose_upgrade(self, pairs):
        return self._pick_pair("REFACTOR", "Que carta queres melhorar?", pairs)

    def choose_mutation_target(self, mutation, pairs):
        return self._pick_pair(f"MUTAÇÃO · {mutation.name}", mutation.description, pairs)

    def choose_relic(self, options):
        self._sfx("relic")
        larg, gap = 430, 50
        total = len(options) * larg + (len(options) - 1) * gap
        rects = [pygame.Rect((W - total) // 2 + i * (larg + gap), 170, larg, 340) for i in range(len(options))]

        def draw(surf):
            self._bg(surf)
            self._title(surf, "ENCONTRASTE UMA RELÍQUIA!", "Escolhe uma (dura até ao fim da run)")
            pos = self._mouse()
            for i, (relic, rect) in enumerate(zip(options, rects), 1):
                risco = relic.description.startswith("RISCO")
                cor = RED if risco else BLUE
                quente = self._hot(("c", rect.topleft), rect.collidepoint(pos))
                r = rect.move(0, -10) if quente else rect
                self._panel(surf, r, cor, shade(cor, .12), 14, 4 if quente else 2)
                D.circle(surf, shade(cor, .3), (r.centerx, r.y + 70), 40)
                draw_icon(surf, "bolt" if not risco else "x", (r.centerx, r.y + 70), 22, cor)
                self._text(surf, relic.name, self.font(28, True), WHITE, (r.centerx, r.y + 140), "center")
                if risco:
                    self._text(surf, "RELÍQUIA DE RISCO", self.font(14, True), ORANGE, (r.centerx, r.y + 172), "center")
                fonte = self.font(18)
                for j, linha in enumerate(wrap(fonte, relic.description, larg - 50)):
                    self._text(surf, linha, fonte, TEXT, (r.x + 25, r.y + 200 + j * 24))
                self._text(surf, f"[{i}]", self.font(18, True), YELLOW if quente else DIM,
                           (r.centerx, r.bottom - 26), "center")

        def on_event(ev):
            if self._clicked(ev):
                for relic, rect in zip(options, rects):
                    if rect.collidepoint(ev.pos):
                        return relic
            elif ev.type == pygame.KEYDOWN:
                d = digit_of(ev)
                if d is not None and 1 <= d <= len(options):
                    return options[d - 1]
            return _KEEP
        return self._loop(draw, on_event)
