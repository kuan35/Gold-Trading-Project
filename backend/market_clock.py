"""Small source-clock tolerance for read-only local displays and reminders.

Observed cTrader timestamps can lead the local clock: about 0.1s at first, and
up to about 0.3s on 2026-11-13 (LIVE), which made previews flicker to 「已過期」.
One second still rejects a clock that is genuinely wrong.
This is not a change to broker draft/confirmation validation.
"""
SOURCE_CLOCK_SKEW_SECONDS = 1.0
