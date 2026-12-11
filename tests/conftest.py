"""
Bases compartidas por los tests.

Cada CSV de data/processed/ se lee una sola vez por sesión de pytest y se
reutiliza en todos los archivos de tests. Antes, varios tests volvían a leer el
mismo archivo (y algunos comparaban un CSV consigo mismo, con lo que nunca
podían fallar).
"""

import sys
from pathlib import Path

import pandas as pd
import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src.config import BASE_FEATURES, BASE_LIMPIA, DATA_DIR, PROCESSED_DIR  # noqa: E402


@pytest.fixture(scope="session")
def features():
    return pd.read_csv(BASE_FEATURES, low_memory=False)


@pytest.fixture(scope="session")
def limpia_ids():
    return pd.read_csv(BASE_LIMPIA, usecols=["ID"])


@pytest.fixture(scope="session")
def flipping_modelo():
    return pd.read_csv(PROCESSED_DIR / "flipping_modelo_economico.csv")


@pytest.fixture(scope="session")
def ranking_visitas():
    return pd.read_csv(PROCESSED_DIR / "ranking_visitas.csv")


@pytest.fixture(scope="session")
def oportunidades():
    return pd.read_csv(PROCESSED_DIR / "oportunidades_benchmark_ajustado.csv")


@pytest.fixture(scope="session")
def revision_manual():
    return pd.read_csv(DATA_DIR / "validation" / "revision_lista_visitas.csv")


@pytest.fixture(scope="session")
def datos_dashboard(features, oportunidades, ranking_visitas):
    from src.dashboard import preparar_datos
    return preparar_datos(features, oportunidades, ranking_visitas)


@pytest.fixture(scope="session")
def flipping_dashboard(flipping_modelo):
    from src.dashboard import preparar_flipping
    return preparar_flipping(flipping_modelo)
