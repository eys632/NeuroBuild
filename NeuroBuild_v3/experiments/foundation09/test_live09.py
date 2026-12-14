"""No live endpoints. Exercise fail-closed inventory and membership."""
import os
import unittest
from pathlib import Path
from unittest.mock import patch
import live09 as live


class GuardTest(unittest.TestCase):
    def test_block_unexpected_allocation_even_if_ps_empty(self):
        with patch.object(live,'config',return_value=dict(CUDA_VISIBLE_DEVICES='selected')), \
                patch.object(live,'belongs',return_value=True),patch.object(live,'get') as api:
            for row in (('different',91,'C'),('different',89,'G'),('selected',11,'G')):
                with patch.object(live,'process_rows',return_value=[row]), self.assertRaises(RuntimeError):
                    live.observe(1)
            api.assert_not_called()

    def test_mixed_inventory(self):
        for entry in ('', 'msg="inference compute" library=Vulkan filter_id=1 end',
                      'msg="inference compute" library=CUDA filter_id=other end'):
            with patch.object(live,'cuda_only'),patch.object(live,'device',return_value={'uuid':'approved'}), \
                 patch.object(live,'listener',return_value=10), \
                 patch.object(Path,'resolve',return_value=live.LAB/'pilot'/'serve.log'), \
                 patch.object(Path,'read_text',return_value=entry+'\ndefault context'),self.assertRaises(RuntimeError):
                live.discovery(10)

    def test_no_plugin(self):
        with patch.object(Path,'resolve',return_value=live.TOOLS/'lib/ollama'), \
             patch.object(Path,'rglob',return_value=[Path('libggml-vulkan.so')]),self.assertRaises(RuntimeError):
            live.cuda_only()

    def test_unverified_listener(self):
        with patch.object(live,'listener',return_value=None),self.assertRaises(RuntimeError):
            live.guard()
        with patch.object(live.subprocess,'check_output',return_value='LISTEN 0 128 0.0.0.0:11506 0.0.0.0:*'):
            with self.assertRaises(RuntimeError):
                live.listener()


if __name__=='__main__':
    unittest.main()
