"""Prueba de la demo pública (sin pytest):  COTORRA_DEMO=1 python tests/prueba_demo.py

Usa las carpetas negocios/ y datos/ de este repo: correrla en una copia limpia (no en una instalación real).
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["COTORRA_DEMO"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from cotorra import demo  # noqa: E402
from cotorra.config import CARPETA_NEGOCIOS  # noqa: E402
from cotorra.web import datos  # noqa: E402
from cotorra.web.app import app  # noqa: E402


def cliente(ip):
    c = TestClient(app, follow_redirects=False)
    c.headers["cf-connecting-ip"] = ip
    return c


def csrf(c, url):
    import re
    html = c.get(url).text
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


# 1) /probar crea su negocio y entra directo
a = cliente("1.1.1.1")
r = a.get("/probar?origen=instagram")
assert r.status_code == 303 and r.headers["location"].startswith("/n/demo-"), r.headers
slug = r.headers["location"].split("/")[2]
pagina = a.get(f"/n/{slug}")
assert pagina.status_code == 200 and "Demo de 7 días" in pagina.text and "Café Tostado" in pagina.text
assert demo.info(slug)["origen"] == "instagram"
# las piezas en cola quedaron programadas a futuro
for p in (CARPETA_NEGOCIOS / slug / "contenido" / "pendiente").iterdir():
    assert json.loads((p / "post.json").read_text(encoding="utf-8"))["fecha"] > datetime.now().strftime("%Y-%m-%dT%H:%M")

# 2) cada visita es otra demo y no ve las demás
b = cliente("2.2.2.2")
otro = b.get("/probar").headers["location"].split("/")[2]
assert otro != slug and a.get(f"/n/{otro}").status_code == 404

# 3) lo que gasta o sale a internet está frenado; mirar las pantallas, no
token = csrf(a, f"/n/{slug}")
for ruta in (f"/n/{slug}/trabajo/ciclo", f"/n/{slug}/trabajo/estrategia", f"/n/{slug}/promociones/1/aprobar",
             f"/n/{slug}/ajustes"):
    r = a.post(ruta, data={"csrf": token})
    assert r.status_code == 303 and r.headers["location"] == f"/n/{slug}", (ruta, r.status_code, r.headers)
assert a.get(f"/n/{slug}/conectar/instagram").headers["location"] == f"/n/{slug}"
for ruta in ("ajustes", "promociones", "estrategia", "contenido", "resultados"):
    assert a.get(f"/n/{slug}/{ruta}").status_code == 200, ruta
assert not datos.activos(slug)  # ningún trabajo de IA en cola

# 4) «Crear» suma una pieza de ejemplo
antes = len(list((CARPETA_NEGOCIOS / slug / "contenido" / "pendiente").iterdir()))
r = a.post(f"/n/{slug}/trabajo/crear", data={"csrf": token, "cantidad": 3})
assert r.headers["location"] == f"/n/{slug}/contenido"
assert len(list((CARPETA_NEGOCIOS / slug / "contenido" / "pendiente").iterdir())) == antes + 1
assert not datos.activos(slug)

# 5) sin cuentas: ni configuración inicial (sería admin), ni registro, ni equipo
for ruta in ("/configuracion", "/registro", "/ingresar", "/equipo"):
    assert cliente("3.3.3.3").get(ruta).headers["location"] == "/probar", ruta
assert cliente("3.3.3.3").get("/").headers["location"] == "/probar"

# 6) límite por IP
c = cliente("9.9.9.9")
assert [c.get("/probar").status_code for _ in range(4)][-1] == 200  # la 4ª muestra el aviso, no crea
assert "Ya abriste varias demos" in c.get("/probar").text

# 7) limpieza: borra solo las vencidas
creadas = [d["slug"] for d in demo._leer()]
lejos = datetime.now(timezone.utc) + timedelta(days=8)
borradas = demo.limpiar(lejos)
assert set(borradas) == set(creadas)
assert not any((CARPETA_NEGOCIOS / s).exists() for s in borradas)
assert not datos.filas("SELECT 1 FROM usuarios WHERE email LIKE ?", (f"%@{demo.DOMINIO_EMAIL}",))
print("OK: demo pública de Cotorra")
