# Cloudflare Tunnel and Nginx ingress

Nginx and Cloudflare Tunnel are optional host-side components. They do not create VMs or configure the guest network. The daemon exposes local Ghost Proxy sockets; Nginx can route HTTP hostnames to those sockets. Cloudflare Tunnel can carry public HTTPS traffic to the host's local Nginx without opening an inbound router port.

## Request path

```mermaid
flowchart LR
    Browser["Browser / client"]
    Edge["Cloudflare HTTPS edge"]
    Tunnel["cloudflared outbound tunnel"]
    Nginx["Host Nginx :80"]
    Flask["Tenant Flask :8080"]
    Socket["/tmp/cryo-<hex>_80.sock"]
    Ghost["Ghost Proxy"]
    VM["Guest TCP :80"]
    Browser -->|HTTPS| Edge --> Tunnel -->|HTTP to 127.0.0.1:80| Nginx
    Nginx -->|cryospawn.* / app.* / admin.*| Flask
    Nginx -->|VM hostname| Socket --> Ghost --> VM
```

Cloudflare terminates browser TLS at its edge. In the example below, `cloudflared` forwards to `http://127.0.0.1:80`; Nginx is not configured for TLS and the tunnel-to-origin hop is local plain HTTP. If you change the origin topology, secure that hop appropriately.

## VM hostname format

The Nginx config accepts an optional `cryo-` prefix followed by an **eight-character lowercase hex** identifier and a dot/domain, for example:

```text
cryo-da05a06c.example.com
da05a06c.example.com
```

It routes HTTP to `/tmp/cryo-da05a06c_80.sock`. That listener exists only if HTTP exposure is enabled for the VM. Nginx also keeps a legacy `vm<number>.cryo` hostname form using compatibility symlinks. `CRYOSPAWN_PUBLIC_DOMAIN` controls the domain rendered in dashboard links; it does not create DNS records.

The platform server block accepts `cryospawn.*`, `app.*`, and `admin.*` and forwards them all to the tenant frontend at `127.0.0.1:8080`. In particular, `admin.example.com` does **not** lead to the private host-admin service on `:9091`. Do not expose `:9091`.

## Install the Nginx configuration

Review [`nginx/server.sh`](https://github.com/NirjharDebnath/CryoSpawn/blob/main/nginx/server.sh), then run it on the host:

```bash
bash nginx/server.sh
```

The script writes `/etc/nginx/conf.d/cryospawn.conf`, tests the configuration with `nginx -t`, and restarts or reloads Nginx. If a systemd `nginx.service` is present, it writes an override setting `PrivateTmp=false` so Nginx can see `/tmp/cryo-*.sock` created by the daemon. Review the script's generated configuration and firewall effects before using it on a shared host.

Nginx forwards WebSocket upgrade headers to the tenant frontend, which is needed for the browser console. It proxies the VM hostname to guest port 80 only; SSH and HTTPS to a VM are separate services, not automatically routed by this Nginx rule.

## Optional named Cloudflare Tunnel

1. Install `cloudflared` and authenticate the host:

   ```bash
   cloudflared tunnel login
   cloudflared tunnel create cryospawn
   ```

2. Create DNS records routed to the named tunnel:

   ```bash
   cloudflared tunnel route dns cryospawn cryospawn.example.com
   cloudflared tunnel route dns cryospawn '*.example.com'
   ```

   The wildcard is needed for VM hostnames. Substitute a domain you control.

3. Configure `/etc/cloudflared/config.yml` using the tunnel ID and credentials file produced by `cloudflared`:

   ```yaml
   tunnel: <tunnel-id>
   credentials-file: /home/<user>/.cloudflared/<tunnel-id>.json

   ingress:
     - hostname: "*.example.com"
       service: http://127.0.0.1:80
     - hostname: "example.com"
       service: http://127.0.0.1:80
     - service: http_status:404
   ```

4. Install and start the service:

   ```bash
   sudo cloudflared service install
   sudo systemctl enable --now cloudflared
   ```

The platform host and wildcard VM names now traverse Cloudflare → local Nginx. DNS routing and Cloudflare account policy are external to this repository; verify the hostnames and tunnel configuration in your Cloudflare account.

## Verify locally before publishing

Check Nginx and confirm its upstreams are listening:

```bash
sudo nginx -t
curl -i -H 'Host: cryospawn.example.com' http://127.0.0.1/
curl -i -H 'Host: cryo-da05a06c.example.com' http://127.0.0.1/
```

The first request should reach the tenant frontend. The second requires an existing VM with HTTP exposure enabled and a running Ghost Proxy socket; otherwise an upstream error is expected. Test WebSocket console access through the same hostname after login.

## Security checklist

- Keep the C++ daemon on loopback; do not proxy or tunnel port `9090`.
- Do not publish admin port `9091`. The admin app binds all interfaces and can control host processes/files.
- Set stable, unpredictable tenant/admin session keys and a non-default tenant password.
- Allow only the intended dashboard and VM hostnames through Cloudflare.
- Remember SSH exposure also opens a host TCP listener on `0.0.0.0:2200+slot`; apply host firewall policy deliberately.
- Ghost Proxy Unix sockets use mode `0666`. Restrict local accounts on the host accordingly.
- Use a production WSGI server and appropriate TLS/session configuration before any high-risk deployment; the supplied Flask apps use the development server.
