import hashlib
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from packing_engine import l_diagram_seed_v2 as v2
from packing_engine.search import BudgetExpired

class LDiagramV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Generate the six-component fixture locally, without a downloaded diagram.
        from PIL import Image, ImageDraw

        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        source = Path(folder.name) / "six.png"
        image = Image.new("RGB", (240, 240), "white")
        draw = ImageDraw.Draw(image)
        draw.line([(1, 1), (119, 1), (119, 119), (238, 119),
                   (238, 238), (1, 238), (1, 1)], fill="black", width=2)
        for x, y in [(10, 10), (65, 10), (10, 65), (65, 65), (130, 130), (185, 130)]:
            draw.polygon([(x, y), (x + 20, y), (x + 20, y + 20),
                          (x + 40, y + 20), (x + 40, y + 40), (x, y + 40)],
                         fill=(216, 240, 248))
        image.save(source)
        cls.instance = dict(id="l-in-l-6", n=6, family="polygons_in_nonconvex",
                            shape={"kind": "l_tromino"})
        cls.target = dict(path=str(source), sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                          url="generated-fixture")

    def test_mask_shades_and_rejected_colors(self):
        colors=np.array([[216,240,248],[212,236,244],[237,255,255],[20,35,45],[255,255,255],[0,0,0],[255,255,0],[250,10,10],[10,14,15]],dtype=np.uint8)
        self.assertEqual(v2.blue_mask(colors).tolist(),[1,1,1,0,0,0,0,0,0])
    def test_hash_and_count_guards(self):
        with self.assertRaisesRegex(ValueError,'hash'):v2.extract(self.instance,dict(self.target,sha256='bad'))
        with self.assertRaisesRegex(ValueError,'count'):v2.extract(dict(self.instance,n=7),self.target)
    def test_deadline(self):
        with self.assertRaises(BudgetExpired):v2.extract(self.instance,self.target,time.process_time()-1)
    def test_residual_guard_not_weakened(self):
        with patch('packing_engine.diagram_batch._fit',return_value=(1,0,1)):
            with self.assertRaisesRegex(ValueError,'6.5%'):v2.extract(self.instance,self.target)
    def test_area_guard_not_weakened(self):
        with patch('packing_engine.diagram_batch._fit',return_value=(0,0,1)):
            with self.assertRaisesRegex(ValueError,'area'):v2.extract(self.instance,self.target)
    def test_scoped_wrapper_restores_after_error(self):
        from packing_engine import l_diagram_variant_v1 as wrapper
        original=wrapper.l_diagram_seed_v1.extract
        with patch.object(wrapper,'run_l_container',side_effect=RuntimeError('interrupted')):
            with self.assertRaises(RuntimeError):wrapper.run_variant({'l_diagram_version':'v2'},1,0,'unused')
        self.assertIs(wrapper.l_diagram_seed_v1.extract,original)

if __name__=='__main__':unittest.main()
