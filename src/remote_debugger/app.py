"""Show a shared greeting in the desktop emulator or on a Pi LCD HAT."""

import argparse
import signal

from luma.core.render import canvas

from .hardware import HAT_SIZES, create_lcd


def render_hello(device):
    message = "Hello, world!"
    with canvas(device) as draw:
        left, top, right, bottom = draw.textbbox((0, 0), message)
        x = (device.width - (right - left)) // 2 - left
        y = (device.height - (bottom - top)) // 2 - top
        draw.text((x, y), message, fill="white")


def run_emulator(hat):
    import pygame
    from luma.emulator.device import pygame as emulator_display

    width, height = HAT_SIZES[hat]
    try:
        device = emulator_display(width=width, height=height)
        pygame.display.set_caption(f"Remote Debugger — {hat}-inch HAT")
        render_hello(device)

        while True:
            event = pygame.event.wait(100)
            if event.type == pygame.QUIT or (
                event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE
            ):
                break
    finally:
        pygame.quit()


def run_lcd(hat):
    previous_handler = signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        # Luma registers its own cleanup at exit; keep the display on until then.
        render_hello(create_lcd(hat))
        while True:
            signal.pause()
    finally:
        signal.signal(signal.SIGTERM, previous_handler)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("emulator", "pi"), default="emulator")
    parser.add_argument("--hat", choices=HAT_SIZES, help="Waveshare HAT size in inches")
    args = parser.parse_args(argv)
    if args.backend == "pi" and args.hat is None:
        parser.error("--backend pi requires --hat")

    try:
        if args.backend == "emulator":
            run_emulator(args.hat or "1.44")
        else:
            run_lcd(args.hat)
    except KeyboardInterrupt:
        pass
    except ImportError as error:
        parser.exit(1, f"{parser.prog}: {error}. Install the '{args.backend}' extra.\n")


if __name__ == "__main__":
    main()