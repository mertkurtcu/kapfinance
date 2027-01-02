"""Read selected KAP archive members without a persistent catalog or network access."""

from collections import defaultdict
from dataclasses import dataclass, field
import os
from pathlib import Path
import stat
from typing import Dict, Iterator, List, Match, Optional, Tuple
from uuid import UUID, uuid4

from .enumeration import (
    EnumerationInterpretation, EnumerationRun, Status, _HISTORICAL_CONFIG, _WEB_EXPORT_CONFIG,
    _enumerate_archive, enumerate_source,
)
from .metadata import MetadataInterpretation, MetadataRun, _FILENAME, extract_metadata
from .models import SourceReportRef
from .source import IngestedSource, ingest_file


@dataclass(frozen=True)
class LocalFiling:
    """One in-memory metadata execution and the exact inputs used to produce it."""

    source: IngestedSource
    enumeration: EnumerationInterpretation
    metadata: MetadataInterpretation
    execution_id: UUID = field(default_factory=uuid4)
    # Compatible KAP replay can require new parser bindings. Keep the original
    # metadata and execution together for selection and observation provenance.
    replay_metadata: Optional[MetadataInterpretation] = field(default=None, repr=False)

    def statement_inputs(
        self, *, allow_profile_replay: bool,
    ) -> Tuple[IngestedSource, EnumerationInterpretation, MetadataInterpretation]:
        """Return the same capture for the statement parser's verification pass."""
        return self.source, self.enumeration, self.replay_metadata or self.metadata


def _linked(info: os.stat_result) -> bool:
    """Exclude links and Windows junctions from the directory walk."""
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def archive_name(name: str) -> Optional[Match[str]]:
    """Recognize filename candidates without changing the recorded source name."""
    if not name.lower().endswith(".xls"):
        return None
    return _FILENAME.fullmatch(name[:-4] + ".xls")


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
                match = archive_name(entry.name)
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


def _read_source(path: Path) -> IngestedSource:
    """Capture one regular file and reject changes detected during the read."""
    before = _file_state(path)
    source = ingest_file(path, source_namespace="local-kap-archive",
                         max_bytes=_HISTORICAL_CONFIG.max_source_bytes)
    if _file_state(path) != before:
        raise OSError(f"Report changed during ingestion: {path}")
    return source


def _interpret_runs(
    source: IngestedSource, nominal: Optional[str], *, allow_web_export: bool = False,
) -> Tuple[EnumerationRun, MetadataRun]:
    """Keep both full executions for admission, including their original diagnostics."""
    scan = _enumerate_archive(source)
    if allow_web_export and scan.interpretation.status is not Status.COMPLETE:
        export = enumerate_source(source, config=_WEB_EXPORT_CONFIG)
        if export.interpretation.status is Status.COMPLETE:
            scan = export
    enumeration = scan.interpretation
    if enumeration.status is not Status.COMPLETE:
        issue = enumeration.diagnostics[0]
        raise ValueError(f"{enumeration.status.value}: {issue.detail_code or issue.code.value}")
    run = extract_metadata(source, enumeration)
    metadata = run.interpretation
    if metadata is None:
        raise ValueError(f"Metadata extraction failed: {run.status.value}")
    report = metadata.report_metadata
    year, quarter = report.nominal_fiscal_year, report.nominal_fiscal_quarter
    if year is None or quarter is None or (nominal is not None and f"{year:04d}-Q{quarter}" != nominal):
        context = f"for filename quarter {nominal}" if nominal is not None else "in document"
        raise ValueError(f"Missing or conflicting report period {context}")
    return scan, run


def read_local_runs(path: Path) -> Tuple[IngestedSource, EnumerationRun, MetadataRun]:
    """Capture and interpret a single trusted local report without losing run evidence."""
    source = _read_source(path)
    match = archive_name(path.name)
    nominal = f"{match[3]}-Q{match[4]}" if match else None
    scan, run = _interpret_runs(source, nominal, allow_web_export=True)
    return source, scan, run


def read_local_filing(path: Path) -> LocalFiling:
    """Open exactly one local archive member or downloaded KAP export, without discovery."""
    source, scan, run = read_local_runs(path)
    assert run.interpretation is not None
    return LocalFiling(source, scan.interpretation, run.interpretation)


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
            source = _read_source(path)
            # The archive adapter supports one physical report per document.
            if report_id is not None and SourceReportRef(source.document.sha256, 0).report_id != report_id:
                continue
            try:
                scan, run = _interpret_runs(source, nominal)
                assert run.interpretation is not None
                yield LocalFiling(source, scan.interpretation, run.interpretation)
            except ValueError as exc:
                raise ValueError(f"Cannot interpret {path.name}: {exc}") from exc
