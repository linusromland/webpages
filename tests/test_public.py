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

    def test_forbidden_stays_forbidden_but_its_assets_load(self):
        for only, path in [(False, '/403.html'), (True, '/'), (True, '/some/private/path')]:
            with self.subTest(only=only, path=path):
                client = create_app(only).test_client()
                with client.get(path) as response:
                    self.assertEqual(response.status_code, 403)
                    self.assertIn(b'Access denied', response.data)
                with client.get('/static/site.css') as css:
                    self.assertEqual(css.status_code, 200)
                    self.assertEqual(css.mimetype, 'text/css')
