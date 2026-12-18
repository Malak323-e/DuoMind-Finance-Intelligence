"""L'inventaire ne promeut jamais les candidats en données approuvées."""
import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import inventaire_financier_soutenance as inventory


class InventoryTests(unittest.TestCase):
    def test_inventory_is_complete_and_unreviewed(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'inventory.csv'
            with patch.object(inventory, 'OUTPUT', out):
                inventory.main()
            with out.open(encoding='utf-8-sig', newline='') as stream:
                rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 72)
        self.assertEqual(len({(r['bank'], r['year'], r['metric']) for r in rows}), 72)
        self.assertTrue(all(r['profile_reviewed'] == 'NO' for r in rows))
        for row in rows:
            if row['inventory_status'] == 'CANDIDAT_NON_VALIDE':
                self.assertEqual(row['value_pct_existing'], '')


if __name__ == '__main__':
    unittest.main()
