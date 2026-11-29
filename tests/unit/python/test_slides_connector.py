"""Form and connector boundaries for Markdown slide conversion."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from importlib.util import find_spec
from io import BytesIO
from zipfile import ZipFile
import sys
import unittest
from unittest.mock import Mock, patch

from zizai.forms import create_form


CONNECTORS = Path(__file__).resolve().parents[3] / 'connectors'


class SlidesConnectorTests(unittest.TestCase):
    def test_toggle_keeps_drafts_and_generates_only_the_chosen_input(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        form = create_form(CONNECTORS, connector='slides')
        self.addCleanup(form.close)
        form.action.value = 'markdown_to_pptx'
        fields = form.field_widgets
        default = CONNECTORS / 'slides/zizai_slides/assets/slide.css'
        example = CONNECTORS / 'slides/config/custom.example.css'
        self.assertTrue(any(str(default) in getattr(row, 'value', '') and str(example) in getattr(row, 'value', '')
                            for row in form.details.children))
        fields['output_folder'].value = str(root)
        fields['markdown_text'].value = '# Draft\n'
        fields['markdown_file'].value = 'relative.md'
        self.assertFalse(form.generate_button.disabled)
        form.generate_button.click()
        self.assertIn('markdown_text =', form.result)
        self.assertNotIn('markdown_file =', form.result)

        fields['input_mode'].value = 'file'
        self.assertEqual(fields['markdown_text'].layout.display, 'none')
        self.assertTrue(form.generate_button.disabled)
        fields['markdown_file'].value = str(root / 'slides.md')
        fields['style_path'].value = str(root / 'custom.css')
        form.generate_button.click()
        self.assertIn('markdown_file =', form.result)
        self.assertNotIn('markdown_text =', form.result)
        self.assertIn('custom.css', form.result)
        compile(form.result, '<generated>', 'exec')
        fields['input_mode'].value = 'text'
        self.assertEqual(fields['markdown_text'].value, '# Draft\n')

    def test_calls_upstream_editable_engine_and_protects_existing_file(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(sys, 'path', [str(CONNECTORS), str(CONNECTORS / 'slides'), *sys.path]))
        from slides_connector import markdown_to_pptx

        def output(source, destination, **kwargs):
            Path(destination).write_bytes(b'pptx fixture')

        text_convert = Mock(side_effect=output)
        engine = SimpleNamespace(convert_text=text_convert)
        with patch.dict(sys.modules, {'slides.zizai_slides': engine, 'zizai_slides': SimpleNamespace()}):
            first = root / 'from text.pptx'
            self.assertEqual(markdown_to_pptx(first, markdown_text='# Text'), first.as_posix())
            self.assertEqual(text_convert.call_args.kwargs, {
                'mode': 'editable', 'style_path': None, 'source_dir': Path.cwd(),
            })
            second = root / 'from file.pptx'
            file_input = root / 'deck.md'
            file_input.write_text('# File\n', encoding='utf-8-sig')
            adjacent_css = file_input.with_suffix('.css')
            adjacent_css.write_text('', encoding='utf-8')
            markdown_to_pptx(second, markdown_file=file_input)
            self.assertEqual(text_convert.call_args.args[0], '# File\n')
            self.assertEqual(text_convert.call_args.kwargs, {
                'mode': 'editable', 'style_path': adjacent_css, 'source_dir': root,
            })
            with self.assertRaises(FileExistsError):
                markdown_to_pptx(first, markdown_text='# Replace')
            self.assertEqual(first.read_bytes(), b'pptx fixture')
            self.assertEqual(text_convert.call_count, 2)

    def test_fenced_diagram_examples_still_use_base_converter_without_optional_package(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(sys, 'path', [str(CONNECTORS), str(CONNECTORS / 'slides'), *sys.path]))
        from slides_connector import markdown_to_pptx

        text = '# Examples\n\n```markdown\n:::: graph src="missing.md"\n::: table\n```\n'
        with patch.dict(sys.modules, {'zizai_diagrams': None}):
            output = markdown_to_pptx(root / 'examples.pptx', markdown_text=text)
        with ZipFile(output) as deck:
            self.assertIn(b'graph', deck.read('ppt/slides/slide1.xml'))

    def test_diagram_mode_explains_the_optional_dependency(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(sys, 'path', [str(CONNECTORS), str(CONNECTORS / 'slides'), *sys.path]))
        from slides_connector import markdown_to_pptx

        target = root / 'table.pptx'
        text = '# Table\n\n::: table\n| 項目 |\n| --- |\n| 集計 |\n:::\n'
        with patch.dict(sys.modules, {'zizai_diagrams': None}), self.assertRaisesRegex(ImportError, 'Zizai Diagrams'):
            markdown_to_pptx(target, markdown_text=text)
        self.assertFalse(target.exists())

    @unittest.skipUnless(find_spec('zizai_diagrams'), 'Zizai Diagrams v0.7.0 is optional')
    def test_file_mode_outputs_editable_diagram_table_and_icons(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(sys, 'path', [str(CONNECTORS), str(CONNECTORS / 'slides'), *sys.path]))
        from slides_connector import markdown_to_pptx

        (root / 'process.md').write_text(
            ':: graph bpmn\nnode A label="抽出" icon=gcp.bigquery\nnode B label="集計"\nA -> B\n:: graph bpmn\n',
            encoding='utf-8',
        )
        deck = root / 'deck.md'
        deck.write_text(
            '# 処理フロー\n\n:::: graph src="process.md" height=320px\n\n---\n# 進捗\n\n'
            '::: table standard\n| 項目 | 状態 |\n| --- | --- |\n| 集計 | 完了 |\n:::\n',
            encoding='utf-8',
        )
        deck.with_suffix('.css').write_text('table td { background-color: #123ABC; }', encoding='utf-8')
        output = markdown_to_pptx(root / 'deck.pptx', markdown_file=deck)
        with ZipFile(output) as pptx:
            diagram = pptx.read('ppt/slides/slide1.xml')
            table = pptx.read('ppt/slides/slide2.xml')
            self.assertIn('抽出'.encode(), diagram)
            self.assertIn(b'<p:cxnSp', diagram)
            self.assertIn(b'svgBlip', diagram)
            self.assertIn('完了'.encode(), table)
            self.assertIn(b'123ABC', table)

    @unittest.skipUnless(find_spec('zizai_diagrams'), 'Zizai Diagrams v0.7.0 is optional')
    def test_rejects_diagram_reference_outside_markdown_folder(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(sys, 'path', [str(CONNECTORS), str(CONNECTORS / 'slides'), *sys.path]))
        from slides_connector import markdown_to_pptx

        (root / 'deck').mkdir()
        markdown = root / 'deck' / 'test.md'
        markdown.write_text('# 図\n\n:::: graph src="../outside.md"\n', encoding='utf-8')
        target = root / 'test.pptx'
        with self.assertRaisesRegex(ValueError, 'ディレクトリ内'):
            markdown_to_pptx(target, markdown_file=markdown)
        self.assertFalse(target.exists())

    @unittest.skipUnless(find_spec('pptx') and find_spec('pandas'), 'slides extra is required')
    def test_generated_read_and_place_preserve_text_and_picture_geometry(self):
        from PIL import Image
        from pptx import Presentation
        from pptx.util import Cm

        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(sys, 'path', [str(CONNECTORS), str(CONNECTORS / 'slides'), *sys.path]))
        image = BytesIO()
        Image.new('RGB', (16, 12), '#8899aa').save(image, format='PNG')
        deck = Presentation()
        first = deck.slides.add_slide(deck.slide_layouts[0])
        first.shapes.title.text = '月次報告'
        table = first.shapes.add_table(2, 2, Cm(1), Cm(4), Cm(10), Cm(2)).table
        table.cell(1, 0).text = '東京'
        photo = first.shapes.add_picture(image, Cm(2), Cm(8), Cm(5), Cm(3))
        photo.rotation = 12.5
        photo.crop_left = 0.1
        photo._element.spPr.xfrm.flipH = True
        group = first.shapes.add_group_shape()
        group.shapes.add_picture(BytesIO(image.getvalue()), Cm(9), Cm(3), Cm(4), Cm(3))
        group.rotation = 20
        group.width = Cm(8)
        deck.slides.add_slide(deck.slide_layouts[6])
        source = root / 'source.pptx'
        deck.save(source)
        exported = root / 'images'
        exported.mkdir()

        scope = {}
        form = create_form(CONNECTORS, connector='slides', namespace=scope)
        self.addCleanup(form.close)
        form.action.value = 'read_pptx'
        form.field_widgets['pptx_file'].value = str(source)
        form.field_widgets['image_folder'].value = str(exported)
        self.assertFalse(form.generate_button.disabled, form.message.value)
        form.generate_button.click()
        exec(compile(form.result, '<read slides form>', 'exec'), scope)
        text = scope['text_df'].set_index('text')
        self.assertEqual(text.loc['月次報告', 'kind'], 'タイトル')
        self.assertEqual(text.loc['東京', ['table_row', 'table_column']].tolist(), [2, 1])
        images = scope['images_df']
        self.assertEqual(images['image_path'].nunique(), 1)
        self.assertEqual(len(list(exported.glob('*.png'))), 1)

        # A fresh form takes the DataFrame produced by the read action.
        place = create_form(CONNECTORS, connector='slides', namespace=scope)
        self.addCleanup(place.close)
        place.action.value = 'place_pptx_images'
        fields = place.field_widgets
        fields['input_variable'].value = 'images_df'
        fields['output_folder'].value = str(root)
        fields['filename'].value = 'rebuilt'
        self.assertFalse(place.generate_button.disabled, place.message.value)
        place.generate_button.click()
        exec(compile(place.result, '<place pictures form>', 'exec'), scope)

        result = Presentation(scope['result'])
        self.assertEqual((len(result.slides), result.slide_width, result.slide_height),
                         (2, deck.slide_width, deck.slide_height))
        restored, restored_group = result.slides[0].shapes
        self.assertEqual((restored.left, restored.top, restored.width, restored.height),
                         (photo.left, photo.top, photo.width, photo.height))
        self.assertEqual((restored.rotation, restored.crop_left), (photo.rotation, photo.crop_left))
        self.assertTrue(restored._element.spPr.xfrm.flipH)
        self.assertEqual((restored_group.width, restored_group.rotation), (group.width, group.rotation))
        self.assertEqual(restored.image.blob, restored_group.shapes[0].image.blob)

        from slides_connector import place_pptx_images, read_pptx
        with self.assertRaises(FileExistsError):
            read_pptx(source, image_folder=exported)
        self.assertEqual(next(exported.glob('*.png')).read_bytes(), image.getvalue())
        with self.assertRaises(FileExistsError):
            place_pptx_images(images, output_path=scope['result'])
        file_backed = images.drop(columns='image_bytes')
        self.assertEqual(len(Presentation(place_pptx_images(file_backed, output_path=root / 'from files.pptx')).slides), 2)
