"""Aplicación web de Cotorra (FastAPI + plantillas Jinja2).

Arrancar:  python -m cotorra web        → http://127.0.0.1:8000
"""
from __future__ import annotations

import math
import secrets
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

from .. import (__version__, analitica, audio, biblioteca, config, contenido, correo, creativo, db, hosting, musica, negocios,
               oauth, productos, promocion, video)
from ..config import CARPETA_NEGOCIOS, CONFIG, RAIZ
from ..secretos import clave_app, guardar_en_env, leer_env
from . import datos, limites, trabajador

AQUI = Path(__file__).parent
plantillas = Jinja2Templates(directory=AQUI / "plantillas")
plantillas.env.filters["etapa"] = lambda e: {"descubrimiento": "Descubrimiento", "confianza": "Confianza",
                                             "conversion": "Conversión"}.get(e or "", e or "")


def registro_abierto() -> bool:
    """False (por defecto) = instalación privada de un cliente: sin registro público, el admin invita al equipo."""
    return oauth.ajuste("COTORRA_REGISTRO_ABIERTO").lower() == "true"


@asynccontextmanager
async def _vida(_: FastAPI):
    avisar_codigo_configuracion()
    trabajador.iniciar()
    yield
    trabajador.detener()


app = FastAPI(title="Cotorra", lifespan=_vida, docs_url=None, redoc_url=None)
app.add_middleware(SessionMiddleware, secret_key=clave_app(), same_site="lax", max_age=60 * 60 * 24 * 14,
                   https_only=oauth.ajuste("COTORRA_HTTPS").lower() == "true")
app.mount("/static", StaticFiles(directory=AQUI / "static"), name="static")


# ------------------------------------------------------------------ utilidades de sesión

class Redirigir(Exception):
    def __init__(self, url: str):
        self.url = url


@app.exception_handler(Redirigir)
async def _redirigir(_: Request, exc: Redirigir):
    return RedirectResponse(exc.url, status_code=303)


@app.exception_handler(datos.ColaLlena)
async def _cola_llena(request: Request, exc: datos.ColaLlena):
    _avisar(request, f"Cotorra ya tiene {datos.MAX_PENDIENTES_POR_NEGOCIO} tareas esperando para este negocio. "
                     "Esperá a que termine alguna y volvé a pedirlo.", "error")
    return RedirectResponse(f"/n/{exc.negocio}", status_code=303)


def _csrf(request: Request) -> str:
    if "csrf" not in request.session:
        request.session["csrf"] = secrets.token_urlsafe(24)
    return request.session["csrf"]


def _verificar_csrf(request: Request, token: str) -> None:
    if not token or not secrets.compare_digest(token, request.session.get("csrf", "")):
        raise HTTPException(400, "Formulario vencido. Volvé atrás y recargá la página.")


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def _avisar(request: Request, texto: str, tipo: str = "ok") -> None:
    request.session["aviso"] = {"texto": texto, "tipo": tipo}


def _iniciar_sesion(request: Request, u: dict) -> None:
    request.session.clear()
    request.session["usuario_id"] = u["id"]
    request.session["sesion"] = u.get("sesion", 0)


def _usuario(request: Request) -> dict:
    id_usuario = request.session.get("usuario_id")
    u = datos.usuario(id_usuario) if id_usuario else None
    # la cookie es firmada y sin estado: la generación de sesión permite cerrarla desde el servidor
    if not u or request.session.get("sesion", 0) != u["sesion"]:
        request.session.clear()
        raise Redirigir("/ingresar")
    return u


def _negocio(request: Request, slug: str) -> dict:
    """Verifica que el negocio sea del usuario y lo activa en el contexto de esta solicitud."""
    u = _usuario(request)
    if not datos.puede_ver(slug, u["id"], u.get("rol") == "admin"):
        raise HTTPException(404, "Negocio no encontrado")
    config.activar(slug)
    for carpeta in ("pendiente", "publicado", "error", "descartado"):
        CONFIG.carpeta(carpeta)
    return u


def _render(request: Request, plantilla: str, **ctx):
    ctx.setdefault("usuario", None)
    ctx["registro_abierto"] = registro_abierto()
    ctx["csrf"] = _csrf(request)
    ctx["aviso"] = request.session.pop("aviso", None)
    return plantillas.TemplateResponse(request, plantilla, ctx)


def _ctx_negocio(slug: str, seccion: str) -> dict:
    perfil = negocios.cargar_perfil(slug)
    return {"slug": slug, "perfil": perfil, "estrategia": negocios.cargar_estrategia(slug), "seccion": seccion,
            "trabajos_activos": datos.activos(slug), "cfg": CONFIG, "nombres_objetivo": negocios.NOMBRES_OBJETIVO,
            "por_aprobar_total": sum(1 for p in contenido.cola() if p.espera_aprobacion),
            "estilos": video.ESTILOS, "musicas": musica.NOMBRES}


# ------------------------------------------------------------------ públicas

@app.get("/")
def inicio(request: Request):
    if not datos.hay_usuarios():
        return RedirectResponse("/configuracion", 303)
    if request.session.get("usuario_id"):
        return RedirectResponse("/panel", 303)
    if not registro_abierto():
        return RedirectResponse("/ingresar", 303)
    return _render(request, "landing.html")


LEGAL_ACTUALIZADO = "14 de diciembre de 2026"


def _legal(request: Request, pagina: str):
    """Páginas públicas que piden Meta, TikTok y Google para aprobar las apps. Los datos del responsable salen del .env."""
    sitio = oauth.url_publica() or str(request.base_url).rstrip("/")
    legal = {
        "responsable": oauth.ajuste("COTORRA_LEGAL_RESPONSABLE") or "el responsable de esta instalación",
        "contacto": oauth.ajuste("COTORRA_LEGAL_CONTACTO") or "[email de contacto]",
        "pais": oauth.ajuste("COTORRA_LEGAL_PAIS") or "Argentina",
        "sitio": sitio.split("://")[-1],
        "fecha": LEGAL_ACTUALIZADO,
    }
    usuario = datos.usuario(request.session["usuario_id"]) if request.session.get("usuario_id") else None
    return _render(request, "legal.html", pagina=pagina, legal=legal, usuario=usuario)


@app.get("/terminos")
def terminos(request: Request):
    return _legal(request, "terminos")


@app.get("/privacidad")
def privacidad(request: Request):
    return _legal(request, "privacidad")


@app.get("/eliminar-datos")
def eliminar_datos(request: Request):
    return _legal(request, "eliminar")


ARCHIVO_TOKEN_CONFIGURACION = RAIZ / "datos" / "codigo_configuracion.txt"


def _token_configuracion(borrar: bool = False) -> str:
    """Código que pide el primer arranque para crear el administrador.

    Sin él, quien llegara primero a una instalación recién publicada se quedaba con el rol de administrador.
    Sale de COTORRA_CODIGO_CONFIGURACION o se genera en datos/ y se muestra en el registro del servidor.
    """
    if borrar:
        ARCHIVO_TOKEN_CONFIGURACION.unlink(missing_ok=True)
        return ""
    valor = oauth.ajuste("COTORRA_CODIGO_CONFIGURACION")
    if valor:
        return valor
    if not ARCHIVO_TOKEN_CONFIGURACION.exists():
        ARCHIVO_TOKEN_CONFIGURACION.parent.mkdir(parents=True, exist_ok=True)
        ARCHIVO_TOKEN_CONFIGURACION.write_text(secrets.token_urlsafe(12), encoding="utf-8")
    return ARCHIVO_TOKEN_CONFIGURACION.read_text(encoding="utf-8").strip()


def avisar_codigo_configuracion() -> None:
    if not datos.hay_usuarios():
        print(f"\n  Instalación sin administrador. Para crearlo, abrí /configuracion e ingresá este código: "
              f"{_token_configuracion()}\n", flush=True)


@app.get("/configuracion")
def configuracion_form(request: Request):
    if datos.hay_usuarios():
        return RedirectResponse("/ingresar", 303)
    return _render(request, "acceso.html", modo="configuracion")


@app.post("/configuracion")
def configuracion(request: Request, nombre: str = Form(""), email: str = Form(...), clave: str = Form(...),
                  codigo: str = Form(""), csrf: str = Form("")):
    """Primer arranque de una instalación: crea el administrador. Después esta ruta queda cerrada."""
    _verificar_csrf(request, csrf)
    if datos.hay_usuarios():
        raise HTTPException(404)
    if not limites.permitido(f"configuracion:{_ip(request)}", 10, 15 * 60):
        _avisar(request, "Demasiados intentos. Esperá 15 minutos.", "error")
        return RedirectResponse("/configuracion", 303)
    if not secrets.compare_digest(codigo.strip().encode(), _token_configuracion().encode()):
        limites.registrar(f"configuracion:{_ip(request)}")
        _avisar(request, "El código no es correcto. Está en el registro (logs) del servidor.", "error")
        return RedirectResponse("/configuracion", 303)
    try:
        id_usuario = datos.crear_usuario(email, nombre, clave, rol="admin", solo_si_no_hay=True)
    except datos.InstalacionYaConfigurada:
        raise HTTPException(404)
    except ValueError as e:
        _avisar(request, str(e), "error")
        return RedirectResponse("/configuracion", 303)
    _token_configuracion(borrar=True)
    _iniciar_sesion(request, datos.usuario(id_usuario))
    return RedirectResponse("/negocios/nuevo", 303)


@app.get("/registro")
def registro_form(request: Request):
    if not registro_abierto():
        raise HTTPException(404)
    return _render(request, "acceso.html", modo="registro")


@app.post("/registro")
def registro(request: Request, nombre: str = Form(""), email: str = Form(...), clave: str = Form(...),
             csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    if not registro_abierto():
        raise HTTPException(404)
    try:
        id_usuario = datos.crear_usuario(email, nombre, clave)
    except ValueError as e:
        _avisar(request, str(e), "error")
        return RedirectResponse("/registro", 303)
    _iniciar_sesion(request, datos.usuario(id_usuario))
    return RedirectResponse("/negocios/nuevo", 303)


@app.get("/ingresar")
def ingresar_form(request: Request):
    return _render(request, "acceso.html", modo="ingresar")


@app.post("/ingresar")
def ingresar(request: Request, email: str = Form(...), clave: str = Form(...), csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    email = email.strip().lower()
    claves = (f"login:{email}", f"login-ip:{_ip(request)}")
    if not limites.permitido(claves[0], 8, 15 * 60) or not limites.permitido(claves[1], 30, 15 * 60):
        _avisar(request, "Demasiados intentos. Esperá 15 minutos y probá de nuevo.", "error")
        return RedirectResponse("/ingresar", 303)
    u = datos.verificar_usuario(email, clave)
    if not u:
        for clave_limite in claves:
            limites.registrar(clave_limite)
        _avisar(request, "Email o contraseña incorrectos.", "error")
        return RedirectResponse("/ingresar", 303)
    limites.limpiar(claves[0])
    _iniciar_sesion(request, u)
    return RedirectResponse("/panel", 303)


@app.post("/salir")
def salir(request: Request, csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    id_usuario = request.session.get("usuario_id")
    if id_usuario:
        datos.cerrar_sesiones(id_usuario)  # una copia de la cookie tampoco sirve más
    request.session.clear()
    return RedirectResponse("/", 303)


# ------------------------------------------------------------------ panel y alta de negocio

@app.get("/panel")
def panel(request: Request):
    u = _usuario(request)
    lista = []
    for slug in datos.negocios_visibles(u["id"], u.get("rol") == "admin"):
        try:
            r = negocios.resumen(slug)
        except FileNotFoundError:
            continue
        r["trabajando"] = bool(datos.activos(slug))
        lista.append(r)
    if not lista:
        return RedirectResponse("/negocios/nuevo", 303)
    return _render(request, "panel.html", usuario=u, negocios=lista)


@app.get("/negocios/nuevo")
def nuevo_form(request: Request):
    return _render(request, "nuevo.html", usuario=_usuario(request))


@app.post("/negocios/nuevo")
def nuevo(request: Request, nombre: str = Form(...), nicho: str = Form(...), descripcion: str = Form(""),
          ubicacion: str = Form(""), usuario_instagram: str = Form(""), usuario_tiktok: str = Form(""),
          publico: str = Form(""), tono: str = Form(""), colores: str = Form(""), notas: str = Form(""),
          problema: str = Form("ambos"), situacion: str = Form(""), csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    u = _usuario(request)
    objetivos = {"alcance": ["alcance"], "ventas": ["ventas"]}.get(problema, ["alcance", "ventas"])
    perfil = negocios.Perfil(nombre=nombre.strip(), nicho=nicho.strip(), descripcion=descripcion, ubicacion=ubicacion,
                             usuario_instagram=usuario_instagram, usuario_tiktok=usuario_tiktok, publico=publico,
                             tono=tono, colores=colores, notas=notas, objetivos=objetivos, situacion=situacion)
    slug = negocios.registrar(perfil)
    datos.asignar_negocio(slug, u["id"])
    datos.encolar(slug, "estrategia")
    return RedirectResponse(f"/n/{slug}", 303)


# ------------------------------------------------------------------ negocio: inicio

@app.get("/n/{slug}")
def negocio_inicio(request: Request, slug: str):
    u = _negocio(request, slug)
    ctx = _ctx_negocio(slug, "inicio")
    cola = contenido.cola()
    ctx.update(
        usuario=u,
        diagnostico=analitica.diagnostico(),
        por_aprobar=[p for p in cola if p.espera_aprobacion],
        programadas=sorted([p for p in cola if p.fecha and not p.espera_aprobacion], key=lambda p: p.fecha)[:5],
        promos_pendientes=len(promocion.listar("propuesta")),
        historial=datos.trabajos_de(slug, 6),
        fotos_propias=len(biblioteca.propias()),
    )
    return _render(request, "negocio/inicio.html", **ctx)


@app.post("/n/{slug}/trabajo/{tipo}")
def lanzar_trabajo(request: Request, slug: str, tipo: str, csrf: str = Form(""), cantidad: int = Form(3),
                   tema: str = Form(""), formato: str = Form("video"), comentario: str = Form(""),
                   problema: str = Form(""), situacion: str = Form(""), volver: str = Form(""),
                   estilo: str = Form("")):
    _verificar_csrf(request, csrf)
    _negocio(request, slug)
    if tipo not in {"crear", "ciclo", "revisar", "objetivo", "metricas", "estrategia"}:
        raise HTTPException(400)
    parametros: dict = {}
    if tipo == "crear":
        parametros = {"cantidad": max(1, min(5, cantidad)), "tema": tema.strip(),
                      "formato": formato if formato in creativo.FORMATOS else "video",
                      "estilo": estilo if (estilo in video.ESTILOS or estilo == "auto") else ""}
    elif tipo == "revisar":
        parametros = {"comentario": comentario.strip()}
    elif tipo == "objetivo":
        parametros = {"objetivos": {"alcance": ["alcance"], "ventas": ["ventas"]}.get(problema, ["alcance", "ventas"]),
                      "situacion": situacion.strip()}
    datos.encolar(slug, tipo, **parametros)
    _avisar(request, "Listo, Cotorra está trabajando en eso. Podés seguir navegando.")
    destino = volver if volver.startswith(f"/n/{slug}") else f"/n/{slug}"
    return RedirectResponse(destino, 303)


@app.get("/n/{slug}/trabajos")
def estado_trabajos(request: Request, slug: str):
    _negocio(request, slug)
    return JSONResponse([{k: t[k] for k in ("id", "tipo", "estado", "progreso", "resultado")}
                         for t in datos.trabajos_de(slug, 5)])


# ------------------------------------------------------------------ estrategia

@app.get("/n/{slug}/estrategia")
def estrategia(request: Request, slug: str):
    u = _negocio(request, slug)
    ctx = _ctx_negocio(slug, "estrategia")
    historial_dir = negocios.carpeta(slug) / "historial_estrategia"
    versiones = []
    if historial_dir.exists():
        import json
        for archivo in sorted(historial_dir.glob("*.json"), reverse=True)[:10]:
            datos_v = json.loads(archivo.read_text(encoding="utf-8"))
            versiones.append({"fecha": archivo.stem, "motivo": datos_v.get("motivo", "")})
    ctx.update(usuario=u, versiones=versiones)
    return _render(request, "negocio/estrategia.html", **ctx)


# ------------------------------------------------------------------ contenido

@app.get("/n/{slug}/contenido")
def ver_contenido(request: Request, slug: str):
    u = _negocio(request, slug)
    ctx = _ctx_negocio(slug, "contenido")
    cola = contenido.cola()
    ctx.update(usuario=u,
               por_aprobar=[p for p in cola if p.espera_aprobacion],
               en_cola=sorted([p for p in cola if not p.espera_aprobacion], key=lambda p: p.fecha or "9999"),
               publicadas=contenido.publicadas(12),
               historial=db.filas("SELECT carpeta_origen, plataforma, estado, enlace FROM publicaciones"))
    return _render(request, "negocio/contenido.html", **ctx)


def _nombre_valido(nombre: str) -> str:
    if not nombre or "/" in nombre or "\\" in nombre or ".." in nombre:
        raise HTTPException(400)
    return nombre


@app.post("/n/{slug}/contenido/{nombre}/{accion}")
def accion_contenido(request: Request, slug: str, nombre: str, accion: str, csrf: str = Form(""),
                     texto_instagram: str = Form(""), texto_tiktok: str = Form(""), fecha: str = Form("")):
    _verificar_csrf(request, csrf)
    _negocio(request, slug)
    nombre = _nombre_valido(nombre)
    try:
        if accion == "aprobar":
            contenido.actualizar(nombre, aprobado=True)
            _avisar(request, "Aprobado: se publica en su horario.")
        elif accion == "guardar":
            contenido.actualizar(nombre, texto_instagram=texto_instagram.strip(), texto_tiktok=texto_tiktok.strip(),
                                 fecha=fecha.strip() or None)
            _avisar(request, "Cambios guardados.")
        elif accion == "descartar":
            contenido.descartar(nombre)
            _avisar(request, "Pieza descartada.")
        elif accion == "revisar":
            contenido.buscar(nombre)  # que exista
            datos.encolar(slug, "revisar_pieza", pieza=nombre)
            _avisar(request, "Cotorra está revisando la pieza; en un minuto ves el resultado acá.")
        else:
            raise HTTPException(400)
    except FileNotFoundError:
        _avisar(request, "Esa pieza ya no está en la cola.", "error")
    return RedirectResponse(f"/n/{slug}/contenido", 303)


@app.get("/n/{slug}/archivo/{carpeta}/{nombre}/{archivo}")
def archivo(request: Request, slug: str, carpeta: str, nombre: str, archivo: str):
    _negocio(request, slug)
    if carpeta not in {"pendiente", "publicado"}:
        raise HTTPException(404)
    ruta = (CONFIG.carpeta_contenido / carpeta / _nombre_valido(nombre) / _nombre_valido(archivo)).resolve()
    if not ruta.is_relative_to(CONFIG.carpeta_contenido.resolve()) or not ruta.is_file():
        raise HTTPException(404)
    return FileResponse(ruta)


# ------------------------------------------------------------------ resultados

@app.get("/n/{slug}/resultados")
def resultados(request: Request, slug: str):
    u = _negocio(request, slug)
    ctx = _ctx_negocio(slug, "resultados")
    ctx.update(usuario=u, diagnostico=analitica.diagnostico(), ranking=analitica.ranking(10),
               bitacora=db.filas("SELECT * FROM bitacora ORDER BY id DESC LIMIT 20"))
    return _render(request, "negocio/resultados.html", **ctx)


@app.post("/n/{slug}/resultados")
def cargar_resultado(request: Request, slug: str, texto: str = Form(...), ventas: str = Form(""),
                     consultas: str = Form(""), csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    _negocio(request, slug)
    a_int = lambda v: int(v) if v.strip().isdigit() else None  # noqa: E731
    db.registrar_resultado(texto.strip(), a_int(ventas), a_int(consultas))
    _avisar(request, "Resultado guardado. Cotorra lo usa en la próxima revisión de la estrategia.")
    return RedirectResponse(f"/n/{slug}/resultados", 303)


# ------------------------------------------------------------------ promociones

@app.get("/n/{slug}/promociones")
def promociones(request: Request, slug: str):
    u = _negocio(request, slug)
    ctx = _ctx_negocio(slug, "promociones")
    ctx.update(usuario=u, promociones=promocion.listar(), comprometido=db.gasto_comprometido_mes())
    return _render(request, "negocio/promociones.html", **ctx)


@app.post("/n/{slug}/promociones/{id_promo}/{accion}")
def accion_promocion(request: Request, slug: str, id_promo: int, accion: str, csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    _negocio(request, slug)
    try:
        if accion == "aprobar":
            promocion.lanzar(id_promo)
            _avisar(request, "Promoción lanzada." + (" (modo prueba: sin gasto real)" if CONFIG.modo_prueba else ""))
        elif accion == "rechazar":
            promocion.rechazar(id_promo)
            _avisar(request, "Promoción rechazada.")
        else:
            raise HTTPException(400)
    except promocion.ErrorPromocion as e:
        _avisar(request, str(e), "error")
    return RedirectResponse(f"/n/{slug}/promociones", 303)


# ------------------------------------------------------------------ ajustes

SECRETOS = {"IG_ACCESS_TOKEN", "TIKTOK_ACCESS_TOKEN", "META_ADS_TOKEN", "TIKTOK_ADS_TOKEN"}
CAMPOS_AJUSTES = [
    "IG_USER_ID", "IG_ACCESS_TOKEN", "COTORRA_URL_BASE_PUBLICA", "TIKTOK_ACCESS_TOKEN", "TIKTOK_PRIVACIDAD",
    "META_AD_ACCOUNT_ID", "META_PAGE_ID", "META_ADS_TOKEN", "META_PAIS_OBJETIVO",
    "TIKTOK_ADS_TOKEN", "TIKTOK_ADVERTISER_ID", "TIKTOK_IDENTITY_ID", "TIKTOK_LOCATION_IDS",
    "PROMO_MODO", "PROMO_PRESUPUESTO_DIARIO_MAX", "PROMO_DIAS_MAX", "PROMO_GASTO_MENSUAL_MAX",
    "COTORRA_CADA_MINUTOS", "COTORRA_ESTILO_VIDEO", "COTORRA_MUSICA", "COTORRA_VOZ", "ELEVENLABS_VOZ",
    "YOUTUBE_PRIVACIDAD",
]
# Campos numéricos del formulario: (mínimo, nombre para el aviso). Un texto ahí rompía la configuración del negocio.
NUMEROS_AJUSTES = {
    "COTORRA_CADA_MINUTOS": (15, "Minutos entre ciclos automáticos"),
    "PROMO_PRESUPUESTO_DIARIO_MAX": (0, "Máximo por día"),
    "PROMO_DIAS_MAX": (1, "Máximo de días"),
    "PROMO_GASTO_MENSUAL_MAX": (0, "Máximo por mes"),
}
INTERRUPTORES = ["COTORRA_AUTOPILOTO", "COTORRA_APROBACION_MANUAL", "COTORRA_PUBLICAR_DE_VERDAD", "COTORRA_SUBTITULOS"]


@app.get("/n/{slug}/ajustes")
def ajustes(request: Request, slug: str):
    u = _negocio(request, slug)
    ctx = _ctx_negocio(slug, "ajustes")
    valores = {k: v or "" for k, v in leer_env(negocios.carpeta(slug) / "negocio.env").items()}
    enmascarados = {k: ("guardado" if valores.get(k) else "") for k in SECRETOS}
    conexiones = {
        "instagram": {"disponible": oauth.disponible("instagram"), "conectado": CONFIG.instagram_configurado,
                      "usuario": CONFIG.ig_usuario,
                      "por_oauth": CONFIG.ig_api == "instagram" or bool(CONFIG.ig_usuario)},
        "tiktok": {"disponible": oauth.disponible("tiktok"), "conectado": CONFIG.tiktok_configurado,
                   "usuario": CONFIG.tiktok_usuario, "por_oauth": bool(CONFIG.tiktok_refresh_token)},
        "youtube": {"disponible": oauth.disponible("youtube"), "conectado": CONFIG.youtube_configurado,
                    "usuario": CONFIG.youtube_canal, "por_oauth": True},
        "facebook": {"disponible": oauth.disponible("facebook"), "conectado": CONFIG.facebook_configurado,
                     "usuario": CONFIG.fb_pagina, "por_oauth": True},
    }
    paginas_facebook = []
    if CONFIG.fb_user_token:
        try:
            paginas_facebook = [{"id": p["id"], "nombre": p["nombre"]} for p in oauth.paginas_facebook()]
        except Exception:  # noqa: BLE001 - sin conexión o permiso revocado: se muestra solo la página actual
            paginas_facebook = []
    from .. import ia
    ia_info = {"proveedor": ia.proveedor(), "texto": ia.modelo("texto"), "agente": ia.modelo("agente"),
               "vision": ia.modelo("vision"), "uso": db.uso_del_mes()}
    voces = audio.voces_elevenlabs()
    ctx.update(usuario=u, valores=valores, enmascarados=enmascarados, conexiones=conexiones, ia_info=ia_info,
               paginas_facebook=paginas_facebook, instagram_por_facebook=oauth.instagram_por_facebook(),
               voces_elevenlabs=voces, hay_clave_elevenlabs=bool(oauth.ajuste("ELEVENLABS_API_KEY")))
    return _render(request, "negocio/ajustes.html", **ctx)


@app.post("/n/{slug}/ajustes")
async def guardar_ajustes(request: Request, slug: str):
    formulario = await request.form()
    _verificar_csrf(request, str(formulario.get("csrf", "")))
    _negocio(request, slug)
    archivo_env = negocios.carpeta(slug) / "negocio.env"
    valores: dict[str, str] = {}
    for clave in CAMPOS_AJUSTES:
        valor = str(formulario.get(clave, "")).strip()
        if clave in SECRETOS and not valor:
            continue  # vacío = mantener el token guardado
        if clave in NUMEROS_AJUSTES and valor:
            minimo, etiqueta = NUMEROS_AJUSTES[clave]
            try:
                numero = float(valor.replace(",", "."))
            except ValueError:
                numero = float("nan")
            if not math.isfinite(numero) or numero < minimo:
                _avisar(request, f"«{etiqueta}» tiene que ser un número mayor o igual a {minimo:g}. "
                                 "No se guardó ningún cambio.", "error")
                return RedirectResponse(f"/n/{slug}/ajustes", 303)
            valor = f"{numero:g}"
        valores[clave] = valor
    for clave in INTERRUPTORES:
        encendido = formulario.get(clave) == "on"
        if clave == "COTORRA_PUBLICAR_DE_VERDAD":
            valores["COTORRA_MODO_PRUEBA"] = "false" if encendido else "true"
        else:
            valores[clave] = "true" if encendido else "false"
    guardar_en_env(archivo_env, valores)  # los tokens se guardan cifrados
    _avisar(request, "Ajustes guardados.")
    return RedirectResponse(f"/n/{slug}/ajustes", 303)


# ------------------------------------------------------------------ biblioteca de fotos y clips

@app.get("/n/{slug}/biblioteca")
def ver_biblioteca(request: Request, slug: str):
    u = _negocio(request, slug)
    ctx = _ctx_negocio(slug, "biblioteca")
    ctx.update(usuario=u, items=list(reversed(biblioteca.listar())))
    return _render(request, "negocio/biblioteca.html", **ctx)


@app.post("/n/{slug}/biblioteca")
async def subir_biblioteca(request: Request, slug: str, archivos: list[UploadFile] = File(...),
                           descripcion: str = Form(""), csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    _negocio(request, slug)
    subidos, errores, sin_descripcion = 0, [], []
    for archivo in archivos[:20]:
        contenido_bytes = await archivo.read(biblioteca.MAX_BYTES + 1)
        try:
            # ffmpeg y Pillow bloquean: van en un hilo para no frenar la app de los demás negocios
            item = await run_in_threadpool(biblioteca.agregar, archivo.filename or "archivo", contenido_bytes,
                                           descripcion if len(archivos) == 1 else "")
            subidos += 1
            if not item["descripcion"]:
                sin_descripcion.append(item["archivo"])
        except biblioteca.ErrorBiblioteca as e:
            errores.append(f"{archivo.filename}: {e}")
    if sin_descripcion and oauth.ajuste("ANTHROPIC_API_KEY"):
        datos.encolar(slug, "describir", archivos=sin_descripcion)
    mensaje = f"{subidos} archivo(s) agregados."
    if sin_descripcion:
        mensaje += " Cotorra les está escribiendo una descripción." if oauth.ajuste("ANTHROPIC_API_KEY") \
            else " Agregales una descripción para que Cotorra sepa cuándo usarlos."
    if errores:
        mensaje += " Errores: " + "; ".join(errores)
    _avisar(request, mensaje, "error" if errores and not subidos else "ok")
    return RedirectResponse(f"/n/{slug}/biblioteca", 303)


@app.post("/n/{slug}/biblioteca/{archivo}/{accion}")
def accion_biblioteca(request: Request, slug: str, archivo: str, accion: str, descripcion: str = Form(""),
                      csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    _negocio(request, slug)
    if not biblioteca.buscar(_nombre_valido(archivo)):
        raise HTTPException(404)
    if accion == "guardar":
        biblioteca.actualizar(archivo, descripcion=descripcion.strip()[:300])
        _avisar(request, "Descripción guardada.")
    elif accion == "eliminar":
        biblioteca.eliminar(archivo)
        _avisar(request, "Archivo eliminado de la biblioteca.")
    else:
        raise HTTPException(400)
    return RedirectResponse(f"/n/{slug}/biblioteca", 303)


@app.get("/n/{slug}/biblioteca-archivo/{archivo}")
def archivo_biblioteca(request: Request, slug: str, archivo: str, mini: int = 0):
    _negocio(request, slug)
    if not biblioteca.buscar(_nombre_valido(archivo)):
        raise HTTPException(404)
    ruta = biblioteca.miniatura(archivo) if mini else biblioteca.ruta(archivo)
    if not ruta.is_file():
        raise HTTPException(404)
    return FileResponse(ruta)


# ------------------------------------------------------------------ catálogo de productos

@app.get("/n/{slug}/productos")
def ver_productos(request: Request, slug: str, editar: str = ""):
    u = _negocio(request, slug)
    ctx = _ctx_negocio(slug, "productos")
    lista = productos.listar()
    for prod in lista:
        recorte = productos.recorte_de(prod)
        prod["recorte"] = recorte.name if recorte else None
        prod["precio_txt"] = productos.precio_texto(prod.get("precio"), prod.get("moneda", "$"))
        prod["anterior_txt"] = productos.precio_texto(prod.get("precio_anterior"), prod.get("moneda", "$"))
        prod["sin_recorte"] = [f for f in prod.get("fotos", []) if not productos.ruta_recorte(f).exists()]
    fotos = [i for i in biblioteca.listar() if i["tipo"] == "foto"]
    ctx.update(usuario=u, productos=lista, fotos=fotos, etiquetas=productos.ETIQUETAS,
               editando=productos.buscar(editar) if editar else None)
    return _render(request, "negocio/productos.html", **ctx)


@app.post("/n/{slug}/productos")
async def guardar_producto(request: Request, slug: str):
    formulario = await request.form()
    _verificar_csrf(request, str(formulario.get("csrf", "")))
    _negocio(request, slug)
    fotos = [str(f) for f in formulario.getlist("fotos")]
    for subida in formulario.getlist("nuevas_fotos")[:10]:  # fotos nuevas: entran a la biblioteca y al producto
        if getattr(subida, "filename", ""):
            try:
                item = await run_in_threadpool(biblioteca.agregar, subida.filename,
                                               await subida.read(biblioteca.MAX_BYTES + 1),
                                               f"Producto: {formulario.get('nombre', '')}", True)
                fotos.append(item["archivo"])
            except biblioteca.ErrorBiblioteca as e:
                _avisar(request, f"{subida.filename}: {e}", "error")
    datos_producto = {k: formulario.get(k, "") for k in ("nombre", "precio", "precio_anterior", "moneda", "talles",
                                                          "colores", "link", "etiqueta", "descripcion")}
    datos_producto["fotos"] = fotos
    id_producto = str(formulario.get("id", "")) or None
    if id_producto and not productos.buscar(id_producto):
        raise HTTPException(404)
    try:
        producto = productos.guardar(datos_producto, id_producto)
    except productos.ErrorProducto as e:
        _avisar(request, str(e), "error")
        return RedirectResponse(f"/n/{slug}/productos", 303)
    pendientes = [f for f in producto["fotos"] if not productos.ruta_recorte(f).exists()]
    if pendientes:
        datos.encolar(slug, "recortar", fotos=pendientes)
    _avisar(request, f"«{producto['nombre']}» guardado." + (" Cotorra está recortando el fondo de las fotos."
                                                           if pendientes else ""))
    return RedirectResponse(f"/n/{slug}/productos", 303)


@app.post("/n/{slug}/productos/{id_producto}/eliminar")
def eliminar_producto(request: Request, slug: str, id_producto: str, csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    _negocio(request, slug)
    productos.eliminar(id_producto)
    _avisar(request, "Producto eliminado del catálogo (sus fotos siguen en la biblioteca).")
    return RedirectResponse(f"/n/{slug}/productos", 303)


@app.post("/n/{slug}/productos/recortar")
def recortar_productos(request: Request, slug: str, csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    _negocio(request, slug)
    pendientes = [f for prod in productos.listar() for f in prod.get("fotos", [])
                  if not productos.ruta_recorte(f).exists()]
    if pendientes:
        datos.encolar(slug, "recortar", fotos=pendientes)
    _avisar(request, "Recortando fotos pendientes." if pendientes else "No hay fotos pendientes de recortar.")
    return RedirectResponse(f"/n/{slug}/productos", 303)


@app.post("/n/{slug}/productos/contenido")
async def contenido_de_productos(request: Request, slug: str):
    formulario = await request.form()
    _verificar_csrf(request, str(formulario.get("csrf", "")))
    _negocio(request, slug)
    ids = [i for i in (str(x) for x in formulario.getlist("seleccion")) if productos.buscar(i)]
    if not ids:
        _avisar(request, "Elegí al menos un producto.", "error")
        return RedirectResponse(f"/n/{slug}/productos", 303)
    formato = str(formulario.get("formato", "video"))
    formato = formato if formato in creativo.FORMATOS else "video"
    cantidad = 1 if formato == "carrusel" else max(1, min(3, int(str(formulario.get("cantidad", "1")) or 1)))
    datos.encolar(slug, "crear", cantidad=cantidad, tema=str(formulario.get("tema", "")).strip(), formato=formato,
                  estilo=str(formulario.get("estilo", "")) if formulario.get("estilo") in video.ESTILOS else "",
                  productos=ids)
    _avisar(request, "Cotorra está creando el contenido de esos productos. Lo vas a ver en Contenido para aprobar.")
    return RedirectResponse(f"/n/{slug}/productos", 303)


@app.get("/n/{slug}/recorte/{archivo}")
def ver_recorte(request: Request, slug: str, archivo: str):
    _negocio(request, slug)
    ruta = (biblioteca.carpeta() / "recortes" / _nombre_valido(archivo)).resolve()
    if not ruta.is_relative_to(biblioteca.carpeta().resolve()) or not ruta.is_file():
        raise HTTPException(404)
    return FileResponse(ruta)


# ------------------------------------------------------------------ editar el guion y regenerar

@app.get("/n/{slug}/guion/{nombre}")
def editar_guion_form(request: Request, slug: str, nombre: str):
    u = _negocio(request, slug)
    datos_guion = creativo.cargar_guion(_nombre_valido(nombre))
    if not datos_guion:
        raise HTTPException(404, "Esta pieza no tiene un guion editable")
    ctx = _ctx_negocio(slug, "contenido")
    ctx.update(usuario=u, nombre=nombre, g=datos_guion["guion"], formato=datos_guion.get("formato", "video"),
               estilo_actual=datos_guion.get("estilo", CONFIG.estilo_video), items=biblioteca.listar(),
               catalogo=[prod for prod in productos.listar(incluir_agotados=False) if productos.recorte_de(prod)])
    return _render(request, "negocio/guion.html", **ctx)


@app.post("/n/{slug}/guion/{nombre}")
async def editar_guion(request: Request, slug: str, nombre: str):
    formulario = await request.form()
    _verificar_csrf(request, str(formulario.get("csrf", "")))
    _negocio(request, slug)
    datos_guion = creativo.cargar_guion(_nombre_valido(nombre))
    if not datos_guion:
        raise HTTPException(404)
    guion = creativo.Guion.model_validate(datos_guion["guion"])
    disponibles = {i["archivo"] for i in biblioteca.listar()}
    con_foto = {prod["id"] for prod in productos.listar(incluir_agotados=False) if productos.recorte_de(prod)}
    for i, escena in enumerate(guion.escenas):
        producto = str(formulario.get(f"producto_{i}", ""))
        escena.producto = producto if producto in con_foto else ""
        escena.texto_pantalla = str(formulario.get(f"texto_{i}", escena.texto_pantalla)).strip()[:160] or escena.texto_pantalla
        escena.narracion = str(formulario.get(f"narracion_{i}", escena.narracion)).strip()[:600]
        escena.destacado = [x.strip() for x in str(formulario.get(f"destacado_{i}", "")).split(",") if x.strip()][:3]
        medio = str(formulario.get(f"medio_{i}", ""))
        escena.medio = medio if medio in disponibles else ""
    estilo = str(formulario.get("estilo", datos_guion.get("estilo")))
    estilo = estilo if estilo in video.ESTILOS else CONFIG.estilo_video
    formato = str(formulario.get("formato", "video"))
    formato = formato if formato in creativo.FORMATOS else "video"
    genero = str(formulario.get("musica", ""))
    guion.musica = genero if genero in musica.GENEROS else ""
    creativo.guardar_guion(nombre, guion, formato, estilo)
    datos.encolar(slug, "regenerar", pieza=nombre)
    _avisar(request, "Guardado. Cotorra está generando la pieza otra vez; después revisala y aprobala.")
    return RedirectResponse(f"/n/{slug}/contenido", 303)


# ------------------------------------------------------------------ subir una pieza terminada

def _transcodificar_pieza(crudo: Path, destino: Path) -> None:
    """H.264 + AAC (lo que piden Instagram y TikTok). Bloquea: se llama en un hilo, con turno compartido."""
    import subprocess
    try:
        with biblioteca._PROCESANDO:
            subprocess.run([biblioteca._ffmpeg(), "-y", "-loglevel", "error", *biblioteca.SOLO_CONTENEDORES_VIDEO,
                            "-i", str(crudo), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                            str(destino)], check=True, timeout=900)
    finally:
        crudo.unlink(missing_ok=True)


def _guardar_fotos_pieza(contenidos: list[bytes], carpeta: Path) -> None:
    with biblioteca._PROCESANDO:
        for i, contenido_foto in enumerate(contenidos, start=1):
            biblioteca.abrir_imagen(contenido_foto).save(carpeta / f"{i:02d}.jpg", quality=92)


@app.post("/n/{slug}/contenido/subir")
async def subir_pieza(request: Request, slug: str, archivos: list[UploadFile] = File(...), titulo: str = Form(""),
                      texto_instagram: str = Form(""), texto_tiktok: str = Form(""), fecha: str = Form(""),
                      etapa: str = Form(""), csrf: str = Form("")):
    """Un video o fotos terminadas (por ejemplo, un video premium hecho aparte) entran a la cola como una pieza más."""
    import json as _json
    import uuid
    _verificar_csrf(request, csrf)
    _negocio(request, slug)
    nombre = f"{__import__('datetime').datetime.now():%Y%m%d-%H%M%S}-{negocios.slug(titulo or 'pieza-propia')[:30]}"
    carpeta = CONFIG.carpeta("pendiente") / nombre
    carpeta.mkdir(parents=True)
    try:
        videos = [a for a in archivos if Path(a.filename or "").suffix.lower() in biblioteca.CLIPS]
        fotos = [a for a in archivos if Path(a.filename or "").suffix.lower() in biblioteca.FOTOS]
        if videos:
            crudo = carpeta / f"subida-{uuid.uuid4().hex[:6]}{Path(videos[0].filename).suffix.lower()}"
            crudo.write_bytes(await videos[0].read(300 * 1024 * 1024))
            await run_in_threadpool(_transcodificar_pieza, crudo, carpeta / "video.mp4")
            tipo = "reel"
        elif fotos:
            contenidos = [await f.read(40 * 1024 * 1024) for f in fotos[:10]]
            await run_in_threadpool(_guardar_fotos_pieza, contenidos, carpeta)
            tipo = "carrusel" if len(fotos) > 1 else "imagen"
        else:
            raise ValueError("Subí un video (MP4, MOV) o fotos (JPG, PNG).")
    except Exception as e:  # noqa: BLE001 - archivo inválido
        import shutil
        shutil.rmtree(carpeta, ignore_errors=True)
        _avisar(request, f"No se pudo agregar la pieza: {e}", "error")
        return RedirectResponse(f"/n/{slug}/contenido", 303)
    (carpeta / "post.json").write_text(_json.dumps({
        "tipo": tipo, "plataformas": ["instagram", "tiktok"], "fecha": fecha.strip() or None,
        "etapa": etapa if etapa in {"descubrimiento", "confianza", "conversion"} else None,
        "texto_instagram": texto_instagram.strip(), "texto_tiktok": texto_tiktok.strip(),
        "generado_por_ia": False, "aprobado": True}, ensure_ascii=False, indent=1), encoding="utf-8")
    (carpeta / "brief.md").write_text(f"# {titulo or 'Pieza propia'}\n\nSubida por el equipo.\n", encoding="utf-8")
    _avisar(request, "Pieza agregada a la cola." + ("" if texto_instagram.strip() else
            " Como no tiene texto, Cotorra lo va a escribir al publicarla."))
    return RedirectResponse(f"/n/{slug}/contenido", 303)


# ------------------------------------------------------------------ equipo (instalación privada)

def _admin(request: Request) -> dict:
    u = _usuario(request)
    if u.get("rol") != "admin":
        raise HTTPException(403, "Solo para administradores")
    return u


def _enlace_absoluto(request: Request, ruta: str) -> str:
    return (oauth.url_publica() or str(request.base_url).rstrip("/")) + ruta


@app.get("/equipo")
def equipo(request: Request):
    u = _admin(request)
    nuevo_enlace = request.session.pop("nuevo_enlace", None)
    return _render(request, "equipo.html", usuario=u, usuarios=datos.usuarios(),
                   invitaciones=datos.invitaciones_pendientes(), nuevo_enlace=nuevo_enlace,
                   smtp=correo.configurado())


@app.post("/equipo/invitar")
def invitar(request: Request, email: str = Form(...), rol: str = Form("miembro"), csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    u = _admin(request)
    token = datos.crear_enlace("invitacion", 24 * 7, email=email, rol="admin" if rol == "admin" else "miembro")
    enlace = _enlace_absoluto(request, f"/invitacion/{token}")
    enviado = correo.enviar(email, "Te invitaron a Cotorra",
                            f"{u['nombre']} te invitó a usar Cotorra.\n\nCreá tu cuenta acá (vence en 7 días):\n{enlace}\n")
    request.session["nuevo_enlace"] = {"texto": f"Invitación para {email}", "url": enlace, "enviado": enviado}
    return RedirectResponse("/equipo", 303)


@app.post("/equipo/{id_usuario}/restablecer")
def enlace_restablecer(request: Request, id_usuario: int, csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    _admin(request)
    destino = datos.usuario(id_usuario)
    if not destino:
        raise HTTPException(404)
    token = datos.crear_enlace("restablecer", 24, usuario_id=id_usuario)
    enlace = _enlace_absoluto(request, f"/restablecer/{token}")
    enviado = correo.enviar(destino["email"], "Restablecé tu contraseña de Cotorra",
                            f"Usá este enlace para elegir una contraseña nueva (vence en 24 h):\n{enlace}\n")
    request.session["nuevo_enlace"] = {"texto": f"Restablecer contraseña de {destino['email']}", "url": enlace,
                                       "enviado": enviado}
    return RedirectResponse("/equipo", 303)


@app.post("/equipo/invitacion/{hash_enlace}/cancelar")
def cancelar_invitacion(request: Request, hash_enlace: str, csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    _admin(request)
    if datos.cancelar_invitacion(hash_enlace):
        _avisar(request, "Invitación cancelada: el enlace ya no sirve.")
    else:
        _avisar(request, "Esa invitación ya no estaba pendiente.", "error")
    return RedirectResponse("/equipo", 303)


@app.post("/equipo/{id_usuario}/eliminar")
def eliminar_usuario(request: Request, id_usuario: int, csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    u = _admin(request)
    if id_usuario == u["id"]:
        _avisar(request, "No podés eliminar tu propia cuenta.", "error")
    else:
        try:
            datos.eliminar_usuario(id_usuario)
            _avisar(request, "Usuario eliminado.")
        except ValueError as e:
            _avisar(request, str(e), "error")
    return RedirectResponse("/equipo", 303)


@app.get("/invitacion/{token}")
def invitacion_form(request: Request, token: str):
    enlace = datos.leer_enlace(token, "invitacion")
    if not enlace:
        return _render(request, "mensaje.html", titulo="Invitación vencida",
                       texto="Este enlace ya se usó o venció. Pedile una invitación nueva al administrador.")
    return _render(request, "acceso.html", modo="invitacion", token=token, email_fijo=enlace["email"])


@app.post("/invitacion/{token}")
def aceptar_invitacion(request: Request, token: str, nombre: str = Form(""), clave: str = Form(...),
                       csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    enlace = datos.leer_enlace(token, "invitacion")
    if not enlace:
        raise HTTPException(404)
    try:
        id_usuario = datos.crear_usuario(enlace["email"], nombre, clave, rol=enlace["rol"] or "miembro")
    except ValueError as e:
        _avisar(request, str(e), "error")
        return RedirectResponse(f"/invitacion/{token}", 303)
    datos.usar_enlace(token)
    _iniciar_sesion(request, datos.usuario(id_usuario))
    return RedirectResponse("/panel", 303)


def _enviar_restablecer(email: str, base: str) -> None:
    fila = datos.filas("SELECT id, email FROM usuarios WHERE email = ?", (email,))
    if fila:
        token = datos.crear_enlace("restablecer", 1, usuario_id=fila[0]["id"])
        correo.enviar(fila[0]["email"], "Restablecé tu contraseña de Cotorra",
                      "Usá este enlace para elegir una contraseña nueva (vence en 1 hora):\n"
                      f"{base}{token}\n\nSi no lo pediste, ignorá este email.")


@app.get("/olvide")
def olvide_form(request: Request):
    return _render(request, "acceso.html", modo="olvide")


@app.post("/olvide")
def olvide(request: Request, email: str = Form(...), csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    email = email.strip().lower()
    # un email por destinatario cada 5 minutos, y un tope por IP para no usar la instalación para mandar spam
    if limites.permitido(f"olvide:{email}", 1, 5 * 60) and limites.permitido(f"olvide-ip:{_ip(request)}", 10, 60 * 60):
        limites.registrar(f"olvide:{email}")
        limites.registrar(f"olvide-ip:{_ip(request)}")
        base = _enlace_absoluto(request, "/restablecer/")
        # En segundo plano: la respuesta tarda lo mismo exista o no la cuenta (el SMTP no delata el email).
        threading.Thread(target=_enviar_restablecer, args=(email, base), daemon=True).start()
    # Misma respuesta exista o no la cuenta, para no revelar qué emails están registrados.
    _avisar(request, "Si el email está registrado, te enviamos un enlace para restablecer la contraseña."
            + ("" if correo.configurado() else " (Esta instalación no tiene email configurado: pedile el enlace al administrador.)"))
    return RedirectResponse("/ingresar", 303)


@app.get("/restablecer/{token}")
def restablecer_form(request: Request, token: str):
    if not datos.leer_enlace(token, "restablecer"):
        return _render(request, "mensaje.html", titulo="Enlace vencido",
                       texto="Este enlace ya se usó o venció. Pedí uno nuevo desde «Olvidé mi contraseña».")
    return _render(request, "acceso.html", modo="restablecer", token=token)


@app.post("/restablecer/{token}")
def restablecer(request: Request, token: str, clave: str = Form(...), csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    enlace = datos.leer_enlace(token, "restablecer")
    if not enlace:
        raise HTTPException(404)
    try:
        datos.cambiar_clave(enlace["usuario_id"], clave)
    except ValueError as e:
        _avisar(request, str(e), "error")
        return RedirectResponse(f"/restablecer/{token}", 303)
    datos.usar_enlace(token)
    _avisar(request, "Listo, ya podés ingresar con tu contraseña nueva.")
    return RedirectResponse("/ingresar", 303)


# ------------------------------------------------------------------ conectar cuentas (OAuth)

@app.get("/n/{slug}/conectar/{red}")
def conectar(request: Request, slug: str, red: str):
    _negocio(request, slug)
    if red not in oauth.REDES or not oauth.disponible(red):
        raise HTTPException(404)
    estado = secrets.token_urlsafe(24)
    request.session["oauth"] = {"estado": estado, "slug": slug, "red": red}
    return RedirectResponse(oauth.url_autorizar(red, estado), 303)


@app.get("/oauth/{red}/vuelta")
def oauth_vuelta(request: Request, red: str, code: str = "", state: str = "", error: str = "",
                 error_description: str = ""):
    pendiente = request.session.pop("oauth", None)
    if not pendiente or pendiente.get("red") != red or not secrets.compare_digest(state, pendiente.get("estado", "")):
        raise HTTPException(400, "La conexión venció o no es válida. Volvé a intentarlo desde Ajustes.")
    slug = pendiente["slug"]
    _negocio(request, slug)
    if error or not code:
        _avisar(request, f"No se conectó {red}: {error_description or error or 'cancelado'}.", "error")
        return RedirectResponse(f"/n/{slug}/ajustes", 303)
    try:
        usuario = oauth.conectar(red, code)
        nombre = NOMBRES_REDES.get(red, red)
        if red == "facebook":
            _avisar(request, f"Facebook conectado: se publica en la página {usuario}. Si administrás más de una, "
                             "elegí la que corresponde en Ajustes.")
        else:
            _avisar(request, f"{nombre} conectado{(' como ' + usuario) if usuario else ''}.")
    except (oauth.ErrorOAuth, KeyError) as e:
        _avisar(request, str(e), "error")
    return RedirectResponse(f"/n/{slug}/ajustes", 303)


@app.post("/n/{slug}/desconectar/{red}")
def desconectar(request: Request, slug: str, red: str, csrf: str = Form("")):
    _verificar_csrf(request, csrf)
    _negocio(request, slug)
    if red not in oauth.REDES:
        raise HTTPException(404)
    oauth.desconectar(red)
    _avisar(request, f"{NOMBRES_REDES.get(red, red)} desconectado.")
    return RedirectResponse(f"/n/{slug}/ajustes", 303)


NOMBRES_REDES = {"instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube", "facebook": "Facebook"}


@app.post("/n/{slug}/facebook/pagina")
def elegir_pagina_facebook(request: Request, slug: str, csrf: str = Form(""), pagina: str = Form("")):
    _verificar_csrf(request, csrf)
    _negocio(request, slug)
    try:
        nombre = oauth.elegir_pagina_facebook(pagina.strip())
        _avisar(request, f"Listo: Cotorra publica en la página {nombre}.")
    except oauth.ErrorOAuth as e:
        _avisar(request, str(e), "error")
    return RedirectResponse(f"/n/{slug}/ajustes", 303)


# ------------------------------------------------------------------ archivos públicos firmados

@app.get("/medios/{token}/{nombre}")
def medios(token: str, nombre: str):
    """Instagram y TikTok descargan de acá los videos e imágenes a publicar (enlace firmado, vence en 48 h)."""
    try:
        negocio, relativa = hosting.resolver_enlace(token)
    except hosting.ErrorHosting:
        raise HTTPException(404)
    base = (CARPETA_NEGOCIOS / negocio).resolve()
    ruta = (base / relativa).resolve()
    if not ruta.is_relative_to(base) or ruta.name != nombre or not ruta.is_file() or "contenido" not in ruta.parts:
        raise HTTPException(404)
    return FileResponse(ruta)


# ------------------------------------------------------------------ estado (monitoreo para el mantenimiento)

@app.get("/estado")
def estado(request: Request, token: str = ""):
    """Público: {"ok": true}. Con ?token=COTORRA_TOKEN_ESTADO devuelve el detalle para monitoreo."""
    import shutil
    esperado = oauth.ajuste("COTORRA_TOKEN_ESTADO")
    respuesta: dict = {"ok": True, "version": __version__}
    if not esperado or not secrets.compare_digest(token, esperado):
        return respuesta
    libre_gb = shutil.disk_usage(RAIZ).free / 1e9
    errores = datos.filas("SELECT negocio, tipo, resultado, terminado_en FROM trabajos WHERE estado = 'error' "
                          "ORDER BY id DESC LIMIT 5")
    consumo = {}
    for slug_negocio in datos.todos_los_negocios():  # costo de IA estimado del mes, por negocio
        try:
            config.activar(slug_negocio)
            consumo[slug_negocio] = db.uso_del_mes()["costo_usd"]
        except Exception:  # noqa: BLE001
            consumo[slug_negocio] = None
    from .. import ia
    respuesta.update({
        "ia": {"proveedor": ia.proveedor(), "modelo": ia.modelo("texto"), "costo_mes_usd": consumo,
               "costo_mes_total_usd": round(sum(v or 0 for v in consumo.values()), 4)},
        "negocios": len(datos.todos_los_negocios()),
        "usuarios": len(datos.usuarios()),
        "trabajos_pendientes": len(datos.filas("SELECT 1 FROM trabajos WHERE estado IN ('pendiente','corriendo')")),
        "ultimos_errores": errores,
        "disco_libre_gb": round(libre_gb, 1),
        "clave_ia_configurada": bool(oauth.ajuste({"ollama": "OLLAMA_API_KEY", "groq": "GROQ_API_KEY"}.get(
            ia.proveedor(), "ANTHROPIC_API_KEY"))),
        "smtp_configurado": correo.configurado(),
        "url_publica": oauth.url_publica() or None,
    })
    respuesta["ok"] = libre_gb > 2
    return respuesta


def main(host: str = "127.0.0.1", puerto: int = 8000) -> None:
    import uvicorn
    # Detrás de un proxy con HTTPS (Caddy, Nginx) hay que confiar en sus cabeceras X-Forwarded-*.
    detras_de_proxy = oauth.ajuste("COTORRA_DETRAS_DE_PROXY").lower() == "true"
    uvicorn.run(app, host=host, port=puerto, proxy_headers=detras_de_proxy,
                forwarded_allow_ips="*" if detras_de_proxy else None)
