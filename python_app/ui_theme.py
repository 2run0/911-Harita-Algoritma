"""Renkler, harita anahtarı ve varsayılan arayüz ayarları."""
from __future__ import annotations

from pathlib import Path
from python_app.simulation import DONUSTE, MUDAHALEDE, MUSAIT, YOLDA


ROOT = Path(__file__).resolve().parents[1]
SERVICES = ("Sağlık", "İtfaiye", "Polis")
SERVICE_COLORS = ("#059669", "#ea6507", "#2563eb")
AREA_COLORS = ("#0ab78c", "#449aff", "#ab69eb")
BOYUTLAR_BENCHMARK = [100, 1_000, 5_000, 10_000, 50_000]
BOYUTLAR_DISPATCH = [20, 50, 100, 250, 500, 1_000]
DEFAULT_SEED = 42
TRAFFIC_MULTIPLIER = 3.2
TRAFFIC_LABEL = f"{TRAFFIC_MULTIPLIER:g}×".replace(".", ",")
ANIM_INTERVAL_MS = 33  # ~30 FPS akıcı ekip hareketi
STEP_GLIDE_MS = 360    # Tek adım ilerlemede yumuşak geçiş süresi
DEFAULT_MAP_PATH = ROOT / "data" / "ankara_merkez.json.gz"

TUR_ADLARI = {0: "SAĞLIK", 1: "YANGIN", 2: "ASAYİŞ"}
TUR_EKIP_ONEK = {0: "AMB", 1: "ITF", 2: "POL"}
CALL_COLORS_LIGHT = {0: "#D85C84", 1: "#E58368", 2: "#7C6AE6"}
CALL_COLORS_DARK = {0: "#F2A7C2", 1: "#F29F8F", 2: "#B69DF8"}

VEHICLE_STATE_LABELS = {
    MUSAIT: "Müsait",
    YOLDA: "İntikalde",
    MUDAHALEDE: "Müdahalede",
    DONUSTE: "Merkeze Dönüş",
}
VEHICLE_STATE_COLORS_LIGHT = {
    MUSAIT: "#16A34A",
    YOLDA: "#0284C7",
    MUDAHALEDE: "#D97706",
    DONUSTE: "#8B5F8D",
}
VEHICLE_STATE_COLORS_DARK = {
    MUSAIT: "#4ADE80",
    YOLDA: "#38BDF8",
    MUDAHALEDE: "#FACC15",
    DONUSTE: "#D87A9E",
}

SPEED_OPTIONS = [
    ("Yavaş (2.0 sn/dk)", 2000),
    ("Normal (1.2 sn/dk)", 1200),
    ("Hızlı (0.45 sn/dk)", 450),
]

# Feminen pastel grafik renkleri
PASTEL_ROSE = "#D87A9E"      # Gül Kurusu
PASTEL_LAVENDER = "#9B7EDE"  # Lavanta Moru
PASTEL_PLUM = "#8B5F8D"      # Mürdüm / Leylak
PASTEL_PINK = "#F2A7C2"      # Yumuşak Pudra Pembe
PASTEL_PEACH = "#F29F8F"     # Şeftali Mercan

THEMES = {
    "light": {
        "app": "#F6F4F9",
        "topbar": "#FFFFFF",
        "panel": "#FFFFFF",
        "card": "#FFFFFF",
        "subtle_card": "#FAF8FC",
        "pill": "#F3EFF8",
        "field": "#FFFFFF",
        "header": "#F2EEF6",
        "alternate": "#FAF8FC",
        "grid": "#EDE7F0",
        "text": "#362738",
        "muted": "#66576E",
        "border": "#E2DBE8",
        "selection": "#F2E8F8",
        "accent": "#9B7EDE",
        "accent_hover": "#8567CC",
        "float_bg": "rgba(255, 255, 255, 232)",
        "outline": "#FFFFFF",
        "label_bg": "#FFFFFF",
        "route_out": "#0284C7",
        "route_ret": "#9B7EDE",
        "visited": "#9B7EDE",
        "chart_fig": "#FFFFFF",
        "chart_ax": "#FFFFFF",
        "chart_grid": "#EDE7F0",
        "chart_text": "#362738",
        "merge": PASTEL_ROSE,
        "heap": PASTEL_LAVENDER,
    },
    "dark": {
        "app": "#11141E",
        "topbar": "#181C2A",
        "panel": "#181C2A",
        "card": "#202537",
        "subtle_card": "#1C2030",
        "pill": "#23283D",
        "field": "#22273B",
        "header": "#262C42",
        "alternate": "#1B2030",
        "grid": "#2D334A",
        "text": "#EFEAF5",
        "muted": "#C0B9CE",
        "border": "#313850",
        "selection": "#352C4F",
        "accent": "#9B7EDE",
        "accent_hover": "#B197EE",
        "float_bg": "rgba(18, 22, 34, 228)",
        "outline": "#11141E",
        "label_bg": "#202537",
        "route_out": "#38BDF8",
        "route_ret": "#D87A9E",
        "visited": "#B197EE",
        "chart_fig": "#181C2A",
        "chart_ax": "#202537",
        "chart_grid": "#30364E",
        "chart_text": "#EFEAF5",
        "merge": PASTEL_PINK,
        "heap": PASTEL_LAVENDER,
    },
}
