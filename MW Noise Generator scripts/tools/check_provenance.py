"""Check that videos/drone.mp4, videos/satellite.mp4 and videos/satellite_2d.mp4 are the files that the Internet Archive's Wayback Machine
captured from YouTube, and read what the archived YouTube watch pages say about them.

  python3 tools/check_provenance.py                  # about 1-3 minutes; writes out/provenance.json
  python3 tools/check_provenance.py --no-download    # index digests and watch pages only

For each video:
  1. The local file: size, SHA-256, and SHA-1 in base 32 (the form of the archive's index digests).
  2. The archive's YouTube lookup (web.archive.org/web/<time>oe_/http://wayback-fakeurl.archive.org/yt/<video ID>)
     redirects to the capture of the video stream nearest to <time> ("2" = the default). The redirect gives the capture
     time and the original stream URL. The satellite video has two captures 5 s apart: the stereo stream (format 84)
     and the 2D stream (format 22, found by asking for a time before it).
  3. The archive's capture index (CDX) for that stream URL gives the digest of the captured bytes, which the archive
     recorded at capture time. It must equal the local file's SHA-1.
  4. A full download of the capture (raw bytes, "id_"), resumed with range requests if it stops short. Its SHA-256 must
     equal the local file's.
  5. The capture index of the YouTube watch page, and the first captured page: its own digest is checked, then the
     title, the channel, the "Published on" date and the length are read from it.
Network: web.archive.org only. The archive sometimes answers "Temporarily Offline"; the tool waits and retries.
"""
import argparse
import base64
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
UA = "MH370-noise-provenance-check/1.0"
VIDEOS = [
    {"name": "satellite", "file": "videos/satellite.mp4", "youtube_id": "5Ok1A1fSzxY", "lookup_time": "2"},
    {"name": "satellite_2d", "file": "videos/satellite_2d.mp4", "youtube_id": "5Ok1A1fSzxY",
     "lookup_time": "20140101000000"},
    {"name": "drone", "file": "videos/drone.mp4", "youtube_id": "ShapuD290K0", "lookup_time": "2"},
]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(url, headers=None, follow=True, tries=6):
    """(status, headers, body) with retries for network errors, 5xx and the 'Temporarily Offline' page."""
    opener = urllib.request.build_opener() if follow else urllib.request.build_opener(NoRedirect)
    wait = 10
    for k in range(tries):
        req = urllib.request.Request(url, headers=dict({"User-Agent": UA}, **(headers or {})))
        try:
            with opener.open(req, timeout=120) as r:
                status, hdr, body = r.status, dict(r.headers), b""
                try:
                    body = r.read()
                except Exception as e:                 # a short read: return what arrived
                    body = getattr(e, "partial", b"") or b""
        except urllib.error.HTTPError as e:
            status, hdr, body = e.code, dict(e.headers), e.read() if e.fp else b""
            if status in (301, 302, 303, 307, 308) and not follow:
                return status, hdr, body
        except Exception as e:
            print("    network error (%s); retry in %d s" % (e.__class__.__name__, wait), flush=True)
            time.sleep(wait)
            wait *= 2
            continue
        offline = status >= 500 or (b"Temporarily Offline" in body[:4000] and b"<html" in body[:200].lower())
        if offline and k < tries - 1:
            print("    archive answered %d%s; retry in %d s" % (status, " (Temporarily Offline)" if status < 500 else "",
                                                               wait), flush=True)
            time.sleep(wait)
            wait *= 2
            continue
        return status, hdr, body
    raise RuntimeError("no answer from " + url)


def sha1_b32(data):
    return base64.b32encode(hashlib.sha1(data).digest()).decode()


def cdx(url, extra=""):
    q = "https://web.archive.org/cdx/search/cdx?url=%s&output=json&fl=timestamp,original,mimetype,statuscode,digest,length%s" % (
        urllib.parse.quote(url, safe=""), extra)
    status, _, body = request(q)
    if status != 200:
        return []
    try:
        rows = json.loads(body.decode("utf-8") or "[]")
    except ValueError:
        return []
    return [dict(zip(rows[0], r)) for r in rows[1:]] if rows else []


def download(url, expect=None):
    """Full raw download, resumed with Range requests."""
    data = b""
    total = expect
    for attempt in range(12):
        hdr = {"Range": "bytes=%d-" % len(data)} if data else {}
        status, h, body = request(url, hdr)
        if status == 200 and data:                     # the server ignored the range: start again
            data = b""
        if status not in (200, 206):
            raise RuntimeError("HTTP %d for %s" % (status, url))
        cr = h.get("Content-Range") or h.get("content-range")
        if cr and "/" in cr:
            total = int(cr.split("/")[-1])
        elif status == 200 and (h.get("Content-Length") or h.get("content-length")):
            total = int(h.get("Content-Length") or h.get("content-length"))
        data += body
        print("    downloaded %d of %s bytes" % (len(data), total), flush=True)
        if total is not None and len(data) >= total:
            return data[:total], attempt + 1
    raise RuntimeError("download stopped short at %d bytes" % len(data))


def watch_page(yid):
    rows = [r for r in cdx("youtube.com/watch?v=" + yid) if r["statuscode"] == "200" and r["mimetype"] == "text/html"]
    out = {"captures_200": len(rows), "capture_times": [r["timestamp"] for r in rows]}
    if not rows:
        return out
    first = rows[0]
    url = "https://web.archive.org/web/%sid_/%s" % (first["timestamp"], first["original"])
    status, _, body = request(url)
    s = body.decode("utf-8", "replace")

    def find(pat):
        m = re.search(pat, s)
        return m.group(1).strip() if m else None
    out.update({
        "first_capture": first["timestamp"], "first_capture_url": url, "index_digest": first["digest"],
        "page_digest": sha1_b32(body), "digest_ok": sha1_b32(body) == first["digest"],
        "title": find(r'<meta name="title" content="([^"]*)"'),
        "channel_id": find(r'<meta itemprop="channelId" content="([^"]*)"'),
        "channel_name": find(r'yt-user-name[^>]*data-name="watch">([^<]+)<') or find(r'<img alt="([^"]+)"[^>]*yt3\.ggpht'),
        "published": find(r"(?:Published|Uploaded) on ([A-Z][a-z]{2} \d{1,2}, \d{4})")
                     or find(r'itemprop="datePublished" content="([^"]+)"'),
        "length_seconds": find(r'"length_seconds":\s*"?(\d+)'),
    })
    return out


def check(v, do_download):
    path = os.path.join(ROOT, v["file"])
    local = open(path, "rb").read()
    rec = {"name": v["name"], "file": v["file"], "youtube_id": v["youtube_id"], "bytes": len(local),
           "sha256": hashlib.sha256(local).hexdigest(), "sha1_base32": sha1_b32(local)}
    print("%s: %s, %d bytes, SHA-256 %s" % (v["name"], v["file"], len(local), rec["sha256"]), flush=True)
    look = "https://web.archive.org/web/%soe_/http://wayback-fakeurl.archive.org/yt/%s" % (v["lookup_time"], v["youtube_id"])
    status, h, _ = request(look, follow=False)
    loc = h.get("Location") or h.get("location") or ""
    m = re.match(r"https?://web\.archive\.org/web/(\d{14})[a-z_]*/(.*)$", loc)
    rec["lookup"] = {"url": look, "status": status, "location": loc}
    if not m:
        print("  lookup gave no capture (HTTP %d)" % status)
        return rec
    ts, original = m.group(1), m.group(2)
    itag = (re.search(r"[?&]itag=(\d+)", original) or [None, None])[1]
    lmt = (re.search(r"[?&]lmt=(\d+)", original) or [None, None])[1]
    sid = (re.search(r"[?&]id=([^&]+)", original) or [None, None])[1]
    rec["capture"] = {"timestamp": ts, "original": original, "itag": itag, "stream_id": sid,
                      "lmt_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(int(lmt) / 1e6)) if lmt else None}
    print("  capture %s, YouTube format (itag) %s, stream ID %s%s" % (ts, itag, sid, ", stream last modified %s UTC" %
                                                                    rec["capture"]["lmt_utc"] if lmt else ""), flush=True)
    rows = [r for r in cdx(original) if r["timestamp"] == ts]
    if rows:
        r = rows[0]
        rec["index"] = r
        rec["index_digest_ok"] = r["digest"] == rec["sha1_base32"]
        print("  capture index: status %s, %s, digest %s -> %s" % (r["statuscode"], r["mimetype"], r["digest"],
              "SAME as the local file" if rec["index_digest_ok"] else "DIFFERENT from the local file"), flush=True)
    else:
        print("  capture index: no row for this capture", flush=True)
    if do_download:
        raw = "https://web.archive.org/web/%sid_/%s" % (ts, original)
        data, n = download(raw, len(local))
        rec["download"] = {"url": raw, "requests": n, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        rec["download_ok"] = data == local
        print("  full download: %d bytes in %d request(s), SHA-256 %s -> %s" % (
            len(data), n, rec["download"]["sha256"], "SAME bytes" if rec["download_ok"] else "DIFFERENT"), flush=True)
    rec["watch_page"] = watch_page(v["youtube_id"])
    w = rec["watch_page"]
    print("  watch page: %d captures; first %s (digest %s): %r by %s (%s), published %s, %s s" % (
        w.get("captures_200", 0), w.get("first_capture"), "ok" if w.get("digest_ok") else "NOT ok", w.get("title"),
        w.get("channel_name"), w.get("channel_id"), w.get("published"), w.get("length_seconds")), flush=True)
    return rec


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-download", action="store_true")
    ap.add_argument("--out", default=os.path.join(ROOT, "out", "provenance.json"))
    a = ap.parse_args()
    recs = [check(v, not a.no_download) for v in VIDEOS]
    ok = all(r.get("index_digest_ok") is not False and r.get("download_ok") is not False and "capture" in r for r in recs)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    json.dump({"checked_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "videos": recs, "all_ok": ok},
              open(a.out, "w"), indent=1)
    print("all checks %s; record: %s" % ("PASSED" if ok else "FAILED", a.out))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
