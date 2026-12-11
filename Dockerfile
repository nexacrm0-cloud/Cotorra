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
RUN apt-get update && apt-get install -y --no-install-recommends \
        fonts-dejavu-core fonts-dejavu-extra fonts-bebas-neue fonts-comfortaa fonts-roboto-slab fonts-comic-neue \
        fonts-jetbrains-mono fonts-ebgaramond \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY cotorra ./cotorra
COPY scripts ./scripts
COPY negocio.env.example .env.example ./

RUN useradd --uid 1000 --create-home cotorra \
    && mkdir -p negocios datos respaldos && chown -R cotorra:cotorra /app
USER cotorra

EXPOSE 8000
HEALTHCHECK --interval=1m --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/estado')"
CMD ["python", "-m", "cotorra", "web"]
