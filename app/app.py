"""Cuida plantas: control de riego y abono de mis plantas (Streamlit)."""

from __future__ import annotations

import io
import re
import sys
import unicodedata
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

from datos import Almacen, ErrorGuardado, en_streamlit_cloud  # noqa: E402
from logica import (  # noqa: E402
    ESTACIONES,
    GRUPOS,
    avisos_clima,
    estacion,
    estado,
    etiqueta,
    fmt,
    hoy,
    obtener_clima,
)

st.set_page_config(page_title="Cuida plantas", page_icon="🪴", layout="centered")

st.markdown(
    """
    <style>
      .block-container {max-width: 760px; padding-top: 1.2rem; padding-bottom: 3rem;}
      div[data-testid="stVerticalBlockBorderWrapper"] {border-radius: 14px;}
      .chico {font-size: .86rem; color: #5b6b63;}
      .dato {font-size: .95rem; margin: 0;}
      h3 {margin-bottom: .2rem;}
      .titulo {font-weight: 700; font-size: 1.02rem; line-height: 1.2; margin: .1rem 0 0;}
      .linea {font-size: .84rem; margin: 0;}
      /* Cuadrícula de tarjetas: 3 por fila en pantallas anchas, 2 en el celular */
      .st-key-grilla_hoy [data-testid="stHorizontalBlock"],
      .st-key-grilla_plantas [data-testid="stHorizontalBlock"] {flex-wrap: wrap !important;}
      .st-key-grilla_hoy [data-testid="stColumn"],
      .st-key-grilla_plantas [data-testid="stColumn"] {
        flex: 0 0 calc((100% - 2rem) / 3) !important;
        width: calc((100% - 2rem) / 3) !important;
        min-width: calc((100% - 2rem) / 3) !important;
        max-width: calc((100% - 2rem) / 3) !important;
      }
      @media (max-width: 640px) {
        .st-key-grilla_hoy [data-testid="stColumn"],
        .st-key-grilla_plantas [data-testid="stColumn"] {
          flex: 0 0 calc((100% - 1rem) / 2) !important;
          width: calc((100% - 1rem) / 2) !important;
          min-width: calc((100% - 1rem) / 2) !important;
          max-width: calc((100% - 1rem) / 2) !important;
        }
      }
      .st-key-grilla_hoy img, .st-key-grilla_plantas img {border-radius: 10px;}
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------- helpers
@st.cache_data(show_spinner=False, max_entries=64)
def miniatura(contenido: bytes, ancho: int = 360, alto: int = 270) -> bytes:
    """Recorta la foto a 4:3 y la achica para las tarjetas de la cuadrícula."""
    from PIL import Image, ImageOps

    img = ImageOps.exif_transpose(Image.open(io.BytesIO(contenido))).convert("RGB")
    img = ImageOps.fit(img, (ancho, alto), centering=(0.5, 0.6))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue()


def imagen(contenido: bytes | None) -> None:
    if not contenido:
        st.markdown("🪴")
        return
    try:
        contenido = miniatura(contenido)
    except Exception:
        pass
    try:
        st.image(contenido, width="stretch")
    except Exception:
        st.image(contenido, use_container_width=True)


def columnas_grilla(n: int) -> list:
    """Una sola fila de columnas que el CSS hace saltar de renglón (3 o 2 por fila)."""
    return st.columns(n, gap="small") if n else []


def avisar(texto: str) -> None:
    st.session_state["_msg"] = texto


def error(texto: str) -> None:
    st.session_state["_err"] = texto


def slug(nombre: str) -> str:
    s = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "planta"


def planta(data: dict, pid: str) -> dict | None:
    return next((p for p in data.get("plantas", []) if p["id"] == pid), None)


def dm(d: date) -> str:
    return f"{d.day:02d}/{d.month:02d}"


# ------------------------------------------------------------- arranque
def almacen() -> Almacen:
    if "almacen" not in st.session_state:
        st.session_state["almacen"] = Almacen()
    return st.session_state["almacen"]


try:
    A = almacen()
except Exception as e:  # sin datos no hay app
    st.error(f"No pude leer los datos: {e}")
    st.stop()

# contraseña opcional
if A.password and not st.session_state.get("_ok"):
    st.title("🪴 Cuida plantas")
    clave = st.text_input("Contraseña", type="password")
    if st.button("Entrar", type="primary"):
        if clave == A.password:
            st.session_state["_ok"] = True
            st.rerun()
        else:
            st.error("Contraseña incorrecta.")
    st.stop()


@st.cache_data(ttl=1800, show_spinner=False)
def clima_cacheado(lat: float, lon: float, dia: str):
    return obtener_clima(lat, lon)


HOY = hoy()
ciudad = A.data.get("ciudad", {"lat": -34.6037, "lon": -58.3816})
CLIMA = clima_cacheado(ciudad["lat"], ciudad["lon"], HOY.isoformat())


# ------------------------------------------------------------- callbacks
def regar(pid: str, fecha: str | None = None, clave_nota: str | None = None, clave_fecha: str | None = None):
    if clave_fecha:
        valor = st.session_state.get(clave_fecha)
        fecha = valor.isoformat() if valor else None
    fecha = fecha or HOY.isoformat()
    nota = (st.session_state.get(clave_nota) or "").strip() if clave_nota else ""
    p = planta(A.data, pid)
    if not p:
        return

    def cambio(d):
        q = planta(d, pid)
        riegos = q.setdefault("riegos", [])
        existente = next((r for r in riegos if r["fecha"] == fecha), None)
        if existente:
            if nota:
                existente["nota"] = nota
        else:
            riegos.append({"fecha": fecha, "nota": nota})
        riegos.sort(key=lambda r: r["fecha"])

    try:
        A.modificar(cambio, f"Riego: ✓ {p['nombre']} {dm(date.fromisoformat(fecha))}")
        avisar(f"💧 {p['nombre']}: riego del {fmt(date.fromisoformat(fecha))} guardado.")
        if clave_nota:
            st.session_state[clave_nota] = ""
    except Exception as e:
        error(f"No se pudo guardar el riego: {e}")


def regar_varias(pids: list[str]):
    fecha = HOY.isoformat()
    nombres = [planta(A.data, pid)["nombre"] for pid in pids if planta(A.data, pid)]

    def cambio(d):
        for pid in pids:
            q = planta(d, pid)
            if q and not any(r["fecha"] == fecha for r in q.get("riegos", [])):
                q.setdefault("riegos", []).append({"fecha": fecha, "nota": ""})
                q["riegos"].sort(key=lambda r: r["fecha"])

    try:
        A.modificar(cambio, f"Riego: ✓ {', '.join(nombres)} {dm(HOY)}")
        avisar(f"💧 Guardado el riego de hoy de {len(nombres)} plantas.")
    except Exception as e:
        error(f"No se pudo guardar: {e}")


def abonar(pid: str, clave_nota: str | None = None):
    fecha = HOY.isoformat()
    nota = (st.session_state.get(clave_nota) or "").strip() if clave_nota else ""
    p = planta(A.data, pid)

    def cambio(d):
        q = planta(d, pid)
        abonos = q.setdefault("abonos", [])
        if not any(a["fecha"] == fecha for a in abonos):
            abonos.append({"fecha": fecha, "nota": nota})
            abonos.sort(key=lambda a: a["fecha"])

    try:
        A.modificar(cambio, f"Abono: ✓ {p['nombre']} {dm(HOY)}")
        avisar(f"🌱 {p['nombre']}: abono de hoy guardado.")
    except Exception as e:
        error(f"No se pudo guardar el abono: {e}")


def borrar_registro(clave: str):
    elegido = st.session_state.get(clave)
    if not elegido:
        return
    pid, tipo, fecha = elegido
    p = planta(A.data, pid)

    def cambio(d):
        q = planta(d, pid)
        q[tipo] = [r for r in q.get(tipo, []) if r["fecha"] != fecha]

    nombre_tipo = "riego" if tipo == "riegos" else "abono"
    try:
        A.modificar(cambio, f"Historial: borra {nombre_tipo} de {p['nombre']} {dm(date.fromisoformat(fecha))}")
        avisar(f"Borrado el {nombre_tipo} del {fmt(date.fromisoformat(fecha))} de {p['nombre']}.")
    except Exception as e:
        error(f"No se pudo borrar: {e}")


def guardar_planta(pid_original: str | None, sufijo: str):
    ss = st.session_state
    s = {k[: -len(sufijo) - 2]: v for k, v in ss.items() if isinstance(k, str) and k.endswith("__" + sufijo)}
    nombre = (s.get("ed_nombre") or "").strip()
    if not nombre:
        error("La planta necesita un nombre.")
        return
    pid = pid_original or slug(nombre)
    if not pid_original:
        base, n = pid, 2
        while planta(A.data, pid):
            pid, n = f"{base}-{n}", n + 1
    ml_min, ml_max = int(s["ed_ml_min"]), int(s["ed_ml_max"])
    if ml_max < ml_min:
        ml_min, ml_max = ml_max, ml_min
    campos = {
        "nombre": nombre,
        "cientifico": (s.get("ed_cientifico") or "").strip(),
        "ubicacion": (s.get("ed_ubicacion") or "").strip() or GRUPOS[s["ed_grupo"]],
        "grupo": s["ed_grupo"],
        "suculenta": bool(s.get("ed_suculenta")),
        "intervalos": {k: int(s[f"ed_iv_{k}"]) for k in ESTACIONES},
        "ml_min": ml_min,
        "ml_max": ml_max,
        "maceta": (s.get("ed_maceta") or "").strip(),
        "revisar": (s.get("ed_revisar") or "").strip(),
        "consejo": (s.get("ed_consejo") or "").strip(),
        "abono_cada_dias": int(s.get("ed_abono") or 0),
    }

    foto = s.get("ed_foto")
    ruta_foto = None
    if foto is not None:
        try:
            from PIL import Image, ImageOps

            img = ImageOps.exif_transpose(Image.open(foto)).convert("RGB")
            img.thumbnail((800, 800))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=82)
            ruta_foto = f"fotos/{pid}.jpg"
            A.guardar_foto(ruta_foto, buf.getvalue(), f"Fotos: {nombre}")
        except Exception as e:
            error(f"No se pudo guardar la foto: {e}")
            return

    def cambio(d):
        q = planta(d, pid)
        if q is None:
            q = {"id": pid, "riegos": [], "abonos": [], "foto": None}
            d["plantas"].append(q)
        q.update(campos)
        if ruta_foto:
            q["foto"] = ruta_foto

    try:
        accion = "edita" if pid_original else "agrega"
        A.modificar(cambio, f"Plantas: {accion} {nombre}")
        avisar(f"Guardada: {nombre}.")
        ss["ed_sel"] = pid
        if not pid_original:
            for k in [k for k in ss.keys() if isinstance(k, str) and k.endswith("__" + sufijo)]:
                del ss[k]
    except Exception as e:
        error(f"No se pudo guardar la planta: {e}")


def eliminar_planta(pid: str):
    p = planta(A.data, pid)
    if not st.session_state.get("ed_confirmar"):
        error("Tildá la confirmación para eliminar la planta.")
        return

    def cambio(d):
        d["plantas"] = [q for q in d["plantas"] if q["id"] != pid]

    try:
        A.modificar(cambio, f"Plantas: elimina {p['nombre']}")
        avisar(f"Eliminada: {p['nombre']}.")
        st.session_state["ed_sel"] = "__nueva__"
    except Exception as e:
        error(f"No se pudo eliminar: {e}")


def recargar():
    try:
        A.leer()
        A._fotos.clear()
        clima_cacheado.clear()
        avisar("Datos recargados.")
    except Exception as e:
        error(f"No se pudo recargar: {e}")


# ------------------------------------------------------------- barra lateral
with st.sidebar:
    st.button("🔄 Recargar datos", on_click=recargar)
    st.caption(f"Datos: {A.modo}")
    est = estacion(HOY)
    st.caption(f"Estación: {ESTACIONES[est][0]} ({ESTACIONES[est][1]})")
    if A.password and st.button("Salir"):
        st.session_state["_ok"] = False
        st.rerun()

# ------------------------------------------------------------- mensajes
if msg := st.session_state.pop("_msg", None):
    st.toast(msg)
if err := st.session_state.pop("_err", None):
    st.error(err)

if en_streamlit_cloud() and not A.en_github:
    st.error(
        "⚠️ Los riegos NO se están guardando: la app no encuentra los Secrets de GitHub, "
        "así que lo que marques se pierde cuando la app se reinicia. "
        "En Streamlit Cloud abrí ⋮ → Settings → Secrets, pegá `github_token` y `github_repo` "
        "(ver `.streamlit/secrets.toml.ejemplo`), guardá y después tocá ⋮ → Reboot app."
    )

PLANTAS = A.data.get("plantas", [])
ESTADOS = sorted((estado(p, CLIMA, HOY) for p in PLANTAS), key=lambda e: e.dias)

st.title("🪴 Cuida plantas")
tab_hoy, tab_plantas, tab_hist, tab_editar = st.tabs(["Hoy", "Plantas", "Historial", "Editar"])


# ===================================================================== HOY
with tab_hoy:
    with st.container(border=True):
        if CLIMA.ok:
            c1, c2, c3 = st.columns(3)
            c1.metric("Máx. hoy", f"{CLIMA.max_hoy:.0f} °C")
            c2.metric("Lluvia hoy", f"{CLIMA.lluvia_hoy:.0f} mm")
            c3.metric("Mañana", f"{CLIMA.min_manana:.0f}–{CLIMA.max_manana:.0f} °C")
            for a in avisos_clima(CLIMA, PLANTAS):
                st.warning(a)
        else:
            st.caption("No pude traer el clima de hoy: los días se calculan sin ajuste.")

    a_regar = [e for e in ESTADOS if e.dias <= 0]
    manana = [e for e in ESTADOS if e.dias == 1]
    abonar_hoy = [e for e in ESTADOS if e.abono_dias is not None and e.abono_dias <= 0]

    if a_regar:
        st.subheader(f"Para regar hoy ({len(a_regar)})")
        st.caption(
            "Antes de regar tocá la tierra: 2–3 cm secos (suculentas, secas del todo). "
            "En el balcón mojá la tierra, no las hojas."
        )
        with st.container(key="grilla_hoy"):
            for col, e in zip(columnas_grilla(len(a_regar)), a_regar):
                p = e.planta
                with col, st.container(border=True):
                    imagen(A.foto(p.get("foto")))
                    st.markdown(f"<p class='titulo'>{p['nombre']}</p>", unsafe_allow_html=True)
                    st.markdown(
                        f"<p class='linea'><b>{etiqueta(e.dias)}</b><br>💧 <b>{e.ml[0]}–{e.ml[1]} ml</b></p>",
                        unsafe_allow_html=True,
                    )
                    nota_key = f"nota_hoy_{p['id']}"
                    with st.expander("Detalles y nota"):
                        extra = f" · {e.ml[2]}" if e.ml[2] else ""
                        motivo = f" · adelantado/estirado: {e.motivo}" if e.motivo else ""
                        st.markdown(
                            f"<p class='chico'>Último: {fmt(e.ultimo)} · cada {e.intervalo} d{extra}{motivo}</p>",
                            unsafe_allow_html=True,
                        )
                        st.markdown(f"<p class='linea'>👆 {p.get('revisar', '')}</p>", unsafe_allow_html=True)
                        st.text_input("Nota (opcional)", key=nota_key, placeholder="ej.: hojas amarillas, llovió")
                    st.button(
                        "💧 Regué hoy",
                        key=f"regar_hoy_{p['id']}",
                        type="primary",
                        on_click=regar,
                        kwargs={"pid": p["id"], "clave_nota": nota_key},
                    )
        if len(a_regar) > 1:
            st.button(
                f"💧 Regué las {len(a_regar)}",
                on_click=regar_varias,
                args=([e.planta["id"] for e in a_regar],),
            )
    else:
        st.success("Hoy no toca regar nada. 🌿")

    if manana:
        st.info("**Mañana:** " + ", ".join(e.planta["nombre"] for e in manana))

    if abonar_hoy:
        st.subheader(f"Para abonar ({len(abonar_hoy)})")
        for e in abonar_hoy:
            p = e.planta
            with st.container(border=True):
                st.markdown(f"**🌱 {p['nombre']}** · {e.abono_texto}")
                st.button(
                    "🌱 Aboné hoy",
                    key=f"abonar_hoy_{p['id']}",
                    on_click=abonar,
                    kwargs={"pid": p["id"]},
                )

    sin_abono = [
        e for e in ESTADOS
        if not e.planta.get("abonos") and e.planta.get("abono_cada_dias") and "reposo" not in e.abono_texto
    ]
    if sin_abono:
        with st.expander(f"Abonos sin registrar ({len(sin_abono)})"):
            st.caption("Cuando abones una planta por primera vez, marcala acá y la app te avisa la próxima.")
            for e in sin_abono:
                st.button(
                    f"🌱 Aboné hoy: {e.planta['nombre']}",
                    key=f"abonar_ini_{e.planta['id']}",
                    on_click=abonar,
                    kwargs={"pid": e.planta["id"]},
                )

    proximos = [e for e in ESTADOS if e.dias > 1]
    if proximos:
        with st.expander("Próximos riegos"):
            for e in proximos:
                st.markdown(f"- **{e.planta['nombre']}**: {fmt(e.proximo)} ({etiqueta(e.dias)})")


# ================================================================== PLANTAS
with tab_plantas:
    st.caption(f"{len(PLANTAS)} plantas, ordenadas por el próximo riego.")
    with st.container(key="grilla_plantas"):
        for col, e in zip(columnas_grilla(len(ESTADOS)), ESTADOS):
            p = e.planta
            with col, st.container(border=True):
                imagen(A.foto(p.get("foto")))
                st.markdown(f"<p class='titulo'>{p['nombre']}</p>", unsafe_allow_html=True)
                if p.get("cientifico"):
                    st.markdown(f"<p class='chico'><i>{p['cientifico']}</i></p>", unsafe_allow_html=True)
                st.markdown(
                    f"<p class='linea'><b>{etiqueta(e.dias)}</b><br>"
                    f"Próximo: <b>{fmt(e.proximo)}</b><br>"
                    f"💧 <b>{e.ml[0]}–{e.ml[1]} ml</b></p>",
                    unsafe_allow_html=True,
                )
                st.button("💧 Regué hoy", key=f"regar_{p['id']}", type="primary", on_click=regar, kwargs={"pid": p["id"]})
                st.button("🌱 Aboné hoy", key=f"abonar_{p['id']}", on_click=abonar, kwargs={"pid": p["id"]})
                with st.expander("Más"):
                    st.markdown(
                        f"<p class='linea'>Último riego: <b>{fmt(e.ultimo)}</b> · cada {e.intervalo} días<br>"
                        f"Dónde: {p.get('ubicacion', '')}<br>"
                        f"Abono: {e.abono_texto}</p>",
                        unsafe_allow_html=True,
                    )
                    if e.motivo:
                        st.caption(f"Ajuste por clima: {e.motivo}.")
                    fk = f"fecha_{p['id']}"
                    st.date_input("Regué el día", value=HOY, max_value=HOY, key=fk, format="DD/MM/YYYY")
                    nk = f"nota_{p['id']}"
                    st.text_input("Nota (opcional)", key=nk)
                    st.button(
                        "Guardar riego de esa fecha",
                        key=f"regar_fecha_{p['id']}",
                        on_click=regar,
                        kwargs={"pid": p["id"], "clave_nota": nk, "clave_fecha": fk},
                    )
                    st.markdown(f"**Antes de regar:** {p.get('revisar', '')}")
                    if p.get("maceta"):
                        st.markdown(f"**Maceta:** {p['maceta']}")
                    if p.get("consejo"):
                        st.markdown(f"**Consejo:** {p['consejo']}")


# ================================================================ HISTORIAL
with tab_hist:
    filas = []
    for p in PLANTAS:
        for r in p.get("riegos", []):
            filas.append({"Fecha": r["fecha"], "Planta": p["nombre"], "Qué": "💧 Riego", "Nota": r.get("nota", ""), "_id": p["id"], "_tipo": "riegos"})
        for a in p.get("abonos", []):
            filas.append({"Fecha": a["fecha"], "Planta": p["nombre"], "Qué": "🌱 Abono", "Nota": a.get("nota", ""), "_id": p["id"], "_tipo": "abonos"})
    if not filas:
        st.info("Todavía no hay registros.")
    else:
        df = pd.DataFrame(filas).sort_values(["Fecha", "Planta"], ascending=[False, True])
        nombres = ["Todas"] + [p["nombre"] for p in PLANTAS]
        elegida = st.selectbox("Planta", nombres)
        if elegida != "Todas":
            df = df[df["Planta"] == elegida]
        df_vista = df.copy()
        df_vista["Fecha"] = df_vista["Fecha"].map(lambda s: fmt(date.fromisoformat(s)) + f" {s[:4]}")
        st.dataframe(df_vista[["Fecha", "Planta", "Qué", "Nota"]], hide_index=True)

        if elegida != "Todas":
            riegos = sorted(df[df["_tipo"] == "riegos"]["Fecha"])
            if len(riegos) >= 2:
                difs = [(date.fromisoformat(b) - date.fromisoformat(a)).days for a, b in zip(riegos, riegos[1:])]
                ult = difs[-6:]
                st.caption(f"En los últimos riegos regaste cada {sum(ult) / len(ult):.1f} días en promedio.")

        with st.expander("Borrar un registro cargado por error"):
            opciones = [(f["_id"], f["_tipo"], f["Fecha"]) for f in df.head(30).to_dict("records")]
            nombre_de = {p["id"]: p["nombre"] for p in PLANTAS}
            st.selectbox(
                "Registro",
                opciones,
                key="hist_borrar",
                format_func=lambda o: f"{fmt(date.fromisoformat(o[2]))} · {nombre_de.get(o[0], o[0])} · {'riego' if o[1] == 'riegos' else 'abono'}",
            )
            st.button("Borrar", on_click=borrar_registro, args=("hist_borrar",))


# =================================================================== EDITAR
with tab_editar:
    ids = ["__nueva__"] + [p["id"] for p in PLANTAS]
    nombre_de = {p["id"]: p["nombre"] for p in PLANTAS}
    if st.session_state.get("ed_sel") not in ids:
        st.session_state["ed_sel"] = "__nueva__"
    sel = st.selectbox(
        "Planta",
        ids,
        key="ed_sel",
        format_func=lambda i: "➕ Nueva planta" if i == "__nueva__" else nombre_de.get(i, i),
    )
    p = planta(A.data, sel) if sel != "__nueva__" else None
    K = lambda nombre: f"{nombre}__{sel}"
    base = p or {
        "nombre": "",
        "cientifico": "",
        "ubicacion": "",
        "grupo": "adentro",
        "suculenta": False,
        "intervalos": {"fresca": 7, "calida": 6, "verano": 4, "otono": 9, "invierno": 12},
        "ml_min": 300,
        "ml_max": 400,
        "maceta": "",
        "revisar": "Regá cuando los 2–3 cm de arriba estén secos.",
        "consejo": "",
        "abono_cada_dias": 30,
    }
    with st.form(f"form_{sel}", border=True):
        st.text_input("Nombre", value=base["nombre"], key=K("ed_nombre"))
        st.text_input("Nombre científico", value=base.get("cientifico", ""), key=K("ed_cientifico"))
        g1, g2 = st.columns(2)
        grupos = list(GRUPOS)
        g1.selectbox(
            "Lugar",
            grupos,
            index=grupos.index(base.get("grupo", "adentro")),
            format_func=lambda g: GRUPOS[g],
            key=K("ed_grupo"),
            help="Define cómo la afecta el calor: las del balcón al sol se adelantan más.",
        )
        g2.checkbox("Suculenta (no se adelanta por calor)", value=base.get("suculenta", False), key=K("ed_suculenta"))
        st.text_input("Ubicación (texto libre)", value=base.get("ubicacion", ""), key=K("ed_ubicacion"))
        st.markdown("**Días entre riegos por estación**")
        cols = st.columns(5)
        for col, (k, (nombre, meses)) in zip(cols, ESTACIONES.items()):
            col.number_input(f"{nombre.split()[-1].capitalize()}\n({meses})", 1, 90, int(base["intervalos"][k]), key=K(f"ed_iv_{k}"))
        m1, m2, m3 = st.columns(3)
        m1.number_input("ml mín.", 0, 5000, int(base["ml_min"]), step=50, key=K("ed_ml_min"))
        m2.number_input("ml máx.", 0, 5000, int(base["ml_max"]), step=50, key=K("ed_ml_max"))
        m3.number_input("Abonar cada (días, 0 = no)", 0, 365, int(base.get("abono_cada_dias") or 0), key=K("ed_abono"))
        st.text_input("Maceta", value=base.get("maceta", ""), key=K("ed_maceta"))
        st.text_area("Qué revisar antes de regar", value=base.get("revisar", ""), key=K("ed_revisar"), height=80)
        st.text_area("Consejo", value=base.get("consejo", ""), key=K("ed_consejo"), height=80)
        st.file_uploader("Foto (opcional)", type=["jpg", "jpeg", "png", "webp"], key=K("ed_foto"))
        st.caption("En verano la app suma 20–25% a los ml y en invierno los resta.")
        st.form_submit_button(
            "Guardar planta", type="primary", on_click=guardar_planta, args=(p["id"] if p else None, sel)
        )

    if p:
        with st.expander("Eliminar esta planta"):
            st.checkbox(f"Sí, eliminar {p['nombre']} y su historial", key="ed_confirmar")
            st.button("Eliminar", on_click=eliminar_planta, args=(p["id"],))
