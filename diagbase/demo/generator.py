"""Re-export (phase 1, until P1-10).

The real estate generator moved to :mod:`diagbase.domaines.immobilier.demo.generator`;
its generic part (result, statistics, defaults) to :mod:`diagbase.demo.resultat`."""

from __future__ import annotations

from diagbase.demo.resultat import DEFAULT_DOCX_RATIO as DEFAULT_DOCX_RATIO
from diagbase.demo.resultat import GenerationResult as GenerationResult
from diagbase.demo.resultat import compute_stats as compute_stats
from diagbase.demo.resultat import default_duplicate_count as default_duplicate_count
from diagbase.domaines.immobilier.demo.generator import BIENS_COLUMNS as BIENS_COLUMNS
from diagbase.domaines.immobilier.demo.generator import CABINETS as CABINETS
from diagbase.domaines.immobilier.demo.generator import CLASSES as CLASSES
from diagbase.domaines.immobilier.demo.generator import (
    COMMENTAIRES_ANOMALIE as COMMENTAIRES_ANOMALIE,
)
from diagbase.domaines.immobilier.demo.generator import COMMENTAIRES_NV as COMMENTAIRES_NV
from diagbase.domaines.immobilier.demo.generator import DIAG_COLUMNS as DIAG_COLUMNS
from diagbase.domaines.immobilier.demo.generator import LOCALISATIONS as LOCALISATIONS
from diagbase.domaines.immobilier.demo.generator import MATERIAUX as MATERIAUX
from diagbase.domaines.immobilier.demo.generator import N_BIENS as N_BIENS
from diagbase.domaines.immobilier.demo.generator import NOMS_VOIES as NOMS_VOIES
from diagbase.domaines.immobilier.demo.generator import OPERATEURS_NOMS as OPERATEURS_NOMS
from diagbase.domaines.immobilier.demo.generator import (
    OPERATEURS_PAR_CABINET as OPERATEURS_PAR_CABINET,
)
from diagbase.domaines.immobilier.demo.generator import ORGANISMES as ORGANISMES
from diagbase.domaines.immobilier.demo.generator import POINTS_ELEC as POINTS_ELEC
from diagbase.domaines.immobilier.demo.generator import POINTS_GAZ as POINTS_GAZ
from diagbase.domaines.immobilier.demo.generator import RISQUES as RISQUES
from diagbase.domaines.immobilier.demo.generator import SECTIONS as SECTIONS
from diagbase.domaines.immobilier.demo.generator import TYPES as TYPES
from diagbase.domaines.immobilier.demo.generator import VILLES as VILLES
from diagbase.domaines.immobilier.demo.generator import VOIES as VOIES
from diagbase.domaines.immobilier.demo.generator import BienFictif as BienFictif
from diagbase.domaines.immobilier.demo.generator import Cabinet as Cabinet
from diagbase.domaines.immobilier.demo.generator import DocSpec as DocSpec
from diagbase.domaines.immobilier.demo.generator import Operateur as Operateur
from diagbase.domaines.immobilier.demo.generator import Referentiel as Referentiel
from diagbase.domaines.immobilier.demo.generator import _address_variants as _address_variants
from diagbase.domaines.immobilier.demo.generator import _apply_error as _apply_error
from diagbase.domaines.immobilier.demo.generator import _choose_bien as _choose_bien
from diagbase.domaines.immobilier.demo.generator import _eligible as _eligible
from diagbase.domaines.immobilier.demo.generator import _entry as _entry
from diagbase.domaines.immobilier.demo.generator import _error_options as _error_options
from diagbase.domaines.immobilier.demo.generator import _fautes_reference as _fautes_reference
from diagbase.domaines.immobilier.demo.generator import _generate_liasses as _generate_liasses
from diagbase.domaines.immobilier.demo.generator import _plant_duplicates as _plant_duplicates
from diagbase.domaines.immobilier.demo.generator import _random_date as _random_date
from diagbase.domaines.immobilier.demo.generator import _resultat as _resultat
from diagbase.domaines.immobilier.demo.generator import _systematic_codes as _systematic_codes
from diagbase.domaines.immobilier.demo.generator import _written_mesure as _written_mesure
from diagbase.domaines.immobilier.demo.generator import build_attendu as build_attendu
from diagbase.domaines.immobilier.demo.generator import build_canonique as build_canonique
from diagbase.domaines.immobilier.demo.generator import build_referentiel as build_referentiel
from diagbase.domaines.immobilier.demo.generator import generate as generate
from diagbase.domaines.immobilier.demo.generator import ground_truth as ground_truth
from diagbase.domaines.immobilier.demo.generator import plan_documents as plan_documents
from diagbase.domaines.immobilier.demo.generator import render_spec as render_spec
from diagbase.domaines.immobilier.demo.generator import write_reference as write_reference
