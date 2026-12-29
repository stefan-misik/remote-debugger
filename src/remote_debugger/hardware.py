"""Waveshare 1.44-inch and 1.3-inch LCD HAT profiles."""

HAT_SIZES = {"1.44": (128, 128), "1.3": (240, 240)}


def create_lcd(hat):
    from luma.core.interface.serial import spi
    from luma.lcd.device import st7735, st7789

    width, height = HAT_SIZES[hat]
    serial = spi(
        port=0, device=0, gpio_DC=25, gpio_RST=27, spi_mode=0,
        bus_speed_hz=16_000_000, reset_hold_time=0.1, reset_release_time=0.1,
    )
    if hat == "1.44":
        return st7735(
            serial, width=width, height=height, gpio_LIGHT=24,
            h_offset=2, v_offset=1, bgr=True,
        )
    return st7789(serial, width=width, height=height, gpio_LIGHT=24, rotate=3)