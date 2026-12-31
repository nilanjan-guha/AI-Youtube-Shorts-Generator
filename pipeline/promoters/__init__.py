"""Optional multi-platform social promoters & static site exporter."""
from .devto import publish_short_to_devto, run_devto_daily_promotion

__all__ = [
    "publish_short_to_devto",
    "run_devto_daily_promotion",
]

try:
    from .pinterest import run_pinterest_daily_promotion
    __all__.append("run_pinterest_daily_promotion")
except ImportError:
    pass

try:
    from .site_exporter import export_site_data
    __all__.append("export_site_data")
except ImportError:
    pass

try:
    from .telegram import run_telegram_promotion, run_telegram_round
    __all__.extend(["run_telegram_round", "run_telegram_promotion"])
except ImportError:
    pass
