import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import geopandas as gpd


def stratified_sample_validated(
    df: gpd.GeoDataFrame,
    groupby_column: str,
    bias_column: str = None,
    random_state: int = 1,
    fractional_power: float = None,
    confidence_z: float = 1.96,  # 95% confidence
    margin_error: float = 0.05,
    p_est: float = 0.5,
    min_samples: int = 30  # minimum per class for meaningful validation
) -> gpd.GeoDataFrame:
    """Draw a statistically-validated random sample from each group in `groupby_column`."""
    df = df.copy()

    assert groupby_column in df.columns

    samples = []

    for class_val in sorted(df[groupby_column].unique(), key=str):
        group_df = df[df[groupby_column] == class_val]
        N = len(group_df)

        if N == 0:
            continue

        # Initial sample size without finite population correction
        n = (confidence_z**2 * p_est * (1 - p_est)) / (margin_error**2)
        # Apply finite population correction
        n = n / (1 + ((n - 1) / N))
        n = int(np.ceil(min(max(n, min_samples), N)))  # Clip to [min_samples, N]

        if bias_column == "area":
            weights = group_df.geometry.area
        elif bias_column is not None:
            weights = group_df[bias_column]
        else:
            weights = None

        if weights is not None:
            if fractional_power == 0:
                weights = np.log1p(weights)
            elif fractional_power is not None:
                weights = weights ** fractional_power
            # pandas.sample() with replace=False rejects any weight distribution
            # where a single weight exceeds 1/n, even after our own normalization,
            # because its internal renormalization can push a borderline weight over
            # the limit. Use numpy's Generator.choice directly — it handles arbitrary
            # weight distributions without this constraint.
            w = weights.values.astype(float)
            w /= w.sum()
            rng = np.random.default_rng(random_state)
            idx = rng.choice(len(group_df), size=n, replace=False, p=w)
            sampled = group_df.iloc[idx]
        else:
            sampled = group_df.sample(n=n, random_state=random_state)
        samples.append(sampled)
        print(f"  {class_val}: {len(sampled)} of {N}", file=sys.stderr)

    return pd.concat(samples, ignore_index=True)


def map_accuracy_prep(df: gpd.GeoDataFrame, mapped_cls_col: str) -> gpd.GeoDataFrame:
    """Add the columns expected by MapAccuracy for manual review of sampled features."""
    df = df.copy()
    df['mapped'] = df[mapped_cls_col].astype(str) # Contains class the feature was mapped as
    df['truth'] = df['mapped'] # Should initially contain the same as 'mapped' by MapAccuracy will re-write this attribute if the user changes it to reflect an error in the mapping
    df['checked'] = pd.Series(-1, index=df.index, dtype='int8')
    df['comment'] = pd.Series([None] * len(df), dtype='object')
    return df


def sample_group(df: gpd.GeoDataFrame, n_groups: int) -> gpd.GeoDataFrame:
    """Assign each row to one of `n_groups` review batches, round-robin."""
    df = df.copy()
    df['sample_group'] = np.arange(len(df)) % n_groups
    df['sample_group'] = df['sample_group'].astype('int8')  # small int type
    return df


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Draw a stratified, statistically-validated sample of features from a "
            "vector dataset (one stratum per value of --groupby-column), and "
            "prepare the output for manual map-accuracy review."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    parser.add_argument(
        "--input", "-i", required=True, type=Path,
        help="Input vector file (GeoPackage, Shapefile, etc.)"
    )
    parser.add_argument(
        "--output", "-o", required=True, type=Path,
        help="Output vector file path for the sampled features"
    )
    parser.add_argument(
        "--groupby-column", "-g", required=True, metavar="COLUMN",
        help="Column to stratify the sample by, e.g. a land-use class column"
    )
    parser.add_argument(
        "--n-groups", default=1, type=int, metavar="N",
        help="Number of review batches to split the output into (written to a "
             "'sample_group' column)"
    )
    parser.add_argument(
        "--bias-column", "-b", default=None, metavar="COLUMN",
        help="Optional column to weight sampling by. Use 'area' to weight by "
             "geometry area, or name a numeric column. Default: unweighted "
             "random sampling"
    )
    parser.add_argument(
        "--fractional-power", "-f", default=None, type=float, metavar="POWER",
        help="Optional power transform applied to --bias-column weights before "
             "sampling (must be < 1). Use 0 for a log1p transform"
    )
    parser.add_argument(
        "--random-state", "-r", default=None, type=int,
        help="Random seed for reproducible sampling. If not given, a random "
             "seed is generated and printed so the run can be reproduced later"
    )
    parser.add_argument(
        "--confidence-z", default=1.96, type=float,
        help="Z-score for the desired confidence level (1.96 = 95%% confidence)"
    )
    parser.add_argument(
        "--margin-error", default=0.05, type=float,
        help="Acceptable margin of error for the sample-size calculation"
    )
    parser.add_argument(
        "--min-samples", default=30, type=int,
        help="Minimum number of samples drawn from each stratum"
    )
    parser.add_argument(
        "--no-explode", action="store_true",
        help="Do not split multipart geometries into single-part features "
             "before sampling"
    )
    parser.add_argument(
        "--ignore-null-groups", action="store_true",
        help="Exclude rows where --groupby-column is null or an empty/whitespace string"
    )

    args = parser.parse_args(argv)

    if args.fractional_power is not None and args.fractional_power >= 1:
        parser.error("--fractional-power must be < 1")
    if args.n_groups < 1:
        parser.error("--n-groups must be >= 1")

    return args


def main(argv=None) -> int:
    args = parse_args(argv)

    if not args.input.exists():
        print(f"Input file not found: {args.input}", file=sys.stderr)
        return 1

    df = gpd.read_file(args.input)

    if args.groupby_column not in df.columns:
        print(f"--groupby-column {args.groupby_column!r} not found in {args.input}", file=sys.stderr)
        return 1

    if args.bias_column not in (None, "area") and args.bias_column not in df.columns:
        print(f"--bias-column {args.bias_column!r} not found in {args.input}", file=sys.stderr)
        return 1

    if args.ignore_null_groups:
        null_mask = df[args.groupby_column].isna() | (df[args.groupby_column].astype(str).str.strip() == "")
        n_dropped = null_mask.sum()
        if n_dropped:
            print(f"Ignoring {n_dropped} rows with null/empty '{args.groupby_column}'", file=sys.stderr)
        df = df[~null_mask]

    if not args.no_explode:
        df = df.explode(column=None, ignore_index=False, index_parts=False)

    random_state = args.random_state
    if random_state is None:
        random_state = int(np.random.default_rng().integers(0, 2**32 - 1))
        print(
            f"No --random-state given; using random seed {random_state} "
            f"(pass --random-state {random_state} to reproduce this sample)",
            file=sys.stderr,
        )

    print(f"Sampling per stratum of '{args.groupby_column}':", file=sys.stderr)
    df = stratified_sample_validated(
        df,
        groupby_column=args.groupby_column,
        bias_column=args.bias_column,
        random_state=random_state,
        fractional_power=args.fractional_power,
        confidence_z=args.confidence_z,
        margin_error=args.margin_error,
        min_samples=args.min_samples,
    )

    df = map_accuracy_prep(df, args.groupby_column)
    df = sample_group(df, args.n_groups)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    df.to_file(args.output)
    print(f"Wrote {len(df)} features to {args.output}", file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
