"""Odisha OSBCL deterministic extraction unit regression tests."""
from decimal import Decimal
import pytest
from app.modules.document_import.odisha_osbcl import recognized, _financials, _money, _count, _osbcl_rows
from app.modules.document_import.odisha_osbcl import _validate_line_amount


def test_loose_bottles_preserve_printed_amount_without_inventing_unit_rate():
    _validate_line_amount(51, Decimal('25644.05'), 0, 2, Decimal('4274.01'))
    _validate_line_amount(52, Decimal('18879.06'), 0, 4, Decimal('6293.02'))
    _validate_line_amount(1, Decimal('100'), 2, 1, Decimal('210'))
    with pytest.raises(ValueError, match='does not cover'):
        _validate_line_amount(1, Decimal('100'), 2, 1, Decimal('200'))
    with pytest.raises(ValueError, match='disagrees'):
        _validate_line_amount(1, Decimal('100'), 2, 0, Decimal('210'))

def test_osbcl_profile_is_specific():
    assert recognized("Odisha State Beverages Corporation Ltd\nDELIVERY CHALLAN CUM INVOICE")
    assert not recognized("West Bengal State Beverages Corporation Ltd\nDELIVERY CHALLAN CUM INVOICE")

def test_indian_grouping_and_financial_reconciliation():
    summary = """Sub Total
13,99,646.23
Sub Total
13,99,646.23
VAT
4,89,876.18
TCS
37,790.00
Total
19,27,312.41
"""
    values=_financials(summary)
    assert values["subtotal"] + values["vat"] + values["tcs"] == values["total"]
    assert _money("1,19,567.40") == Decimal("119567.40")

def test_conflicting_subtotal_blocks_purchase():
    with pytest.raises(ValueError,match="conflicting"):
        _financials("Sub Total\n10.00\nSub Total\n12.00\nVAT\n2.00\nTCS\n1.00\nTotal\n13.00")

def test_case_count_rejects_decimal_fraction():
    with pytest.raises(ValueError):
        _count("2.5")

def test_merged_continuation_grid_preserves_product_and_printed_subtotal():
    rows = [
        ["SlProduct\nNo.Category", "", "Item Name", "Pack\nSize", "Rate /\nCase",
         "Qty\n(In\nCases)", "", "Qty\n(in loose\nunits)", "MGER\nValue\n(In Rs.)", "Amount\n(In Rs.)"],
        ["77WHISKY (IMFL)", "Seagram's Royal Stag Superior Whisky\n(180)", "", "180ML",
         "6,922.32", "19", "", "0", "92,989.99", "1,31,524.08"],
        ["", "", "", "", "Sub Total", "200", "", "0", "9,77,123.58", "13,80,137.70"],
        ["", "", "", "", "", "Sub Total", "", "", "", "13,80,137.70"],
    ]
    canonical = _osbcl_rows(rows)
    assert canonical[0] == ["77", "WHISKY (IMFL)", "Seagram's Royal Stag Superior Whisky\n(180)",
                            "180ML", "6,922.32", "19", "0", "92,989.99", "1,31,524.08"]
    assert canonical[1][4:] == ["Sub Total", "200", "0", "9,77,123.58", "13,80,137.70"]
    assert len(canonical) == 2

def test_malformed_continuation_grid_fails_closed():
    rows = [
        ["SlProduct\nNo.Category", "", "Item Name", "Pack\nSize", "Rate /\nCase",
         "Qty\n(In\nCases)", "", "Qty\n(in loose\nunits)", "MGER\nValue\n(In Rs.)", "Amount\n(In Rs.)"],
        ["77WHISKY (IMFL)", "Whisky", "unexpected", "180ML", "10.00", "1", "", "0", "10.00", "10.00"],
    ]
    with pytest.raises(ValueError, match="unexpected column layout"):
        _osbcl_rows(rows)


def test_eight_column_merged_serial_category_and_footer():
    rows = [
        ['SlProduct\nNo.Category', 'Item Name', 'Pack Size', 'Rate / Case',
         'Qty (In Cases)', 'Qty (in loose units)', 'MGER Value (In Rs.)', 'Amount (In Rs.)'],
        ['1VODKA (IMFL)', 'Vodka', '750ML', '6765.00', '10', '0', '49236.00', '67650.00'],
        ['', '', '', 'Sub Total', '10', '0', '49236.00', '67650.00'],
        ['Total LPL : 10', '', '', '', '', '', '', ''],
    ]
    result = _osbcl_rows(rows)
    assert result == [
        ['1', 'VODKA (IMFL)', 'Vodka', '750ML', '6765.00', '10', '0', '49236.00', '67650.00'],
        ['', '', '', '', 'Sub Total', '10', '0', '49236.00', '67650.00'],
    ]


def test_nine_column_table_stops_after_printed_product_subtotal():
    from app.modules.document_import.odisha_osbcl import HEADERS
    product = ['1', 'WHISKY', 'Whisky', '180ML', '100.00', '1', '0', '50.00', '100.00']
    subtotal = ['', '', '', '', 'Sub Total', '1', '0', '50.00', '100.00']
    assert _osbcl_rows([list(HEADERS), product, subtotal,
                        ['Total LPL : 134.73', '', '', '', '', '', '', '', '']]) == [product, subtotal]


def test_merged_serial_may_be_between_category_lines():
    from app.modules.document_import.odisha_osbcl import _split_serial_category
    assert _split_serial_category('WHISKY\n85\n(IMFL)') == ('85', 'WHISKY (IMFL)')
    assert _split_serial_category('85WHISKY (IMFL)') == ('85', 'WHISKY (IMFL)')
    assert _split_serial_category('WHISKY\n85\n86\n(IMFL)') is None


def test_layouts_with_verified_blank_spacers():
    from app.modules.document_import.odisha_osbcl import HEADERS
    product = ['1', 'WHISKY', 'Whisky', '180ML', '100.00', '1', '0', '50.00', '100.00']
    subtotal = ['', '', '', '', 'Sub Total', '1', '0', '50.00', '100.00']
    outer = [['', *row, ''] for row in (list(HEADERS), product, subtotal)]
    assert _osbcl_rows(outer) == [product, subtotal]
    outer[1][0] = 'unexpected'
    with pytest.raises(ValueError, match='spacer'):
        _osbcl_rows(outer)
    merged = [
        ['SlProductNo.Category', '', *list(HEADERS[2:])],
        ['1WHISKY', 'Whisky', '', *product[3:]],
        subtotal,
    ]
    assert _osbcl_rows(merged) == [product, subtotal]


@pytest.mark.parametrize('bad_tax', [False, True])
def test_summary_subtotal_is_authoritative_and_both_values_survive(monkeypatch, bad_tax):
    from types import SimpleNamespace
    from app.modules.document_import import pdf_extractor as pe
    from app.modules.document_import.odisha_osbcl import extract_osbcl, HEADERS
    from app.modules.document_import.service import DocumentImportService
    import json
    text = '''Odisha State Beverages Corporation Ltd
Delivery Challan Cum Invoice
Invoice No.: INV(SAM) / 2026-2027 / 123
Invoice Date: 02/07/2026
Token No.: OD-TEST
Depot Name: TEST
Retailer Code: 1967
Item Name Qty In Cases Qty In Loose Units
Sub
Total
99.98
VAT
10.00
TCS
1.00
Total
110.98
'''
    if bad_tax:
        text = text.replace('110.98', '111.98')
    rows = [list(HEADERS), ['1', 'WHISKY', 'Test Whisky', '750ML', '100.00', '1', '0', '50.00', '100.00'],
            ['', '', '', '', 'Sub Total', '1', '0', '50.00', '100.00']]
    table = SimpleNamespace(rows=[SimpleNamespace(cells=row) for row in rows])
    page = SimpleNamespace(get_text=lambda mode: text, find_tables=lambda: SimpleNamespace(tables=[table]))
    monkeypatch.setattr(pe, '_horizontal_page_chars', lambda page: [])
    monkeypatch.setattr(pe, '_horizontal_cell_text', lambda cell, *args: cell)
    if bad_tax:
        with pytest.raises(ValueError, match='grand total'):
            extract_osbcl([page])
        return
    doc, meta = extract_osbcl([page])
    financials = doc.invoiceFinancials
    assert financials['subtotal'] == financials['financialSummarySubtotal'] == '99.98'
    assert financials['printedTableSubtotal'] == financials['itemAmountSum'] == '100.00'
    assert financials['subtotalDifference'] == '-0.02'
    assert doc.items[0].invoiceAmount == '100.00'
    service = DocumentImportService(None)
    monkeypatch.setattr(service, 'get_items', lambda *args: [{'raw_data_json': json.dumps({'sourceState': 'ODISHA', 'invoiceFinancials': financials})}])
    handoff = service.get_invoice_financials({}, 'job')
    assert handoff['subTotal'] == handoff['totalAmount'] == '99.98'
    assert handoff['sourceFinancials']['itemAmountSum'] == '100.00'
