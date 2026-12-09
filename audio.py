"""
audio.py - Sons e música do jogo, SINTETIZADOS por código (não há ficheiros de áudio).

Cada efeito é uma lista de amostras calculada com ondas simples (seno, quadrada,
triangular, ruído). A música são 3 pistas em loop (menu, combate e boss) escritas
como padrões de notas: baixo, arpejo e bateria.

A síntese em Python puro demora 1-2 segundos, por isso corre numa thread à parte:
o jogo arranca logo e o som aparece quando estiver pronto. Sem placa de som, ou
com pygame.mixer indisponível, tudo isto fica em silêncio e o jogo funciona na mesma.
Só usa o pygame (sem numpy).
"""
import math
import random
import threading
from array import array
from functools import lru_cache

import pygame

RATE = 22050
SFX_VOLUME = 0.75
MUSIC_VOLUME = 0.30
TAU = math.tau


# ---------------------------------------------------------------------------
# Blocos de síntese (listas de números entre -1 e 1)
# ---------------------------------------------------------------------------
def tone(freq, dur, vol=0.5, wave="sine", decay=6.0, f_end=None):
    """Um som com frequência (que pode deslizar até f_end) e um envelope que decai."""
    n = max(1, int(dur * RATE))
    ataque = max(1, int(0.004 * RATE))
    saida, fase = [], 0.0
    for i in range(n):
        t = i / n
        f = freq if f_end is None else freq + (f_end - freq) * t
        fase = (fase + f / RATE) % 1.0
        if wave == "sine":
            v = math.sin(TAU * fase)
        elif wave == "square":
            v = 1.0 if fase < 0.5 else -1.0
        elif wave == "pulse":
            v = 1.0 if fase < 0.25 else -1.0
        elif wave == "tri":
            v = 4.0 * abs(fase - 0.5) - 1.0
        else:                                   # "saw"
            v = 2.0 * fase - 1.0
        saida.append(v * vol * math.exp(-decay * t) * min(1.0, i / ataque))
    return saida


def noise(dur, vol=0.5, decay=8.0, lowpass=1.0, swell=False, rnd=random):
    """Ruído (com filtro: lowpass baixo = som mais surdo). swell = sobe e desce (whoosh)."""
    n = max(1, int(dur * RATE))
    saida, y = [], 0.0
    for i in range(n):
        t = i / n
        y += lowpass * (rnd.uniform(-1, 1) - y)
        env = (math.sin(math.pi * t) ** 1.5) if swell else math.exp(-decay * t)
        saida.append(y * vol * env)
    return saida


def layer(*partes):
    """Sons ao mesmo tempo."""
    saida = [0.0] * max(len(p) for p in partes)
    for p in partes:
        for i, v in enumerate(p):
            saida[i] += v
    return saida


def concat(*partes):
    """Sons um a seguir ao outro."""
    saida = []
    for p in partes:
        saida += p
    return saida


def arpeggio(freqs, dur, vol=0.3, wave="tri", decay=7.0):
    return concat(*[tone(f, dur, vol, wave, decay) for f in freqs])


def build_sfx():
    """Todos os efeitos do jogo: nome -> amostras."""
    r = random.Random(7)       # o mesmo ruído sempre: os sons são iguais em todas as máquinas
    return {
        "click": tone(900, .05, .35, "sine", 30),
        "tick": tone(1800, .018, .14, "sine", 40),
        "hover": tone(1250, .03, .16, "sine", 30, f_end=1500),
        "key1": layer(noise(.025, .45, 60, .8, rnd=r), tone(820, .03, .22, "sine", 40)),
        "key2": layer(noise(.025, .45, 60, .8, rnd=r), tone(700, .03, .22, "sine", 40)),
        "key3": layer(noise(.025, .45, 60, .8, rnd=r), tone(940, .03, .22, "sine", 40)),
        "back": layer(noise(.03, .4, 50, .6, rnd=r), tone(420, .05, .25, "sine", 25)),
        "enter": concat(tone(660, .05, .28, "sine", 20), tone(990, .09, .28, "sine", 14)),
        "whoosh": noise(.24, .5, lowpass=.3, swell=True, rnd=r),
        "hit": layer(noise(.14, .6, 18, .35, rnd=r), tone(190, .16, .7, "sine", 12, f_end=50)),
        "hurt": layer(tone(150, .30, .55, "square", 9, f_end=55), noise(.2, .4, 14, .2, rnd=r)),
        "block": layer(tone(1320, .24, .30, "sine", 13), tone(1980, .2, .2, "sine", 16),
                       noise(.03, .3, 60, .9, rnd=r)),
        "heal": arpeggio([523, 659, 784, 1047], .09, .30),
        "boom": layer(noise(.6, .7, 5, .12, rnd=r), tone(110, .55, .7, "sine", 5, f_end=30)),
        "draw": layer(noise(.06, .35, 35, .6, rnd=r), tone(700, .04, .18, "sine", 40)),
        "error": tone(130, .18, .4, "square", 10),
        "turn": tone(440, .1, .22, "sine", 12, f_end=660),
        "reward": arpeggio([523, 659, 784, 988, 1319], .08, .30),
        "relic": layer(arpeggio([1047, 1319, 1568, 2093, 1568, 2093], .07, .22, "sine", 6),
                       tone(2093, .5, .08, "sine", 4)),
        "win": concat(arpeggio([523, 659, 784], .14, .32, "tri", 4),
                      layer(tone(1047, .7, .3, "tri", 3), tone(784, .7, .2, "tri", 3),
                            tone(523, .7, .2, "tri", 3))),
        "lose": concat(arpeggio([440, 349, 294], .22, .34, "tri", 4),
                       layer(tone(220, .9, .35, "tri", 3), tone(185, .9, .2, "tri", 3))),
    }


# ---------------------------------------------------------------------------
# Música: padrões de notas repetidos em loop
# ---------------------------------------------------------------------------
def _freq(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


@lru_cache(maxsize=None)
def _note(wave, midi, dur, vol, decay):
    return tuple(tone(_freq(midi), dur, vol, wave, decay))


@lru_cache(maxsize=None)
def _drum(kind):
    r = random.Random(3)
    if kind == "kick":
        return tuple(layer(tone(130, .16, .55, "sine", 9, f_end=40)))
    if kind == "snare":
        return tuple(layer(noise(.14, .32, 14, .7, rnd=r), tone(190, .08, .15, "tri", 20)))
    return tuple(noise(.04, .12, 40, 1.0, rnd=r))     # hat


MAJOR, MINOR = (0, 4, 7), (0, 3, 7)

# Cada pista: tempo, compassos por acorde, acordes (nota-base MIDI, tipo) e que instrumentos entram.
TRACKS = {
    # menu: animada e luminosa (do-sol-lá menor-fá), com melodia, bateria e baixo sincopado
    "menu": dict(bpm=126, por_acorde=2, acordes=[(48, MAJOR), (43, MAJOR), (45, MINOR), (41, MAJOR)],
                 baixo="tri", passos_baixo=(0, 3, 6, 8, 11, 14), bombo=(0, 6, 8, 14), caixa=(4, 12),
                 hats=2, melodia=True, vol_arp=.07),
    # combate: mais escura (lá menor)
    "combat": dict(bpm=116, por_acorde=2, acordes=[(45, MINOR), (41, MAJOR), (48, MAJOR), (43, MAJOR)],
                   baixo="tri", passos_baixo=(0, 4, 8, 12), bombo=(0, 8), caixa=(4, 12),
                   hats=2, melodia=False, vol_arp=.07),
    # boss: rápida, baixo quadrado e bombo a cada tempo
    "boss": dict(bpm=148, por_acorde=1, acordes=[(38, MINOR), (34, MAJOR), (36, MAJOR), (33, MAJOR),
                                                  (38, MINOR), (34, MAJOR), (41, MAJOR), (33, MAJOR)],
                 baixo="square", passos_baixo=tuple(range(0, 16, 2)), bombo=(0, 4, 8, 12), caixa=(4, 12),
                 hats=1, melodia=False, vol_arp=.09),
}
# melodia do menu: (passo no compasso, índice na lista de notas do acorde)
MELODIA = ((0, 2), (3, 1), (6, 2), (8, 3), (11, 2), (14, 1))


def build_music(nome):
    """Uma pista em loop perfeito (16 passos por compasso)."""
    c = TRACKS[nome]
    passo = int(RATE * 60 / c["bpm"] / 4)
    compassos = c["por_acorde"] * len(c["acordes"])
    n = passo * 16 * compassos
    buf = [0.0] * n
    boss = nome == "boss"

    def pôr(amostras, idx):
        base = idx * passo
        for i, v in enumerate(amostras):
            buf[(base + i) % n] += v          # a cauda do fim volta ao início: loop sem corte

    for comp in range(compassos):
        raiz, tipo = c["acordes"][comp // c["por_acorde"]]
        notas = [raiz + 24 + t for t in tipo] + [raiz + 36 + tipo[0]]
        ordem = (0, 2, 1, 3, 0, 2, 3, 1) if boss else (0, 1, 2, 3, 2, 1, 2, 3) if c["melodia"] else (0, 1, 2, 3, 2, 1, 2, 1)
        melodia = MELODIA if comp % 2 == 0 else tuple((p, 3 - i if i < 4 else i) for p, i in MELODIA)
        for s in range(16):
            idx = comp * 16 + s
            if s in c["passos_baixo"]:
                oitava = 12 if s % 4 == 2 else 0
                pôr(_note(c["baixo"], raiz + oitava, .22, .17 if boss else .24, 7), idx)
            deslocar = -12 if c["melodia"] else 0           # o arpejo desce para dar espaço à melodia
            pôr(_note("pulse", notas[ordem[s % 8]] + deslocar, .11, c["vol_arp"], 9), idx)
            if c["melodia"]:
                for p, i in melodia:
                    if p == s:
                        pôr(_note("square", notas[i], .24, .055, 5), idx)
            if s in c["bombo"]:
                pôr(_drum("kick"), idx)
            if s in c["caixa"]:
                pôr(_drum("snare"), idx)
            if s % c["hats"] == 0:
                pôr(_drum("hat"), idx)
    pico = max(1.0, max(abs(v) for v in buf) / 0.9)
    return [v / pico for v in buf]


def to_bytes(amostras):
    return array("h", (int(max(-1.0, min(1.0, v)) * 32000) for v in amostras)).tobytes()


_CACHE = {}                    # nome -> bytes (calculado uma só vez por processo)
_CACHE_LOCK = threading.Lock()


def synthesize():
    """Calcula tudo (efeitos primeiro, depois a música). Corre numa thread."""
    for nome, amostras in build_sfx().items():
        with _CACHE_LOCK:
            _CACHE[nome] = to_bytes(amostras)
    for nome in TRACKS:
        dados = to_bytes(build_music(nome))
        with _CACHE_LOCK:
            _CACHE["music:" + nome] = dados


class Audio:
    """Toca os efeitos e a música. Se não houver som, todos os métodos são seguros e não fazem nada."""

    def __init__(self, enabled=True):
        self.ok = False
        self.muted = False
        self._sounds = {}
        self._wanted = None            # pista pedida
        self._playing = None           # pista a tocar
        self._thread = None
        if not enabled:
            return
        try:
            pygame.mixer.quit()
            pygame.mixer.init(RATE, -16, 1, 512, allowedchanges=0)
            pygame.mixer.set_num_channels(16)
            pygame.mixer.set_reserved(1)       # o canal 0 é só da música
            self._channel = pygame.mixer.Channel(0)
        except (pygame.error, NotImplementedError):
            return
        self.ok = True
        with _CACHE_LOCK:
            pronto = "music:boss" in _CACHE
        if not pronto:
            self._thread = threading.Thread(target=synthesize, daemon=True)
            self._thread.start()

    # ---- chamado a cada fotograma: transforma o que a thread já calculou em Sounds ----
    def poll(self):
        if not self.ok:
            return
        with _CACHE_LOCK:
            novos = [(k, v) for k, v in _CACHE.items() if k not in self._sounds]
        for nome, dados in novos:
            som = pygame.mixer.Sound(buffer=dados)
            som.set_volume(MUSIC_VOLUME if nome.startswith("music:") else SFX_VOLUME)
            self._sounds[nome] = som
        self._apply_music()

    def sfx(self, nome, volume=1.0):
        som = self._sounds.get(nome) if self.ok and not self.muted else None
        if som is not None:
            canal = som.play()
            if canal is not None:
                canal.set_volume(volume)

    def music(self, nome):
        """Pede uma pista ('menu', 'combat', 'boss') ou None para silêncio."""
        self._wanted = nome
        self._apply_music()

    def _apply_music(self):
        if not self.ok or self._wanted == self._playing:
            return
        if self._wanted is None:
            self._channel.fadeout(400)
            self._playing = None
            return
        som = self._sounds.get("music:" + self._wanted)
        if som is not None:                    # ainda não está pronta: tenta no próximo fotograma
            self._channel.play(som, loops=-1, fade_ms=600)
            self._playing = self._wanted

    def toggle_mute(self):
        """Liga/desliga o som todo. Devolve True se ficou mudo."""
        self.muted = not self.muted
        if self.ok:
            for nome, som in self._sounds.items():
                if nome.startswith("music:"):
                    som.set_volume(0.0 if self.muted else MUSIC_VOLUME)
        return self.muted

    def close(self):
        if self.ok:
            try:
                pygame.mixer.stop()
            except pygame.error:
                pass
