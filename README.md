# air-quality-pipeline — Pipeline de données sur la qualité de l'air

![CI](https://github.com/maximesd64-stack/air-quality-pipeline/actions/workflows/ci.yml/badge.svg)
![Daily](https://github.com/maximesd64-stack/air-quality-pipeline/actions/workflows/daily.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![SQL](https://img.shields.io/badge/SQL-SQLite%20%7C%20PostgreSQL-336791)
![License](https://img.shields.io/badge/license-MIT-green)

**▶ Rapport mis à jour chaque jour : [maximesd64-stack.github.io/air-quality-pipeline](https://maximesd64-stack.github.io/air-quality-pipeline/)**

Un pipeline **ELT incrémental** qui collecte chaque jour la qualité de l'air (PM2.5, PM10, NO2, ozone) de 8 grandes villes françaises. Il stocke les données brutes, les charge dans un entrepôt SQL, calcule des indicateurs en SQL, **contrôle la qualité des données**, puis publie un rapport HTML.

![Rapport généré](docs/report.jpg)

## Architecture

```mermaid
flowchart LR
    API[API Open-Meteo] -->|extract<br/>retries + backoff| RAW[(raw/<br/>JSON bruts)]
    RAW -->|load<br/>upsert idempotent| STG[(stg_air_quality)]
    STG -->|transform<br/>SQL| MARTS[(mart_daily<br/>mart_exceedances<br/>mart_city_summary)]
    MARTS --> CHECK{contrôles<br/>qualité}
    CHECK -->|échec| STOP[pipeline en erreur]
    CHECK -->|ok| REPORT[rapport HTML<br/>GitHub Pages]
```

| Couche | Contenu |
|---|---|
| **raw** | Réponses de l'API, inchangées, une par ville et par période (`raw/city=paris/2026-11-15_2026-12-14.json`). On peut tout rejouer sans rappeler l'API. |
| **staging** | Une ligne par ville, heure et polluant. Clé primaire `(city, measured_at, pollutant)`. |
| **marts** | Moyennes journalières, comparaison aux valeurs guides de l'OMS 2021, jours de dépassement, classement des villes. |

## Ce que le projet montre

- **Chargement incrémental.** Chaque ville a un *watermark* : le dernier jour chargé. Le run suivant repart de ce jour-là, qui pouvait être incomplet, au lieu de tout recharger.
- **Idempotence.** Relancer le pipeline ne crée jamais de doublons, grâce à `INSERT ... ON CONFLICT DO UPDATE`. Un test le vérifie.
- **SQL portable.** Le même SQL tourne sur SQLite (en local) et sur PostgreSQL (la CI le teste sur un vrai serveur PostgreSQL 16). Il utilise une CTE, `UNION ALL`, une fonction de fenêtre (`AVG ... OVER ... ROWS BETWEEN 7 PRECEDING`) et `RANK()`.
- **Des indicateurs fidèles aux définitions de l'OMS.** Moyenne sur 24 h pour les particules et le NO2. Pour l'ozone, maximum journalier de la moyenne glissante sur 8 h.
- **Une extraction robuste.** En cas d'erreur 5xx, de code 429 ou de coupure réseau, la requête est retentée avec un délai exponentiel (1 s, 2 s, 4 s). Une erreur 4xx n'est pas retentée, car c'est notre requête qui est fausse.
- **Contrôle qualité bloquant.** Données présentes, toutes les villes, polluants connus, valeurs plausibles, journées complètes, fraîcheur. Un contrôle en échec fait échouer le pipeline, et le rapport n'est pas publié.
- **Traçabilité.** La table `load_log` enregistre quel fichier a été chargé, quand, et combien de lignes il a produites ou rejetées.

### Un vrai problème de données détecté

Au premier run, le graphique chutait à 0 pour toutes les villes le dernier jour. En fait, l'API renvoie des zéros pour les heures **pas encore calculées**. Ce n'est pas de l'air pur.

Correction en deux temps :

1. Au chargement, une journée entièrement à 0 pour un polluant est traitée comme **manquante**. Le *watermark* reste donc avant ce jour, et le run suivant le recharge automatiquement quand les vraies valeurs existent.
2. Un nouveau contrôle qualité, `no_flat_zero_days`, fait échouer le pipeline si de telles journées arrivent quand même dans l'entrepôt.

## Résultats (15 novembre – 13 décembre 2026)

| Rang | Ville | PM2.5 moyen (µg/m³) |
|---|---|---|
| 1 | Strasbourg | 19,5 |
| 2 | Lyon | 19,1 |
| 3 | Paris | 15,9 |
| 4 | Bordeaux | 14,2 |
| 5 | Lille | 12,9 |
| 6 | Toulouse | 10,7 |
| 7 | Nantes | 10,1 |
| 8 | Marseille | 7,4 |

Sur ces 29 jours, la valeur guide de l'OMS pour les PM2.5 (15 µg/m³) est dépassée pendant **86 jours-ville sur 232**, et celle du NO2 pendant 76. Le run complet (8 villes, 22 272 mesures) prend environ 4 secondes.

Attention : ces données sont des **estimations du modèle européen CAMS**, pas des mesures de stations.

## Installation

```bash
git clone https://github.com/maximesd64-stack/air-quality-pipeline.git
cd air-quality-pipeline
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -e ".[dev]"
aqpipe run --days 30          # → data/report/index.html
```

Avec PostgreSQL :

```bash
pip install -e ".[postgres]"
export DATABASE_URL=postgresql://user:password@localhost:5432/aq
aqpipe run
```

## Automatisation

| Workflow | Quand | Ce qu'il fait |
|---|---|---|
| `ci.yml` | À chaque push | Lint, 11 tests sur SQLite (Python 3.10 et 3.13), puis les mêmes tests sur PostgreSQL 16 |
| `daily.yml` | Chaque jour à 6 h UTC | Lance le vrai pipeline et publie le rapport sur GitHub Pages, seulement si les contrôles passent |

Les tests n'appellent pas l'API : ils rejouent des réponses réelles enregistrées dans `tests/fixtures/`.

## Limites et pistes

- Le rapport est recalculé entièrement chaque jour. Avec des années de données, il faudrait des marts incrémentaux.
- Pistes : orchestration avec Airflow ou Dagster, transformations avec dbt, alertes (e-mail, Slack) quand un contrôle échoue.

## Sources et licence

Code sous licence MIT. Données [Open-Meteo](https://open-meteo.com/) (CC BY 4.0), issues du service européen [CAMS](https://atmosphere.copernicus.eu/). Valeurs guides : [OMS, 2021](https://www.who.int/publications/i/item/9789240034228).
