"""Test-only PostgreSQL. Dedicated loopback Docker container, random test DB.
Refuses runserver, migrate, shell, and every non-test invocation.
"""
import sys
import uuid
from .settings import *
if len(sys.argv) < 2 or sys.argv[1] != 'test':
    raise RuntimeError('production_audit_pg_settings is only for manage.py test')
DATABASES = {'default': {'ENGINE':'django.db.backends.postgresql', 'NAME':'queuebee_audit_bootstrap',
    'USER':'queuebee_audit_only','PASSWORD':'queuebee_audit_local_only_55439', 'HOST':'127.0.0.1','PORT':'55439',
    'CONN_MAX_AGE':0,'TEST':{'NAME':'test_qb_audit_'+uuid.uuid4().hex}}}
CACHES={'default':{'BACKEND':'django.core.cache.backends.locmem.LocMemCache','LOCATION':'qb-audit-pg'}}
