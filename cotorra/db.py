"""Persistencia en SQLite: publicaciones, métricas y promociones."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from .config import CONFIG

ESQUEMA = """
CREATE TABLE IF NOT EXISTS publicaciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plataforma TEXT NOT NULL,            -- instagram | tiktok
    tipo TEXT NOT NULL,                  -- imagen | carrusel | reel | historia | video | fotos | nota
    id_externo TEXT,                     -- id del post en la plataforma
    enlace TEXT,
    texto TEXT,
    carpeta_origen TEXT,
    estado TEXT NOT NULL,                -- publicado | prueba | manual_pendiente | error
    detalle TEXT,
    creado_en TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_pub_externo ON publicaciones(plataforma, id_externo);

CREATE TABLE IF NOT EXISTS metricas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plataforma TEXT NOT NULL,
    id_externo TEXT NOT NULL,
    tipo TEXT,
    publicado_en TEXT,
    alcance INTEGER, vistas INTEGER, likes INTEGER, comentarios INTEGER,
    compartidos INTEGER, guardados INTEGER,
    texto TEXT, enlace TEXT,
    medido_en TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_met_post ON metricas(plataforma, id_externo, medido_en);

CREATE TABLE IF NOT EXISTS cuenta (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plataforma TEXT NOT NULL,
    seguidores INTEGER,
    medido_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bitacora (     -- resultados que reporta el dueño (ventas, consultas, etc.)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    texto TEXT NOT NULL,
    ventas INTEGER,                       -- cantidad de ventas atribuibles a redes, si la dio
    consultas INTEGER,                    -- DMs / consultas recibidas, si la dio
    creado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS uso_ia (       -- consumo de cada llamada al modelo de IA
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    proveedor TEXT NOT NULL,
    modelo TEXT NOT NULL,
    tarea TEXT NOT NULL,                  -- estrategia | guiones | agente | vision | ...
    tokens_entrada INTEGER NOT NULL,
    tokens_salida INTEGER NOT NULL,
    costo_usd REAL,                       -- estimado con la tabla de precios de cotorra/ia.py
    creado_en TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS promociones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plataforma TEXT NOT NULL,
    id_externo TEXT NOT NULL,
    presupuesto_diario REAL NOT NULL,
    dias INTEGER NOT NULL,
    objetivo TEXT,
    motivo TEXT,
    estado TEXT NOT NULL,                -- propuesta | activa | rechazada | error | finalizada
    ids_anuncio TEXT,                    -- JSON con ids de campaña / grupo / anuncio
    detalle TEXT,
    creado_en TEXT NOT NULL,
    actualizado_en TEXT NOT NULL
);
"""


def ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def conexion() -> Iterator[sqlite3.Connection]:
    CONFIG.ruta_db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(CONFIG.ruta_db)
    con.row_factory = sqlite3.Row
    try:
        con.executescript(ESQUEMA)
        _migrar(con)
        yield con
        con.commit()
    finally:
        con.close()


def _migrar(con: sqlite3.Connection) -> None:
    """Agrega columnas nuevas a bases creadas con versiones anteriores."""
    existentes = {r[1] for r in con.execute("PRAGMA table_info(metricas)")}
    for columna in ("seguidores_nuevos", "visitas_perfil"):
        if columna not in existentes:
            con.execute(f"ALTER TABLE metricas ADD COLUMN {columna} INTEGER")


def filas(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    with conexion() as con:
        return [dict(r) for r in con.execute(sql, params).fetchall()]


def registrar_publicacion(**datos: Any) -> int:
    datos.setdefault("creado_en", ahora())
    columnas = ", ".join(datos)
    marcas = ", ".join("?" for _ in datos)
    with conexion() as con:
        cur = con.execute(f"INSERT OR REPLACE INTO publicaciones ({columnas}) VALUES ({marcas})", tuple(datos.values()))
        return int(cur.lastrowid)


def guardar_metricas(lista: list[dict[str, Any]]) -> int:
    momento = ahora()
    with conexion() as con:
        for m in lista:
            con.execute(
                """INSERT INTO metricas (plataforma, id_externo, tipo, publicado_en, alcance, vistas, likes,
                   comentarios, compartidos, guardados, texto, enlace, medido_en, seguidores_nuevos, visitas_perfil)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    m["plataforma"], m["id_externo"], m.get("tipo"), m.get("publicado_en"),
                    m.get("alcance"), m.get("vistas"), m.get("likes"), m.get("comentarios"),
                    m.get("compartidos"), m.get("guardados"), (m.get("texto") or "")[:500],
                    m.get("enlace"), momento, m.get("seguidores_nuevos"), m.get("visitas_perfil"),
                ),
            )
    return len(lista)


def guardar_seguidores(plataforma: str, seguidores: int | None) -> None:
    if seguidores is None:
        return
    with conexion() as con:
        con.execute("INSERT INTO cuenta (plataforma, seguidores, medido_en) VALUES (?,?,?)",
                    (plataforma, seguidores, ahora()))


def registrar_resultado(texto: str, ventas: int | None = None, consultas: int | None = None) -> int:
    with conexion() as con:
        cur = con.execute("INSERT INTO bitacora (texto, ventas, consultas, creado_en) VALUES (?,?,?,?)",
                          (texto, ventas, consultas, ahora()))
        return int(cur.lastrowid)


def ultimas_metricas() -> list[dict[str, Any]]:
    """La medición más reciente de cada post."""
    return filas(
        """SELECT m.* FROM metricas m
           JOIN (SELECT plataforma, id_externo, MAX(medido_en) AS ult FROM metricas
                 GROUP BY plataforma, id_externo) u
           ON m.plataforma = u.plataforma AND m.id_externo = u.id_externo AND m.medido_en = u.ult"""
    )


def crear_promocion(**datos: Any) -> int:
    datos.setdefault("creado_en", ahora())
    datos.setdefault("actualizado_en", datos["creado_en"])
    columnas = ", ".join(datos)
    marcas = ", ".join("?" for _ in datos)
    with conexion() as con:
        cur = con.execute(f"INSERT INTO promociones ({columnas}) VALUES ({marcas})", tuple(datos.values()))
        return int(cur.lastrowid)


def actualizar_promocion(id_promo: int, **datos: Any) -> None:
    datos["actualizado_en"] = ahora()
    if "ids_anuncio" in datos and not isinstance(datos["ids_anuncio"], str):
        datos["ids_anuncio"] = json.dumps(datos["ids_anuncio"])
    sets = ", ".join(f"{k} = ?" for k in datos)
    with conexion() as con:
        con.execute(f"UPDATE promociones SET {sets} WHERE id = ?", (*datos.values(), id_promo))


def gasto_comprometido_mes() -> float:
    """Presupuesto total comprometido por promociones activas creadas este mes."""
    mes = datetime.now(timezone.utc).strftime("%Y-%m")
    fila = filas(
        "SELECT COALESCE(SUM(presupuesto_diario * dias), 0) AS total FROM promociones "
        "WHERE estado IN ('activa', 'finalizada') AND substr(creado_en, 1, 7) = ?",
        (mes,),
    )
    return float(fila[0]["total"])


def registrar_uso(proveedor: str, modelo: str, tarea: str, entrada: int, salida: int, costo: float | None) -> None:
    with conexion() as con:
        con.execute("INSERT INTO uso_ia (proveedor, modelo, tarea, tokens_entrada, tokens_salida, costo_usd, creado_en) "
                    "VALUES (?,?,?,?,?,?,?)", (proveedor, modelo, tarea, entrada, salida, costo, ahora()))


def uso_del_mes() -> dict:
    """Consumo de IA del mes calendario en curso: totales y detalle por modelo y tarea."""
    mes = datetime.now(timezone.utc).strftime("%Y-%m")
    detalle = filas("SELECT modelo, tarea, COUNT(*) AS llamadas, SUM(tokens_entrada) AS entrada, "
                    "SUM(tokens_salida) AS salida, SUM(COALESCE(costo_usd, 0)) AS costo FROM uso_ia "
                    "WHERE substr(creado_en, 1, 7) = ? GROUP BY modelo, tarea ORDER BY costo DESC", (mes,))
    return {"mes": mes, "llamadas": sum(f["llamadas"] for f in detalle),
            "tokens_entrada": sum(f["entrada"] or 0 for f in detalle),
            "tokens_salida": sum(f["salida"] or 0 for f in detalle),
            "costo_usd": round(sum(f["costo"] or 0 for f in detalle), 4), "detalle": detalle}
