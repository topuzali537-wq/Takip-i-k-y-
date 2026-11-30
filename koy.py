"""Takipçi Köyü: her gün abone sayısına göre ev ekler/yıkar, yorumlara göre yeni yer ekler,
1080x1920 Shorts videosu üretir ve YouTube'a yükler. Ek paket gerekmez (Pillow + ffmpeg).
Kullanım:  python koy.py          (gerçek mod: YouTube anahtarları ortam değişkenlerinde)
           python koy.py --demo   (YouTube'a bağlanmadan deneme videosu)"""
import json, os, sys, random, math, subprocess, urllib.request, urllib.parse, datetime
from PIL import Image, ImageDraw, ImageFont

W, H, FPS, SURE = 1080, 1920, 30, 12
STATE = "durum.json"
KOY_ADI = os.environ.get("KOY_ADI", "TAKİPÇİ KÖYÜ")
GIZLILIK = os.environ.get("GIZLILIK", "public")  # public / unlisted / private
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
if not os.path.exists(FONT):
    FONT = "DejaVuSans-Bold.ttf"
def F(s): return ImageFont.truetype(FONT, int(s))

YERLER = {  # tür: (etiket, anahtar kelimeler, renk)
    "cami": ("Cami", ["cami", "mescit"], (235, 235, 225)),
    "okul": ("Okul", ["okul"], (230, 120, 80)),
    "cesme": ("Çeşme", ["çeşme", "cesme"], (90, 170, 230)),
    "park": ("Park", ["park", "bahçe", "bahce", "ağaç", "agac", "orman"], (70, 160, 70)),
    "market": ("Bakkal", ["market", "bakkal", "dükkan", "dukkan"], (240, 190, 60)),
    "kahve": ("Kahvehane", ["kahve", "çay ocağı", "cay ocagi"], (150, 95, 60)),
    "firin": ("Fırın", ["fırın", "firin", "ekmek"], (220, 150, 90)),
    "saglik": ("Sağlık Ocağı", ["hastane", "sağlık", "saglik", "doktor"], (240, 240, 245)),
    "saha": ("Saha", ["saha", "futbol", "maç", "mac"], (60, 180, 90)),
    "kutuphane": ("Kütüphane", ["kütüphane", "kutuphane", "kitap"], (140, 90, 160)),
    "degirmen": ("Değirmen", ["değirmen", "degirmen"], (200, 180, 140)),
    "gol": ("Gölet", ["göl", "gol ", "gölet", "golet"], (70, 140, 210)),
    "kopru": ("Köprü", ["köprü", "kopru"], (160, 140, 120)),
    "ahir": ("Ahır", ["ahır", "ahir", "inek", "koyun", "hayvan"], (170, 70, 50)),
}
EV_RENK = [(230, 90, 80), (90, 140, 220), (240, 200, 90), (130, 200, 120), (200, 130, 210),
           (250, 160, 90), (100, 200, 200), (240, 240, 230), (180, 120, 90)]

def kucuk(s): return s.replace("I", "ı").replace("İ", "i").lower()

# ---------------- YouTube ----------------
def yt_token():
    v = urllib.parse.urlencode({"client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
                                "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"}).encode()
    return json.load(urllib.request.urlopen("https://oauth2.googleapis.com/token", v))["access_token"]

def yt_get(tok, yol, **p):
    url = "https://www.googleapis.com/youtube/v3/" + yol + "?" + urllib.parse.urlencode(p)
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})))

def yt_veri(tok):
    ch = yt_get(tok, "channels", part="statistics", mine="true")["items"][0]
    abone = int(ch["statistics"]["subscriberCount"])
    yorumlar = []
    try:
        r = yt_get(tok, "commentThreads", part="snippet", allThreadsRelatedToChannelId=ch["id"], maxResults=100, order="time")
        for it in r.get("items", []):
            s = it["snippet"]["topLevelComment"]["snippet"]
            yorumlar.append({"id": it["id"], "yazar": s["authorDisplayName"].lstrip("@"), "metin": s["textOriginal"]})
    except Exception as e:
        print("Yorumlar alınamadı:", e)
    yeni_aboneler = []
    try:  # sadece aboneliğini herkese açık yapanlar görünür
        r = yt_get(tok, "subscriptions", part="subscriberSnippet", myRecentSubscribers="true", maxResults=50)
        yeni_aboneler = [i["subscriberSnippet"]["title"] for i in r.get("items", [])]
    except Exception as e:
        print("Abone isimleri alınamadı:", e)
    return abone, yorumlar, yeni_aboneler

def yt_yukle(tok, dosya, baslik, aciklama):
    meta = json.dumps({"snippet": {"title": baslik, "description": aciklama, "categoryId": "22",
                                   "tags": ["shorts", "köy", "takipçi köyü"]},
                       "status": {"privacyStatus": GIZLILIK, "selfDeclaredMadeForKids": False}}).encode()
    boy = os.path.getsize(dosya)
    req = urllib.request.Request("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                                 data=meta, method="POST", headers={"Authorization": "Bearer " + tok,
                                 "Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Type": "video/mp4",
                                 "X-Upload-Content-Length": str(boy)})
    yer = urllib.request.urlopen(req).headers["Location"]
    with open(dosya, "rb") as f:
        r = urllib.request.urlopen(urllib.request.Request(yer, data=f.read(), method="PUT",
                                   headers={"Content-Type": "video/mp4", "Content-Length": str(boy)}))
    vid = json.load(r)["id"]
    print("Yüklendi: https://youtube.com/shorts/" + vid)
    return vid

# ---------------- Köy mantığı ----------------
def yukle_durum():
    if os.path.exists(STATE):
        return json.load(open(STATE, encoding="utf-8"))
    return {"gun": 0, "abone": None, "evler": [], "yerler": [], "gorulen_yorumlar": [], "kullanilan_isimler": [], "sayac": 0}

def guncelle(d, abone, yorumlar, yeni_aboneler):
    d["gun"] += 1
    onceki = d["abone"] if d["abone"] is not None else abone
    if d["abone"] is None:  # ilk gün: mevcut abone sayısı kadar ev (en fazla 30, gerisi toplu)
        fark_ekle, fark_yik = min(abone, 30), 0
    else:
        fark = abone - onceki
        fark_ekle, fark_yik = max(fark, 0), max(-fark, 0)
    d["abone"] = abone
    yeni_yorumlar = [y for y in yorumlar if y["id"] not in d["gorulen_yorumlar"]]
    isim_havuzu = [n for n in yeni_aboneler if n not in d["kullanilan_isimler"]]
    isim_havuzu += [y["yazar"] for y in yeni_yorumlar if y["yazar"] not in d["kullanilan_isimler"] and y["yazar"] not in isim_havuzu]
    yikilan = []
    for _ in range(min(fark_yik, len(d["evler"]))):
        yikilan.append(d["evler"].pop())  # en son eklenen ev yıkılır
    eklenen = []
    for _ in range(fark_ekle):
        d["sayac"] += 1
        isim = isim_havuzu.pop(0) if isim_havuzu else "Komşu %d" % d["sayac"]
        d["kullanilan_isimler"].append(isim)
        ev = {"isim": isim[:14], "renk": random.randrange(len(EV_RENK)), "gun": d["gun"], "no": d["sayac"]}
        d["evler"].append(ev); eklenen.append(ev)
    var = {y["tur"] for y in d["yerler"]}
    oylar = {}
    for y in yeni_yorumlar:
        m = kucuk(y["metin"]) + " "
        for tur, (_, kel, _) in YERLER.items():
            if tur not in var and any(k in m for k in kel):
                oylar.setdefault(tur, []).append(y["yazar"])
    yeni_yerler = []
    for tur, kim in sorted(oylar.items(), key=lambda x: -len(x[1]))[:2]:  # günde en çok istenen 2 yer
        yer = {"tur": tur, "isteyen": kim[0][:16], "gun": d["gun"]}
        d["yerler"].append(yer); yeni_yerler.append(yer)
    d["gorulen_yorumlar"] = (d["gorulen_yorumlar"] + [y["id"] for y in yeni_yorumlar])[-3000:]
    return eklenen, yikilan, yeni_yerler

# ---------------- Çizim ----------------
def izgara(n, x0, y0, x1, y1, maks=170):
    if n == 0: return []
    w, h = x1 - x0, y1 - y0
    best = (0, 1)
    for c in range(1, n + 1):
        r = math.ceil(n / c); s = min(w / c, h / r, maks)
        if s > best[0]: best = (s, c)
    s, c = best; r = math.ceil(n / c)
    ox, oy = x0 + (w - c * s) / 2, y0 + (h - r * s) / 2
    out = []
    for i in range(n):
        rr, cc = divmod(i, c)
        rnd = random.Random(i)
        out.append((ox + (cc + .5) * s + rnd.uniform(-.06, .06) * s, oy + (rr + 1) * s - s * .12, s))
    return out

def ev_ciz(d, cx, by, s, ev, sx=1.0, sy=1.0, font=None):
    if sx <= 0.01 or sy <= 0.01: return
    renk = EV_RENK[ev["renk"] % len(EV_RENK)]
    bw, bh = s * .62 * sx, s * .38 * sy
    rh = s * .26 * sy
    d.rectangle([cx - bw / 2, by - bh, cx + bw / 2, by], fill=renk, outline=(60, 40, 30), width=max(1, int(s / 45)))
    d.polygon([(cx - bw / 2 - s * .06 * sx, by - bh), (cx + bw / 2 + s * .06 * sx, by - bh), (cx, by - bh - rh)],
              fill=(170, 60, 45), outline=(80, 30, 20))
    d.rectangle([cx - bw * .12, by - bh * .55, cx + bw * .12, by], fill=(110, 70, 40))
    if s > 50:
        d.rectangle([cx + bw * .22, by - bh * .8, cx + bw * .42, by - bh * .5], fill=(200, 230, 250), outline=(60, 40, 30))
    if font and sy > .9:
        t = ev["isim"]
        tw = d.textlength(t, font=font)
        d.text((cx - tw / 2, by + 2), t, font=font, fill=(255, 255, 255), stroke_width=2, stroke_fill=(40, 60, 30))

def yer_ciz(d, cx, by, s, yer, k=1.0, font=None):
    if k <= 0.01: return
    etiket, _, renk = YERLER[yer["tur"]]
    s2 = s * k; t = yer["tur"]
    if t in ("park",):
        for dx in (-.25, 0, .25):
            d.rectangle([cx + dx * s2 - s2 * .03, by - s2 * .2, cx + dx * s2 + s2 * .03, by], fill=(110, 70, 40))
            d.ellipse([cx + dx * s2 - s2 * .14, by - s2 * .5, cx + dx * s2 + s2 * .14, by - s2 * .18], fill=renk)
    elif t in ("cesme", "gol"):
        d.ellipse([cx - s2 * .38, by - s2 * .22, cx + s2 * .38, by], fill=renk, outline=(40, 80, 140), width=3)
        if t == "cesme":
            d.rectangle([cx - s2 * .05, by - s2 * .45, cx + s2 * .05, by - s2 * .1], fill=(200, 200, 200))
    elif t == "saha":
        d.rectangle([cx - s2 * .42, by - s2 * .3, cx + s2 * .42, by], fill=renk, outline=(255, 255, 255), width=3)
        d.line([cx, by - s2 * .3, cx, by], fill=(255, 255, 255), width=3)
    else:
        bw, bh = s2 * .6, s2 * .36
        d.rectangle([cx - bw / 2, by - bh, cx + bw / 2, by], fill=renk, outline=(60, 50, 40), width=3)
        if t == "cami":
            d.ellipse([cx - bw * .3, by - bh - bw * .3, cx + bw * .3, by - bh + bw * .3], fill=(120, 170, 200))
            d.rectangle([cx + bw / 2 + s2 * .02, by - s2 * .75, cx + bw / 2 + s2 * .07, by], fill=(235, 235, 225), outline=(90, 90, 90))
        elif t == "degirmen":
            for a in range(4):
                ang = a * math.pi / 2 + .5
                d.line([cx, by - bh - s2 * .05, cx + math.cos(ang) * s2 * .3, by - bh - s2 * .05 + math.sin(ang) * s2 * .3], fill=(90, 70, 50), width=5)
        else:
            d.polygon([(cx - bw / 2 - 6, by - bh), (cx + bw / 2 + 6, by - bh), (cx, by - bh - s2 * .2)], fill=(120, 60, 50))
            if t == "okul":
                d.line([cx, by - bh - s2 * .2, cx, by - bh - s2 * .45], fill=(80, 80, 80), width=3)
                d.rectangle([cx, by - bh - s2 * .45, cx + s2 * .16, by - bh - s2 * .35], fill=(220, 30, 40))
    if font and k > .9:
        tw = d.textlength(etiket, font=font)
        d.text((cx - tw / 2, by + 4), etiket, font=font, fill=(255, 245, 200), stroke_width=3, stroke_fill=(50, 40, 20))

def ease_back(t):
    t = max(0, min(1, t)); c = 1.70158
    return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2

def video_yap(d, eklenen, yikilan, yeni_yerler, cikti):
    gun = d["gun"]
    eski_evler = [e for e in d["evler"] if e not in eklenen] + list(reversed(yikilan))
    tum_evler = eski_evler + eklenen  # yıkılanlar sonda değil, eklenenlerden önce; konumlar sabit
    yer_listesi = d["yerler"]
    ev_yer = izgara(len(tum_evler), 50, 900, 1030, 1640)
    yer_yer = izgara(len(yer_listesi), 60, 560, 1020, 840, maks=230)
    # sabit arka plan
    bg = Image.new("RGB", (W, H))
    g = ImageDraw.Draw(bg)
    for y in range(H):
        if y < 820:
            t = y / 820; g.line([(0, y), (W, y)], fill=(int(120 + 90 * t), int(190 + 40 * t), 250))
        else:
            t = (y - 820) / (H - 820); g.line([(0, y), (W, y)], fill=(int(110 - 40 * t), int(180 - 50 * t), int(80 - 30 * t)))
    g.polygon([(0, 830), (250, 600), (520, 830)], fill=(120, 150, 170))
    g.polygon([(380, 830), (720, 540), (1080, 830)], fill=(105, 135, 160))
    g.ellipse([820, 120, 960, 260], fill=(255, 230, 120))
    g.text((W / 2, 150), KOY_ADI, font=F(86), fill=(255, 255, 255), anchor="mm", stroke_width=6, stroke_fill=(60, 90, 40))
    g.rounded_rectangle([0, 1700, W, H], 0, fill=(40, 55, 30))
    g.text((W / 2, 1765), "Abone ol, köye evin eklensin!", font=F(50), fill=(255, 230, 120), anchor="mm")
    g.text((W / 2, 1840), "Köye ne eklensin? Yorumlara yaz", font=F(42), fill=(255, 255, 255), anchor="mm")
    if not yer_listesi:
        g.text((W / 2, 700), "Henüz yer yok - yorumlarda iste!", font=F(40), fill=(255, 255, 255), anchor="mm", stroke_width=3, stroke_fill=(50, 70, 40))
    ev_font = F(max(12, min(26, ev_yer[0][2] * .15))) if ev_yer else None
    yer_font = F(max(16, min(32, yer_yer[0][2] * .14))) if yer_yer else None
    f_bilgi, f_dev = F(52), F(170)
    yikilan_set = {id(e) for e in yikilan}; eklenen_set = {id(e) for e in eklenen}
    yeni_yer_set = {id(y) for y in yeni_yerler}
    tmp = cikti[:-4] + ".tmp.mp4"
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-shortest",
                           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-movflags", "+faststart", tmp], stdin=subprocess.PIPE)
    for fr in range(SURE * FPS):
        t = fr / FPS
        im = bg.copy(); dr = ImageDraw.Draw(im)
        ev_sayisi = len(eski_evler) - (len(yikilan) if t > 4 else 0) + (len(eklenen) if t > 7 else 0)
        dr.text((W / 2, 260), f"Gün {gun}  •  {ev_sayisi} ev  •  {len(yer_listesi) - (0 if t > 8 else len(yeni_yerler))} yer",
                font=f_bilgi, fill=(255, 255, 255), anchor="mm", stroke_width=4, stroke_fill=(50, 80, 40))
        for yer, (cx, by, s) in zip(yer_listesi, yer_yer):
            k = ease_back((t - 6.5) / .8) if id(yer) in yeni_yer_set else 1
            yer_ciz(dr, cx, by, s, yer, k, yer_font)
        for i, (ev, (cx, by, s)) in enumerate(zip(tum_evler, ev_yer)):
            sx = sy = 1.0
            if id(ev) in yikilan_set:
                if 2.2 < t < 3.2: cx += math.sin(t * 60) * s * .06
                elif t >= 3.2: sy = max(0, 1 - (t - 3.2) / .5)
                if 3.2 < t < 4.4:
                    for j in range(6):
                        r = s * (.1 + .25 * (t - 3.2)); a = j * 1.05
                        dr.ellipse([cx + math.cos(a) * r * 1.6 - r / 2, by - s * .1 - r / 2 + math.sin(a) * r * .5,
                                    cx + math.cos(a) * r * 1.6 + r / 2, by - s * .1 + r / 2 + math.sin(a) * r * .5], fill=(170, 160, 150))
                if t >= 3.7: continue
            if id(ev) in eklenen_set:
                k0 = 4.3 + 2.2 * (eklenen.index(ev) / max(1, len(eklenen)))
                sx = sy = ease_back((t - k0) / .5)
            ev_ciz(dr, cx, by, s, ev, sx, sy, ev_font)
        # açılış kartı
        if t < 2:
            a = 1 if t < 1.4 else 1 - (t - 1.4) / .6
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
            od.rounded_rectangle([90, 760, 990, 1160], 40, fill=(30, 40, 25, int(210 * a)))
            od.text((W / 2, 900), f"GÜN {gun}", font=f_dev, fill=(255, 230, 120, int(255 * a)), anchor="mm")
            od.text((W / 2, 1060), "Köyde bugün neler oldu?", font=F(54), fill=(255, 255, 255, int(255 * a)), anchor="mm")
            im = Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB"); dr = ImageDraw.Draw(im)
        # bölüm başlıkları
        def serit(yazi, renk):
            fs = 54
            while fs > 30 and dr.textlength(yazi, font=F(fs)) > 880: fs -= 2
            dr.rounded_rectangle([60, 380, 1020, 480], 30, fill=renk)
            dr.text((W / 2, 430), yazi, font=F(fs), fill=(255, 255, 255), anchor="mm")
        if yikilan and 2.1 < t < 4.2: serit(f"-{len(yikilan)} komşu ayrıldı, ev yıkıldı", (180, 50, 40))
        elif eklenen and 4.2 < t < 6.6: serit(f"+{len(eklenen)} yeni komşu geldi!", (40, 140, 60))
        elif yeni_yerler and 6.6 < t < 8.4:
            y = yeni_yerler[0]; serit(f"Yeni: {YERLER[y['tur']][0]} ({y['isteyen']} istedi)", (40, 100, 170))
        elif not (yikilan or eklenen or yeni_yerler) and 2.1 < t < 8: serit("Köyde sakin bir gün", (90, 90, 90))
        if t > 9:  # kapanış özeti
            p = min(1, (t - 9) / .5); y0 = 1700 - 330 * p
            dr.rounded_rectangle([60, y0, 1020, y0 + 300], 36, fill=(255, 248, 225), outline=(60, 90, 40), width=6)
            dr.text((W / 2, y0 + 70), f"Toplam {len(d['evler'])} ev • {len(yer_listesi)} yer", font=F(56), fill=(50, 70, 30), anchor="mm")
            dr.text((W / 2, y0 + 155), f"+{len(eklenen)} yeni   -{len(yikilan)} yıkılan", font=F(48), fill=(120, 70, 40), anchor="mm")
            dr.text((W / 2, y0 + 235), "Yarın köye ne eklensin?", font=F(46), fill=(40, 100, 170), anchor="mm")
        ff.stdin.write(im.tobytes())
    ff.stdin.close()
    if ff.wait() != 0: raise SystemExit("ffmpeg hatası")
    os.replace(tmp, cikti)

# ---------------- Ana akış ----------------
def main():
    demo = "--demo" in sys.argv or not os.environ.get("YT_REFRESH_TOKEN")
    d = yukle_durum()
    if demo:
        print("DEMO modu: YouTube'a bağlanılmıyor, yükleme yapılmıyor.")
        rnd = random.Random(d["gun"] + 7)
        onceki = d["abone"] if d["abone"] is not None else 12
        abone = onceki if d["abone"] is None else onceki + rnd.randint(2, 6) - rnd.randint(0, 2)
        ornek = ["köye bir cami yapın", "okul olsun!", "çeşme eklesene", "kahvehane şart", "futbol sahası lütfen", "bir park olsun"]
        yorumlar = [{"id": f"demo{d['gun']}_{i}", "yazar": rnd.choice(["Ayşe", "Mehmet", "Zeynep", "Ali", "Elif", "Can", "Fatma", "Emre"]) + str(rnd.randint(1, 99)),
                     "metin": rnd.choice(ornek)} for i in range(3)]
        yeni = []
    else:
        tok = yt_token()
        abone, yorumlar, yeni = yt_veri(tok)
    eklenen, yikilan, yeni_yerler = guncelle(d, abone, yorumlar, yeni)
    cikti = f"koy_gun_{d['gun']}.mp4"
    video_yap(d, eklenen, yikilan, yeni_yerler, cikti)
    print(f"Gün {d['gun']}: +{len(eklenen)} ev, -{len(yikilan)} ev, yeni yerler: {[y['tur'] for y in yeni_yerler]} -> {cikti}")
    if not demo:
        baslik = f"{KOY_ADI.title()} - Gün {d['gun']} | {len(d['evler'])} ev #shorts"
        aciklama = (f"Her abone köye bir ev ekliyor, abonelikten çıkan olursa ev yıkılıyor!\n"
                    f"Bugün: +{len(eklenen)} yeni komşu, -{len(yikilan)} yıkılan ev.\n"
                    f"Yorumlara köye ne eklensin yaz (okul, cami, çeşme, park, fırın, saha...)\n#shorts #köy")
        yt_yukle(tok, cikti, baslik[:100], aciklama)
    json.dump(d, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

if __name__ == "__main__":
    main()
