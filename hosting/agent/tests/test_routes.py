import json
import os
import unittest

import fakes  # noqa: F401
from olymphost import routes
from olymphost.runtime import container_name


class RoutesTest(unittest.TestCase):
    def test_build(self):
        config = routes.build({3: (['b.oshsu.xyz', 'Shop.Example.com.', 'bad host`)', 'b.oshsu.xyz'], 8080),
                               4: ([], 8080), 5: (['c.oshsu.xyz'], 3000)},
                              'http://olymphost-agent:8090', 20, container_name)
        http = config['http']
        self.assertEqual(http['routers']['p3']['rule'], 'Host(`b.oshsu.xyz`) || Host(`shop.example.com`)')
        self.assertNotIn('p4', http['routers'])
        self.assertEqual(http['services']['p5']['loadBalancer']['servers'][0]['url'], 'http://olymphost-p5:3000')
        self.assertEqual(http['routers']['waker']['priority'], 1)
        self.assertGreater(http['routers']['p3']['priority'], 1)
        limit = http['middlewares']['limit']['rateLimit']
        self.assertEqual((limit['average'], limit['burst']), (20, 40))
        self.assertTrue(limit['sourceCriterion']['requestHost'])
        self.assertEqual(http['routers']['p3']['middlewares'], ['limit', 'down'])
        self.assertEqual(http['middlewares']['down']['errors'], {
            'status': ['502', '504'], 'service': 'waker', 'query': '/.olymphost/unavailable',
            'statusRewrites': {'502': 503, '504': 503}})
        self.assertEqual(http['routers']['waker']['middlewares'], ['limit'])

    def test_write_atomic_and_only_on_change(self):
        folder = fakes.tempdir()
        config = routes.build({}, 'http://w:8090', 50, container_name)
        self.assertTrue(routes.write(folder, config))
        self.assertFalse(routes.write(folder, config))
        self.assertEqual(os.listdir(folder), ['routes.yml'])
        with open(os.path.join(folder, 'routes.yml')) as f:
            self.assertEqual(json.load(f), config)


if __name__ == '__main__':
    unittest.main()
