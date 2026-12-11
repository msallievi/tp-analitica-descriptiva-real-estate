"""
Tests unitarios (con datos sintéticos) de la definición de propiedad "barata":
umbral de brecha del 25 % y cuartil inferior (P25) de los comparables.

También cubren las particiones de la validación cruzada (duplicados agrupados y
extremos marcados solo con el entrenamiento).

Ejecutar desde la raíz del repositorio:  python -m pytest tests/
"""

import numpy as np
import pandas as pd
import pytest

from src.benchmark import benchmark_jerarquico, clasificar_oportunidad
from src.config import UMBRAL_GAP
from src.modelos import (asignar_pliegues, clasificar_barata_doble, grupos_duplicados,
                         marcar_extremos_entrenamiento)


def aviso(**kw):
    base = dict(Gap_Subvaluacion_pct=30.0, USD_m2_Homogeneizado=1_500.0,
                P25_USD_m2_Comparable=1_800.0, Benchmark_USD_m2=2_200.0,
                Estado_Propiedad="Buen_estado", Descripcion="Luminoso",
                Flag_Atipico_Bajo=False, Flag_Outlier_Multivariado=False,
                Flag_Coordenadas_Invalidas=False)
    base.update(kw)
    return base


def clasificar(*avisos):
    return list(clasificar_oportunidad(pd.DataFrame(list(avisos))))


# --- Umbral del 25 % ------------------------------------------------------------

@pytest.mark.parametrize("gap, esperado", [
    (UMBRAL_GAP - 0.01, "Precio_de_mercado"),
    (UMBRAL_GAP, "Barata"),                 # el umbral es inclusivo (≥)
    (UMBRAL_GAP + 0.01, "Barata"),
])
def test_borde_del_umbral_de_gap(gap, esperado):
    assert clasificar(aviso(Gap_Subvaluacion_pct=gap)) == [esperado]


def test_umbral_configurable():
    a = aviso(Gap_Subvaluacion_pct=20.0)
    assert list(clasificar_oportunidad(pd.DataFrame([a]), umbral_gap=15)) == ["Barata"]
    assert list(clasificar_oportunidad(pd.DataFrame([a]))) == ["Precio_de_mercado"]


# --- Condición del P25 ------------------------------------------------------------

@pytest.mark.parametrize("usd_m2, esperado", [
    (1_799.0, "Barata"),
    (1_800.0, "Barata"),                    # igual al P25: cuenta (≤)
    (1_801.0, "Precio_de_mercado"),         # brecha ≥ 25 % pero sobre el P25
])
def test_borde_del_p25(usd_m2, esperado):
    assert clasificar(aviso(USD_m2_Homogeneizado=usd_m2)) == [esperado]


def test_barata_con_flags_requiere_verificacion_y_necesita_obra_no_es_barata():
    assert clasificar(
        aviso(Flag_Atipico_Bajo=True),
        aviso(Descripcion=np.nan),
        aviso(Estado_Propiedad="Necesita_obra"),
        aviso(Benchmark_USD_m2=np.nan),
    ) == ["Barata_requiere_verificacion", "Barata_requiere_verificacion",
          "A_refaccionar_con_descuento", "Sin_benchmark"]


def test_clasificacion_doble_aplica_umbral_y_p25():
    d = pd.DataFrame({
        "Benchmark_USD_m2":       [2000.0, 2000.0, 2000.0, 2000.0, 2000.0],
        "USD_m2_Homogeneizado":   [1500.0, 1500.0, 1500.0, 1520.0, 1900.0],
        "P25_USD_m2_Comparable":  [1600.0, 1600.0, 1400.0, 1600.0, 1800.0],
        "Pred_USD_m2_Propio":     [2000.0, 1800.0, 2000.0, 2000.0, 2000.0],
        "Estado_Propiedad":       ["Buen_estado"] * 5,
    })
    # brechas benchmark: 25 / 25 / 25 / 24 / 5 ; hedónica: 25 / 16,7 / 25 / 24 / 5
    r = clasificar_barata_doble(d, umbral_gap=25)["Categoria_Doble"].tolist()
    assert r == ["Confirmada_por_ambos", "Solo_benchmark", "Solo_hedonico", "No_barata", "No_barata"]


# --- Cálculo del P25 en el benchmark jerárquico ----------------------------------

def _mercado(n_fino=12, n_amplio=30, semilla=0):
    rng = np.random.default_rng(semilla)
    filas = [dict(Barrio="A", Amb="2", v=float(x)) for x in rng.normal(2000, 200, n_fino)]
    filas += [dict(Barrio="B", Amb="2", v=float(x)) for x in rng.normal(2500, 300, n_amplio)]
    filas += [dict(Barrio="C", Amb="2", v=float(x)) for x in rng.normal(3000, 300, 3)]
    df = pd.DataFrame(filas)
    df["Todo"] = "CABA"
    return df


NIVELES = {1: ["Barrio", "Amb"], 2: ["Todo", "Amb"]}   # como en el proyecto, siempre 2+ columnas


def test_p25_y_mediana_son_los_cuantiles_de_los_comparables():
    df = _mercado()
    r = benchmark_jerarquico(df, "v", NIVELES, pd.Series(True, index=df.index),
                             min_n=10, leave_one_out=False)
    a = df["Barrio"].eq("A")
    assert r.loc[a, "Q25"].eq(np.quantile(df.loc[a, "v"], 0.25)).all()
    assert r.loc[a, "Q50"].eq(np.quantile(df.loc[a, "v"], 0.50)).all()
    con = r["Q50"].notna()
    assert (r.loc[con, "Q25"] <= r.loc[con, "Q50"]).all() and (r.loc[con, "Q50"] <= r.loc[con, "Q75"]).all()
    assert r.loc[a, "Nivel"].eq(1).all()


def test_p25_con_leave_one_out_excluye_al_propio_aviso():
    df = _mercado()
    r = benchmark_jerarquico(df, "v", NIVELES, pd.Series(True, index=df.index), min_n=10)
    i = df.index[df["Barrio"].eq("A")][0]
    otros = df.loc[df["Barrio"].eq("A") & (df.index != i), "v"]
    assert r.at[i, "Q25"] == pytest.approx(np.quantile(otros, 0.25))
    assert r.at[i, "N"] == len(otros)


def test_sin_suficientes_comparables_se_amplia_el_grupo():
    df = _mercado()
    r = benchmark_jerarquico(df, "v", NIVELES, pd.Series(True, index=df.index),
                             min_n=10, leave_one_out=False)
    c = df["Barrio"].eq("C")                # solo 3 avisos: pasa al nivel 2 (toda la base)
    assert r.loc[c, "Nivel"].eq(2).all()
    assert r.loc[c, "Q25"].eq(np.quantile(df["v"], 0.25)).all()


# --- Validación cruzada sin fuga ---------------------------------------------------

def _avisos_cv():
    return pd.DataFrame({
        "Direccion": ["Calle 1", "calle 1 ", "Calle 2", None, None, "Calle 3", "Calle 3"],
        "Precio_Valor": [100.0, 100.0, 90.0, 80.0, 80.0, 70.0, 75.0],
        "Ambientes": [2, 2, 3, 1, 1, 2, 2],
    }, index=[10, 11, 12, 13, 14, 15, 16])


def test_grupos_duplicados():
    g = grupos_duplicados(_avisos_cv())
    assert g[10] == g[11]                   # misma dirección (normalizada), precio y ambientes
    assert g[13] != g[14]                   # sin dirección: no se asume duplicado
    assert g[15] != g[16]                   # misma dirección, distinto precio
    assert g.nunique() == 6


@pytest.mark.parametrize("semilla", range(5))
def test_pliegues_mantienen_juntos_los_duplicados(semilla):
    d = pd.concat([_avisos_cv()] * 20, ignore_index=True)
    d["Direccion"] = d["Direccion"] + d.index.map(lambda i: f"-{i // 7}")
    p = asignar_pliegues(d, k=5, semilla=semilla, grupos=grupos_duplicados(d))
    assert set(p) == set(range(5))
    assert (p.groupby(grupos_duplicados(d)).nunique() == 1).all()


def test_extremos_se_estiman_solo_con_entrenamiento():
    rng = np.random.default_rng(1)
    def base(n):
        return pd.DataFrame({v: rng.lognormal(7, 0.2, n) for v in
                             ["Precio_m2_Total", "Precio_Valor", "Superficie_Total_m2"]})
    train = base(400)
    test = base(50)
    test.iloc[0, 0] = train["Precio_m2_Total"].max() * 20    # extremo
    ext_e, ext_p = marcar_extremos_entrenamiento(train, test)
    assert ext_p.iloc[0] and ext_p.iloc[1:].sum() <= 1
    # Agregar avisos extremos a la prueba no cambia lo que se marca en entrenamiento
    test_mas = pd.concat([test, test.iloc[[0]] * 5])
    ext_e2, _ = marcar_extremos_entrenamiento(train, test_mas)
    pd.testing.assert_series_equal(ext_e, ext_e2)
