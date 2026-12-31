"""
Node-type filtering for the PrimeKG loader. The full PrimeKG dataset is
dominated by molecular-biology edges (protein-protein interactions,
biological_process/molecular_function/cellular_component hierarchies) that
aren't relevant to an AA certification exam and are the main reason the
full load blows past Supabase's 500MB free-tier database cap. Filtering to
clinically-relevant node types (drug, disease, effect/phenotype, anatomy)
before loading cuts the dataset dramatically while keeping what actually
matters for generating anesthesia questions.
"""
from scripts.load_primekg import edge_passes_filter


def test_edge_between_two_kept_types_passes():
    assert edge_passes_filter("drug", "disease", keep_types={"drug", "disease"}) is True


def test_edge_with_one_excluded_type_is_filtered_out():
    # e.g. drug -> gene/protein: mechanism-level detail, not exam-relevant
    assert edge_passes_filter("drug", "gene/protein", keep_types={"drug", "disease"}) is False


def test_edge_between_two_excluded_types_is_filtered_out():
    assert edge_passes_filter("gene/protein", "gene/protein", keep_types={"drug", "disease"}) is False


def test_no_filter_keeps_everything():
    assert edge_passes_filter("gene/protein", "biological_process", keep_types=None) is True
