"""Errors whose message is short enough for the LCD and safe to show."""


class AppError(Exception):
    pass


class Busy(AppError):
    pass
