#!/usr/bin/env python3
import os, re, io, socket, urllib.parse, urllib.request
from http.server import HTTPServer, BaseHTTPRequestHandler

ONBOARD_API = os.environ.get("ONBOARD_API_URL", "https://xzb2ppvtml.execute-api.af-south-1.amazonaws.com//onboard")
ENV_PATH = "/opt/secod/.env"

def get_lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

def make_qr_svg(url):
    try:
        import qrcode, qrcode.image.svg
        img = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=6)
        buf = io.BytesIO()
        img.save(buf)
        return buf.getvalue().decode("utf-8")
    except Exception:
        return f"<div style='padding:10px;background:#F1F5F9;border-radius:8px;font-size:12px;'>Setup URL: <b>{url}</b></div>"

def print_terminal_qr(url):
    print(f"\n=== SecOD FIRST-BOOT WIZARD: {url} ===")
    try:
        import qrcode
        qr = qrcode.QRCode(border=1)
        qr.add_data(url)
        qr.print_ascii(invert=True)
    except Exception:
        print(f"Scan or open on mobile: {url}")

def render_page(setup_url):
    qr_svg = make_qr_svg(setup_url)
    return f"""<!DOCTYPE html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>SecOD First-Boot Setup</title></head>
<body style="margin:0;padding:20px;background:#0F172A;font-family:sans-serif;color:#1E293B;">
<div style="max-width:520px;margin:20px auto;background:#fff;border-radius:14px;overflow:hidden;">
  <div style="background:#0F172A;padding:18px 24px;border-bottom:3px solid #38BDF8;">
    <span style="color:#38BDF8;font-weight:800;font-size:20px;">SecOD Edge Appliance</span>
    <span style="color:#94A3B8;font-size:13px;margin-left:8px;">First-Boot Field Setup</span>
  </div>
  <div style="padding:20px 24px 0;text-align:center;">
    <p style="font-size:12px;color:#64748B;margin:0 0 8px;">Scan QR to open setup on client/installer phone (<b>{setup_url}</b>)</p>
    <div style="display:inline-block;padding:8px;border:1px solid #E2E8F0;border-radius:10px;">{qr_svg}</div>
  </div>
  <form method="POST" style="padding:20px 24px 24px;">
    <p style="font-size:13px;color:#475569;margin-top:0;">Appliance Hostname: <b>{socket.gethostname()}</b></p>
    <input name="site_id" placeholder="Site ID (e.g. harare-borrowdale-02)" required style="width:100%;padding:10px;margin-bottom:10px;box-sizing:border-box;">
    <input name="address" placeholder="Street Address" required style="width:100%;padding:10px;margin-bottom:10px;box-sizing:border-box;">
    <input type="email" name="owner_email" placeholder="Customer Email" required style="width:100%;padding:10px;margin-bottom:10px;box-sizing:border-box;">
    <input name="owner_phone" placeholder="Customer Mobile (+263...)" required style="width:100%;padding:10px;margin-bottom:10px;box-sizing:border-box;">
    <select name="tier" style="width:100%;padding:10px;margin-bottom:10px;box-sizing:border-box;">
      <option value="1">Tier 1 — $12/mo (Pay-As-You-Dispatch)</option>
      <option value="2">Tier 2 — $25/mo (1 Callout + Auto-Escalation)</option>
      <option value="3">Tier 3 — $55/mo (Commercial Priority)</option>
    </select>
    <input name="nvr_ip" placeholder="Closed NVR Local IP (e.g. 192.168.1.100)" required style="width:100%;padding:10px;margin-bottom:10px;box-sizing:border-box;">
    <input name="nvr_auth" placeholder="NVR Credentials (admin:password)" required style="width:100%;padding:10px;margin-bottom:10px;box-sizing:border-box;">
    <input type="password" name="pin" placeholder="Technician Onboarding PIN" required style="width:100%;padding:10px;margin-bottom:14px;box-sizing:border-box;">
    <button type="submit" style="width:100%;background:#0284C7;color:#fff;border:none;padding:13px;border-radius:8px;font-size:15px;font-weight:700;">Activate Appliance &amp; Start Monitoring</button>
  </form>
</div></body></html>"""

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = f"http://{get_lan_ip()}:8085"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(render_page(url).encode())

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8")
        data = {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}
        data["appliance_id"] = socket.gethostname()
        data["channels"] = "cam_01_gate,cam_02_driveway"
        encoded = urllib.parse.urlencode(data).encode("utf-8")
        req = urllib.request.Request(ONBOARD_API, data=encoded, method="POST")
        with urllib.request.urlopen(req, timeout=15) as resp:
            html = resp.read().decode("utf-8")
        m = re.search(r"curl -sSL '([^']+)'", html)
        if m:
            boot_script = urllib.request.urlopen(m.group(1), timeout=15).read().decode("utf-8")
            os.system(boot_script)
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<h2>Appliance Activated! Starting SecOD Edge Watchdog...</h2>")
        if os.path.exists(ENV_PATH):
            os._exit(0)

if __name__ == "__main__":
    if not os.path.exists(ENV_PATH):
        setup_url = f"http://{get_lan_ip()}:8085"
        print_terminal_qr(setup_url)
        HTTPServer(("0.0.0.0", 8085), Handler).serve_forever()
