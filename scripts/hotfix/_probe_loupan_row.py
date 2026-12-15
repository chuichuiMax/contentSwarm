#!/usr/bin/env python3
import json, os, paramiko
H="172.16.103.15"; p=os.environ.get("DEPLOY_SSH_PASSWORD") or "Hirun2026@"
c=paramiko.SSHClient(); c.set_missing_host_key_policy(paramiko.AutoAddPolicy()); c.connect(H,username="root",password=p,timeout=20)
_,o,_=c.exec_command("docker exec api-dev python -c \"import json; r=json.load(open('/tmp/hunan-loupan-data/hunan-loupan.json'))[0]; print(json.dumps(r,ensure_ascii=False,indent=2))\"",timeout=60)
print(o.read().decode())
c.close()