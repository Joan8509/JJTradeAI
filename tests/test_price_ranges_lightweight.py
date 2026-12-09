from pathlib import Path
import builtins,runpy
from unittest import TestCase
from unittest.mock import patch


class PremiumLoadingTests(TestCase):
    def test_real_premium_lookup_does_not_import_analysis_libraries(self):
        original=builtins.__import__
        def guarded(name,*args,**kwargs):
            if name in ('pandas','live_market'):
                raise AssertionError('Premium lookup imported analysis: '+name)
            return original(name,*args,**kwargs)
        with patch.object(builtins,'__import__',side_effect=guarded):
            module=runpy.run_path(str(Path(__file__).resolve().parents[1]/'price_ranges.py'))
            low,high=module['optimal_option_premium']('QQQ')
        self.assertGreater(high,low);self.assertGreater(low,0)
