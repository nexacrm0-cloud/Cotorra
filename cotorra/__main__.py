"""Línea de comandos de Cotorra.

    python -m cotorra negocio nuevo              # cargar un negocio: Cotorra arma su estrategia
    python -m cotorra negocio lista
    python -m cotorra negocio ver -n mi-negocio
    python -m cotorra negocio diagnostico -n mi-negocio   # KPIs del embudo, semana vs. semana anterior
    python -m cotorra negocio objetivo -n mi-negocio      # contar un problema nuevo y rearmar la estrategia
    python -m cotorra negocio revisar -n mi-negocio       # revisar la estrategia con los resultados
    python -m cotorra resultado -n mi-negocio "12 ventas esta semana" --ventas 12
    python -m cotorra crear -n mi-negocio --cantidad 3          # idear y renderizar videos
    python -m cotorra crear -n mi-negocio --tema "café de especialidad" --formato carrusel
    python -m cotorra estado -n mi-negocio
    python -m cotorra ciclo -n mi-negocio        # un ciclo autónomo (sin -n: todos los negocios)
    python -m cotorra servir --cada 180          # ciclos de todos los negocios cada 180 minutos
    python -m cotorra chat -n mi-negocio
    python -m cotorra metricas -n mi-negocio
    python -m cotorra promociones -n mi-negocio [aprobar|rechazar <id>]

    python -m cotorra web                        # aplicación web en http://127.0.0.1:8000
    python -m cotorra respaldo [--sin-medios]    # respaldo completo en respaldos/
    python -m cotorra admin vos@mail.com         # crear admin o resetear su contraseña

Con un solo negocio cargado, -n se puede omitir.
"""
from __future__ import annotations

import argparse
import os
import json
import sys
import time
from datetime import datetime

from . import config
from .config import CONFIG

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _tabla(filas: list[dict], columnas: list[str]) -> None:
    if not filas:
        print("  (vacío)")
        return
    anchos = {c: max(len(c), *(len(str(f.get(c, ""))[:40]) for f in filas)) for c in columnas}
    print("  " + "  ".join(c.ljust(anchos[c]) for c in columnas))
    for f in filas:
        print("  " + "  ".join(str(f.get(c) if f.get(c) is not None else "-")[:40].ljust(anchos[c]) for c in columnas))


def _preguntar(texto: str, obligatorio: bool = False) -> str:
    while True:
        valor = input(f"{texto}: ").strip()
        if valor or not obligatorio:
            return valor
        print("  (obligatorio)")


PREGUNTA_PROBLEMA = """
¿Cuál es hoy el problema principal en redes?
  1) No soy viral / casi nadie ve mis videos / no crezco
  2) Me ven, pero no me compran
  3) Las dos cosas"""
OPCIONES_PROBLEMA = {"1": ["alcance"], "2": ["ventas"], "3": ["alcance", "ventas"]}


def _preguntar_problema() -> tuple[list[str], str]:
    print(PREGUNTA_PROBLEMA)
    opcion = ""
    while opcion not in OPCIONES_PROBLEMA:
        opcion = input("Elegí 1, 2 o 3: ").strip()
    situacion = _preguntar("Contalo con tus palabras (seguidores, vistas por video, ventas, qué probaste)")
    return OPCIONES_PROBLEMA[opcion], situacion


def _mostrar_estrategia(e) -> None:
    from .negocios import NOMBRES_OBJETIVO
    print(f"\nDiagnóstico: {e.diagnostico}")
    print(f"Foco: {NOMBRES_OBJETIVO[e.objetivo_principal]} · Mezcla: "
          + " · ".join(f"{m.etapa} {m.porcentaje}%" for m in e.mezcla))
    print("Pilares: " + " · ".join(f"{p.nombre} ({p.etapa})" for p in e.pilares))
    print("Metas: " + " · ".join(f"{k.metrica} {k.meta}" for k in e.kpis))
    for semana in e.plan_4_semanas:
        print(f"  Semana {semana.semana}: {semana.foco}")
    print(f"Ritmo: {e.videos_por_semana} videos por semana, horarios {', '.join(e.horarios_sugeridos)}")


def _activar(args: argparse.Namespace) -> None:
    existentes = config.negocios_existentes()
    nombre = args.negocio
    if not nombre:
        if len(existentes) == 1:
            nombre = existentes[0]
        elif not existentes:
            sys.exit("No hay negocios cargados. Creá uno con: python -m cotorra negocio nuevo")
        else:
            sys.exit(f"Indicá el negocio con -n. Disponibles: {', '.join(existentes)}")
    config.activar(nombre)
    for carpeta in ("pendiente", "publicado", "error"):
        CONFIG.carpeta(carpeta)


def _todos_o_uno(args: argparse.Namespace) -> list[str]:
    return [args.negocio] if args.negocio else config.negocios_existentes()


# ------------------------------------------------------------------ negocios

def cmd_negocio(args: argparse.Namespace) -> None:
    from . import negocios

    if args.accion == "lista":
        _tabla([negocios.resumen(s) for s in config.negocios_existentes()],
               ["negocio", "nombre", "nicho", "videos_por_semana"])
        return
    if args.accion == "nuevo":
        print("Contame del negocio. Cotorra va a armar la estrategia de contenido a partir de esto.\n")
        perfil = negocios.Perfil(
            nombre=_preguntar("Nombre del negocio", True),
            nicho=_preguntar("Rubro o nicho (ej: cafetería de especialidad, estudio de pilates)", True),
            descripcion=_preguntar("¿Qué venden u ofrecen? ¿Qué los diferencia?"),
            ubicacion=_preguntar("Ciudad y país"),
            usuario_instagram=_preguntar("Usuario de Instagram (@...)"),
            usuario_tiktok=_preguntar("Usuario de TikTok (@...)"),
            publico=_preguntar("¿A quién le venden? (opcional)"),
            tono=_preguntar("Tono de comunicación (opcional)"),
            colores=_preguntar("Colores de marca en hex (opcional, ej: #1B1410 #F2A65A)"),
            notas=_preguntar("Algo más que Cotorra deba saber (promos, temas prohibidos...)"),
        )
        perfil.objetivos, perfil.situacion = _preguntar_problema()
        print("\nArmando la estrategia con Claude...")
        slug = negocios.crear(perfil)
        e = negocios.cargar_estrategia(slug)
        print(f"\nListo: negocio '{slug}' en negocios/{slug}/")
        if e:
            _mostrar_estrategia(e)
        print(f"\nCompletá las cuentas en negocios/{slug}/negocio.env y probá: python -m cotorra crear -n {slug}")
        return
    _activar(args)
    from . import analitica, estratega
    if args.accion == "diagnostico":
        print(json.dumps(analitica.diagnostico(), ensure_ascii=False, indent=1, default=str))
        return
    if args.accion == "objetivo":
        objetivos, situacion = _preguntar_problema()
        print("Rearmando la estrategia para ese objetivo...")
        _mostrar_estrategia(estratega.cambiar_objetivos(objetivos, situacion))
        return
    if args.accion in {"revisar", "estrategia"}:
        print("Revisando la estrategia con los resultados...")
        r = estratega.revisar()
        print(f"\n{r.analisis}")
        for cambio in r.cambios or ["Sin cambios: la estrategia sigue vigente."]:
            print(f"  - {cambio}")
        _mostrar_estrategia(r.estrategia)
        return
    perfil = negocios.cargar_perfil(CONFIG.negocio)
    e = negocios.cargar_estrategia(CONFIG.negocio)
    print(json.dumps({"perfil": perfil.model_dump(), "estrategia": e.model_dump() if e else None},
                     ensure_ascii=False, indent=1))


def cmd_resultado(args: argparse.Namespace) -> None:
    from . import db
    _activar(args)
    id_ = db.registrar_resultado(args.texto, args.ventas, args.consultas)
    print(f"Resultado #{id_} registrado para '{CONFIG.negocio}'. Se usa en la próxima revisión de estrategia.")


def cmd_crear(args: argparse.Namespace) -> None:
    from . import creativo
    _activar(args)
    print(f"Ideando {args.cantidad} pieza(s) para '{CONFIG.negocio}'...")
    for nombre in creativo.crear(args.cantidad, args.tema, args.formato):
        print(f"  OK  {CONFIG.carpeta('pendiente') / nombre}")


# ------------------------------------------------------------------ operación

def cmd_estado(args: argparse.Namespace) -> None:
    from . import contenido
    _activar(args)
    print(f"Negocio:       {CONFIG.negocio}")
    print(f"Modo prueba:   {'SÍ (no publica de verdad)' if CONFIG.modo_prueba else 'NO: publica de verdad'}")
    print(f"Modelo:        {CONFIG.modelo} (esfuerzo {CONFIG.esfuerzo}) · voz: {CONFIG.voz}")
    print(f"Instagram:     {'configurado' if CONFIG.instagram_configurado else 'falta configurar'}")
    print(f"TikTok:        {'configurado' if CONFIG.tiktok_configurado else 'falta configurar'}")
    print(f"YouTube:       {'conectado (' + CONFIG.youtube_canal + ')' if CONFIG.youtube_configurado else 'sin conectar'}")
    print(f"Facebook:      {'conectado (' + CONFIG.fb_pagina + ')' if CONFIG.facebook_configurado else 'sin conectar'}")
    print(f"Promociones:   modo {CONFIG.modo_promocion}, tope {CONFIG.presupuesto_diario_max}/día, "
          f"{CONFIG.dias_max} días, {CONFIG.gasto_mensual_max}/mes")
    print("\nCola de contenido:")
    _tabla([p.resumen() for p in contenido.cola()], ["nombre", "tipo", "fecha_programada", "lista_para_publicar"])


def _ciclo_de(nombre: str) -> None:
    from .agente import ciclo
    config.activar(nombre)
    for carpeta in ("pendiente", "publicado", "error"):
        CONFIG.carpeta(carpeta)
    print(f"\n=== {nombre} · {datetime.now():%Y-%m-%d %H:%M} ===")
    print(ciclo())


def cmd_ciclo(args: argparse.Namespace) -> None:
    for nombre in _todos_o_uno(args):
        try:
            _ciclo_de(nombre)
        except Exception as e:  # noqa: BLE001 - un negocio con error no frena a los demás
            print(f"[{nombre}] el ciclo falló: {e}", file=sys.stderr)


def cmd_servir(args: argparse.Namespace) -> None:
    print(f"Cotorra corriendo: un ciclo cada {args.cada} minutos. Ctrl+C para cortar.")
    while True:
        cmd_ciclo(args)
        time.sleep(args.cada * 60)


def cmd_chat(args: argparse.Namespace) -> None:
    from .agente import ejecutar
    _activar(args)
    historial: list[dict] = []
    print(f"Hablá con Cotorra sobre '{CONFIG.negocio}' (escribí 'salir' para terminar).")
    while True:
        try:
            texto = input("\nvos> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if texto.lower() in {"salir", "exit", "q"}:
            break
        if not texto:
            continue
        respuesta = ejecutar(texto, historial)
        print(f"\ncotorra> {respuesta}")
        historial += [{"role": "user", "content": texto}, {"role": "assistant", "content": respuesta or "(sin texto)"}]


def cmd_metricas(args: argparse.Namespace) -> None:
    from . import analitica
    _activar(args)
    print("Actualizando:", json.dumps(analitica.actualizar_metricas(), ensure_ascii=False))
    print("\nMejores posts:")
    _tabla(analitica.ranking(args.limite), ["plataforma", "tipo", "puntaje", "tasa", "base", "id_externo", "enlace"])
    print("\nCandidatos a promoción:")
    _tabla(analitica.candidatos_promocion(), ["plataforma", "tipo", "puntaje", "id_externo"])


def cmd_promociones(args: argparse.Namespace) -> None:
    from . import promocion
    _activar(args)
    if args.accion == "aprobar":
        print(json.dumps(promocion.lanzar(args.id), ensure_ascii=False, indent=1))
    elif args.accion == "rechazar":
        promocion.rechazar(args.id)
        print(f"Promoción {args.id} rechazada.")
    else:
        _tabla(promocion.listar(), ["id", "plataforma", "id_externo", "presupuesto_diario", "dias", "estado", "motivo"])


def cmd_respaldo(args: argparse.Namespace) -> None:
    from pathlib import Path
    from . import respaldo
    if args.restaurar:
        respaldo.restaurar(Path(args.restaurar))
        print(f"Restaurado desde {args.restaurar}. Reiniciá la app.")
        return
    archivo = respaldo.crear(Path(args.destino) if args.destino else None, args.sin_medios)
    print(f"Respaldo creado: {archivo} ({archivo.stat().st_size / 1e6:.1f} MB)")
    print("Incluye la clave de cifrado y credenciales: guardalo en un lugar seguro.")


def cmd_admin(args: argparse.Namespace) -> None:
    """Crear un administrador o restablecer su contraseña desde la consola (por si nadie puede entrar)."""
    import getpass
    from .web import datos
    email = args.email.strip().lower()
    clave = getpass.getpass("Contraseña nueva (mínimo 8 caracteres): ")
    fila = datos.filas("SELECT id FROM usuarios WHERE email = ?", (email,))
    if fila:
        datos.cambiar_clave(fila[0]["id"], clave)
        with datos.conexion() as con:
            con.execute("UPDATE usuarios SET rol = 'admin' WHERE id = ?", (fila[0]["id"],))
        print(f"Contraseña actualizada y {email} es administrador.")
    else:
        datos.crear_usuario(email, args.nombre or email, clave, rol="admin")
        print(f"Administrador {email} creado.")


def cmd_web(args: argparse.Namespace) -> None:
    from .web.app import main as web
    print(f"Cotorra web en http://{args.host}:{args.puerto}")
    web(args.host, args.puerto)


def main() -> None:
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument("-n", "--negocio", default="", help="identificador del negocio (carpeta en negocios/)")

    parser = argparse.ArgumentParser(prog="cotorra", description="Agente que crea, publica y promociona en Instagram y TikTok")
    sub = parser.add_subparsers(dest="comando", required=True)

    n = sub.add_parser("negocio", parents=[comun], help="cargar y ver negocios")
    n.add_argument("accion", choices=["nuevo", "lista", "ver", "diagnostico", "objetivo", "revisar", "estrategia"])
    n.set_defaults(func=cmd_negocio)

    r = sub.add_parser("resultado", parents=[comun], help="registrar ventas o consultas que vinieron de redes")
    r.add_argument("texto")
    r.add_argument("--ventas", type=int)
    r.add_argument("--consultas", type=int)
    r.set_defaults(func=cmd_resultado)

    c = sub.add_parser("crear", parents=[comun], help="idear y renderizar contenido nuevo")
    c.add_argument("--cantidad", type=int, default=3)
    c.add_argument("--tema", default="")
    c.add_argument("--formato", choices=["video", "carrusel", "historia"], default="video")
    c.set_defaults(func=cmd_crear)

    sub.add_parser("estado", parents=[comun]).set_defaults(func=cmd_estado)
    sub.add_parser("ciclo", parents=[comun]).set_defaults(func=cmd_ciclo)
    s = sub.add_parser("servir", parents=[comun])
    s.add_argument("--cada", type=int, default=180, help="minutos entre ciclos")
    s.set_defaults(func=cmd_servir)
    sub.add_parser("chat", parents=[comun]).set_defaults(func=cmd_chat)
    m = sub.add_parser("metricas", parents=[comun])
    m.add_argument("--limite", type=int, default=10)
    m.set_defaults(func=cmd_metricas)
    p = sub.add_parser("promociones", parents=[comun])
    p.add_argument("accion", nargs="?", choices=["listar", "aprobar", "rechazar"], default="listar")
    p.add_argument("id", nargs="?", type=int)
    p.set_defaults(func=cmd_promociones)

    rp = sub.add_parser("respaldo", help="respaldar (o restaurar) toda la instalación")
    rp.add_argument("--destino", default="")
    rp.add_argument("--sin-medios", action="store_true", help="no incluir videos ni imágenes")
    rp.add_argument("--restaurar", default="", help="ruta de un .zip de respaldo a restaurar")
    rp.set_defaults(func=cmd_respaldo)

    ad = sub.add_parser("admin", help="crear un administrador o cambiarle la contraseña")
    ad.add_argument("email")
    ad.add_argument("--nombre", default="")
    ad.set_defaults(func=cmd_admin)

    w = sub.add_parser("web", help="abrir la aplicación web")
    w.add_argument("--host", default=os.environ.get("COTORRA_HOST", "127.0.0.1"))
    w.add_argument("--puerto", type=int, default=int(os.environ.get("PORT", "8000")))
    w.set_defaults(func=cmd_web)

    args = parser.parse_args()
    if getattr(args, "accion", None) in {"aprobar", "rechazar"} and args.id is None:
        parser.error("indicá el id de la promoción")
    from .ia import ErrorIA
    try:
        args.func(args)
    except ErrorIA as e:  # problemas del proveedor de IA (cupo, clave, límites): el mensaje alcanza, sin traceback
        raise SystemExit(f"Error de IA: {e}") from None


if __name__ == "__main__":
    main()
