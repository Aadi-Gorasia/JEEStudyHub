import test_env
import io
import json
import unittest
from unittest.mock import patch
from jeehub import cloud_ai

class CloudTests(unittest.TestCase):
    def test_request_uses_cropped_images_and_json(self):
        captured=[]
        def transport(req,timeout):
            captured.append(json.loads(req.data))
            return io.BytesIO(json.dumps({"choices":[{"message":{"content":'{"selected":"A"}'}}]}).encode())
        with patch.object(cloud_ai,"config",return_value={"account":"a"*32,"token":"secret"}),patch.object(cloud_ai,"reserve"):
            result=cloud_ai.ask("Read",["abc"],transport)
        self.assertEqual(result["selected"],"A")
        self.assertEqual(captured[0]["messages"][0]["content"][1]["image_url"]["url"],"data:image/png;base64,abc")
        self.assertFalse(captured[0]["store"])

    def test_disabled_never_calls_network(self):
        with patch.object(cloud_ai,"config",return_value=None):
            with self.assertRaises(RuntimeError):cloud_ai.ask("Read",[],lambda *a,**k:self.fail("network used"))

    def test_cloud_error_falls_back_to_local(self):
        from jeehub import workcheck
        with patch.object(cloud_ai,"config",return_value={ "enabled":True }), \
             patch.object(cloud_ai,"ask",side_effect=RuntimeError("quota")), \
             patch.object(workcheck,"ask",side_effect=[{"selected":"A"},{"answer":"C","reason":"test","uncertain":False}]):
            result=workcheck.check("blank","marked")
        self.assertEqual(result["provider"],"ollama")
        self.assertEqual(result["predicted"],"C")

if __name__=="__main__":unittest.main()

class CloudOnlyTests(unittest.TestCase):
    def test_cloud_only_never_starts_local_model(self):
        from unittest.mock import patch
        from jeehub import cloud_ai, workcheck
        with patch.object(cloud_ai,"config",return_value={"cloud_only":True}), \
             patch.object(cloud_ai,"ask",side_effect=RuntimeError("unavailable")), \
             patch.object(workcheck,"ask",side_effect=AssertionError("local inference started")):
            with self.assertRaises(workcheck.CloudDeferred):
                workcheck.check("blank","marked")
