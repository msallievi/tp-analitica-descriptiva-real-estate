"""
Archivo local de los avisos que muestra el dashboard.

Los links a RE/MAX dejan de funcionar cuando un aviso se vende o se da de baja
(el sitio redirige a su página principal), y el tablero perdía la evidencia de
qué decía cada aviso. Este módulo persiste los avisos en dos capas:

1. **Ficha local** (`dashboard/avisos/<ID>.html`), siempre disponible: una
   página HTML autocontenida generada con los datos que ya están versionados en
   `data/processed/remax_deptos_features.csv` (título, descripción, precio,
   superficie, ubicación, amenities, fecha de publicación y link original). No
   necesita internet y se publica junto con el dashboard, de modo que el link
   "Copia" del tablero nunca queda caído.
2. **Original** (opcional, `--descargar`): el HTML de la página de RE/MAX y el
   JSON del detalle que devuelve su API, comprimidos en
   `data/avisos_html/originales/`, con huella SHA-256. Si el aviso ya no está
   publicado se registra como "caido" y se busca la captura más cercana en
   Internet Archive (Wayback Machine).

Todo queda registrado en `data/avisos_html/indice.csv`.

Uso, desde la raíz del repositorio:

    python -m src.archivo_avisos               # solo fichas locales (sin internet)
    python -m src.archivo_avisos --descargar   # además, HTML y JSON originales

Se archivan las candidatas del ranking de visitas y las unidades del modelo de
flipping (las que el tablero lista con link). `--todos` archiva los 9.500 avisos.
"""

import argparse
import gzip
import hashlib
import html
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd

from src.config import BASE_FEATURES, DATA_DIR, PROCESSED_DIR, RAIZ

ARCHIVO_DIR = DATA_DIR / "avisos_html"
ORIGINALES_DIR = ARCHIVO_DIR / "originales"
INDICE = ARCHIVO_DIR / "indice.csv"
FICHAS_DIR = RAIZ / "dashboard" / "avisos"
# Ruta de las fichas relativa a dashboard/index.html
FICHAS_URL = "avisos/"

PREFIJO_LINK = "https://www.remax.com.ar/listings/"
DETALLE_API = "https://api-ar.redremax.com/remaxweb-ar/api/listings/findBySlug/{slug}"
WAYBACK_API = "https://archive.org/wayback/available"
FECHA_EXTRACCION = "2026-09-26"

COLUMNAS_INDICE = ["ID", "Link", "Ficha", "Estado_Original", "Archivo_HTML", "Archivo_JSON",
                   "SHA256_HTML", "Fecha_Descarga", "Wayback_URL"]

AMENITIES = ["Pileta", "SUM", "Parrilla", "Gimnasio", "Laundry", "Seguridad", "Solarium",
             "Balcon", "Terraza", "Patio", "Ascensor", "Baulera", "Cochera_Incluida"]


# SELECCIÓN

def ids_a_archivar(ranking=PROCESSED_DIR / "ranking_visitas.csv",
                   flipping=PROCESSED_DIR / "flipping_modelo_economico.csv"):
    """IDs de las candidatas a visitar y de las unidades del modelo de flipping."""
    ids = pd.concat([pd.read_csv(ranking, usecols=["ID"])["ID"],
                     pd.read_csv(flipping, usecols=["ID"])["ID"]])
    return sorted(set(ids))


# FICHA LOCAL

def _fmt_num(x, decimales=0):
    if pd.isna(x):
        return "–"
    return f"{x:,.{decimales}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _texto(x):
    return "–" if pd.isna(x) or str(x).strip() == "" else html.escape(str(x))


def ficha_html(fila):
    """Página HTML autocontenida con los datos del aviso tal como se extrajeron."""
    amen = [a.replace("_", " ") for a in AMENITIES if fila.get(a) in (True, 1, "True")]
    datos = [
        ("Precio publicado", f"USD {_fmt_num(fila.get('Precio_Valor'))}"),
        ("Superficie cubierta / total", f"{_fmt_num(fila.get('Superficie_Cubierta_m2'), 1)} / "
                                        f"{_fmt_num(fila.get('Superficie_Total_m2'), 1)} m²"),
        ("USD/m² homogeneizado", _fmt_num(fila.get("USD_m2_Homogeneizado"))),
        ("Ambientes / dormitorios / baños", f"{_fmt_num(fila.get('Ambientes'))} / "
                                            f"{_fmt_num(fila.get('Dormitorios'))} / {_fmt_num(fila.get('Baños'))}"),
        ("Expensas", f"{_texto(fila.get('Moneda_Expensas'))} {_fmt_num(fila.get('Expensas'))}"),
        ("Antigüedad (años)", _fmt_num(fila.get("Antiguedad"))),
        ("Dirección", _texto(fila.get("Direccion"))),
        ("Barrio (oficial)", f"{_texto(fila.get('Barrio'))} ({_texto(fila.get('Barrio_Oficial'))})"),
        ("Estado de la propiedad", _texto(fila.get("Estado_Propiedad"))),
        ("Estado de publicación", _texto(fila.get("Estado_Publicacion"))),
        ("Fecha de publicación", _texto(fila.get("Fecha_Publicacion"))),
        ("Amenities", ", ".join(amen) if amen else "–"),
    ]
    filas = "\n".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in datos)
    link = fila.get("Link")
    link_html = (f'<a href="{html.escape(link)}" rel="noopener noreferrer">{html.escape(link)}</a>'
                 if isinstance(link, str) and link.startswith("https://") else "–")
    descripcion = _texto(fila.get("Descripcion")).replace("\n", "<br>")
    return f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Aviso {int(fila['ID'])} — {_texto(fila.get('Titulo'))}</title>
<style>
body{{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;max-width:760px;margin:2rem auto;padding:0 1rem;color:#1f2328;line-height:1.5}}
h1{{font-size:1.35rem;margin-bottom:.25rem}} .n{{color:#59636e;font-size:.9rem}}
table{{border-collapse:collapse;width:100%;margin:1rem 0}} th,td{{text-align:left;padding:.35rem .5rem;border-bottom:1px solid #d1d9e0;vertical-align:top}}
th{{width:40%;font-weight:600}} .desc{{background:#f6f8fa;padding:1rem;border-radius:6px}}
</style></head><body>
<p class="n"><a href="../index.html">← Volver al dashboard</a></p>
<h1>{_texto(fila.get('Titulo'))}</h1>
<p class="n">Copia local del aviso {int(fila['ID'])}, con los datos extraídos de RE/MAX el {FECHA_EXTRACCION}.
El aviso original puede haberse vendido o dado de baja.</p>
<table>{filas}</table>
<h2>Descripción publicada</h2>
<div class="desc">{descripcion}</div>
<p class="n">Aviso original: {link_html}</p>
</body></html>
"""


def escribir_fichas(features, ids, destino=FICHAS_DIR):
    """Escribe una ficha por ID y devuelve {ID: ruta relativa al dashboard}."""
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    sub = features[features["ID"].isin(ids)]
    rutas = {}
    for fila in sub.to_dict("records"):
        nombre = f"{int(fila['ID'])}.html"
        (destino / nombre).write_text(ficha_html(fila), encoding="utf-8")
        rutas[int(fila["ID"])] = FICHAS_URL + nombre
    return rutas


# ORIGINAL (requiere internet)

def _redirigido_a_portada(url_final):
    """RE/MAX redirige los avisos dados de baja a la portada o a un listado genérico."""
    return "/listings/" not in urlparse(url_final).path


def _guardar_gz(contenido, ruta):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(ruta, "wb") as f:
        f.write(contenido)
    return ruta.relative_to(RAIZ).as_posix()


def wayback(url, sesion, timeout=15):
    """URL de la captura de Internet Archive más cercana a la fecha de extracción, o None."""
    try:
        r = sesion.get(WAYBACK_API, params={"url": url, "timestamp": FECHA_EXTRACCION.replace("-", "")},
                       timeout=timeout)
        snap = r.json().get("archived_snapshots", {}).get("closest", {})
        return snap.get("url") if snap.get("available") else None
    except Exception:
        return None


def descargar_original(id_, link, sesion, timeout=20):
    """Descarga HTML y JSON de detalle de un aviso. Devuelve una fila del índice."""
    from src.scraper_remax import HEADERS

    fila = {"ID": id_, "Link": link, "Estado_Original": "error",
            "Fecha_Descarga": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    try:
        r = sesion.get(link, headers={**HEADERS, "Accept": "text/html"}, timeout=timeout)
        if r.status_code == 404 or _redirigido_a_portada(r.url):
            fila["Estado_Original"] = "caido"
        elif r.ok:
            fila["Estado_Original"] = "ok"
            fila["Archivo_HTML"] = _guardar_gz(r.content, ORIGINALES_DIR / f"{id_}.html.gz")
            fila["SHA256_HTML"] = hashlib.sha256(r.content).hexdigest()
            slug = link[len(PREFIJO_LINK):] if link.startswith(PREFIJO_LINK) else None
            if slug:
                d = sesion.get(DETALLE_API.format(slug=slug), headers=HEADERS, timeout=timeout)
                if d.ok:
                    fila["Archivo_JSON"] = _guardar_gz(
                        json.dumps(d.json(), ensure_ascii=False).encode("utf-8"),
                        ORIGINALES_DIR / f"{id_}.json.gz")
    except Exception as e:  # red caída, timeout, etc.: se registra y se sigue
        fila["Estado_Original"] = f"error: {type(e).__name__}"
    if fila["Estado_Original"] != "ok":
        fila["Wayback_URL"] = wayback(link, sesion)
    return fila


# ÍNDICE

def leer_indice(ruta=INDICE):
    if Path(ruta).exists():
        return pd.read_csv(ruta)
    return pd.DataFrame(columns=COLUMNAS_INDICE)


def archivar(descargar=False, todos=False, pausa=1.0, features=BASE_FEATURES):
    """
    Genera las fichas locales y, con `descargar`, los originales. No vuelve a
    descargar avisos que ya figuran como "ok" en el índice. Devuelve el índice.
    """
    feat = pd.read_csv(features, low_memory=False) if not isinstance(features, pd.DataFrame) else features
    ids = list(feat["ID"]) if todos else ids_a_archivar()
    fichas = escribir_fichas(feat, ids)

    previo = leer_indice().set_index("ID")
    links = feat.set_index("ID")["Link"]
    filas = []
    sesion = None
    if descargar:
        import requests
        sesion = requests.Session()
    for id_ in ids:
        base = previo.loc[id_].to_dict() if id_ in previo.index else {}
        fila = {**{c: None for c in COLUMNAS_INDICE}, **base, "ID": id_, "Link": links.get(id_),
                "Ficha": fichas.get(id_)}
        if not fila.get("Estado_Original") or pd.isna(fila.get("Estado_Original")):
            fila["Estado_Original"] = "no_intentado"
        if descargar and fila["Estado_Original"] != "ok" and isinstance(fila["Link"], str):
            fila.update(descargar_original(id_, fila["Link"], sesion))
            time.sleep(pausa)
        filas.append(fila)

    indice = pd.DataFrame(filas, columns=COLUMNAS_INDICE).sort_values("ID")
    INDICE.parent.mkdir(parents=True, exist_ok=True)
    indice.to_csv(INDICE, index=False)
    return indice


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--descargar", action="store_true", help="descargar HTML y JSON originales (requiere internet)")
    p.add_argument("--todos", action="store_true", help="archivar todos los avisos, no solo los del tablero")
    p.add_argument("--pausa", type=float, default=1.0, help="segundos entre descargas")
    a = p.parse_args()
    idx = archivar(descargar=a.descargar, todos=a.todos, pausa=a.pausa)
    print(f"{len(idx)} avisos archivados en {FICHAS_DIR.relative_to(RAIZ)}/ e índice en {INDICE.relative_to(RAIZ)}")
    print(idx["Estado_Original"].value_counts().to_string())
