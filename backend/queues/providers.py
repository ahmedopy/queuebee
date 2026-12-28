"""Optional server-to-server QueueBee integration adapter.

A configured external integration service must implement these JSON contracts.
No delivery, geographic proof, payment or travel result is fabricated.
"""
import json
from urllib.parse import urlsplit
from urllib.request import Request, urlopen, HTTPRedirectHandler, build_opener
from django.conf import settings
from django.utils.dateparse import parse_datetime

def https_url(value):
    p=urlsplit(value or "")
    return p.scheme=="https" and bool(p.hostname) and not p.username and not p.password

def configured(kind):
    return bool(https_url(getattr(settings,"QUEUEBEE_PROVIDER_URL","")) and
                getattr(settings,"QUEUEBEE_PROVIDER_TOKEN","") and
                kind in settings.QUEUEBEE_PROVIDER_CAPABILITIES)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError("Provider redirects are not permitted")

def call(kind, payload):
    if not configured(kind):
        raise ValueError("Provider unavailable")
    url=settings.QUEUEBEE_PROVIDER_URL.rstrip("/")+"/"+kind
    req=Request(url,data=json.dumps(payload).encode(),headers={
        "Authorization":"Bearer "+settings.QUEUEBEE_PROVIDER_TOKEN,
        "Content-Type":"application/json","Accept":"application/json"},method="POST")
    with build_opener(NoRedirect()).open(req,timeout=8) as response:
        content=response.read(65537)
        if len(content)>65536: raise ValueError("Oversized provider response")
        result=json.loads(content)
        if not isinstance(result,dict): raise ValueError("Invalid provider response")
        return result

def send_otp(*,phone,code,identity_ref=None):
    return call("otp",{"phone":phone,"code":code,"identity_ref":identity_ref}).get("accepted") is True

def verify_location(**payload):
    result=call("location",payload)
    result["observed_at"]=parse_datetime(result.get("observed_at",""))
    return result

def location_link(branch,browser,purpose):
    if not configured("location-session"): return None
    result=call("location-session",{"business_id":branch.business_id,"branch_id":branch.pk,
        "browser_id":str(browser),"purpose":purpose})
    url=result.get("url")
    if not isinstance(url,str) or not https_url(url): raise ValueError("Invalid verification URL")
    return url

def travel_estimate(*,origin,destination):
    return call("travel",{"origin":origin,"destination":destination}).get("minutes")
