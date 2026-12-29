# reflex run
import reflex as rx
from reflex.utils import exec as reflex_exec

# Data pasar yang ditulis app (cache, unduhan) ada di dalam folder project. Tanpa ini
# hot reload menganggapnya perubahan kode dan server restart setiap ganti bulan.
# `.tmp`: pengunduh candle menulis ke file sementara dulu (mis. 2026-02-01.parquet.tmp) lalu
# menggantinya; tanpa pola ini backend restart di tengah unduhan dan unduhannya terputus.
reflex_exec.HOTRELOAD_IGNORE_PATTERNS = (
    *reflex_exec.HOTRELOAD_IGNORE_PATTERNS,
    r"^.*\.parquet$",
    r"^.*\.tmp$",
    # Test tracker (research/test_tracker.jsonl) ditambah satu baris setiap ada pengujian.
    r"^.*\.jsonl$",
)

config = rx.Config(
    app_name="numora_quant",
    state_auto_setters=True,
    plugins=[
        rx.plugins.SitemapPlugin(),
        rx.plugins.TailwindV4Plugin(),
    ]
)