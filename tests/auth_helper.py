"""Test helper: every page and API call needs a login now, so tests sign in once as a temporary coach."""
import json,urllib.error,urllib.request
import auth

def cookie(base,username,password):
    r=urllib.request.Request(base+"/api/login",data=json.dumps({"username":username,"password":password}).encode(),headers={"Content-Type":"application/json"},method="POST")
    with urllib.request.urlopen(r) as x:return x.headers["Set-Cookie"].split(";")[0]
def login_as_coach(base):
    """Creates the account in the test database and sends its cookie with every later urllib.request.urlopen call."""
    auth.set_account("test-coach","test-password-1","coach");c=cookie(base,"test-coach","test-password-1")
    op=urllib.request.build_opener();op.addheaders=[("Cookie",c)];urllib.request.install_opener(op);return c
