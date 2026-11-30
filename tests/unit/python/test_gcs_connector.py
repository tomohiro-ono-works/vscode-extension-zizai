"""Verify the form and real GCS SDK request construction without network access."""
from base64 import b64encode
from io import BytesIO
from pathlib import Path
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from zizai.forms import create_form


CATALOG = Path(__file__).resolve().parents[3] / 'connectors'


class GCSConnectorTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.root / '売上.csv'
        self.file.write_bytes(b'year,sales\n2026,120\n')
        self.enterContext(patch.object(sys, 'path', [str(CATALOG / 'gcs'), *sys.path]))

    def test_gcs_line_magic_opens_form_and_dispatches_paths(self):
        from IPython.core.interactiveshell import InteractiveShell
        from traitlets.config import Config
        import gcs_connector

        shell = InteractiveShell(ipython_dir=str(self.root / 'ipython'),
                                 config=Config({'HistoryManager': {'hist_file': ':memory:'}}))
        self.addCleanup(shell.history_manager.end_session)
        shell.run_line_magic('load_ext', 'ziz.forms')
        with patch('zizai.forms.show_form') as show:
            shell.run_line_magic('gcs', '')
            show.assert_called_once_with(connector='gcs')

        uri = '"gs://example-archive/reports/売上 #1.csv"'
        object_name = 'reports/売上 #1.csv'
        upload_path = r'C:\送信 先\売上.csv'
        shell.user_ns['uploadfile'] = Path(upload_path)
        download_path = self.root / '今月の 売上.csv'
        shell.user_ns['downloadfile'] = str(download_path)
        with (patch.object(gcs_connector, 'upload_file') as upload,
              patch.object(gcs_connector, 'download_file') as download):
            self.assertIs(shell.run_line_magic('gcs', f'{uri} < "{upload_path}"'), upload.return_value)
            upload.assert_called_once_with(upload_path, 'example-archive', object_name=object_name)
            upload.reset_mock()
            self.assertIs(shell.run_line_magic('gcs', f'{uri} < $uploadfile'), upload.return_value)
            upload.assert_called_once_with(os.fspath(shell.user_ns['uploadfile']), 'example-archive',
                                           object_name=object_name)
            self.assertIs(shell.run_line_magic('gcs', f'{uri} > $downloadfile'), download.return_value)
            download.assert_called_once_with('example-archive', object_name, destination_folder=str(self.root),
                                             filename=download_path.name)
            upload.reset_mock()
            download.reset_mock()
            shell.user_ns['bad_path'] = 123
            for command in (f'{uri} > $missing', f'{uri} < $bad_path', f'{uri} >> "out.csv"',
                            f'{uri} >', 'gs://example-archive/ > out.csv', f'{uri} > "C:/受信/"'):
                with self.subTest(command=command), self.assertRaises(ValueError):
                    shell.run_line_magic('gcs', command)
            upload.assert_not_called()
            download.assert_not_called()

    def storage_client(self, status, content):
        from google.auth.credentials import AnonymousCredentials
        from google.cloud import storage
        from requests import Request, Response, Session

        # Keep the SDK's background tracing lookups out of upload request assertions.
        self.enterContext(patch.dict(os.environ, {'DISABLE_GCS_PYTHON_CLIENT_OTEL_BUCKET_METADATA': 'true'}))
        response = Response()
        response.status_code = status
        if isinstance(content, bytes):
            import google_crc32c
            from urllib3.response import HTTPResponse

            response.headers['Content-Type'] = 'application/octet-stream'
            response.headers['Content-Length'] = str(len(content))
            checksum = b64encode(google_crc32c.Checksum(content).digest()).decode('ascii')
            response.headers['x-goog-hash'] = f'crc32c={checksum}'
            response.raw = HTTPResponse(body=BytesIO(content), headers=dict(response.headers),
                                        status=status, preload_content=False)
        else:
            response.headers['Content-Type'] = 'application/json'
            response._content = json.dumps(content).encode('utf-8')
        transport = Mock(spec=Session)
        transport.is_mtls = False

        def send(method, url, **_kwargs):
            response.request = Request(method, url).prepare()
            response.url = url
            return response

        transport.request.side_effect = send
        client = storage.Client(project=None, credentials=AnonymousCredentials(), _http=transport)
        constructor = self.enterContext(patch.object(storage, 'Client', return_value=client))
        return constructor, transport

    def test_generated_upload_sends_selected_file_with_create_only_precondition(self):
        form = create_form(CATALOG, connector='gcs', namespace={})
        self.addCleanup(form.close)
        form.action.value = 'upload_file'
        fields = form.field_widgets
        fields['file_path'].value = str(self.file)
        fields['bucket_name'].value = 'example-archive'
        fields['object_name'].value = 'reports/quarter.csv'
        client, transport = self.storage_client(200, {
            'bucket': 'example-archive', 'name': 'reports/quarter.csv', 'size': '20', 'generation': '23',
        })
        form.generate_button.click()
        client.assert_not_called()
        self.assertIn('# アップロードするファイル', form.result)
        namespace = {}
        exec(compile(form.result, '<gcs-form>', 'exec'), namespace)
        client.assert_called_once_with(project=None)

        args, kwargs = transport.request.call_args
        method = kwargs.get('method', args[0] if args else None)
        url = kwargs.get('url', args[1] if len(args) > 1 else '')
        self.assertEqual(method, 'POST')
        self.assertIn('/upload/storage/v1/b/example-archive/o', url)
        self.assertEqual(parse_qs(urlsplit(url).query)['ifGenerationMatch'], ['0'])
        self.assertIn(b'reports/quarter.csv', kwargs['data'])
        self.assertIn(self.file.read_bytes(), kwargs['data'])
        transport.close.assert_called_once()
        self.assertEqual(namespace['gcs_result'].to_dict('records'), [{
            'gs_uri': 'gs://example-archive/reports/quarter.csv', 'bucket_name': 'example-archive',
            'object_name': 'reports/quarter.csv', 'size_bytes': 20, 'generation': 23,
        }])

    def test_uses_basename_when_object_name_not_given(self):
        from gcs_connector import upload_file

        _, transport = self.storage_client(200, {
            'bucket': 'example-archive', 'name': self.file.name, 'size': '20', 'generation': '23',
        })
        self.assertEqual(upload_file(self.file, 'example-archive').object_name.tolist(), [self.file.name])
        transport.request.assert_called_once()

    def test_preexisting_object_fails_without_overwriting(self):
        from gcs_connector import upload_file

        _, transport = self.storage_client(412, {'error': {'code': 412, 'message': 'Condition not met'}})
        with self.assertRaisesRegex(FileExistsError, 'gs://example-archive/reports/quarter.csv'):
            upload_file(self.file, 'example-archive', object_name='reports/quarter.csv')
        transport.request.assert_called_once()
        transport.close.assert_called_once()

    def test_invalid_input_does_not_instantiate_google_client(self):
        from google.cloud import storage
        from gcs_connector import upload_file

        with patch.object(storage, 'Client') as client:
            with self.assertRaises(FileNotFoundError):
                upload_file(self.root / 'missing.csv', 'example-archive')
            with self.assertRaises(ValueError):
                upload_file(self.file, 'gs://example-archive/object')
            client.assert_not_called()

    def test_generated_download_saves_object_in_selected_folder(self):
        form = create_form(CATALOG, connector='gcs', namespace={})
        self.addCleanup(form.close)
        form.action.value = 'download_file'
        fields = form.field_widgets
        fields['bucket_name'].value = 'example-archive'
        fields['object_name'].value = 'reports/quarter.csv'
        fields['destination_folder'].value = str(self.root)
        data = b'year,sales\n2026,75\n'
        client, transport = self.storage_client(200, data)
        form.generate_button.click()
        client.assert_not_called()
        namespace = {}
        exec(compile(form.result, '<gcs-form>', 'exec'), namespace)

        path = self.root / 'quarter.csv'
        self.assertEqual(path.read_bytes(), data)
        transport.request.assert_called_once()
        method, url = transport.request.call_args.args[:2]
        self.assertEqual(method, 'GET')
        self.assertIn('/storage/v1/b/example-archive/o/reports%2Fquarter.csv', url)
        self.assertEqual(parse_qs(urlsplit(url).query)['alt'], ['media'])
        transport.close.assert_called_once()
        result = namespace['gcs_result'].to_dict('records')
        self.assertEqual(Path(result[0].pop('file_path')), path.resolve())
        self.assertEqual(result, [{
            'gs_uri': 'gs://example-archive/reports/quarter.csv', 'bucket_name': 'example-archive',
            'object_name': 'reports/quarter.csv', 'size_bytes': len(data),
        }])

    def test_download_preserves_existing_file_and_rejects_paths_as_filenames(self):
        from google.cloud import storage
        from gcs_connector import download_file

        with patch.object(storage, 'Client') as client:
            with self.assertRaises(FileExistsError):
                download_file('example-archive', 'reports/another.csv', destination_folder=self.root,
                              filename=self.file.name)
            with self.assertRaises(ValueError):
                download_file('example-archive', 'reports/..', destination_folder=self.root)
            with self.assertRaises(ValueError):
                download_file('example-archive', 'reports/quarter.csv', destination_folder=self.root,
                              filename='../outside.csv')
            client.assert_not_called()
        self.assertEqual(self.file.read_bytes(), b'year,sales\n2026,120\n')

    def test_download_failure_and_file_created_during_download_leave_no_partial_files(self):
        from google.cloud import storage
        from gcs_connector import download_file

        destination = self.root / 'quarter.csv'
        for concurrent in (False, True):
            with self.subTest(concurrent=concurrent), patch.object(storage, 'Client') as client:
                blob = client.return_value.bucket.return_value.blob.return_value

                def write_or_fail(stream):
                    stream.write(b'new download')
                    if concurrent:
                        destination.write_bytes(b'another process')
                        return
                    raise OSError('download interrupted')

                blob.download_to_file.side_effect = write_or_fail
                with self.assertRaises(FileExistsError if concurrent else OSError):
                    download_file('example-archive', 'reports/source.csv', destination_folder=self.root,
                                  filename=destination.name)
                expected = {self.file, destination} if concurrent else {self.file}
                self.assertEqual(set(self.root.iterdir()), expected)
        self.assertEqual(destination.read_bytes(), b'another process')
