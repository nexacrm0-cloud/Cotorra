"""Datos de la aplicación web: usuarios, a quién pertenece cada negocio y cola de trabajos en segundo plano."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from ..config import RAIZ

RUTA_DB = RAIZ / "datos" / "app.db"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    nombre TEXT NOT NULL,
    clave TEXT NOT NULL,
    creado_en TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS enlaces (       -- invitaciones y restablecimientos de contraseña
    hash TEXT PRIMARY KEY,                   -- sha256 del token (el token solo viaja en el enlace)
    tipo TEXT NOT NULL,                      -- invitacion | restablecer
    email TEXT,
    usuario_id INTEGER,
    rol TEXT,
    vence_en TEXT NOT NULL,
    usado_en TEXT
);
CREATE TABLE IF NOT EXISTS negocios (
    slug TEXT PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    creado_en TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trabajos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    negocio TEXT NOT NULL,
    tipo TEXT NOT NULL,            -- estrategia | crear | ciclo | revisar | objetivo | metricas
    parametros TEXT NOT NULL,
    estado TEXT NOT NULL,          -- pendiente | corriendo | ok | error
    progreso TEXT NOT NULL DEFAULT '',
    resultado TEXT,
    creado_en TEXT NOT NULL,
    terminado_en TEXT
);
CREATE INDEX IF NOT EXISTS ix_trabajos_negocio ON trabajos(negocio, id);
"""


def ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def conexion() -> Iterator[sqlite3.Connection]:
    RUTA_DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(RUTA_DB, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        con.executescript(ESQUEMA)
        columnas = {r[1] for r in con.execute("PRAGMA table_info(usuarios)")}
        if "rol" not in columnas:
            con.execute("ALTER TABLE usuarios ADD COLUMN rol TEXT NOT NULL DEFAULT 'miembro'")
            # en instalaciones existentes, el primer usuario queda como administrador
            con.execute("UPDATE usuarios SET rol = 'admin' WHERE id = (SELECT MIN(id) FROM usuarios)")
        if "sesion" not in columnas:
            # generación de sesión: al cambiar la contraseña o salir sube, y las cookies firmadas viejas dejan de valer
            con.execute("ALTER TABLE usuarios ADD COLUMN sesion INTEGER NOT NULL DEFAULT 0")
        con.commit()  # sin transacción abierta: quien la necesite puede usar BEGIN IMMEDIATE
        yield con
        con.commit()
    finally:
        con.close()


def filas(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    with conexion() as con:
        return [dict(r) for r in con.execute(sql, params).fetchall()]


# ------------------------------------------------------------------ usuarios

def _hash(clave: str, sal: bytes) -> str:
    return hashlib.scrypt(clave.encode(), salt=sal, n=2 ** 14, r=8, p=1).hex()


# Sin espacios, comillas ni marcado: el email se muestra en varias páginas y viaja en encabezados de correo.
_EMAIL = re.compile(r"[^\s@\"'<>`\\]+@[^\s@\"'<>`\\]+\.[^\s@\"'<>`\\]+")


class InstalacionYaConfigurada(Exception):
    pass


def crear_usuario(email: str, nombre: str, clave: str, rol: str = "miembro", solo_si_no_hay: bool = False) -> int:
    """Crea un usuario. Con solo_si_no_hay=True el INSERT y la comprobación de que la tabla esté vacía son una sola
    sentencia: dos pedidos simultáneos al primer arranque no pueden crear dos administradores."""
    email = email.strip().lower()
    if len(clave) < 8:
        raise ValueError("La contraseña tiene que tener al menos 8 caracteres.")
    if not _EMAIL.fullmatch(email):
        raise ValueError("El email no es válido.")
    sal = secrets.token_bytes(16)
    valores = (email, nombre.strip() or email, f"scrypt${sal.hex()}${_hash(clave, sal)}", ahora(), rol)
    try:
        with conexion() as con:
            if solo_si_no_hay:
                cur = con.execute("INSERT INTO usuarios (email, nombre, clave, creado_en, rol) SELECT ?,?,?,?,? "
                                  "WHERE NOT EXISTS (SELECT 1 FROM usuarios)", valores)
                if cur.rowcount == 0:
                    raise InstalacionYaConfigurada()
            else:
                cur = con.execute("INSERT INTO usuarios (email, nombre, clave, creado_en, rol) VALUES (?,?,?,?,?)",
                                  valores)
            return int(cur.lastrowid)
    except sqlite3.IntegrityError as e:
        raise ValueError("Ya hay una cuenta con ese email.") from e


def verificar_usuario(email: str, clave: str) -> dict | None:
    fila = filas("SELECT * FROM usuarios WHERE email = ?", (email.strip().lower(),))
    if not fila:
        _hash(clave, b"x" * 16)  # mismo tiempo de respuesta exista o no el usuario
        return None
    _, sal, guardado = fila[0]["clave"].split("$")
    if hmac.compare_digest(_hash(clave, bytes.fromhex(sal)), guardado):
        return fila[0]
    return None


def usuario(id_usuario: int) -> dict | None:
    fila = filas("SELECT id, email, nombre, rol, sesion FROM usuarios WHERE id = ?", (id_usuario,))
    return fila[0] if fila else None


def hay_usuarios() -> bool:
    return bool(filas("SELECT 1 FROM usuarios LIMIT 1"))


def usuarios() -> list[dict]:
    return filas("SELECT id, email, nombre, rol, creado_en FROM usuarios ORDER BY id")


def cambiar_clave(id_usuario: int, clave: str) -> None:
    if len(clave) < 8:
        raise ValueError("La contraseña tiene que tener al menos 8 caracteres.")
    sal = secrets.token_bytes(16)
    with conexion() as con:
        # la contraseña nueva cierra todas las sesiones abiertas y anula los otros enlaces de restablecimiento
        con.execute("UPDATE usuarios SET clave = ?, sesion = sesion + 1 WHERE id = ?",
                    (f"scrypt${sal.hex()}${_hash(clave, sal)}", id_usuario))
        con.execute("UPDATE enlaces SET usado_en = ? WHERE tipo = 'restablecer' AND usuario_id = ? AND usado_en IS NULL",
                    (ahora(), id_usuario))


def cerrar_sesiones(id_usuario: int) -> None:
    """Invalida todas las cookies de sesión del usuario (las firmadas antes dejan de valer)."""
    with conexion() as con:
        con.execute("UPDATE usuarios SET sesion = sesion + 1 WHERE id = ?", (id_usuario,))


def eliminar_usuario(id_usuario: int) -> None:
    with conexion() as con:
        con.execute("BEGIN IMMEDIATE")  # el conteo de admins y el borrado, sin otro borrado en el medio
        admins = con.execute("SELECT COUNT(*) FROM usuarios WHERE rol = 'admin' AND id != ?", (id_usuario,)).fetchone()[0]
        if admins == 0:
            raise ValueError("No se puede eliminar al único administrador.")
        fila = con.execute("SELECT email FROM usuarios WHERE id = ?", (id_usuario,)).fetchone()
        con.execute("UPDATE negocios SET usuario_id = (SELECT MIN(id) FROM usuarios WHERE rol = 'admin' AND id != ?) "
                    "WHERE usuario_id = ?", (id_usuario, id_usuario))
        # las invitaciones y enlaces pendientes de esa persona dejan de servir para volver a entrar
        con.execute("UPDATE enlaces SET usado_en = ? WHERE usado_en IS NULL AND (usuario_id = ? OR email = ?)",
                    (ahora(), id_usuario, fila["email"] if fila else ""))
        con.execute("DELETE FROM usuarios WHERE id = ?", (id_usuario,))


# ------------------------------------------------------------------ enlaces de un solo uso

def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def crear_enlace(tipo: str, horas: int, email: str = "", usuario_id: int | None = None, rol: str = "miembro") -> str:
    from datetime import timedelta
    token = secrets.token_urlsafe(32)
    vence = (datetime.now(timezone.utc) + timedelta(hours=horas)).isoformat(timespec="seconds")
    with conexion() as con:
        con.execute("INSERT INTO enlaces (hash, tipo, email, usuario_id, rol, vence_en) VALUES (?,?,?,?,?,?)",
                    (_sha(token), tipo, email.strip().lower(), usuario_id, rol, vence))
    return token


def leer_enlace(token: str, tipo: str) -> dict | None:
    fila = filas("SELECT * FROM enlaces WHERE hash = ? AND tipo = ? AND usado_en IS NULL", (_sha(token), tipo))
    if not fila or datetime.fromisoformat(fila[0]["vence_en"]) < datetime.now(timezone.utc):
        return None
    return fila[0]


def usar_enlace(token: str) -> None:
    with conexion() as con:
        con.execute("UPDATE enlaces SET usado_en = ? WHERE hash = ?", (ahora(), _sha(token)))


def invitaciones_pendientes() -> list[dict]:
    """El hash identifica la invitación para cancelarla; no sirve para aceptarla (eso pide el token)."""
    return [f for f in filas("SELECT hash, email, rol, vence_en FROM enlaces "
                             "WHERE tipo = 'invitacion' AND usado_en IS NULL")
            if datetime.fromisoformat(f["vence_en"]) > datetime.now(timezone.utc)]


def cancelar_invitacion(hash_enlace: str) -> bool:
    with conexion() as con:
        cur = con.execute("UPDATE enlaces SET usado_en = ? WHERE hash = ? AND tipo = 'invitacion' AND usado_en IS NULL",
                          (ahora(), hash_enlace))
        return cur.rowcount > 0


# ------------------------------------------------------------------ negocios

def asignar_negocio(slug: str, id_usuario: int) -> None:
    with conexion() as con:
        con.execute("INSERT INTO negocios (slug, usuario_id, creado_en) VALUES (?,?,?)", (slug, id_usuario, ahora()))


def negocios_de(id_usuario: int) -> list[str]:
    return [f["slug"] for f in filas("SELECT slug FROM negocios WHERE usuario_id = ? ORDER BY creado_en", (id_usuario,))]


def es_duenio(slug: str, id_usuario: int) -> bool:
    return bool(filas("SELECT 1 FROM negocios WHERE slug = ? AND usuario_id = ?", (slug, id_usuario)))


def puede_ver(slug: str, id_usuario: int, ver_todo: bool) -> bool:
    """El admin ve todos los negocios; cada usuario común, solo los suyos."""
    if ver_todo:
        return bool(filas("SELECT 1 FROM negocios WHERE slug = ?", (slug,)))
    return es_duenio(slug, id_usuario)


def negocios_visibles(id_usuario: int, ver_todo: bool) -> list[str]:
    if ver_todo:
        return [f["slug"] for f in filas("SELECT slug FROM negocios ORDER BY creado_en")]
    return negocios_de(id_usuario)


def todos_los_negocios() -> list[str]:
    return [f["slug"] for f in filas("SELECT slug FROM negocios")]


# ------------------------------------------------------------------ trabajos

MAX_PENDIENTES_POR_NEGOCIO = 5


class ColaLlena(Exception):
    def __init__(self, negocio: str):
        super().__init__(negocio)
        self.negocio = negocio


def encolar(negocio: str, tipo: str, **parametros: Any) -> int:
    """Encola un trabajo. Un negocio no puede tener más de MAX_PENDIENTES_POR_NEGOCIO esperando: la cola es una sola
    para toda la instalación y un negocio no puede dejar a los demás sin turno."""
    with conexion() as con:
        con.execute("BEGIN IMMEDIATE")
        pendientes = con.execute("SELECT COUNT(*) FROM trabajos WHERE negocio = ? AND estado = 'pendiente'",
                                 (negocio,)).fetchone()[0]
        if pendientes >= MAX_PENDIENTES_POR_NEGOCIO:
            raise ColaLlena(negocio)
        cur = con.execute("INSERT INTO trabajos (negocio, tipo, parametros, estado, creado_en) VALUES (?,?,?,?,?)",
                          (negocio, tipo, json.dumps(parametros, ensure_ascii=False), "pendiente", ahora()))
        return int(cur.lastrowid)


def tomar_siguiente() -> dict | None:
    with conexion() as con:
        fila = con.execute("SELECT * FROM trabajos WHERE estado = 'pendiente' ORDER BY id LIMIT 1").fetchone()
        if not fila:
            return None
        con.execute("UPDATE trabajos SET estado = 'corriendo' WHERE id = ?", (fila["id"],))
        return dict(fila)


def progreso(id_trabajo: int, linea: str) -> None:
    with conexion() as con:
        con.execute("UPDATE trabajos SET progreso = progreso || ? WHERE id = ?", (linea.strip() + "\n", id_trabajo))


def terminar(id_trabajo: int, estado: str, resultado: str) -> None:
    with conexion() as con:
        con.execute("UPDATE trabajos SET estado = ?, resultado = ?, terminado_en = ? WHERE id = ?",
                    (estado, resultado, ahora(), id_trabajo))


def trabajos_de(negocio: str, limite: int = 10) -> list[dict]:
    return filas("SELECT * FROM trabajos WHERE negocio = ? ORDER BY id DESC LIMIT ?", (negocio, limite))


def activos(negocio: str) -> list[dict]:
    return filas("SELECT * FROM trabajos WHERE negocio = ? AND estado IN ('pendiente','corriendo') ORDER BY id",
                 (negocio,))


def ultimo(negocio: str, tipo: str) -> dict | None:
    fila = filas("SELECT * FROM trabajos WHERE negocio = ? AND tipo = ? ORDER BY id DESC LIMIT 1", (negocio, tipo))
    return fila[0] if fila else None


def reiniciar_interrumpidos() -> None:
    """Al arrancar, los trabajos que quedaron 'corriendo' se marcan con error (el proceso se cortó)."""
    with conexion() as con:
        con.execute("UPDATE trabajos SET estado = 'error', resultado = 'Interrumpido: el servidor se reinició.', "
                    "terminado_en = ? WHERE estado = 'corriendo'", (ahora(),))
