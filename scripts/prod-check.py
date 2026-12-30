"""Production-level check against a running DataYade API: the main user journey, isolation between accounts, sign-in
hardening and a light load (20 people at once, 4 exports at once). See docs/PRODUCTION_TEST_REPORT.md.

Run it against a SEPARATE API with its own data (it makes throwaway *.example.test accounts), started with
DY_ENV=production, DY_SECRET_KEY=<random>, DY_MAIL_BACKEND=console (it reads the sign-up links from the outbox) and
DY_DATABASE_URL / DY_MEDIA_DIR / DY_OUTBOX_DIR / DY_CACHE_DIR / DY_RENDER_DIR / DY_RECORDINGS_DIR pointing at a scratch folder:

    apps/api/.venv/Scripts/python -I scripts/prod-check.py http://127.0.0.1:8011 <outbox dir> <path to ffmpeg>

Over plain http the Secure sign-in cookie is sent by hand; behind HTTPS a browser sends it itself."""
import base64, concurrent.futures as cf, json, re, statistics, subprocess, sys, tempfile, time
from pathlib import Path
import httpx

BASE, OUTBOX, FF = sys.argv[1].rstrip("/"), Path(sys.argv[2]), sys.argv[3]
A = BASE + "/api/v1"
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)


def link_for(email, kind="signup"):
    for f in sorted(OUTBOX.glob("*.json"), reverse=True):
        m = json.loads(f.read_text(encoding="utf-8"))
        if m["to"].lower() == email.lower() and (k := re.search(rf"/{kind}/([A-Za-z0-9_\-]{{20,200}})", m["body"])):
            return k.group(1)
    return None


def signup(c, email, pw, name):
    r = c.post(A + "/auth/register", json={"email": email, "password": pw, "name": name})
    assert r.status_code == 202, r.text
    for _ in range(20):
        if (t := link_for(email)):
            break
        time.sleep(0.25)
    return c.post(A + "/auth/register/complete", json={"token": t})


stamp = str(int(time.time()))
PW = "Prod-check-" + stamp + "-xyz"
tmp = Path(tempfile.mkdtemp())

# ------------------------------------------------------------------ journey
c = httpx.Client(timeout=60)
r = signup(c, f"prod-a-{stamp}@example.test", PW, "Prod A")
check("sign-up by emailed link", r.status_code == 201, r.status_code)
tok = r.json()["access_token"]
ck = r.headers.get("set-cookie", "")
check("refresh cookie is HttpOnly, Secure, SameSite, scoped to /api/v1/auth",
      all(x in ck.lower() for x in ("httponly", "secure", "samesite=lax", "path=/api/v1/auth")), ck.split(";", 1)[0][:12] + "…")
H = {"Authorization": "Bearer " + tok}
me = c.get(A + "/auth/me", headers=H).json()
check("signed in as the new user", me.get("email") == f"prod-a-{stamp}@example.test")
ws = c.get(A + "/workspaces", headers=H).json()
check("a workspace is made on sign-up", len(ws) == 1)
W = ws[0]["id"]

clip = tmp / "red.mp4"
subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=640x360:r=25:d=3", "-f", "lavfi", "-i", "sine=f=440:d=3",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(clip)], check=True)
up = c.post(f"{A}/workspaces/{W}/assets", files={"file": ("red.mp4", clip.open("rb"))}, headers=H)
check("upload a video", up.status_code == 201, up.status_code)
asset = up.json()
check("upload probed (3 s, 640 wide, with sound)", abs(asset["meta"]["duration"] - 3) < 0.2 and asset["meta"]["width"] == 640 and asset["meta"]["has_audio"])

pr = c.post(f"{A}/workspaces/{W}/projects", json={"name": "Prod check"}, headers=H).json()
P = f"{A}/workspaces/{W}/projects/{pr['id']}"
doc = {"width": 640, "height": 360, "fps": 25, "tracks": [{"id": "v1", "kind": "video", "clips": [
    {"id": "a", "asset_id": asset["id"], "start": 0, "duration": 3}]}]}
check("save the edit", c.patch(P, json={"document": doc, "base_revision": 1}, headers=H).status_code == 200)
check("a stale save is refused (conflict)", c.patch(P, json={"document": doc, "base_revision": 1}, headers=H).status_code == 409)
t0 = time.time()
job = c.post(P + "/render", json={"hardware": False}, headers=H)
check("start an export", job.status_code == 202, job.status_code)
jid = job.json()["id"]
while time.time() - t0 < 180:
    j = c.get(f"{A}/workspaces/{W}/jobs/{jid}", headers=H).json()
    if j["status"] in ("done", "failed", "cancelled"):
        break
    time.sleep(0.5)
check("export finishes", j["status"] == "done", f"{j['status']} in {time.time() - t0:.1f}s")
out = tmp / "out.mp4"
out.write_bytes(c.get(f"{A}/workspaces/{W}/assets/{j['result_asset_id']}/content", headers=H).content)
px = subprocess.run([FF, "-v", "error", "-ss", "1.5", "-i", str(out), "-frames:v", "1", "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                    capture_output=True, check=True).stdout[:3]
check("exported file is the red clip", px[0] > 200 and px[1] < 60 and px[2] < 60, tuple(px))

# ------------------------------------------------------------------ isolation between accounts
c2 = httpx.Client(timeout=60)
r2 = signup(c2, f"prod-b-{stamp}@example.test", PW, "Prod B")
H2 = {"Authorization": "Bearer " + r2.json()["access_token"]}
W2 = c2.get(A + "/workspaces", headers=H2).json()[0]["id"]
for what, url in (("workspace", f"{A}/workspaces/{W}/projects"), ("project", P), ("asset file", f"{A}/workspaces/{W}/assets/{asset['id']}/content"),
                  ("job", f"{A}/workspaces/{W}/jobs/{jid}"), ("usage", f"{A}/workspaces/{W}/usage")):
    s = c2.get(url, headers=H2).status_code
    check(f"another account can't read A's {what}", s in (403, 404), s)
s = c2.patch(P, json={"document": doc, "base_revision": 2}, headers=H2).status_code
check("another account can't change A's project", s in (403, 404), s)
s = c2.get(f"{A}/workspaces/{W2}/assets/{asset['id']}/content", headers=H2).status_code
check("A's asset id under B's own workspace is not served", s == 404, s)

# ------------------------------------------------------------------ auth hardening
check("no token: 401", c.get(A + "/auth/me").status_code == 401)
hdr, body, sig = tok.split(".")
forged_body = json.loads(base64.urlsafe_b64decode(body + "=="))
forged_body["sub"] = c2.get(A + "/auth/me", headers=H2).json()["id"]
fb = base64.urlsafe_b64encode(json.dumps(forged_body).encode()).decode().rstrip("=")
check("token with a changed user id: 401", c.get(A + "/auth/me", headers={"Authorization": f"Bearer {hdr}.{fb}.{sig}"}).status_code == 401)
none_hdr = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').decode().rstrip("=")
check("unsigned (alg none) token: 401", c.get(A + "/auth/me", headers={"Authorization": f"Bearer {none_hdr}.{fb}."}).status_code == 401)
check("garbage token: 401", c.get(A + "/auth/me", headers={"Authorization": "Bearer abc.def.ghi"}).status_code == 401)
bad = [httpx.post(A + "/auth/login", json={"email": f"prod-a-{stamp}@example.test", "password": "wrong-password-123"}).status_code for _ in range(12)]
check("repeated wrong passwords get rate-limited", 429 in bad, bad)
check("SQL-looking input is just text", c.get(f"{A}/workspaces/{W}/projects", params={"q": "' OR 1=1 --"}, headers=H).status_code in (200, 422))
s = c.get(f"{A}/workspaces/{W}/assets/..%2F..%2F..%2Fconfig.py/content", headers=H).status_code
check("path tricks in an asset id: not served", s in (404, 422), s)
big = c.patch(P, content=b'{"document": {"tracks": [' + b'{"id":"x","kind":"video","clips":[]},' * 200000 + b'{}]}, "base_revision": 2}',
              headers={**H, "Content-Type": "application/json"})
check("a huge project save is refused, not crashing", big.status_code in (413, 422), big.status_code)
check("API still healthy after the abuse", c.get(A + "/health").status_code == 200)

# refresh and sign out. The cookie is Secure, so a plain-http client won't send it by itself: send it by hand
# (browsers send Secure cookies to http://localhost; a real deployment is HTTPS).
def cookie_of(resp):
    m = re.search(r"dy_refresh=([^;]+)", resp.headers.get("set-cookie", ""))
    return m.group(1) if m else ""
ra = cookie_of(r)
rf = httpx.post(A + "/auth/refresh", headers={"Cookie": "dy_refresh=" + ra})
check("refresh with the cookie gives a new access token", rf.status_code == 200 and rf.json().get("access_token"), rf.status_code)
new = cookie_of(rf)
# A second tab may use the cookie that was just exchanged for a few seconds (DY_REFRESH_GRACE_SECONDS, 10 by default);
# replayed after that it is taken as stolen and the whole session ends.
refresh = lambda ck: httpx.post(A + "/auth/refresh", headers={"Cookie": "dy_refresh=" + ck}).status_code  # noqa: E731
check("a second tab refreshing with the same cookie straight away is let in (grace window)", refresh(ra) == 200)
time.sleep(11)
check("the old refresh cookie replayed after the grace window is refused", refresh(ra) == 401)
check("... and the replay ends the whole session (theft detection)", refresh(new) == 401)

# ------------------------------------------------------------------ light load: 20 people at once
tok3 = r2.json()["access_token"]
H3 = {"Authorization": "Bearer " + tok3}
urls = [A + "/auth/me", f"{A}/workspaces/{W2}/projects", f"{A}/workspaces/{W2}/usage", A + "/health"]


def hit(i):
    t = time.perf_counter()
    s = httpx.get(urls[i % len(urls)], headers=H3, timeout=30).status_code
    return s, (time.perf_counter() - t) * 1000


t = time.time()
with cf.ThreadPoolExecutor(20) as ex:
    got = list(ex.map(hit, range(400)))
el = time.time() - t
ms = sorted(m for _, m in got)
errs = [s for s, _ in got if s != 200]
p50, p95 = statistics.median(ms), ms[int(len(ms) * .95)]
check("400 requests from 20 at once, no errors", not errs, f"{len(errs)} errors {sorted(set(errs))}")
check("p95 under 1 s", p95 < 1000, f"p50 {p50:.0f} ms, p95 {p95:.0f} ms, max {ms[-1]:.0f} ms, {len(got) / el:.0f} req/s")

# exports queue up instead of failing when several start at once
pr2 = c2.post(f"{A}/workspaces/{W2}/projects", json={"name": "Load"}, headers=H3).json()
up2 = c2.post(f"{A}/workspaces/{W2}/assets", files={"file": ("red.mp4", clip.open("rb"))}, headers=H3).json()
P2 = f"{A}/workspaces/{W2}/projects/{pr2['id']}"
d2 = {**doc, "tracks": [{"id": "v1", "kind": "video", "clips": [{"id": "a", "asset_id": up2["id"], "start": 0, "duration": 3}]}]}
c2.patch(P2, json={"document": d2, "base_revision": 1}, headers=H3)
t = time.time()
jobs = [c2.post(P2 + "/render", json={"hardware": False}, headers=H3) for _ in range(4)]
codes = [x.status_code for x in jobs]
ids = [x.json()["id"] for x in jobs if x.status_code == 202]
fin = {}
while time.time() - t < 300 and len(fin) < len(ids):
    for i in ids:
        if i not in fin:
            s = c2.get(f"{A}/workspaces/{W2}/jobs/{i}", headers=H3).json()["status"]
            if s in ("done", "failed", "cancelled"):
                fin[i] = s
    time.sleep(1)
check("4 exports started at once all finish (or are politely limited)",
      all(s == "done" for s in fin.values()) and all(x in (202, 429) for x in codes) and len(fin) == len(ids),
      f"codes {codes}, results {sorted(fin.values())}, {time.time() - t:.0f}s")
check("API healthy at the end", httpx.get(A + "/health").status_code == 200)

# sign out everywhere (account B: account A's session was ended by the theft check above)
rb = httpx.post(A + "/auth/refresh", headers={"Cookie": "dy_refresh=" + cookie_of(r2)})
check("signing out works", httpx.post(A + "/auth/logout-all", headers={"Authorization": "Bearer " + rb.json()["access_token"], "Cookie": "dy_refresh=" + cookie_of(rb)}).status_code == 204)
check("after signing out everywhere, the refresh is refused", refresh(cookie_of(rb)) == 401)

print(json.dumps({"passed": sum(ok for _, ok, _ in results), "failed": [n for n, ok, _ in results if not ok],
                  "accounts": [f"prod-a-{stamp}@example.test", f"prod-b-{stamp}@example.test"]}))
