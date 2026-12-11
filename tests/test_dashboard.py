"""
Tests del dashboard (src/dashboard.py): las cifras que muestra deben coincidir
con las de las notebooks 07, 09 y 11, y el HTML versionado debe estar al día.
"""

import json
import re

import pandas as pd
import pytest

from src.config import UMBRAL_GAP
from src.dashboard import DESTINO, construir_json, construir_json_flipping


def _json_embebido(html, nombre):
    m = re.search(rf"const {nombre} = (\{{.*?\}});\n", html)
    assert m, f"no se encontró {nombre} en el dashboard"
    return json.loads(m.group(1))


@pytest.fixture(scope="module")
def html_versionado():
    return DESTINO.read_text(encoding="utf-8")


def test_candidatas_son_baratas_confirmadas(datos_dashboard, oportunidades, features):
    """
    Las candidatas de mayor confianza (ranking de visitas) deben ser baratas
    según la definición completa (clasificación de la notebook 03) y estar
    confirmadas por el benchmark ajustado (notebook 11). Se cruza contra las
    bases de origen, no contra el propio ranking.
    """
    ids = set(datos_dashboard.loc[datos_dashboard["Confianza"], "ID"])
    assert ids
    cat = oportunidades.set_index("ID")["Categoria_Doble"]
    clas = features.set_index("ID")["Clasificacion_Oportunidad"]
    assert (cat.loc[list(ids)] == "Confirmada_por_ambos").all()
    assert (clas.loc[list(ids)] == "Barata").all()


def test_dashboard_versionado_esta_al_dia(html_versionado, datos_dashboard, flipping_dashboard):
    """dashboard/index.html contiene exactamente los datos que genera src/dashboard.py hoy."""
    assert _json_embebido(html_versionado, "DATOS") == construir_json(datos_dashboard)
    assert _json_embebido(html_versionado, "FLIP") == construir_json_flipping(flipping_dashboard)


def test_flipping_del_dashboard_refleja_el_modelo(flipping_dashboard, features):
    """Las unidades del tablero de flipping son las que necesitan obra y tienen PER."""
    f = flipping_dashboard
    estado = features.set_index("ID")["Estado_Propiedad"]
    assert f["ID"].is_unique
    assert (estado.loc[f["ID"]] == "Necesita_obra").all()
    js = construir_json_flipping(f)
    assert sum(x is not None and x > 0 for x in js["data"]["roic"]) == (f["ROI_Conservador_pct"].round(1) > 0).sum()


def test_json_columnas_del_mismo_largo(datos_dashboard, flipping_dashboard):
    for js in (construir_json(datos_dashboard), construir_json_flipping(flipping_dashboard)):
        assert all(len(v) == js["n"] for v in js["data"].values())


def test_baratas_del_dashboard_cumplen_la_definicion_que_muestra(datos_dashboard, features):
    """Barata según el benchmark = brecha ≥ 25 % y USD/m² ≤ P25 de los comparables."""
    d = datos_dashboard.merge(features[["ID", "P25_USD_m2_Comparable"]], on="ID")
    b = d[d["Cat"].isin(["Confirmada_por_ambos", "Solo_benchmark"])]
    assert len(b) > 0
    assert (b["Gap_Benchmark_pct"] >= UMBRAL_GAP).all()
    assert (b["USD_m2_Homogeneizado"] <= b["P25_USD_m2_Comparable"]).all()
    a = d[d["Cat"].isin(["Confirmada_por_ambos", "Solo_hedonico"])]
    assert (a["Gap_Hedonico_pct"] >= UMBRAL_GAP).all()
    # Y en sentido inverso: las que no se marcan no cumplen ambas condiciones a la vez
    no = d[d["Cat"].isin(["No_barata", "Solo_hedonico"])]
    assert not ((no["Gap_Benchmark_pct"] >= UMBRAL_GAP)
                & (no["USD_m2_Homogeneizado"] <= no["P25_USD_m2_Comparable"])).any()


def test_estado_de_publicacion_informado(datos_dashboard):
    d = datos_dashboard
    assert d["Publicacion"].isin(["Activo", "Reservado", "En negociación", "Sin dato"]).all()
    assert (d["Publicacion"] != "Sin dato").mean() > 0.99
