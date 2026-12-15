"""Public OAuth and local HTTP boundary using an offline provider fixture."""
import base64
import hashlib
import json
from http.client import HTTPConnection
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit,urlencode

from poegraph.account import Account, API, AUTH, SCOPE, delay
from poegraph.server import LocalServer,Handler

TOKEN={"access_token":"fake-access","refresh_token":"fake-refresh","scope":SCOPE,
       "token_type":"bearer","expires_in":3600}


class LoginTests(unittest.TestCase):
    def setUp(self):
        self.account=Account(8739,"test-app","contact@example.test")
        mock=patch("poegraph.account.HTTPSConnection")
        self.addCleanup(mock.stop)
        self.network=mock.start()

    def reply(self,obj,status=200,headers=None):
        response=self.network.return_value.getresponse.return_value
        response.read.return_value=json.dumps(obj).encode()
        response.status=status
        response.headers=headers or {}

    def sign_in(self):
        url, cookie=self.account.login("")
        session=cookie.split(";")[0]
        self.assertIn("HttpOnly",cookie)
        query=parse_qs(urlsplit(url).query)
        self.assertEqual(query["scope"],[SCOPE])
        self.assertEqual(query["code_challenge_method"],["S256"])
        state=query["state"][0]
        with self.assertRaises(ValueError):
            self.account.complete("wrong=browser",state,"abc")
        with self.assertRaises(ValueError):
            self.account.complete(session,"wrong","abc")
        self.network.assert_not_called()
        self.reply(TOKEN)
        self.account.complete(session,state,"abc")
        self.network.assert_called_with(AUTH,timeout=15)
        request=self.network.return_value.request.call_args.args
        self.assertEqual(request[:2],("POST","/oauth/token"))
        form=parse_qs(request[2])
        self.assertNotIn("client_secret",form)
        sha=hashlib.sha256(form["code_verifier"][0].encode()).digest()
        self.assertEqual(base64.urlsafe_b64encode(sha).decode().rstrip("="),query["code_challenge"][0])
        with self.assertRaises(ValueError):
            self.account.complete(session,state,"abc")
        return session

    def test_scoped_login_and_owned_roster(self):
        session=self.sign_in()
        account=self.account
        self.assertFalse(account.action("",{"action":"status"})["connected"])
        with self.assertRaises(ValueError):
            account.action("",{"action":"list"})
        self.reply({"characters":[{"name":"Игра","level":17,"id":"private"}]})
        rows=account.action(session,{"action":"list"})
        self.network.assert_called_with(API,timeout=15)
        self.assertNotIn("private",str(rows))
        with self.assertRaises(ValueError):
            account.action(session,{"action":"pull","name":"wrong"})
        self.reply({"character":{"name":"Игра","inventory":[1,2],"equipment":[]}})
        data=account.action(session,{"action":"pull","name":"Игра"})
        self.assertNotIn("inventory",data["character"])
        self.assertNotIn("fake",str(data))
        count=self.network.call_count
        same=account.action(session,{"action":"pull","name":"Игра","previous":data["digest"]})
        self.assertEqual(same["build"],"")
        self.assertEqual(count,self.network.call_count)
        account.action(session,{"action":"disconnect"})
        self.assertFalse(account.access or account.refresh or account.last or account.roster)

    def test_refresh_and_limits(self):
        session=self.sign_in()
        self.account.expires=0
        self.reply({**TOKEN,"access_token":"new","characters":[]})
        self.account.action(session,{"action":"list"})
        self.assertEqual(self.account.access,"new")
        self.reply({},429,{"Retry-After":"120"})
        with self.assertRaises(ValueError):
            self.account.action(session,{"action":"list"})
        count=self.network.call_count
        with self.assertRaises(ValueError):
            self.account.action(session,{"action":"list"})
        self.assertEqual(count,self.network.call_count)
        self.assertEqual(delay({"X-Rate-Limit-Rules":"account,client","X-Rate-Limit-Client":"10:5:10,40:90:10",
                                "X-Rate-Limit-Client-State":"1:5:0,40:90:0"}),90)

    def test_unavailable_and_refused(self):
        with self.assertRaises(ValueError):
            Account(8727,"","").login("")
        self.network.assert_not_called()
        session=self.sign_in()
        self.reply({},401)
        with self.assertRaises(ValueError):
            self.account.action(session,{"action":"list"})
        self.assertIsNone(self.account.access)

    def test_loopback_callback(self):
        with LocalServer(("127.0.0.1",0),Handler) as server:
            server.account=Account(server.server_port,"test","test@example.test")
            Thread(target=server.serve_forever,args=(.01,),daemon=True).start()
            c=HTTPConnection("127.0.0.1",server.server_port,timeout=5)
            try:
                def post(payload,cookie=""):
                    c.request("POST","/api/account", json.dumps(payload),{"Cookie":cookie,"X-Atlas":"1","Content-Type":"application/json"})
                    r=c.getresponse()
                    return r,json.load(r)
                res,data=post({"action":"login"})
                self.assertEqual(res.status,200)
                cookie=res.getheader("Set-Cookie").split(";")[0]
                state=parse_qs(urlsplit(data["url"]).query)["state"][0]
                self.reply(TOKEN)
                c.request("GET","/oauth/callback?"+urlencode({"state":state,"code":"code"}),headers={"Cookie":cookie})
                callback=c.getresponse()
                self.assertEqual(callback.status,303)
                self.assertEqual(callback.getheader("Location"),"/#character")
                callback.read()
                self.assertTrue(post({"action":"status"},cookie)[1]["connected"])
                self.assertFalse(post({"action":"status"})[1]["connected"])
            finally:
                c.close()
                server.shutdown()
