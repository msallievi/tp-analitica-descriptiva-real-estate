"""
Controles de consistencia sobre los datos procesados versionados.

Verifican que los archivos de data/processed/ correspondan a la misma versión
del análisis (criterio de trazabilidad de la consigna). Si un notebook se
vuelve a correr y algún control falla, hay que revisar el cambio antes de
subirlo.
"""

import sys
from pathlib import Path

import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src.benchmark import NIVELES_COMPARABLES, benchmark_jerarquico, clasificar_oportunidad
from src.config import MIN_COMPARABLES, UMBRAL_GAP
from src.patrones import clasificar_estado

# Las bases (features, flipping_modelo, ranking_visitas, ...) vienen de
# tests/conftest.py y se leen una sola vez por sesión.


def test_base_limpia_sin_duplicados(limpia_ids):
    limpia = limpia_ids
    assert len(limpia) == 9_500
    assert limpia["ID"].is_unique


def test_umbral_de_gap_es_el_documentado():
    """El README y los resultados reportados usan un umbral de 25 %."""
    assert UMBRAL_GAP == 25


def test_clasificacion_respeta_umbral_de_gap_y_p25(features):
    baratas = features[features["Clasificacion_Oportunidad"].isin(["Barata", "Barata_requiere_verificacion"])]
    assert len(baratas) > 0
    assert (baratas["Gap_Subvaluacion_pct"] >= UMBRAL_GAP).all()
    assert (baratas["USD_m2_Homogeneizado"] <= baratas["P25_USD_m2_Comparable"]).all()
    assert not baratas["Estado_Propiedad"].eq("Necesita_obra").any()
    # Hay avisos con brecha ≥ 25 % que NO son baratas por estar sobre el P25:
    # el criterio del P25 efectivamente filtra.
    sobre_p25 = (features["Gap_Subvaluacion_pct"] >= UMBRAL_GAP) \
        & (features["USD_m2_Homogeneizado"] > features["P25_USD_m2_Comparable"])
    assert sobre_p25.any()
    assert not features.loc[sobre_p25, "Clasificacion_Oportunidad"].str.startswith("Barata").any()


def test_clasificacion_exportada_se_reproduce(features):
    """Recalcular la clasificación con el código actual da la misma columna exportada."""
    assert (clasificar_oportunidad(features) == features["Clasificacion_Oportunidad"]).all()


def test_benchmark_y_p25_se_reproducen(features):
    """Mediana y P25 de los comparables (notebook 03, sección del benchmark) se recalculan igual."""
    r = benchmark_jerarquico(features, "USD_m2_Homogeneizado", NIVELES_COMPARABLES,
                             features["Flag_Comparable_Valido"].astype(bool), min_n=MIN_COMPARABLES)
    pd.testing.assert_series_equal(r["Q50"], features["Benchmark_USD_m2"], check_names=False)
    pd.testing.assert_series_equal(r["Q25"], features["P25_USD_m2_Comparable"], check_names=False)
    con = features["Benchmark_USD_m2"].notna()
    assert (features.loc[con, "P25_USD_m2_Comparable"] <= features.loc[con, "Benchmark_USD_m2"]).all()
    assert (features.loc[con, "N_Comparables"] >= MIN_COMPARABLES).all()


def test_per_conservador_es_el_p25_de_comparables_reciclados(features):
    """El escenario conservador del PER usa el P25 de comparables en buen estado o reciclados."""
    ref = (features["Estado_Agrupado"].eq("Buen_o_reciclada")
           & ~features["Reciclado_Parcial"].astype(bool)
           & ~features["Flag_Extremo"].fillna(False).astype(bool)
           & ~features["Flag_Ambientes_Dudoso"].fillna(False).astype(bool))
    obra = features["Estado_Propiedad"].eq("Necesita_obra")
    per = benchmark_jerarquico(features, "USD_m2_Homogeneizado", NIVELES_COMPARABLES, ref, obra,
                               min_n=MIN_COMPARABLES, leave_one_out=False)
    pd.testing.assert_series_equal(per["Q25"], features["PER_USD_m2_P25"], check_names=False)
    pd.testing.assert_series_equal(per["Q50"], features["PER_USD_m2_Base"], check_names=False)
    esperado = features["PER_USD_m2_P25"] * features["Superficie_Homogeneizada_m2"]
    pd.testing.assert_series_equal(features["PER_Conservador"], esperado, check_names=False)


def test_per_ordenado_por_escenario(features):
    per = features.dropna(subset=["PER_Base"])
    assert (per["PER_Conservador"] <= per["PER_Base"]).all()
    assert (per["PER_Base"] <= per["PER_Optimista"]).all()


def test_flipping_consistente_con_features(features, flipping_modelo):
    flip = flipping_modelo
    evaluables = features["Precio_Valor"].gt(0) & features["PER_Base"].gt(0) & features["Superficie_Cubierta_m2"].gt(0)
    assert len(flip) == evaluables.sum()
    assert flip["ID"].is_unique
    assert set(flip["ID"]) <= set(features["ID"])


def test_ranking_visitas_solo_confirmadas(ranking_visitas, features):
    rv = ranking_visitas
    assert rv["ID"].is_unique
    # Confirmadas por ambos métodos: las dos brechas superan el umbral de 25 %
    assert (rv["Gap_Hedonico_pct"] >= UMBRAL_GAP).all() and (rv["Gap_Benchmark_pct"] >= UMBRAL_GAP).all()
    # y el USD/m² está en el cuartil inferior de sus comparables
    m = rv[["ID"]].merge(features[["ID", "USD_m2_Homogeneizado", "P25_USD_m2_Comparable"]], on="ID")
    assert len(m) == len(rv)
    assert (m["USD_m2_Homogeneizado"] <= m["P25_USD_m2_Comparable"]).all()


@pytest.mark.parametrize("texto, esperado", [
    ("departamento a reciclar en caballito", "Necesita_obra"),
    ("excelente estado, muy luminoso", "Buen_estado"),
    ("departamento de 3 ambientes", "Sin_clasificar"),
])
def test_clasificador_de_estado(texto, esperado):
    assert clasificar_estado(pd.Series([texto]))[0] == esperado
