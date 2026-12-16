# Node 22 solo para HyperFrames (estilo Cine): se copia el binario oficial a la imagen de Python.
FROM node:22-bookworm-slim AS node

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    COTORRA_HOST=0.0.0.0 \
    PORT=8000 \
    COTORRA_DETRAS_DE_PROXY=true \
    U2NET_HOME=/app/datos/modelos

# Fuentes libres para los estilos de video (en Linux no hay Segoe UI / Arial / Georgia / Impact):
# DejaVu (base), Bebas Neue (pop, kinético, glitch), Comfortaa (neón, retro), Roboto Slab (editorial),
# Comic Neue (pizarra, polaroid), JetBrains Mono (terminal), EB Garamond (lujo).
# Estilo Cine (HyperFrames): ffmpeg y las librerías del sistema que necesita Chrome sin ventana
# (se instalan con el paquete chromium; HyperFrames después baja su propia versión fija de Chrome).
RUN apt-get update && apt-get install -y --no-install-recommends \
        fonts-dejavu-core fonts-dejavu-extra fonts-bebas-neue fonts-comfortaa fonts-roboto-slab fonts-comic-neue \
        fonts-jetbrains-mono fonts-ebgaramond \
        ffmpeg chromium ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && npm install -g hyperframes@0.10.45 && npm cache clean --force

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY cotorra ./cotorra
COPY scripts ./scripts
# Demo pública (COTORRA_DEMO=1): el negocio de ejemplo que se copia a cada visitante.
COPY demo ./demo
COPY negocio.env.example .env.example ./

RUN useradd --uid 1000 --create-home cotorra \
    && mkdir -p negocios datos respaldos && chown -R cotorra:cotorra /app
USER cotorra
# Chrome fijo de HyperFrames (queda en el home del usuario, dentro de la imagen). Si falla, Cine usa el motor propio.
RUN hyperframes browser ensure || echo "HyperFrames: sin Chrome propio; el estilo Cine usará el motor de Cotorra"

EXPOSE 8000
HEALTHCHECK --interval=1m --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/estado')"
CMD ["python", "-m", "cotorra", "web"]
