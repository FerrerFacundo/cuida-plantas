"""Cálculo de próximos riegos y abonos, estaciones y ajuste por clima."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests

TZ = ZoneInfo("America/Argentina/Buenos_Aires")

ESTACIONES = {
    "fresca": ("Primavera fresca", "sep–oct"),
    "calida": ("Primavera cálida", "nov y mar"),
    "verano": ("Verano", "dic–feb"),
    "otono": ("Otoño", "abr–may"),
    "invierno": ("Invierno", "jun–ago"),
}
GRUPOS = {
    "adentro": "Adentro",
    "balcon_sol": "Balcón al sol",
    "balcon": "Balcón (sol parcial)",
}
MESES_ABONO = {9, 10, 11, 12, 1, 2, 3}  # temporada de crecimiento
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def hoy() -> date:
    return datetime.now(TZ).date()


def estacion(d: date) -> str:
    m = d.month
    if m in (9, 10):
        return "fresca"
    if m in (11, 3):
        return "calida"
    if m in (12, 1, 2):
        return "verano"
    if m in (4, 5):
        return "otono"
    return "invierno"


def fmt(d: date | None) -> str:
    if d is None:
        return "—"
    return f"{DIAS[d.weekday()]} {d.day:02d}/{d.month:02d}"


def a_fecha(s: str) -> date:
    return date.fromisoformat(s)


def ml_ajustados(p: dict, d: date) -> tuple[int, int, str]:
    """ml por riego según la estación: +20–25% en verano, −20–25% en invierno."""
    mn, mx = p["ml_min"], p["ml_max"]
    e = estacion(d)
    r10 = lambda x: int(round(x / 10.0) * 10)
    if e == "verano":
        return r10(mn * 1.2), r10(mx * 1.25), "verano: +20–25%"
    if e == "invierno":
        return r10(mn * 0.75), r10(mx * 0.8), "invierno: −20–25%"
    return mn, mx, ""


# ------------------------------------------------------------------- clima
@dataclass
class Clima:
    max_hoy: float | None = None
    min_hoy: float | None = None
    lluvia_hoy: float | None = None
    nublado_hoy: bool = False
    max_manana: float | None = None
    min_manana: float | None = None
    lluvia_manana: float | None = None
    ok: bool = False
    error: str = ""


def obtener_clima(lat: float, lon: float) -> Clima:
    """Hoy y mañana en Buenos Aires desde Open-Meteo (gratis, sin clave)."""
    try:
        r = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,weather_code",
                "timezone": "America/Argentina/Buenos_Aires",
                "forecast_days": 2,
            },
            timeout=15,
        )
        r.raise_for_status()
        d = r.json()["daily"]
        return Clima(
            max_hoy=d["temperature_2m_max"][0],
            min_hoy=d["temperature_2m_min"][0],
            lluvia_hoy=d["precipitation_sum"][0],
            nublado_hoy=(d["weather_code"][0] or 0) >= 3,
            max_manana=d["temperature_2m_max"][1],
            min_manana=d["temperature_2m_min"][1],
            lluvia_manana=d["precipitation_sum"][1],
            ok=True,
        )
    except Exception as e:  # sin clima la app sigue funcionando
        return Clima(error=str(e))


def ajuste_clima(p: dict, c: Clima) -> tuple[int, str]:
    """Días a sumar (+) o restar (−) al próximo riego según el clima de hoy."""
    if not c.ok or c.max_hoy is None or p.get("suculenta"):
        return 0, ""
    g = p.get("grupo", "adentro")
    if c.max_hoy >= 28:
        dias = -2 if (g == "balcon_sol" and c.max_hoy >= 32) else -1
        return dias, f"hoy hizo {c.max_hoy:.0f} °C"
    if c.max_hoy <= 16 and c.nublado_hoy and g == "adentro":
        return 2, f"día fresco y nublado ({c.max_hoy:.0f} °C)"
    return 0, ""


def avisos_clima(c: Clima, plantas: list[dict]) -> list[str]:
    avisos = []
    if not c.ok:
        return avisos
    if (c.lluvia_hoy or 0) >= 5:
        avisos.append(
            f"Hoy llovieron unos {c.lluvia_hoy:.0f} mm: las plantas del balcón probablemente no "
            "necesiten riego. Si les llovió, registralo como riego con la nota «lluvia»."
        )
    if c.min_manana is not None and c.min_manana <= 5:
        suc_balcon = [p["nombre"] for p in plantas if p.get("suculenta") and p.get("grupo") != "adentro"]
        if suc_balcon:
            avisos.append(
                f"Mañana la mínima es de {c.min_manana:.0f} °C: entrá {', '.join(suc_balcon)}."
            )
    return avisos


# ------------------------------------------------------------ estado planta
@dataclass
class Estado:
    planta: dict
    ultimo: date | None
    intervalo: int
    base: date | None
    proximo: date | None
    dias: int  # días hasta el próximo riego (negativo = atrasada)
    motivo: str = ""
    ml: tuple[int, int, str] = (0, 0, "")
    abono_ultimo: date | None = None
    abono_proximo: date | None = None
    abono_dias: int | None = None
    abono_texto: str = ""
    extra: dict = field(default_factory=dict)


def estado(p: dict, c: Clima, h: date | None = None) -> Estado:
    h = h or hoy()
    riegos = sorted(a_fecha(r["fecha"]) for r in p.get("riegos", []))
    ultimo = riegos[-1] if riegos else None
    ref = ultimo or h
    iv = int(p["intervalos"][estacion(ref)])
    if ultimo is None:
        base = proximo = h
        motivo = "sin riegos registrados"
        delta = 0
    else:
        base = ultimo + timedelta(days=iv)
        delta, motivo = ajuste_clima(p, c)
        proximo = max(base + timedelta(days=delta), ultimo + timedelta(days=1))
    dias = (proximo - h).days

    # abono
    abonos = sorted(a_fecha(a["fecha"]) for a in p.get("abonos", []))
    a_ult = abonos[-1] if abonos else None
    cada = int(p.get("abono_cada_dias") or 0)
    a_prox = a_dias = None
    if not cada:
        a_txt = "no se abona"
    elif h.month not in MESES_ABONO:
        a_txt = "en reposo: no abonar hasta septiembre"
    elif a_ult is None:
        a_txt = f"cada {cada} días · sin abonos registrados"
    else:
        a_prox = a_ult + timedelta(days=cada)
        a_dias = (a_prox - h).days
        a_txt = f"cada {cada} días · próximo {fmt(a_prox)}"

    return Estado(
        planta=p,
        ultimo=ultimo,
        intervalo=iv,
        base=base,
        proximo=proximo,
        dias=dias,
        motivo=motivo if delta else "",
        ml=ml_ajustados(p, h),
        abono_ultimo=a_ult,
        abono_proximo=a_prox,
        abono_dias=a_dias,
        abono_texto=a_txt,
    )


def etiqueta(dias: int) -> str:
    if dias < 0:
        return f"🔴 Atrasada {-dias} d"
    if dias == 0:
        return "💧 Regar hoy"
    if dias == 1:
        return "🟠 Mañana"
    return f"🟢 En {dias} días"
