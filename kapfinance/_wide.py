"""Lossless statement presentation with one reported observation per populated cell."""

from typing import Dict, Iterator, List, Mapping, Tuple

import numpy as np
import pandas as pd

from ._filing_selection import SelectionConflict
from ._general_statement import GeneralStatement, source_row_token


_PERIOD = ("period_end", "period_start", "period_kind", "period_relation", "duration_label")
_Cell = Tuple[tuple, tuple]


def row_keys(statement: GeneralStatement) -> Dict[int, str]:
    """Use the source layout as well as the displayed caption to identify rows."""
    role = statement.presentation.role_raw
    keys = {}
    for row in statement.rows:
        if row.row_block_context is not None:
            # Equity repeats its rows in separate physical blocks for each period.
            key = f"block:{row.row_ordinal - row.row_block_context.row_ordinal}"
        elif row.typed_parent_row_ordinal is not None:
            key = f"typed:{keys[row.typed_parent_row_ordinal]}"
        else:
            key = source_row_token(row, role) or f"ordinal:{row.row_ordinal}"
        keys[row.row_ordinal] = key
    return keys


class _Observations(Mapping[_Cell, dict]):
    """Sparse evidence keyed by axis labels, stable when a frame is reordered."""

    def __init__(self, cells: Dict[_Cell, dict]) -> None:
        self._cells = cells

    def __getitem__(self, key: _Cell) -> dict:
        # pandas renders missing MultiIndex components as NaN, NaT or NA.
        def normalize(labels: tuple) -> tuple:
            return tuple(None if not isinstance(x, tuple) and pd.isna(x) else x for x in labels)

        row, column = key
        return self._cells[normalize(row), normalize(column)].copy()

    def __iter__(self) -> Iterator[_Cell]:
        return iter(self._cells)

    def __len__(self) -> int:
        return len(self._cells)

    def __deepcopy__(self, memo: dict) -> "_Observations":
        # pandas copies attrs on selection. Each lookup already returns a fresh
        # record containing only scalars, tuples and immutable source models.
        return self


def _row_fields(observations: List[dict]) -> List[str]:
    fields = ["account"]
    if "account_id" in observations[0]:
        fields.extend(("account_id", "mapping_status"))
    if any(row["section"] is not None for row in observations):
        fields.append("section")
    fields.extend(("statement_role", "source_row", "scope", "currency", "scale"))
    if any(row["qualifier"] is not None for row in observations):
        fields.append("qualifier")
    if any(row["column_dimension"] is not None for row in observations):
        fields.append("equity_row_kind")
    return fields


def wide_frame(observations: List[dict]) -> pd.DataFrame:
    """Check all coordinates before building the matrix. Never aggregate or coerce values."""
    fields = _row_fields(observations)
    names = list(fields)
    if "equity_row_kind" in fields:
        names.extend(("dimension_index", "dimension_path", "is_subtotal"))
    rows: Dict[tuple, int] = {}
    periods = set()
    cells: Dict[_Cell, dict] = {}
    filings = {}
    for fact in observations:
        nominal = (fact["filing_year"], fact["filing_quarter"])
        if filings.setdefault(nominal, fact["report_id"]) != fact["report_id"]:
            raise SelectionConflict("Multiple filings for one nominal period in wide presentation. "
                                    "Select a report_id or a single filing version.")
        row = tuple(fact[field] for field in fields)
        dimension = fact["column_dimension"]
        if dimension is not None:
            path = tuple(header.evidence.raw_text for header in dimension.path)
            row += (dimension.source_index, path, dimension.is_subtotal)
        period = tuple(fact[field] for field in _PERIOD)
        if (row, period) in cells or fact.get("mapping_reason") == "competing_rows_for_account_context":
            raise SelectionConflict(f"Competing observations for {fact['account']!r} at {period[0]} "
                                    "in wide presentation. Use presentation='full' to inspect the sources.")
        rows.setdefault(row, len(rows))
        periods.add(period)
        cells[row, period] = fact

    ordered = sorted(periods, key=lambda p: (p[0], p[1] or p[0], p[2], p[3], p[4] or ""))
    columns = {key: i for i, key in enumerate(ordered)}
    amounts = np.full((len(rows), len(columns)), None, dtype=object)
    for (row, column), fact in cells.items():
        amounts[rows[row], columns[column]] = fact["amount"]
    frame = pd.DataFrame(amounts, dtype=object,
                         index=pd.MultiIndex.from_tuples(list(rows), names=names),
                         columns=pd.MultiIndex.from_tuples(ordered, names=_PERIOD))
    frame.attrs["observations"] = _Observations(cells)
    return frame
