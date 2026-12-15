import unittest
from urllib.error import HTTPError
from unittest.mock import patch

from tools import updates


class ReleaseTest(unittest.TestCase):
    def test_manual_check(self):
        missing = HTTPError(updates.API, 404, "", {}, None)
        for results, expected in [
            ([{"tag_name": "v0.1.10"}], "发现新版本 v0.1.10"),
            ([{"tag_name": "v0.1.8"}], "已是最新"),
            ([{"tag_name": "v0.1.9", "prerelease": True}], "尚未发布"),
            ([missing, []], "尚未发布"), ([missing, missing], "无法获取"),
            ([TimeoutError()], "检查失败"), ([{"tag_name": "bad"}], "检查失败"),
            ([HTTPError(updates.API, 429, "", {}, None)], "限制访问"),
        ]:
            with self.subTest(results=results), patch.object(updates, "_fetch", side_effect=results):
                self.assertIn(expected, updates.check_release("0.1.8"))
