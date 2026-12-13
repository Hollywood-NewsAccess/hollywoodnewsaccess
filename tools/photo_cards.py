"""Photo cards: every social card carries a real, licensed photo (Terry, Dec 10 2026:
never post a text-only card). Reads data/photo-cards.json, pulls each Commons photo,
refuses anything not clearly free, builds a branded 1080x1350 card, credits the photographer."""
import json, re, io, sys, html, textwrap, urllib.request, urllib.parse
from PIL import Image, ImageDraw, ImageFont, ImageOps
UA = {"User-Agent": "PRSTARPOWER-photo-cards/1.0 (info@prstarpower.com)"}
def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
def strip(s): return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()
def font(bold, size):
    for p in (["/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"] if bold
              else ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]):
        try: return ImageFont.truetype(p, size)
        except OSError: pass
    return ImageFont.load_default()
jobs = json.load(open("data/photo-cards.json"))["cards"]
for j in jobs:
    need_card = not j.get("done")
    need_web = bool(j.get("out_web")) and not j.get("web_done")
    if not (need_card or need_web): continue
    # A job can name a file, or give commons_search: the robot then takes the first
    # clearly free, large-enough photo that Commons returns for that search.
    names = [j["commons_file"]] if j.get("commons_file") else []
    if not names and j.get("commons_search"):
        sq = urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": j["commons_search"] + " filetype:bitmap",
              "srnamespace": 6, "srlimit": 15, "format": "json"})
        names = [r["title"][5:] for r in json.loads(get("https://commons.wikimedia.org/w/api.php?" + sq))["query"]["search"]]
    ii = None
    for name in names:
        q = urllib.parse.urlencode({"action": "query", "titles": "File:" + name, "prop": "imageinfo",
             "iiprop": "url|extmetadata|size", "iiurlwidth": 1600, "format": "json"})
        page = list(json.loads(get("https://commons.wikimedia.org/w/api.php?" + q))["query"]["pages"].values())[0]
        c = (page.get("imageinfo") or [None])[0]
        if not c: continue
        ex = c.get("extmetadata", {})
        lic = strip(ex.get("LicenseShortName", {}).get("value"))
        author = strip(ex.get("Artist", {}).get("value")) or strip(ex.get("Credit", {}).get("value"))
        if not lic or not author or re.search(r"fair use|non-?free|copyright", lic, re.I):
            print("SKIP not clearly free:", name, lic); continue
        if c.get("width", 0) < 900 or c.get("height", 0) < 600 or not re.search(r"\.(jpe?g|png)$", name, re.I):
            print("SKIP too small or not a photo:", name); continue
        ii = c; j["commons_file"] = name; break
    if not ii:
        print("NO FREE PHOTO for job:", j.get("out")); continue
    src = ImageOps.exif_transpose(Image.open(io.BytesIO(get(ii.get("thumburl") or ii["url"])))).convert("RGB")
    if need_web:
        # Clean photo for the website: no text on it, face kept in frame (16:9).
        # A wide photo is cropped to 16:9. A portrait or tight head shot is never
        # cropped (that cut faces off at the forehead): the whole photo sits in the
        # middle of the frame on a soft, darkened, blurred copy of itself.
        if src.width / src.height >= 1.5:
            ImageOps.fit(src, (1600, 900), centering=(0.5, j.get("web_focus_y", 0.25))).save(j["out_web"], quality=88)
        else:
            from PIL import ImageFilter, ImageEnhance
            back = ImageEnhance.Brightness(ImageOps.fit(src, (1600, 900)).filter(ImageFilter.GaussianBlur(40))).enhance(0.45)
            fg = ImageOps.contain(src, (1600, 900))
            back.paste(fg, ((1600 - fg.width) // 2, (900 - fg.height) // 2))
            back.save(j["out_web"], quality=88)
        j["web_done"] = True
        print("WEB ", j["out_web"])
    if not need_card:
        continue
    img = src
    W, H = 1080, 1350
    img = ImageOps.fit(img, (W, H), centering=(j.get("focus_x", 0.5), j.get("focus_y", 0.3)))
    # dark fade on the lower half only, so faces stay clean
    fade = Image.new("L", (1, H))
    for y in range(H): fade.putpixel((0, y), int(max(0, min(255, (y - H * 0.45) / (H * 0.4) * 235))))
    img.paste(Image.new("RGB", (W, H), j["bg"]), (0, 0), fade.resize((W, H)))
    d = ImageDraw.Draw(img); acc = j["accent"]
    d.rectangle([0, 0, W, 12], fill=acc)
    d.rectangle([48, 48, 48 + 20 + d.textlength(j["brand"].upper(), font(True, 40)), 104], fill=j["bg"])
    d.text((58, 52), j["brand"].upper(), font=font(True, 40), fill=acc)
    lines = textwrap.wrap(j["headline"], 24)[:3]
    y = H - 190 - len(lines) * 78
    d.text((60, y - 52), j["kicker"].upper(), font=font(True, 32), fill=acc)
    for l in lines: d.text((60, y), l, font=font(True, 68), fill="white"); y += 78
    d.rectangle([60, H - 120, W - 60, H - 117], fill=acc)
    d.text((60, H - 100), j["domain"], font=font(False, 34), fill="white")
    cred = "Photo: %s / %s via Wikimedia Commons" % (author[:48], lic)
    d.text((60, H - 50), cred, font=font(False, 20), fill="#CCCCCC")
    img.save(j["out"], quality=90)
    credit_html = 'Photo: %s, %s, via <a href="%s" target="_blank" rel="noopener">Wikimedia Commons</a>.' % (
        html.escape(author), html.escape(lic), html.escape(strip(ex.get("DescriptionUrl", {}).get("value")) or ii["descriptionurl"]))
    for f in j.get("pages", []):
        plain = "Photo: %s, %s, via Wikimedia Commons" % (author, lic)
        s = open(f, encoding="utf-8").read().replace("PHOTO_CREDIT_PENDING", plain if f.endswith(".json") else credit_html)
        open(f, "w", encoding="utf-8").write(s)
    j["done"] = True; j["credit"] = "%s, %s" % (author, lic)
    print("CARD", j["out"], "|", j["credit"])
json.dump({"_note": "Photo cards robot. Add a job; push; the card is built in Actions.", "cards": jobs},
          open("data/photo-cards.json", "w"), indent=1, ensure_ascii=False)
