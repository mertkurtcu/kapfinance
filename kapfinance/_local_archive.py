"""Read selected KAP archive members without a persistent catalog or network access."""

from collections import defaultdict
from dataclasses import dataclass, field
import os
from pathlib import Path
import stat
from typing import Dict, Iterator, List, Optional, Tuple
from uuid import UUID, uuid4

from .enumeration import EnumerationInterpretation, Status, _HISTORICAL_CONFIG, _enumerate_archive
from .metadata import MetadataInterpretation, _FILENAME, extract_metadata
from .models import SourceReportRef
from .source import IngestedSource, ingest_file


@dataclass(frozen=True)
class LocalFiling:
    """One in-memory metadata execution and the exact inputs used to produce it."""

    source: IngestedSource
    enumeration: EnumerationInterpretation
    metadata: MetadataInterpretation
    execution_id: UUID = field(default_factory=uuid4)

    def statement_inputs(
        self, *, allow_profile_replay: bool,
    ) -> Tuple[IngestedSource, EnumerationInterpretation, MetadataInterpretation]:
        """Return the same capture for the statement parser's verification pass."""
        return self.source, self.enumeration, self.metadata


def _linked(info: os.stat_result) -> bool:
    """Exclude links and Windows junctions from the directory walk."""
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _index(root: Path, ticker: str, disclosure: Optional[str]) -> Dict[str, List[Path]]:
    """Build a query-local nominal quarter index from names, without opening files."""
    periods: Dict[str, List[Path]] = defaultdict(list)
    pending = [root]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    if not _linked(entry.stat(follow_symlinks=False)):
                        pending.append(Path(entry.path))
                    continue
                if not entry.name.lower().endswith(".xls"):
                    continue
                match = _FILENAME.fullmatch(entry.name[:-4] + ".xls")
                if match is None or match[1].upper() != ticker:
                    continue
                if disclosure is not None and match[2] != disclosure:
                    continue
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISREG(info.st_mode) and not _linked(info):
                    periods[f"{match[3]}-Q{match[4]}"].append(Path(entry.path))
    return periods


def _file_state(path: Path) -> Tuple[int, int, int, int, int]:
    """Detect replacements and ordinary concurrent changes around a binary read."""
    info = path.lstat()
    if _linked(info) or not stat.S_ISREG(info.st_mode):
        raise OSError(f"Expected a regular local report: {path}")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _interpret(source: IngestedSource, nominal: str) -> LocalFiling:
    """Require the reviewed archive layout and an independently stated filing period."""
    enumeration = _enumerate_archive(source).interpretation
    if enumeration.status is not Status.COMPLETE:
        issue = enumeration.diagnostics[0]
        raise ValueError(f"{enumeration.status.value}: {issue.detail_code or issue.code.value}")
    run = extract_metadata(source, enumeration)
    metadata = run.interpretation
    if metadata is None:
        raise ValueError(f"Metadata extraction failed: {run.status.value}")
    report = metadata.report_metadata
    year, quarter = report.nominal_fiscal_year, report.nominal_fiscal_quarter
    if year is None or quarter is None or f"{year:04d}-Q{quarter}" != nominal:
        raise ValueError(f"Missing or conflicting report period for filename quarter {nominal}")
    return LocalFiling(source, enumeration, metadata)


def local_filings(
    root: Path, ticker: str, *, disclosure: Optional[str], report_id: Optional[str],
    first: Optional[str], last: Optional[str],
) -> Iterator[LocalFiling]:
    """Read all competing versions in the requested filename window in stable order."""
    periods = _index(root, ticker, disclosure)
    for nominal in sorted(periods):
        if (first and nominal < first) or (last and nominal > last):
            continue
        for path in sorted(periods[nominal], key=str):
            before = _file_state(path)
            source = ingest_file(path, source_namespace="local-kap-archive",
                                 max_bytes=_HISTORICAL_CONFIG.max_source_bytes)
            if _file_state(path) != before:
                raise OSError(f"Report changed during ingestion: {path}")
            # The archive adapter supports one physical report per document.
            if report_id is not None and SourceReportRef(source.document.sha256, 0).report_id != report_id:
                continue
            try:
                yield _interpret(source, nominal)
            except ValueError as exc:
                raise ValueError(f"Cannot interpret {path.name}: {exc}") from exc
