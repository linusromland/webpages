import unittest

from public import create_app


class PublicRoutingTests(unittest.TestCase):
    def test_alias_preserves_encoded_path_and_query(self):
        client = create_app().test_client()
        response = client.get('/about%2Fme?from=a%2Bb', base_url='https://romland.dev',
                              environ_overrides={'RAW_URI': '/about%2Fme?from=a%2Bb'})
        self.assertEqual(response.status_code, 308)
        self.assertEqual(response.location, 'https://linusromland.com/about%2Fme?from=a%2Bb')

    def test_public_page_is_not_a_file_browser(self):
        client = create_app().test_client()
        for path in ['/dashboard.html', '/dashboard.py', '/entrypoint.sh', '/unknown']:
            with self.subTest(path=path):
                self.assertEqual(client.get(path).status_code, 404)
        with client.get('/') as response:
            self.assertEqual(response.status_code, 200)
            self.assertIn(b'https://github.com/linusromland', response.data)

    def test_error_pages_preserve_status_and_load_their_assets(self):
        cases = [(None, '/403.html', 403), (None, '/404.html', 404), (None, '/gone', 404),
                 (403, '/', 403), (403, '/some/private/path', 403),
                 (404, '/', 404), (404, '/nowhere', 404)]
        for mode, path, status in cases:
            with self.subTest(mode=mode, path=path):
                client = create_app(mode).test_client()
                with client.get(path) as response:
                    self.assertEqual(response.status_code, status)
                    label = '403 Forbidden' if status == 403 else '404 Not Found'
                    self.assertIn(label, response.get_data(as_text=True))
                    self.assertIn(b'Back to homepage', response.data)
                with client.get('/static/site.css') as css:
                    self.assertEqual(css.status_code, 200)
                    self.assertEqual(css.mimetype, 'text/css')
