"""Read the verified two-piece SEC filing for the WFC FY2024 balance audit."""
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from lxml import etree

from .xbrl import NS_IX, NS_XBRLI, _contexts, _parse_number, _units


ACCESSION = '0000072971-25-000066'
PRIMARY = ('WFC_2024_000007297125000066.html', 'c5820850343c094b644c2b5b8369d80645509c4992467bef81dce7cdf14c5f83')
EXHIBIT = ('WFC_2024_exhibit13.html', '675413d667e0c43fb759a0993f4c470796ed3153fa4c4f979f74e54e142db121')
FACTS = {'f-288': 'us-gaap:Assets', 'f-312': 'us-gaap:Liabilities',
         'f-338': 'us-gaap:StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest'}
CONTEXT = 'c-24'
XB = f'{{{NS_XBRLI}}}'


def read_balance(root: Path) -> tuple[Decimal, Decimal, Decimal] | None:
    """Match the local copies of both pieces before joining their facts and resources."""
    folder = root / '.cache' / 'sec_filings_catalogue'
    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=True, huge_tree=True)
    trees = []
    try:
        for name, expected in (PRIMARY, EXHIBIT):
            path = folder / name
            if path.is_symlink() or not path.is_file():
                return None
            data = path.read_bytes()
            if sha256(data).hexdigest() != expected:
                return None
            trees.append(etree.fromstring(data, parser))
    except (OSError, etree.LxmlError):
        return None
    primary, exhibit = trees
    period, dims = _contexts(primary).get(CONTEXT, (None, ()))
    context = primary.find(f'.//{XB}context[@id="{CONTEXT}"]')
    if (not period or not period.is_instant or period.end != '2024-12-31' or dims or context is None or
            context.findtext(f'{XB}entity/{XB}identifier') != '0000072971' or
            context.find(f'{XB}entity/{XB}segment') is not None or context.find(f'{XB}scenario') is not None):
        return None
    units = _units(primary)
    values = {}
    for node in exhibit.iter(f'{{{NS_IX}}}nonFraction'):
        ref = node.get('id')
        if ref not in FACTS:
            continue
        if (ref in values or node.get('contextRef') != CONTEXT or node.get('name') != FACTS[ref]
                or units.get(node.get('unitRef')) != 'iso4217:USD' or node.get('decimals') != '-6'
                or node.get('scale') != '6' or node.get('sign') == '-'):
            return None
        number = _parse_number(''.join(node.itertext()), node.get('format'))
        if number is None:
            return None
        values[ref] = number.scaleb(6)
    if values.keys() != FACTS.keys():
        return None
    return values['f-288'], values['f-312'], values['f-338']
