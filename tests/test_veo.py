import base64
import json
import tempfile
import unittest
from pathlib import Path

import httpx

from veo_mcp import (
    VeoClient, decode_reference, operation_path, download_headers,
    request_payload, MAX_REFERENCE_BYTES,
)

PNG = b'\x89PNG\r\n\x1a\n' + b'example'
REF = 'data:image/png;base64,' + base64.b64encode(PNG).decode()
OP = 'models/veo-3.1-generate-preview/operations/job_1'
URI = 'https://generativelanguage.googleapis.com/v1beta/files/test:download?alt=media'


class ValidationTests(unittest.TestCase):
    def test_png_keeps_mime(self):
        self.assertEqual(decode_reference(REF), {'mimeType':'image/png','data':base64.b64encode(PNG).decode()})

    def test_remote_and_invalid_reference_rejected(self):
        for value in ['http://127.0.0.1:80/', 'https://example.com/a.png', 'file:///etc/passwd', 'data:image/png;base64,!notvalid', 'data:image/png;base64,YWJj']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                decode_reference(value)

    def test_oversize_rejected(self):
        with self.assertRaises(ValueError):
            decode_reference('A' * (4 * ((MAX_REFERENCE_BYTES + 2)//3) + 5))

    def test_operation_validation(self):
        self.assertEqual(operation_path(OP), OP)
        for value in ['../files/secret', 'https://example.com/operations/x', 'models/a/operations/../other', 'models/a/operations/x?key=test', 'operations/%2e%2e']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                operation_path(value)

    def test_download_credentials_do_not_cross_origin(self):
        self.assertEqual(download_headers(URI, 'test-key', first=True), {'x-goog-api-key':'test-key'})
        self.assertEqual(download_headers('https://storage.googleapis.com/bucket/signed', 'test-key', first=False), {})
        for value in ['http://generativelanguage.googleapis.com/v1beta/files/x:download', 'https://generativelanguage.googleapis.com.evil.test/a', 'https://evil.test/video', 'https://user@generativelanguage.googleapis.com/v1beta/files/x:download', 'https://generativelanguage.googleapis.com:8443/v1beta/files/x:download']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                download_headers(value, 'test-key', first=True)

    def test_cost_acknowledgment_and_parameters(self):
        with self.assertRaises(ValueError):
            request_payload('test', [], '16:9', '720p', 8, 'veo-3.1-generate-preview', False)
        with self.assertRaises(ValueError):
            request_payload('test', [REF], '16:9', '720p', 4, 'veo-3.1-generate-preview', True)
        p = request_payload('test', [REF], '9:16', '1080p', 8, 'veo-3.1-generate-preview', True)
        self.assertEqual(p['parameters']['numberOfVideos'], 1)
        self.assertEqual(p['instances'][0]['referenceImages'][0]['image']['inlineData']['mimeType'], 'image/png')


class ClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_generate_poll_download(self):
        seen = []
        def handler(request):
            seen.append((str(request.url), request.headers.get('x-goog-api-key')))
            if request.method == 'POST':
                self.assertEqual(json.loads(request.content)['parameters']['numberOfVideos'], 1)
                return httpx.Response(200, json={'name':OP})
            if str(request.url).endswith(OP):
                return httpx.Response(200, json={'done':True,'response':{'generateVideoResponse':{'generatedSamples':[{'video':{'uri':URI}}]}}})
            if str(request.url) == URI:
                return httpx.Response(302, headers={'Location':'https://storage.googleapis.com/signed/file'})
            if request.url.host == 'storage.googleapis.com':
                self.assertNotIn('x-goog-api-key', request.headers)
                return httpx.Response(200, headers={'Content-Type':'video/mp4'}, content=b'\0\0\0\x18ftypmp42' + b'payload')
            raise AssertionError(str(request.url))
        with tempfile.TemporaryDirectory() as td:
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
                client = VeoClient('test-key', Path(td), http)
                result = await client.generate('test', [], '9:16', '720p', 8, 'veo-3.1-generate-preview', True)
                self.assertEqual(result['operation_name'], OP)
                self.assertEqual((await client.status(OP))['status'], 'complete')
                out = await client.download(OP)
                self.assertTrue(Path(out['path']).is_file())
                self.assertEqual(Path(out['path']).parent, Path(td))
                self.assertGreater(out['bytes'], 0)
                self.assertEqual(len({x[0] for x in seen}), 4)

    async def test_no_network_when_not_authorized(self):
        def handler(_):
            self.fail('Unexpected paid network request')
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = VeoClient('test-key', Path('.'), http)
            with self.assertRaises(ValueError):
                await client.generate('test', [], '9:16', '720p', 8, 'veo-3.1-generate-preview', False)


if __name__ == '__main__':
    unittest.main()
