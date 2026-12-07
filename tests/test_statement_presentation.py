"""Statement-specific metadata stays scoped to the physical statement."""
from kapfinance.models import Scope
from test_metadata_resolution import fixture,extract


def test_scope_and_scale_heterogeneity():
    i=extract(fixture(header={0:('1.000 TL','Unconsolidated'),1:('1.000.000 TL','Consolidated')}))
    assert i.statements[0].scope is Scope.UNCONSOLIDATED
    assert i.statements[1].scope is Scope.CONSOLIDATED
    assert [s.monetary_scale for s in i.statements]==[1000,1000000,1,1]
    assert i.report_metadata.scope is Scope.UNKNOWN
    assert i.report_metadata.raw_scope is None
    assert not hasattr(i.report_metadata,'currency')
    assert any(x.code.value=='MIXED_PRESENTATION' for x in i.issues)


def test_duplicate_periods_not_collapsed():
    i=extract(fixture(change={1:['Current Period 01.04.2025 - 31.12.2025']*2}));s=i.statements[1]
    assert len(s.contexts)==2 and s.contexts[0].evidence_id!=s.contexts[1].evidence_id
    assert s.contexts[0].start==s.contexts[1].start


def _bank_grid(bad_grid=False, unknown=False):
    from kapfinance.enumeration import Family
    from test_metadata_resolution import instant
    raw = fixture(Family.BANKS)
    role = 'banks_role_210011'
    anchor = f'<tr class="{role}-row-1 abstract-row">'.encode()
    start = raw.index(anchor)
    end = raw.index(b'</tr>', start) + len(b'</tr>')
    first = (f'<tr class="{role}-row-1 abstract-row">'
             '<td colspan="3" class="taxonomy-field-title"><span class="content-en">Example</span></td>'
             f'<td class="context-header" colspan="3">{instant()}</td>'
             f'<td class="context-header" colspan="3">{instant("31.12.2024", True)}</td></tr>')
    second = f'<tr class="{role}-row-2"><td colspan="3">Context</td>'
    for j, token in enumerate(('TC', 'FC', 'Total') * 2):
        span = ' colspan="2"' if bad_grid and j == 0 else ''
        klass = 'context-header taxonomy-dimensional-header-cell'
        if unknown and j == 0:
            token = 'Unrecognized period'
            klass = 'context-header'
        second += f'<td class="{klass}"{span}>{token}</td>'
    second += '</tr>'
    return raw[:start] + (first + second).encode() + raw[end:]


def test_bank_grid_parent_proof():
    from kapfinance.metadata import ContextKind
    i = extract(_bank_grid())
    s = i.statements[0]
    parents = [c.evidence_id for c in s.contexts if c.kind is ContextKind.PERIOD]
    children = [c for c in s.contexts if c.kind is ContextKind.QUALIFIER]
    assert len(children) == 6
    assert [c.parent_period_evidence_id for c in children] == [parents[0]] * 3 + [parents[1]] * 3


def test_c21_unknown_bank_grid_preserves_dates():
    from test_metadata_resolution import START, END
    i = extract(_bank_grid(bad_grid=True))
    assert (i.current_coverage_start, i.current_coverage_end) == (START, END)
    assert all(c.parent_period_evidence_id is None for c in i.statements[0].contexts if c.qualifier)


def test_c22_unclassified_bank_context_blocks_end():
    from test_metadata_resolution import START
    i = extract(_bank_grid(bad_grid=True, unknown=True))
    assert i.current_coverage_start == START
    assert i.current_coverage_end is None
