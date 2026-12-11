"""
Tests del archivo local de avisos (src/archivo_avisos.py): el dashboard no debe
depender de que RE/MAX mantenga publicados los avisos.

Ejecutar desde la raíz del repositorio:  python -m pytest tests/
"""

import pandas as pd

from src import archivo_avisos as aa
from src.dashboard import construir_json_flipping, construir_json, fichas_locales


def test_ficha_escapa_el_texto_del_aviso():
    fila = dict(ID=1, Titulo="<script>alert(1)</script>", Descripcion="Linea 1\nLinea <b>2</b>",
                Precio_Valor=100_000.0, Link="https://www.remax.com.ar/listings/x", Pileta=True)
    h = aa.ficha_html(fila)
    assert "<script>alert" not in h and "&lt;script&gt;" in h
    assert "Linea 1<br>Linea &lt;b&gt;2&lt;/b&gt;" in h
    assert "USD 100.000" in h and "Pileta" in h


def test_detecta_aviso_dado_de_baja():
    assert aa._redirigido_a_portada("https://www.remax.com.ar/")
    assert not aa._redirigido_a_portada("https://www.remax.com.ar/listings/venta-2-amb")


def test_todas_las_candidatas_y_unidades_de_flipping_tienen_copia_local(ranking_visitas, flipping_modelo):
    fichas = fichas_locales()
    ids = set(ranking_visitas["ID"]) | set(flipping_modelo["ID"])
    faltan = ids - set(fichas)
    assert not faltan, f"sin copia local: {sorted(faltan)[:5]}... (correr python -m src.archivo_avisos)"
    for ruta in fichas.values():
        assert (aa.FICHAS_DIR.parent / ruta).is_file()


def test_indice_bien_formado():
    idx = aa.leer_indice()
    assert list(idx.columns) == aa.COLUMNAS_INDICE
    assert idx["ID"].is_unique
    assert idx["Estado_Original"].notna().all()
    ok = idx["Estado_Original"].eq("ok")
    assert idx.loc[ok, "Archivo_HTML"].notna().all() and idx.loc[ok, "SHA256_HTML"].notna().all()


def test_dashboard_enlaza_las_copias(datos_dashboard, flipping_dashboard):
    fichas = fichas_locales()
    js = construir_json(datos_dashboard, fichas)
    con_copia = [f for f in js["data"]["ficha"] if f]
    assert len(con_copia) == datos_dashboard["ID"].isin(list(fichas)).sum() > 0
    jf = construir_json_flipping(flipping_dashboard, fichas)
    assert all(jf["data"]["ficha"])
