"""Crea una cuenta y un negocio de demostración con datos de ejemplo (sin llamar a Claude).

    .venv\\Scripts\\python scripts\\sembrar_demo.py

Sirve para probar la web y para mostrar el producto. Credenciales de la demo (solo para desarrollo local):
    email: demo@cotorra.test
    contraseña: demo-cotorra-2026
"""
from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from cotorra import config, creativo, db, negocios, promocion  # noqa: E402
from cotorra.negocios import Estrategia, Kpi, Mezcla, Paleta, Perfil, Pilar, Semana  # noqa: E402
from cotorra.web import datos  # noqa: E402

EMAIL, CLAVE = "demo@cotorra.test", "demo-cotorra-2026"

usuario = datos.filas("SELECT id FROM usuarios WHERE email = ?", (EMAIL,))
id_usuario = usuario[0]["id"] if usuario else datos.crear_usuario(EMAIL, "Demo", CLAVE)
if datos.negocios_de(id_usuario):
    sys.exit("La demo ya existe. Ingresá con demo@cotorra.test")

perfil = Perfil(nombre="Café Tostado", nicho="cafetería de especialidad", descripcion="Café de especialidad tostado en el local, "
                "brunch y venta de granos para casa.", ubicacion="Palermo, Buenos Aires, Argentina",
                usuario_instagram="@cafe.tostado", objetivos=["alcance", "ventas"],
                situacion="Tengo 1.800 seguidores, los reels no pasan de 300 vistas y casi no vendo granos online.")
estrategia = Estrategia(
    diagnostico="El cuello de botella es el alcance: con 300 vistas por video (17% de tus seguidores) todavía no hay "
                "suficiente gente nueva para vender granos. Primero 4 semanas de contenido para llegar a gente nueva, "
                "sin dejar de mostrar los granos para ir generando confianza.",
    objetivo_principal="alcance", resumen_negocio="Cafetería de especialidad con tostado propio y venta de granos.",
    publico_objetivo="Amantes del café de 25 a 45 años en CABA que quieren tomar mejor café en casa.",
    propuesta_de_valor="Café tostado en el local esta semana, explicado sin snobismo.", tono="Cercano, con humor, voseo.",
    mezcla=[Mezcla(etapa="descubrimiento", porcentaje=60, para_que="Llegar a gente que todavía no te conoce"),
            Mezcla(etapa="confianza", porcentaje=25, para_que="Mostrar el tostado y el proceso"),
            Mezcla(etapa="conversion", porcentaje=15, para_que="Vender granos y suscripciones")],
    pilares=[Pilar(nombre="Errores del café en casa", etapa="descubrimiento", objetivo="Atraer con contenido compartible",
                   ideas_ejemplo=["3 errores que arruinan tu café", "Mitos del café", "Cómo guardar el café"]),
             Pilar(nombre="Detrás del tostado", etapa="confianza", objetivo="Generar confianza",
                   ideas_ejemplo=["Así tostamos los martes", "De dónde viene este grano", "Qué es un café de especialidad"]),
             Pilar(nombre="Granos para casa", etapa="conversion", objetivo="Vender granos",
                   ideas_ejemplo=["Qué grano elegir según tu cafetera", "Suscripción mensual", "Combo de regalo"])],
    formatos_recomendados=["errores", "mitos", "tips"], llamados_a_la_accion=["Guardalo para mañana", "Compartilo con tu amigo cafetero", "Escribinos GRANO por DM"],
    kpis=[Kpi(metrica="vistas_promedio", meta="+50% (450)", por_que="Medir si llegamos a gente nueva"),
          Kpi(metrica="tasa_compartidos", meta="≥ 2%", por_que="El contenido compartible empuja el alcance"),
          Kpi(metrica="seguidores_nuevos_semana", meta="≥ 60", por_que="Crecimiento de la audiencia")],
    plan_4_semanas=[Semana(semana=1, foco="Serie 'Errores del café en casa'", acciones=["3 videos de errores", "1 detrás del tostado"]),
                    Semana(semana=2, foco="Mitos y opiniones con postura", acciones=["2 mitos", "1 opinión polémica suave"]),
                    Semana(semana=3, foco="Duplicar lo que más se compartió", acciones=["Parte 2 del mejor video"]),
                    Semana(semana=4, foco="Primer empujón de venta", acciones=["Video 'qué grano elegir'", "CTA GRANO por DM"])],
    palabras_si=["tostado", "grano", "rico"], palabras_no=["barato", "premium"], hashtags=["#cafedeespecialidad", "#palermo", "#baristas"],
    paleta=Paleta(fondo="#1B1410", fondo_2="#3A2418", texto="#FFF4E6", acento="#F2A65A"),
    videos_por_semana=4, horarios_sugeridos=["08:30", "19:00"])

slug = negocios.registrar(perfil)
negocios.guardar_estrategia(slug, perfil, estrategia, "estrategia inicial (demo)")
datos.asignar_negocio(slug, id_usuario)
config.activar(slug)
for c in ("pendiente", "publicado", "error", "descartado"):
    config.CONFIG.carpeta(c)

guion = {"titulo": "3 errores que arruinan tu café", "pilar": "Errores del café en casa", "etapa": "descubrimiento",
         "formato": "errores"}
muestra = RAIZ / "muestras" / "demo.mp4"
manana = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT08:30")
pasado = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT19:00")
for nombre, etapa, fecha, aprobado, origen in [
    ("demo-3-errores-cafe", "descubrimiento", manana, False, "video"),
    ("demo-que-grano-elegir", "conversion", pasado, True, "carrusel"),
]:
    carpeta = config.CONFIG.carpeta("pendiente") / nombre
    carpeta.mkdir()
    if origen == "video" and muestra.exists():
        shutil.copy(muestra, carpeta / "video.mp4")
    else:
        g = creativo.Guion(titulo="Qué grano elegir según tu cafetera", pilar="Granos para casa", etapa="conversion",
                           formato="tips", por_que_funciona="Pregunta frecuente en el local",
                           escenas=[creativo.EscenaGuion(tipo="gancho", texto_pantalla="¿Qué grano va con tu cafetera?", destacado=["cafetera"], narracion=""),
                                    creativo.EscenaGuion(tipo="desarrollo", texto_pantalla="Italiana: tueste medio y molienda fina", destacado=["Italiana"], narracion=""),
                                    creativo.EscenaGuion(tipo="desarrollo", texto_pantalla="Prensa francesa: molienda gruesa", destacado=["gruesa"], narracion=""),
                                    creativo.EscenaGuion(tipo="cierre", texto_pantalla="Escribinos GRANO y te asesoramos", destacado=["GRANO"], narracion="")],
                           texto_instagram="", texto_tiktok="")
        from cotorra import video
        video.renderizar_carrusel(g.model_dump(), estrategia.paleta.model_dump(), "@cafe.tostado", carpeta)
    (carpeta / "post.json").write_text(json.dumps({
        "tipo": "reel" if origen == "video" else "carrusel", "plataformas": ["instagram", "tiktok"], "fecha": fecha,
        "etapa": etapa, "generado_por_ia": True, "aprobado": aprobado,
        "texto_instagram": "3 errores que arruinan tu café en casa ☕️\nEl segundo lo comete casi todo el mundo.\n\nGuardalo para mañana 👇\n#cafedeespecialidad #palermo",
        "texto_tiktok": "3 errores con el café en casa\n#cafe #cafedeespecialidad #barista"}, ensure_ascii=False, indent=1), encoding="utf-8")
    (carpeta / "brief.md").write_text(f"# {'3 errores que arruinan tu café' if origen == 'video' else 'Qué grano elegir según tu cafetera'}\n\n"
                                      f"Etapa: {etapa}\n", encoding="utf-8")

# Guiones editables desde la web (Contenido → Editar guion y video)
def _escenas(filas):
    return [{"tipo": t, "texto_pantalla": tp, "destacado": d, "narracion": n, "medio": ""} for t, tp, d, n in filas]


creativo.guardar_guion("demo-3-errores-cafe", creativo.Guion(
    titulo="3 errores que arruinan tu café", pilar="Errores del café en casa", etapa="descubrimiento", formato="errores",
    por_que_funciona="Formato de errores: muy compartible", texto_instagram="", texto_tiktok="",
    escenas=_escenas([
        ("gancho", "3 errores que arruinan tu café en casa", ["arruinan"], "Tres errores que arruinan tu café en casa. El segundo lo comete casi todo el mundo."),
        ("desarrollo", "Usar agua hirviendo", ["hirviendo"], "Uno: usar agua hirviendo. Quema el café y lo vuelve amargo."),
        ("desarrollo", "Moler el café días antes", ["días antes"], "Dos: moler el café días antes. Pierde aroma en horas."),
        ("desarrollo", "No medir la proporción", ["medir"], "Tres: no medir. Probá un gramo de café cada quince de agua."),
        ("cierre", "Guardalo y probá mañana", ["Guardalo"], "Guardalo y probalo mañana.")])), "video", "oscuro")
creativo.guardar_guion("demo-que-grano-elegir", creativo.Guion(
    titulo="Qué grano elegir según tu cafetera", pilar="Granos para casa", etapa="conversion", formato="tips",
    por_que_funciona="Pregunta frecuente en el local", texto_instagram="", texto_tiktok="",
    escenas=_escenas([
        ("gancho", "¿Qué grano va con tu cafetera?", ["cafetera"], ""),
        ("desarrollo", "Italiana: tueste medio y molienda fina", ["Italiana"], ""),
        ("desarrollo", "Prensa francesa: molienda gruesa", ["gruesa"], ""),
        ("cierre", "Escribinos GRANO y te asesoramos", ["GRANO"], "")])), "carrusel", "oscuro")

t = lambda h: (datetime.now(timezone.utc) - timedelta(hours=h)).isoformat()  # noqa: E731
db.guardar_metricas([
    {"plataforma": "instagram", "id_externo": "1790001", "tipo": "reel", "publicado_en": t(30), "alcance": 2400, "likes": 180,
     "comentarios": 22, "compartidos": 64, "guardados": 41, "seguidores_nuevos": 38, "visitas_perfil": 95,
     "texto": "Mitos del café: el espresso NO tiene más cafeína", "enlace": "https://www.instagram.com/"},
    {"plataforma": "instagram", "id_externo": "1790002", "tipo": "carrusel", "publicado_en": t(80), "alcance": 610, "likes": 44,
     "comentarios": 6, "compartidos": 3, "guardados": 29, "seguidores_nuevos": 4, "visitas_perfil": 31,
     "texto": "Cómo guardar el café para que dure", "enlace": "https://www.instagram.com/"},
    {"plataforma": "instagram", "id_externo": "1790003", "tipo": "reel", "publicado_en": t(200), "alcance": 290, "likes": 21,
     "comentarios": 2, "compartidos": 1, "guardados": 3, "seguidores_nuevos": 2, "visitas_perfil": 12, "texto": "Nuevo brunch de los sábados"},
    {"plataforma": "instagram", "id_externo": "1790004", "tipo": "reel", "publicado_en": t(250), "alcance": 330, "likes": 25,
     "comentarios": 3, "compartidos": 2, "guardados": 5, "seguidores_nuevos": 3, "visitas_perfil": 10, "texto": "Latte art del día"},
])
db.guardar_seguidores("instagram", 1840)
db.registrar_resultado("Vendí 6 bolsas de granos, 2 clientas dijeron que me vieron en el reel de mitos", ventas=2, consultas=7)
db.crear_promocion(plataforma="instagram", id_externo="1790001", presupuesto_diario=4, dias=3, objetivo="interaccion",
                   motivo="El reel de mitos tuvo 2.400 de alcance (8× tu promedio) y 2,7% de compartidos: "
                          "es el mejor candidato para llegar a más gente.", estado="propuesta")
print(f"Demo creada: negocio '{slug}'. Ingresá en http://127.0.0.1:8000 con {EMAIL}")
