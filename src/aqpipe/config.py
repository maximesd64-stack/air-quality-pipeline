"""Cities, pollutants and settings."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class City:
    slug: str
    name: str
    latitude: float
    longitude: float


CITIES: tuple[City, ...] = (
    City("paris", "Paris", 48.8566, 2.3522),
    City("lyon", "Lyon", 45.7640, 4.8357),
    City("marseille", "Marseille", 43.2965, 5.3698),
    City("lille", "Lille", 50.6292, 3.0573),
    City("toulouse", "Toulouse", 43.6047, 1.4442),
    City("bordeaux", "Bordeaux", 44.8378, -0.5792),
    City("nantes", "Nantes", 47.2184, -1.5536),
    City("strasbourg", "Strasbourg", 48.5734, 7.7521),
)


@dataclass(frozen=True)
class Pollutant:
    code: str  # Open-Meteo variable name
    label: str
    guideline: float  # WHO 2021 air quality guideline, µg/m³
    averaging: str  # what the guideline is compared with


# WHO global air quality guidelines (2021).
POLLUTANTS: tuple[Pollutant, ...] = (
    Pollutant("pm2_5", "PM2.5", 15.0, "moyenne sur 24 h"),
    Pollutant("pm10", "PM10", 45.0, "moyenne sur 24 h"),
    Pollutant("nitrogen_dioxide", "NO2", 25.0, "moyenne sur 24 h"),
    Pollutant("ozone", "O3", 100.0, "maximum journalier de la moyenne sur 8 h"),
)
POLLUTANT_CODES = tuple(p.code for p in POLLUTANTS)

API_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///data/warehouse.db"
    data_dir: Path = Path("data")
    cities: tuple[City, ...] = field(default=CITIES)

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @classmethod
    def from_env(cls) -> Settings:
        data_dir = Path(os.environ.get("AQ_DATA_DIR", "data"))
        default_db = f"sqlite:///{(data_dir / 'warehouse.db').as_posix()}"
        return cls(database_url=os.environ.get("DATABASE_URL", default_db), data_dir=data_dir)
