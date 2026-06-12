import numpy as np
import pandas as pd
import geopandas as gpd
import pytest
from shapely.geometry import box

from stratified_sample import (
    map_accuracy_prep,
    parse_args,
    sample_group,
    stratified_sample_validated,
)


def _make_gdf(n_a: int, n_b: int) -> gpd.GeoDataFrame:
    """Build a GeoDataFrame with two strata ('A', 'B') of square polygons of
    increasing size, so geometry area can be used as a bias column."""
    n = n_a + n_b
    geoms = [box(0, 0, i + 1, i + 1) for i in range(n)]
    cls = ["A"] * n_a + ["B"] * n_b
    return gpd.GeoDataFrame({"cls": cls}, geometry=geoms, crs="EPSG:3857")


def test_min_samples_clips_to_group_size():
    # Group "B" has fewer rows than min_samples, so all of it is sampled.
    df = _make_gdf(n_a=50, n_b=8)
    sampled = stratified_sample_validated(df, groupby_column="cls", min_samples=10, random_state=1)

    counts = sampled["cls"].value_counts()
    assert counts["B"] == 8
    # Group "A" (N=50) yields n=45 with the default confidence/margin settings.
    assert counts["A"] == 45


def test_reproducible_with_same_random_state():
    df = _make_gdf(n_a=50, n_b=8)
    first = stratified_sample_validated(df, groupby_column="cls", min_samples=10, random_state=42)
    second = stratified_sample_validated(df, groupby_column="cls", min_samples=10, random_state=42)

    assert first["cls"].tolist() == second["cls"].tolist()
    pd.testing.assert_frame_equal(first.reset_index(drop=True), second.reset_index(drop=True))


def test_area_bias_column_runs_and_returns_expected_total():
    df = _make_gdf(n_a=50, n_b=8)
    sampled = stratified_sample_validated(
        df, groupby_column="cls", bias_column="area", min_samples=10, random_state=1
    )
    assert len(sampled) == 45 + 8


def test_fractional_power_log1p_transform_runs():
    df = _make_gdf(n_a=50, n_b=8)
    sampled = stratified_sample_validated(
        df,
        groupby_column="cls",
        bias_column="area",
        fractional_power=0,
        min_samples=10,
        random_state=1,
    )
    assert len(sampled) == 45 + 8


def test_map_accuracy_prep_adds_expected_columns():
    df = _make_gdf(n_a=3, n_b=2)
    prepped = map_accuracy_prep(df, "cls")

    assert prepped["mapped"].tolist() == df["cls"].astype(str).tolist()
    assert prepped["truth"].tolist() == prepped["mapped"].tolist()
    assert (prepped["checked"] == -1).all()
    assert prepped["checked"].dtype == "int8"
    assert prepped["comment"].isna().all()


def test_sample_group_assigns_round_robin():
    df = _make_gdf(n_a=10, n_b=0)
    grouped = sample_group(df, n_groups=3)

    assert grouped["sample_group"].tolist() == [0, 1, 2, 0, 1, 2, 0, 1, 2, 0]
    assert grouped["sample_group"].dtype == "int8"


def test_parse_args_random_state_defaults_to_none():
    args = parse_args([
        "--input", "in.gpkg",
        "--output", "out.gpkg",
        "--groupby-column", "cls",
    ])
    assert args.random_state is None


def test_parse_args_rejects_fractional_power_ge_1():
    with pytest.raises(SystemExit):
        parse_args([
            "--input", "in.gpkg",
            "--output", "out.gpkg",
            "--groupby-column", "cls",
            "--fractional-power", "1.0",
        ])


def test_parse_args_rejects_zero_n_groups():
    with pytest.raises(SystemExit):
        parse_args([
            "--input", "in.gpkg",
            "--output", "out.gpkg",
            "--groupby-column", "cls",
            "--n-groups", "0",
        ])
