# ui/theme.py
from __future__ import annotations
import customtkinter as ctk

class Theme:
    # Base claros
    BG          = "#F7FAFF"   # fondo general
    CARD        = "#FFFFFF"   # tarjetas/paneles
    SUBCARD     = "#F1F5FF"   # bloques dentro de tarjetas
    MUTED       = "#EEF2FF"   # bloques sutiles
    BORDER      = "#E2E8FF"   # borde suave

    # Tipografía
    TEXT        = "#0F172A"   # título / texto principal
    SUBTEXT     = "#475569"   # texto secundario

    # Acentos (azul moderno)
    ACCENT      = "#2563EB"
    ACCENT_HOVER= "#1E40AF"

    # Badges
    SUCCESS_BG  = "#DCFCE7"
    SUCCESS_TEXT= "#065F46"
    BADGE_BG    = "#E5E7EB"
    BADGE_TEXT  = "#111827"
    
    # Danger/Warning
    DANGER      = "#DC2626"  # Red for delete/danger actions
    DANGER_BG   = "#FEE2E2"  # Light red background for hover states

def apply_theme():
    # Fuerza modo claro y tema base azul de CTk (usamos nuestros colores encima)
    ctk.set_appearance_mode("light")
    ctk.set_default_color_theme("blue")
