"""Round-trip the public collection without using private photographs or a live NAS."""
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory

from custom_themes import _png_dimensions, valid_id
from paint_series import build, collection, encode, web_bundle


class SeriesTests(unittest.TestCase):
    def test_catalog_is_additive_and_matches_the_browser(self):
        catalog = dict(collection())
        self.assertEqual(len(catalog), 30)
        self.assertEqual(len({t['name'] for t in catalog.values()}), 30)
        self.assertEqual(len({t['series'] for t in catalog.values()}), 6)
        root = Path(__file__).resolve().parent
        self.assertFalse({p.stem for p in (root/'themes').glob('*.json')} & catalog.keys())
        self.assertEqual((root.parent/'theme-maker/series.js').read_text(encoding='utf8'), web_bundle())

    def test_frames_have_bounded_tiles_and_leave_clock_clear(self):
        solar_count = 0
        for key, theme in collection():
            with self.subTest(name=theme['name']):
                self.assertTrue(valid_id(key))
                self.assertLess(len(encode(theme)), 22000)
                clock = theme['setup'][-1]
                self.assertEqual(clock['content'], 'H:i')
                self.assertNotEqual(clock['fgColor'], clock['bgColor'])
                self.assertEqual([x['y'] for x in theme['setup'][:-1]], list(range(0, 64, 8)))
                self.assertTrue(theme['loop'])
                for i, track in enumerate(theme['loop']):
                    self.assertEqual(track['sprite'], i)
                    images = [f['image'] for f in theme['sprites'][i]]
                    self.assertGreater(len(set(images)), 1)
                    dims = {_png_dimensions(image) for image in images}
                    self.assertEqual(len(dims), 1)
                    w, h = dims.pop()
                    self.assertLessEqual(track['x'] + w, 64)
                    self.assertLessEqual(track['y'] + h, 64)
                    self.assertTrue(track['y'] > clock['y'] or track['y'] + h <= clock['y'] - 13)
                    if track.get('solar'):
                        self.assertEqual(len(set(images)), 4)
                        solar_count += 1
        self.assertEqual(solar_count, 6)

    def test_generation_refuses_to_overwrite_edited_art(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            target = folder / (next(collection())[0] + '.json')
            target.write_bytes(b'custom')
            with self.assertRaises(FileExistsError):
                build(folder)
            self.assertEqual(target.read_bytes(), b'custom')
