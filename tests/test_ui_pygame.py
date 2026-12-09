"""Testes da interface gráfica (sem janela: usa o driver "dummy" do SDL)."""
import os
import random
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
try:
    import pygame
except ImportError:      # o pygame é opcional
    pygame = None

from cards import make_card
from game import Game
from hall_of_fame import HallOfFame
from modes import MODES
from relics import make_relic
from savegame import SaveGame


def key(texto, tecla=None):
    return pygame.event.Event(pygame.KEYDOWN, key=tecla or ord(texto), unicode=texto, mod=0)


@unittest.skipIf(pygame is None, "pygame não está instalado")
class PygameUITest(unittest.TestCase):
    def setUp(self):
        from ui_pygame import PygameUI

        class FastUI(PygameUI):
            FPS = 0                      # sem limite de fotogramas

        self.ui = FastUI()
        self.ui.speed = 0                # sem pausas entre mensagens
        self._original = pygame.event.get
        self.addCleanup(self._restore)

    def _restore(self):
        pygame.event.get = self._original
        self.ui.close()

    def _feed(self, eventos):
        """Cada chamada a event.get devolve o próximo evento (e [] quando acabam)."""
        fila = list(eventos)
        pygame.event.get = lambda *a, **k: [fila.pop(0)] if fila else []

    def test_full_run_with_random_keys(self):
        """Uma run completa só com teclas aleatórias acaba sem rebentar."""
        rnd = random.Random(3)
        inicio = [key("2"), key("D"), key("i"), key("n"), key("o"), key("\r", pygame.K_RETURN)]
        pool = [key("1"), key("2"), key("3"), key("4"), key("0"), key(" ", pygame.K_SPACE)]
        pygame.event.get = lambda *a, **k: [inicio.pop(0)] if inicio else [rnd.choice(pool)]
        chamadas = []
        menu = self.ui.main_menu
        self.ui.main_menu = lambda has_save=False: (
            chamadas.append(1) or (menu(has_save) if len(chamadas) == 1 else "quit"))
        hall = HallOfFame(None)
        Game(ui=self.ui, hall=hall, save=SaveGame(None)).menu()
        self.assertEqual(len(hall.entries), 1)
        self.assertEqual(hall.entries[0].name, "Dino")

    def test_name_rejects_bad_names(self):
        self._feed([key("\r", pygame.K_RETURN),              # vazio
                    *[key(c) for c in "fuck"], key("\r", pygame.K_RETURN),   # impróprio
                    *[pygame.event.Event(pygame.KEYDOWN, key=pygame.K_BACKSPACE, unicode="", mod=0)] * 4,
                    key("A"), key("n"), key("a"), key("\r", pygame.K_RETURN)])
        self.assertEqual(self.ui.ask_name(), "Ana")

    def test_pair_screens_return_index_or_none(self):
        pares = [(make_card("Segfault"), make_card("Segfault+")),
                 (make_card("Firewall"), make_card("Firewall+"))]
        self._feed([key("2")])
        self.assertEqual(self.ui.choose_upgrade(pares), 1)
        self._feed([key("0")])
        self.assertIsNone(self.ui.choose_upgrade(pares))

    def test_relic_reward_and_discard_screens(self):
        reliquias = [make_relic("Overclock"), make_relic("Overvolt")]
        self._feed([key("2")])
        self.assertIs(self.ui.choose_relic(reliquias), reliquias[1])
        opcoes = [make_card("Segfault"), make_card("Firewall"), make_card("Sudo")]
        self._feed([key("3")])
        self.assertIs(self.ui.choose_reward(opcoes), opcoes[2])
        self._feed([key("0")])
        self.assertIsNone(self.ui.choose_reward(opcoes))
        self._feed([key("1")])
        self.assertEqual(self.ui.choose_discard(opcoes), 0)

    def test_menu_has_one_button_per_option(self):
        self._feed([key("3")])
        self.assertEqual(self.ui.main_menu(has_save=False), "hall")
        self._feed([key("3")])
        self.assertEqual(self.ui.main_menu(has_save=True), "continue")

    def test_closing_window_quits_game(self):
        from ui import QuitGame
        self._feed([pygame.event.Event(pygame.QUIT)])
        with self.assertRaises(QuitGame):
            self.ui.main_menu()


if __name__ == "__main__":
    unittest.main()
