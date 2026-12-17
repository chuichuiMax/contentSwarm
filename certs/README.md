# 生产 HTTPS 证书（不入库）

`ai.hi-run.net` / `hycanvas.hi-run.net`（生产 **172.16.103.17**）与 `testai.hi-run.net`（测试 **172.16.103.15**）宿主机 Nginx 使用同一套 `*.hi-run.net` 证书：

| 环境 | 证书目录 |
|------|----------|
| 生产 | `/opt/contentSwarm/certs/hi-run.net.{pem,key}` |
| 测试 | `/srv/contentswarm/certs/hi-run.net.{pem,key}` |

备份（两台机通用）：`/var/lib/contentswarm/ssl-backup/`

**勿将 `.pem` / `.key` 提交 Git。** 本地保管原件（如 `外网证书/nginx/`）。

## 首次或更换证书

在仓库根目录（Git Bash / WSL）：

```bash
export SSL_CERT_PEM="/path/to/hi-run.net.pem"
export SSL_CERT_KEY="/path/to/hi-run.net.key"
bash scripts/deploy-hi-run-ssl-certs.sh
```

生产默认 `SSL_DEPLOY_HOST=172.16.103.17`、`SSL_REMOTE_DIR=/opt/contentSwarm/certs`。

测试机证书与 103.15 站点：`python scripts/hotfix/_setup_testai_hi_run_net.py`。公网 `testai.hi-run.net` 解析 **124.232.148.28**（非 .18）；若 HTTPS 502，需在 **.28 入口** 把 443 转到 103.15，见 `docs/develop-guides/testai-hi-run-net-ingress.md`。

## 持久化与自愈

- 部署脚本会写入主目录，并同步到 **`/var/lib/contentswarm/ssl-backup/`**（与代码目录分离，避免误删仓库时丢证书）。
- 服务器 `nginx` 启动前执行 `scripts/ensure-hi-run-ssl-certs.sh`：主目录缺失时从备份恢复。

手动在服务器上恢复：

```bash
/opt/contentSwarm/scripts/ensure-hi-run-ssl-certs.sh
nginx -t && systemctl reload nginx
```
