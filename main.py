"""
main.py - Ponto de entrada.

  python main.py            # janela gráfica (pygame); se não houver, rich; se não, texto
  python main.py --rich     # força a interface a cores no terminal
  python main.py --plain    # força o modo texto simples
"""
import sys

from game import Game
from ui import QuitGame, TextUI


def choose_ui():
    """
    Janela gráfica se houver 'pygame' (pip install pygame); senão cores com 'rich'
    (pip install rich); senão texto simples. As opções --rich e --plain forçam uma.
    """
    if "--plain" in sys.argv:
        return TextUI()
    if "--rich" not in sys.argv:
        try:
            from ui_pygame import PygameUI
            return PygameUI()
        except ImportError:
            pass
    try:
        from ui_rich import RichUI
        return RichUI()
    except ImportError:
        return TextUI()


def main():
    ui = choose_ui()
    try:
        Game(ui=ui).menu()
    except (QuitGame, KeyboardInterrupt):
        print("\nJogo terminado. Até breve! (A run fica gravada, podes continuar.)")
    finally:
        if hasattr(ui, "close"):      # a janela do pygame
            ui.close()


if __name__ == "__main__":
    main()
