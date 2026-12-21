"""Leer y guardar data/riego.json, en GitHub (con token) o en el disco local.

Streamlit Cloud borra el disco cada vez que la app se reinicia, así que en la
nube los datos se leen y se escriben con la API de contenidos de GitHub. Sin
token (por ejemplo en la PC con abrir_web.bat) se usa el archivo local.

Importante: la última versión de los datos vive en ``self.data`` y el objeto
Almacen se guarda una sola vez en ``st.session_state['almacen']``. No copiar los
datos a ``st.session_state['data']``: si Streamlit interrumpe una ejecución, esa
copia puede quedar vieja y provocar guardados repetidos.
"""

from __future__ import annotations

import base64
import copy
import json
import os
from pathlib import Path
from typing import Callable

import requests

RAIZ = Path(__file__).resolve().parent.parent
RUTA_DATOS = "data/riego.json"
API = "https://api.github.com"


def _secreto(nombre: str, defecto: str = "") -> str:
    """Lee un valor de st.secrets y, si no está, de una variable de entorno.

    También lo busca dentro de una sección (por ejemplo si los Secrets se
    pegaron debajo de una línea como ``[github]``).
    """
    try:
        import streamlit as st

        valor = st.secrets.get(nombre)
        if valor:
            return str(valor).strip()
        for seccion in st.secrets.values():
            if hasattr(seccion, "get"):
                valor = seccion.get(nombre)
                if valor:
                    return str(valor).strip()
    except Exception:
        pass
    return os.environ.get(nombre.upper(), os.environ.get(nombre, defecto)) or defecto


def en_streamlit_cloud() -> bool:
    """Streamlit Community Cloud monta el repo en /mount/src."""
    return str(RAIZ).startswith("/mount/src")


class ErrorGuardado(Exception):
    pass


class Almacen:
    def __init__(self, ruta: str = RUTA_DATOS):
        self.ruta = ruta
        self.token = _secreto("github_token")
        self.repo = _secreto("github_repo")
        self.rama = _secreto("github_branch", "main")
        self.password = _secreto("app_password")
        self.sha: str | None = None
        self.data: dict = {}
        self._fotos: dict[str, bytes] = {}
        self.leer()

    # ------------------------------------------------------------------ modo
    @property
    def en_github(self) -> bool:
        return bool(self.token and self.repo)

    @property
    def modo(self) -> str:
        return f"GitHub · {self.repo}" if self.en_github else "Archivo local"

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def _url(self, ruta: str) -> str:
        return f"{API}/repos/{self.repo}/contents/{ruta}"

    # ----------------------------------------------------------------- leer
    def leer(self) -> dict:
        if self.en_github:
            r = requests.get(
                self._url(self.ruta), headers=self._headers(), params={"ref": self.rama}, timeout=20
            )
            r.raise_for_status()
            info = r.json()
            self.sha = info["sha"]
            self.data = json.loads(base64.b64decode(info["content"]).decode("utf-8"))
        else:
            self.data = json.loads((RAIZ / self.ruta).read_text(encoding="utf-8"))
        return self.data

    # -------------------------------------------------------------- guardar
    def _escribir_local(self, ruta: str, contenido: bytes) -> None:
        try:
            destino = RAIZ / ruta
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(contenido)
        except Exception:
            pass  # en la nube el disco puede ser de solo lectura

    def _put(self, ruta: str, contenido: bytes, mensaje: str, sha: str | None) -> requests.Response:
        cuerpo = {
            "message": mensaje,
            "content": base64.b64encode(contenido).decode("ascii"),
            "branch": self.rama,
        }
        if sha:
            cuerpo["sha"] = sha
        return requests.put(self._url(ruta), headers=self._headers(), json=cuerpo, timeout=30)

    @staticmethod
    def _serializar(data: dict) -> bytes:
        return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    def guardar(self, data: dict, mensaje: str) -> None:
        """Guarda los datos tal cual. Ante un 409 relee el sha y reintenta una vez."""
        contenido = self._serializar(data)
        if self.en_github:
            r = self._put(self.ruta, contenido, mensaje, self.sha)
            if r.status_code == 409:
                self._actualizar_sha()
                r = self._put(self.ruta, contenido, mensaje, self.sha)
            if r.status_code not in (200, 201):
                raise ErrorGuardado(f"GitHub respondió {r.status_code}: {r.text[:200]}")
            self.sha = r.json()["content"]["sha"]
        self._escribir_local(self.ruta, contenido)
        self.data = data

    def modificar(self, cambio: Callable[[dict], None], mensaje: str) -> None:
        """Aplica ``cambio`` sobre una copia de los datos y la guarda.

        Si GitHub responde 409 (alguien guardó antes), vuelve a leer el archivo,
        aplica el mismo cambio sobre la versión nueva y reintenta una vez, así no
        se pisa lo que guardó el otro.
        """
        nuevo = copy.deepcopy(self.data)
        nuevo.setdefault("plantas", [])
        cambio(nuevo)
        if not self.en_github:
            self.guardar(nuevo, mensaje)
            return
        r = self._put(self.ruta, self._serializar(nuevo), mensaje, self.sha)
        if r.status_code == 409:
            self.leer()
            nuevo = copy.deepcopy(self.data)
            cambio(nuevo)
            r = self._put(self.ruta, self._serializar(nuevo), mensaje, self.sha)
        if r.status_code not in (200, 201):
            raise ErrorGuardado(f"GitHub respondió {r.status_code}: {r.text[:200]}")
        self.sha = r.json()["content"]["sha"]
        self._escribir_local(self.ruta, self._serializar(nuevo))
        self.data = nuevo

    def _actualizar_sha(self) -> None:
        r = requests.get(
            self._url(self.ruta), headers=self._headers(), params={"ref": self.rama}, timeout=20
        )
        r.raise_for_status()
        self.sha = r.json()["sha"]

    # ---------------------------------------------------------------- fotos
    def foto(self, ruta: str | None) -> bytes | None:
        """Bytes de una foto del repo: primero del disco, si no de GitHub."""
        if not ruta:
            return None
        if ruta in self._fotos:
            return self._fotos[ruta]
        local = RAIZ / ruta
        if local.exists():
            return local.read_bytes()
        if self.en_github:
            try:
                r = requests.get(
                    self._url(ruta), headers=self._headers(), params={"ref": self.rama}, timeout=20
                )
                if r.ok:
                    datos = base64.b64decode(r.json()["content"])
                    self._fotos[ruta] = datos
                    return datos
            except Exception:
                return None
        return None

    def guardar_foto(self, ruta: str, contenido: bytes, mensaje: str) -> None:
        if self.en_github:
            sha = None
            r = requests.get(
                self._url(ruta), headers=self._headers(), params={"ref": self.rama}, timeout=20
            )
            if r.ok:
                sha = r.json()["sha"]
            r = self._put(ruta, contenido, mensaje, sha)
            if r.status_code not in (200, 201):
                raise ErrorGuardado(f"GitHub respondió {r.status_code}: {r.text[:200]}")
        self._escribir_local(ruta, contenido)
        self._fotos[ruta] = contenido
